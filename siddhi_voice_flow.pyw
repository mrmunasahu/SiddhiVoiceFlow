"""
Siddhi Voice Flow — Floating Voice Dictation & Neural TTS Desktop App.

Captures microphone speech via configurable global hotkeys, trims silence with
Silero ONNX VAD, transcribes/translates using Groq Cloud, Gemini Cloud, or
offline Faster-Whisper (plus optional OpenAI-compatible LLM formatting), and
pastes clean text into the active foreground application.
"""

import asyncio
import logging
import math
import os
import sys
import threading
import time
import tkinter as tk
from typing import Optional

import certifi
import customtkinter as ctk
import edge_tts
import numpy as np
import pyautogui
import pyperclip
import pystray
import pyttsx3
import sounddevice as sd
import soundfile as sf
from PIL import Image

from config_manager import LOCAL_MODEL_SPECS, PROMPT_MODES, load_config, save_config
from context_detector import get_active_app_context
from hotkey_manager import HotkeyPoller
from paths import get_log_file, get_temp_tts_file, migrate_legacy_files, resolve_asset
from stats_manager import StatsManager
from studio_dashboard import StudioDashboard
from transcriber import TranscriptionEngine

os.environ.setdefault("SSL_CERT_FILE", certifi.where())
os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())

APP_TITLE = "Siddhi Voice Flow"
pyautogui.PAUSE = 0.05


if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _setup_logging() -> None:
    log_path = get_log_file()
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=True,
    )


class VoiceFlowApp:
    """Main desktop UI, audio recorder, hotkey handler, and tray controller."""

    def __init__(self) -> None:
        migrate_legacy_files()
        _setup_logging()
        logging.info("Initializing %s...", APP_TITLE)

        self.config = load_config()
        self.stats_mgr = StatsManager()
        self.engine = TranscriptionEngine(target_samplerate=16000)

        self.rec_start_time = 0.0
        self.is_recording = False
        self.is_speaking = False
        self.audio_frames: list = []
        self.native_samplerate = 44100
        self.target_samplerate = 16000
        self.model_loaded = False
        self.stream: Optional[sd.InputStream] = None
        self.current_rms = 0.0
        self.wave_phase = 0.0
        self.current_model_name = str(self.config.get("active_model", "groq-cloud"))
        self.drag_data = {"x": 0, "y": 0}
        self._current_state = "idle"
        self._active_app_ctx = get_active_app_context()

        try:
            dev = sd.query_devices(kind="input")
            self.native_samplerate = int(dev["default_samplerate"])
            logging.info("Mic: %s @ %dHz", dev["name"], self.native_samplerate)
        except Exception as exc:
            logging.warning("Mic query failed: %s", exc)

        try:
            self.tts_engine = pyttsx3.init()
            self.tts_engine.setProperty("rate", 175)
        except Exception:
            self.tts_engine = None

        self._build_ui()
        self.studio_dashboard = StudioDashboard(
            self.root,
            self.stats_mgr,
            self.config,
            save_config,
            on_switch_model=self.switch_model,
            on_settings_updated=self._apply_runtime_settings,
        )

        self.hotkey_poller = HotkeyPoller(
            on_hold_start=self._on_hold_start,
            on_hold_stop=self._on_hold_stop,
            on_toggle=self._on_toggle_key,
            on_tts=self._speak_selected,
        )
        self._apply_runtime_settings()
        self.hotkey_poller.start()

        threading.Thread(target=self._load_model, daemon=True).start()

    # ── Runtime Settings & Model Loading ─────────────────────────────
    def _apply_runtime_settings(self) -> None:
        try:
            self.hotkey_poller.update_hotkeys(
                self.config.get("hold_hotkey", "ctrl+win"),
                self.config.get("toggle_hotkey", "f8"),
                self.config.get("tts_hotkey", "f9"),
            )
        except ValueError as exc:
            logging.warning("Failed to apply hotkeys: %s", exc)
        if self.model_loaded:
            self.root.after(0, lambda: self._set_status("ready", self._ready_label()))

    def _ready_label(self) -> str:
        hk = str(self.config.get("hold_hotkey", "ctrl+win")).upper()
        return f"Ready · {hk}"

    def _model_badge_text(self) -> str:
        if "groq" in self.current_model_name:
            return "Groq"
        if "gemini" in self.current_model_name:
            return "Gemini"
        return "Local"

    def _load_model(self) -> None:
        m_name = self.current_model_name
        if m_name in ("groq-cloud", "gemini-cloud"):
            self.model_loaded = True
            self.root.after(0, lambda: self._set_status("ready", self._ready_label()))
            return

        self.root.after(0, lambda: self._set_status("loading", f"Loading {m_name}..."))
        try:
            loaded_name = self.engine.load_local_model(m_name, self.config)
            self.current_model_name = loaded_name
            self.config["active_model"] = loaded_name
            save_config(self.config)
            self.model_loaded = True
            self.root.after(0, lambda: self._set_status("ready", self._ready_label()))
        except Exception as exc:
            logging.error("Model load error: %s", exc, exc_info=True)
            self.root.after(0, lambda: self._set_status("error", "Model load failed"))

    def switch_model(self, model_name: str) -> None:
        """Switch active transcription engine safely without blocking UI."""
        if self.is_recording:
            return
        self.model_loaded = False
        self.current_model_name = model_name
        self.config["active_model"] = model_name
        save_config(self.config)

        if model_name in ("groq-cloud", "gemini-cloud"):
            self.model_loaded = True
            self._set_status("ready", self._ready_label())
            key_name = "GROQ_API_KEY" if model_name == "groq-cloud" else "GEMINI_API_KEY"
            if not self.config.get(key_name) and not os.environ.get(key_name):
                self.studio_dashboard.open("ai_keys")
            return

        self._set_status("loading", f"Loading {model_name}...")
        threading.Thread(target=self._load_model, daemon=True).start()

    def switch_prompt_mode(self, mode_key: str) -> None:
        """Switch active Prompt Mode from Tray/Context menu cleanly."""
        if mode_key not in PROMPT_MODES:
            return
        self.config["prompt_mode"] = mode_key
        save_config(self.config)
        label = PROMPT_MODES[mode_key]["label"]
        self._set_status("success", f"Mode: {label[:14]}")
        self.root.after(1200, lambda: self._set_status("ready", self._ready_label()))

    # ── UI & Tray Setup ──────────────────────────────────────────────
    def _build_ui(self) -> None:
        ctk.set_appearance_mode("dark")
        self.root = ctk.CTk()
        self.root.title(APP_TITLE)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", "#010101")
        self.root.configure(fg_color="#010101")

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w, h = 235, 34
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{sh - h - 55}")

        self.pill_frame = ctk.CTkFrame(self.root, fg_color="#090d16", border_width=0, corner_radius=17)
        self.pill_frame.pack(fill="both", expand=True, padx=2, pady=2)
        self.pill_frame.grid_columnconfigure(0, weight=1)

        self.info_frame = ctk.CTkFrame(self.pill_frame, fg_color="transparent")
        self.info_frame.grid(row=0, column=0, sticky="w", padx=(12, 4), pady=2)

        self.title_label = ctk.CTkLabel(
            self.info_frame,
            text=self._ready_label(),
            font=ctk.CTkFont(family="Segoe UI", size=9, weight="bold"),
            text_color="#f8fafc",
            anchor="w",
        )
        self.title_label.pack(anchor="w")

        self.wave_canvas = tk.Canvas(self.info_frame, width=140, height=14, bg="#090d16", highlightthickness=0)

        self.model_badge = ctk.CTkLabel(
            self.pill_frame,
            text=self._model_badge_text(),
            font=ctk.CTkFont(family="Segoe UI", size=9, weight="bold"),
            text_color="#38bdf8",
        )
        self.model_badge.grid(row=0, column=1, padx=(0, 12), pady=2)

        for widget in (self.pill_frame, self.info_frame, self.title_label, self.model_badge):
            widget.bind("<ButtonPress-1>", self._on_drag_start)
            widget.bind("<B1-Motion>", self._on_drag_motion)
            widget.bind("<Button-3>", self._show_ctx_menu)

        self.ctx_menu = tk.Menu(self.root, tearoff=0, bg="#0f172a", fg="#f8fafc", activebackground="#3b82f6", activeforeground="#ffffff", font=("Segoe UI", 9))
        self.ctx_menu.add_command(label="🎙  Start / Stop Recording", command=self._toggle_recording)
        self.ctx_menu.add_command(label="🔊  Read Aloud", command=self._speak_selected)
        self.ctx_menu.add_separator()

        model_menu = tk.Menu(self.ctx_menu, tearoff=0, bg="#0f172a", fg="#f8fafc", activebackground="#3b82f6", activeforeground="#ffffff", font=("Segoe UI", 9))
        model_menu.add_command(label="⚡ Groq Cloud (whisper-large-v3)", command=lambda: self.switch_model("groq-cloud"))
        model_menu.add_command(label="🌟 Gemini Cloud (gemini-3.5-flash-lite)", command=lambda: self.switch_model("gemini-cloud"))
        model_menu.add_separator()
        for k, label, _ in LOCAL_MODEL_SPECS:
            model_menu.add_command(label=f"💻 Local {label}", command=lambda mn=k: self.switch_model(mn))
        self.ctx_menu.add_cascade(label="🧠 AI Engine", menu=model_menu)

        mode_menu = tk.Menu(self.ctx_menu, tearoff=0, bg="#0f172a", fg="#f8fafc", activebackground="#3b82f6", activeforeground="#ffffff", font=("Segoe UI", 9))
        for mk, meta in PROMPT_MODES.items():
            mode_menu.add_command(label=meta["label"], command=lambda m=mk: self.switch_prompt_mode(m))
        self.ctx_menu.add_cascade(label="🎛️ Prompt Mode", menu=mode_menu)

        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="📊  Analytics Studio", command=lambda: self.studio_dashboard.open("analytics"))
        self.ctx_menu.add_command(label="🎛️  Modes & Hotkeys", command=lambda: self.studio_dashboard.open("modes"))
        self.ctx_menu.add_command(label="📖  Vocabulary", command=lambda: self.studio_dashboard.open("vocabulary"))
        self.ctx_menu.add_command(label="⚙️  AI, VAD & Keys", command=lambda: self.studio_dashboard.open("ai_keys"))

        self.root.withdraw()
        self._setup_tray()
        self._animate()

    def _create_tray_icon_img(self) -> Image.Image:
        icon_path = resolve_asset("Siddhi_Voice_Flow.ico") or resolve_asset("app_icon.png")
        if icon_path:
            try:
                return Image.open(icon_path).convert("RGBA")
            except Exception as exc:
                logging.error("Tray icon load error (%s): %s", icon_path, exc)
        return Image.new("RGBA", (64, 64), color=(59, 130, 246, 255))

    def _setup_tray(self) -> None:
        try:
            icon_img = self._create_tray_icon_img()
            menu = pystray.Menu(
                pystray.MenuItem("🎙  Toggle Dictation", lambda: self.root.after(0, self._popup_dictation)),
                pystray.MenuItem("🧠  AI Engine", pystray.Menu(
                    pystray.MenuItem("⚡ Groq Cloud", lambda: self.root.after(0, lambda: self.switch_model("groq-cloud"))),
                    pystray.MenuItem("🌟 Gemini Cloud", lambda: self.root.after(0, lambda: self.switch_model("gemini-cloud"))),
                    pystray.MenuItem("💻 Local Medium", lambda: self.root.after(0, lambda: self.switch_model("medium"))),
                    pystray.MenuItem("💻 Local Large-v3-Turbo", lambda: self.root.after(0, lambda: self.switch_model("large-v3-turbo"))),
                )),
                pystray.MenuItem("🎛️  Prompt Mode", pystray.Menu(
                    *[
                        pystray.MenuItem(
                            meta["label"],
                            (lambda mode_id: lambda: self.root.after(0, lambda: self.switch_prompt_mode(mode_id)))(mk),
                        )
                        for mk, meta in PROMPT_MODES.items()
                    ]
                )),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("📊  Analytics Dashboard", lambda: self.root.after(0, lambda: self.studio_dashboard.open("analytics"))),
                pystray.MenuItem("🎛️  Modes & Hotkeys", lambda: self.root.after(0, lambda: self.studio_dashboard.open("modes"))),
                pystray.MenuItem("📖  Vocabulary & Dictionary", lambda: self.root.after(0, lambda: self.studio_dashboard.open("vocabulary"))),
                pystray.MenuItem("⚙️  AI, VAD & API Keys", lambda: self.root.after(0, lambda: self.studio_dashboard.open("ai_keys"))),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("✕   Quit", lambda: self.root.after(0, self._quit)),
            )
            self.tray_icon = pystray.Icon("SiddhiVoiceFlow", icon_img, APP_TITLE, menu)
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
        except Exception as exc:
            logging.error("Tray setup error: %s", exc)

    def _show_popup(self) -> None:
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.lift()

    def _popup_dictation(self) -> None:
        self._show_popup()
        self._toggle_recording()

    # ── Waveform Animation & Status ──────────────────────────────────
    def _animate(self) -> None:
        self.wave_phase += 0.12
        if hasattr(self, "wave_canvas"):
            self.wave_canvas.delete("all")
            w, h = 140, 16
            mid_y = h / 2
            state = self._current_state

            if self.is_recording:
                amp = max(2.5, min(self.current_rms * 1100, 7.0))
                ribbons = [
                    (0.08, -1.2, 1.0, "#38bdf8", 2.0),
                    (0.06, 1.4, 0.8, "#ec4899", 1.8),
                    (0.11, -0.9, 0.5, "#a855f7", 1.4),
                ]
                for freq, phase_mul, scale, color, width in ribbons:
                    pts = []
                    for x in range(0, w + 1, 3):
                        env = math.sin(math.pi * x / w) ** 1.3
                        y = mid_y + (amp * scale) * math.sin(freq * x + self.wave_phase * phase_mul) * env
                        pts.extend([x, y])
                    if len(pts) >= 4:
                        self.wave_canvas.create_line(pts, fill=color, width=width, smooth=True, capstyle="round")

            elif state == "processing":
                for freq, phase_mul, scale, color, width in [
                    (0.12, -2.0, 3.5, "#06b6d4", 2.0),
                    (0.09, 1.6, 2.4, "#818cf8", 1.5),
                ]:
                    pts = []
                    for x in range(0, w + 1, 3):
                        env = math.sin(math.pi * x / w) ** 1.3
                        pts.extend([x, mid_y + scale * math.sin(freq * x + self.wave_phase * phase_mul) * env])
                    if len(pts) >= 4:
                        self.wave_canvas.create_line(pts, fill=color, width=width, smooth=True, capstyle="round")

            elif state == "success":
                pts = []
                for x in range(0, w + 1, 3):
                    env = math.sin(math.pi * x / w) ** 1.3
                    pts.extend([x, mid_y + 2.8 * math.sin(0.08 * x + self.wave_phase) * env])
                if len(pts) >= 4:
                    self.wave_canvas.create_line(pts, fill="#22c55e", width=2, smooth=True, capstyle="round")

        self.root.after(30, self._animate)

    def _set_status(self, state: str, text: str) -> None:
        self._current_state = state
        if not hasattr(self, "pill_frame"):
            return
        self.model_badge.configure(text=self._model_badge_text())

        if state == "recording":
            self.pill_frame.configure(fg_color="#12080a")
            self.title_label.pack_forget()
            self.wave_canvas.pack(anchor="w")
            self.wave_canvas.configure(bg="#12080a")
        elif state == "processing":
            self.pill_frame.configure(fg_color="#080f1e")
            self.title_label.pack_forget()
            self.wave_canvas.pack(anchor="w")
            self.wave_canvas.configure(bg="#080f1e")
        elif state == "success":
            self.pill_frame.configure(fg_color="#08140c")
            self.wave_canvas.pack_forget()
            self.title_label.pack(anchor="w")
            self.title_label.configure(text=text or "✓ Pasted!", text_color="#4ade80")
        elif state in ("error", "warning"):
            self.pill_frame.configure(fg_color="#140f08")
            self.wave_canvas.pack_forget()
            self.title_label.pack(anchor="w")
            self.title_label.configure(text=text or "No speech", text_color="#fbbf24")
            self.root.after(1200, self.root.withdraw)
        else:
            self.pill_frame.configure(fg_color="#090d16")
            self.wave_canvas.pack_forget()
            self.title_label.pack(anchor="w")
            self.title_label.configure(text=text or self._ready_label(), text_color="#f8fafc")

    def _on_drag_start(self, event) -> None:
        self.drag_data["x"] = event.x
        self.drag_data["y"] = event.y

    def _on_drag_motion(self, event) -> None:
        x = self.root.winfo_x() + (event.x - self.drag_data["x"])
        y = self.root.winfo_y() + (event.y - self.drag_data["y"])
        self.root.geometry(f"+{x}+{y}")

    def _show_ctx_menu(self, event) -> None:
        self.ctx_menu.tk_popup(event.x_root, event.y_root)

    # ── Hotkey Callbacks ─────────────────────────────────────────────
    def _on_hold_start(self) -> None:
        if not self.is_recording and self.model_loaded:
            self._start_rec()
        elif not self.model_loaded:
            self.root.after(0, lambda: self._set_status("loading", "Loading model..."))

    def _on_hold_stop(self) -> None:
        if self.is_recording:
            self._stop_rec()

    def _on_toggle_key(self) -> None:
        if self.model_loaded:
            self._toggle_recording()
        else:
            self.root.after(0, lambda: self._set_status("loading", "Loading model..."))

    # ── Audio Capture & Transcription ────────────────────────────────
    def _audio_cb(self, indata, _frames, _time_info, status) -> None:
        if status:
            logging.warning("Audio status: %s", status)
        if self.is_recording:
            self.audio_frames.append(indata.copy())
            self.current_rms = float(np.sqrt(np.mean(indata ** 2)))

    def _toggle_recording(self) -> None:
        if self.is_recording:
            self._stop_rec()
        else:
            self._start_rec()

    def _start_rec(self) -> None:
        if self.is_recording:
            return
        self._active_app_ctx = get_active_app_context()
        self.root.after(0, self._show_popup)
        self.is_recording = True
        self.rec_start_time = time.time()
        self.audio_frames = []
        self.current_rms = 0.0
        self.root.after(0, lambda: self._set_status("recording", "Listening..."))
        try:
            self.stream = sd.InputStream(samplerate=self.native_samplerate, channels=1, dtype="float32", callback=self._audio_cb)
            self.stream.start()
        except Exception as exc:
            logging.error("Audio stream start error: %s", exc)
            self.is_recording = False
            self.root.after(0, lambda: self._set_status("error", "Mic error"))

    def _stop_rec(self) -> None:
        if not self.is_recording:
            return
        self.is_recording = False
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.root.after(0, lambda: self._set_status("processing", "Transcribing..."))
        threading.Thread(target=self._transcribe_worker, daemon=True).start()

    def _transcribe_worker(self) -> None:
        try:
            res = self.engine.process_audio(
                self.audio_frames,
                self.native_samplerate,
                self.config,
                self._active_app_ctx,
            )
            if res.status == "missing_key":
                self.root.after(0, lambda: self._set_status("warning", f"Set {res.missing_key_for}"))
                self.root.after(200, lambda: self.studio_dashboard.open("ai_keys"))
                return

            if res.status != "ok" or not res.text:
                self.root.after(0, lambda: self._set_status("warning", "No speech detected"))
                return

            dur = time.time() - self.rec_start_time if self.rec_start_time > 0 else 2.0
            self.stats_mgr.log_session(
                res.text,
                duration_sec=dur,
                model_used=self.current_model_name,
                app_name=res.app_name,
                prompt_mode=res.mode_used,
            )
            self.root.after(0, lambda: self._set_status("success", "✓ Pasted!"))
            pyperclip.copy(res.text + " ")
            time.sleep(0.08)
            pyautogui.hotkey("ctrl", "v")
            self.root.after(1000, self.root.withdraw)
        except Exception as exc:
            logging.error("Transcribe error: %s", exc, exc_info=True)
            self.root.after(0, lambda: self._set_status("error", "Transcribe error"))

    # ── Neural Read-Aloud TTS ────────────────────────────────────────
    def _speak_selected(self) -> None:
        if self.is_speaking:
            return
        self.is_speaking = True
        self.root.after(0, self._show_popup)
        self.root.after(0, lambda: self._set_status("processing", "Reading aloud..."))

        pyperclip.copy("")
        pyautogui.hotkey("ctrl", "c")
        time.sleep(0.1)
        text = pyperclip.paste().strip()
        if not text:
            self.root.after(0, lambda: self._set_status("warning", "Select text first"))
            self.is_speaking = False
            return
        threading.Thread(target=self._tts_worker, args=(text,), daemon=True).start()

    def _tts_worker(self, text: str) -> None:
        path = get_temp_tts_file()
        voice = str(self.config.get("tts_voice") or "en-US-AvaNeural")
        try:
            async def _gen():
                comm = edge_tts.Communicate(text, voice)
                await comm.save(path)

            asyncio.run(_gen())
            data, fs = sf.read(path)
            sd.play(data, fs)
            sd.wait()
            if os.path.exists(path):
                os.remove(path)
            self.root.after(0, lambda: self._set_status("success", "✓ Done reading"))
            self.root.after(1000, self.root.withdraw)
        except Exception as exc:
            logging.warning("Edge-TTS failed (%s); falling back to SAPI5.", exc)
            try:
                if self.tts_engine:
                    self.tts_engine.say(text)
                    self.tts_engine.runAndWait()
                self.root.after(0, lambda: self._set_status("success", "✓ Done (offline)"))
                self.root.after(1000, self.root.withdraw)
            except Exception as ex2:
                self.root.after(0, lambda: self._set_status("error", "TTS error"))
                logging.error("Offline TTS failed: %s", ex2)
        finally:
            self.is_speaking = False

    def _quit(self) -> None:
        self.hotkey_poller.stop()
        if hasattr(self, "tray_icon"):
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.root.destroy()
        os._exit(0)

    def run(self) -> None:
        """Start the Tkinter event loop."""
        self.root.mainloop()


if __name__ == "__main__":
    try:
        app = VoiceFlowApp()
        app.run()
    except Exception:
        _setup_logging()
        logging.exception("Fatal startup error in %s", APP_TITLE)
        raise
