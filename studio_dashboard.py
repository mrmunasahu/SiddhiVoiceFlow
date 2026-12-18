"""
Siddhi Voice Flow — Studio Dashboard
Analytics, searchable app-context history, prompt modes, custom hotkeys,
vocabulary/dictionary manager, and cloud/local/OpenAI-compatible AI configuration.
"""

import logging
import os
import threading
import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk
import pyperclip
from PIL import Image

from config_manager import LOCAL_MODEL_SPECS, PROMPT_MODES
from hotkey_manager import normalize_hotkey
from paths import get_models_dir, resolve_asset

logger = logging.getLogger("SiddhiVoiceFlow.Dashboard")

BG_MAIN = "#0f172a"
BG_SIDEBAR = "#111827"
BG_CARD = "#1e293b"
BG_CARD_HOVER = "#263348"
BG_INPUT = "#1e293b"
BORDER = "#334155"

ACCENT_BLUE = "#3b82f6"
ACCENT_CYAN = "#22d3ee"
ACCENT_GREEN = "#22c55e"
ACCENT_AMBER = "#f59e0b"
ACCENT_PURPLE = "#a855f7"

TEXT_WHITE = "#f8fafc"
TEXT_LIGHT = "#e2e8f0"
TEXT_MUTED = "#94a3b8"
TEXT_DIM = "#64748b"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def _is_local_model_installed(models_dir: str, model_name: str) -> bool:
    """Detect whether a local Faster-Whisper model is present directly or via HF cache."""
    direct = os.path.join(models_dir, model_name, "model.bin")
    if os.path.exists(direct):
        return True
    try:
        for entry in os.listdir(models_dir):
            if entry.startswith("models--") and model_name in entry:
                return True
    except OSError:
        pass
    return False


class StudioDashboard:
    """Dark-themed Studio Control Center for Siddhi Voice Flow."""

    def __init__(
        self,
        parent_root: tk.Tk,
        stats_mgr,
        config: dict,
        save_config_fn: Callable[[dict], bool],
        on_switch_model: Optional[Callable[[str], None]] = None,
        on_settings_updated: Optional[Callable[[], None]] = None,
    ):
        self.parent_root = parent_root
        self.stats_mgr = stats_mgr
        self.config = config
        self.save_config_fn = save_config_fn
        self.on_switch_model = on_switch_model
        self.on_settings_updated = on_settings_updated
        self.window: Optional[ctk.CTkToplevel] = None
        self.current_page: Optional[str] = None
        self.content_frame: Optional[ctk.CTkFrame] = None
        self.nav_buttons: dict = {}

    def open(self, target_page: str = "analytics") -> None:
        """Open the Studio Dashboard window on the requested sidebar tab."""
        if self.window is not None and self.window.winfo_exists():
            self.window.focus_force()
            self.window.lift()
            self._navigate_to(target_page, force=True)
            return

        self.stats_mgr.load()
        self.window = ctk.CTkToplevel(self.parent_root)
        self.window.title("Siddhi Voice Flow Studio")
        self.window.geometry("1120x740")
        self.window.minsize(920, 620)
        self.window.configure(fg_color=BG_MAIN)
        self.window.attributes("-topmost", True)
        self.window.after(500, lambda: self.window and self.window.winfo_exists() and self.window.attributes("-topmost", False))

        self.window.grid_columnconfigure(1, weight=1)
        self.window.grid_rowconfigure(0, weight=1)

        self.current_page = None
        self.nav_buttons = {}
        self._build_sidebar()
        self._build_content_area()
        self._navigate_to(target_page, force=True)

    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(self.window, width=225, fg_color=BG_SIDEBAR, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        logo_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        logo_frame.pack(fill="x", padx=16, pady=(24, 8))

        self._logo_img = None
        icon_path = resolve_asset("Siddhi_Voice_Flow.ico") or resolve_asset("app_icon.png")
        if icon_path:
            try:
                pil_im = Image.open(icon_path).convert("RGBA")
                self._logo_img = ctk.CTkImage(light_image=pil_im, dark_image=pil_im, size=(32, 32))
            except Exception as exc:
                logger.warning("Could not load logo %s: %s", icon_path, exc)

        if self._logo_img:
            ctk.CTkLabel(logo_frame, text="", image=self._logo_img).pack(side="left", padx=(0, 10))
        else:
            ctk.CTkLabel(logo_frame, text="🎙️", font=ctk.CTkFont(size=26), text_color=ACCENT_BLUE).pack(side="left", padx=(0, 8))

        title_frame = ctk.CTkFrame(logo_frame, fg_color="transparent")
        title_frame.pack(side="left", fill="x")
        ctk.CTkLabel(
            title_frame, text="Siddhi Voice Flow",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_WHITE, anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_frame, text="Studio & Controls",
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color=TEXT_DIM, anchor="w",
        ).pack(anchor="w")

        ctk.CTkFrame(sidebar, height=1, fg_color=BORDER).pack(fill="x", padx=16, pady=(16, 12))

        nav_items = [
            ("analytics", "📊", "Analytics"),
            ("history", "📜", "History"),
            ("modes", "🎛️", "Modes & Hotkeys"),
            ("vocabulary", "📖", "Vocabulary"),
            ("ai_keys", "⚙️", "AI, VAD & Keys"),
        ]
        for page_id, icon, label in nav_items:
            btn = ctk.CTkButton(
                sidebar,
                text=f"  {icon}   {label}",
                font=ctk.CTkFont(family="Segoe UI", size=13),
                fg_color="transparent",
                text_color=TEXT_MUTED,
                hover_color=BG_CARD,
                anchor="w",
                height=42,
                corner_radius=8,
                command=lambda pid=page_id: self._navigate_to(pid),
            )
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[page_id] = btn

        spacer = ctk.CTkFrame(sidebar, fg_color="transparent")
        spacer.pack(fill="both", expand=True)
        ctk.CTkFrame(sidebar, height=1, fg_color=BORDER).pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(
            sidebar, text="v5.0  ·  Open Source",
            font=ctk.CTkFont(family="Segoe UI", size=10), text_color=TEXT_DIM,
        ).pack(pady=(0, 4))
        ctk.CTkLabel(
            sidebar, text="VAD · App-Aware · Local/Cloud",
            font=ctk.CTkFont(family="Segoe UI", size=10), text_color=ACCENT_GREEN,
        ).pack(pady=(0, 16))

    def _build_content_area(self) -> None:
        self.content_frame = ctk.CTkFrame(self.window, fg_color=BG_MAIN, corner_radius=0)
        self.content_frame.grid(row=0, column=1, sticky="nsew")

    def _navigate_to(self, page_id: str, force: bool = False) -> None:
        if self.current_page == page_id and not force:
            return
        for pid, btn in self.nav_buttons.items():
            btn.configure(
                fg_color=ACCENT_BLUE if pid == page_id else "transparent",
                text_color=TEXT_WHITE if pid == page_id else TEXT_MUTED,
            )
        for widget in self.content_frame.winfo_children():
            widget.destroy()

        self.current_page = page_id
        builders = {
            "analytics": self._page_analytics,
            "history": self._page_history,
            "modes": self._page_modes,
            "vocabulary": self._page_vocabulary,
            "ai_keys": self._page_ai_keys,
        }
        builder = builders.get(page_id)
        if builder:
            builder()

    # ── PAGE: ANALYTICS ──────────────────────────────────────────────
    def _page_analytics(self) -> None:
        page = ctk.CTkScrollableFrame(self.content_frame, fg_color="transparent")
        page.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(
            page, text="Analytics & Performance",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=TEXT_WHITE, anchor="w",
        ).pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(
            page, text="Track your voice dictation productivity, speed, and time saved.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_DIM, anchor="w",
        ).pack(anchor="w", pady=(0, 20))

        cards_row = ctk.CTkFrame(page, fg_color="transparent")
        cards_row.pack(fill="x", pady=(0, 24))
        cards_row.grid_columnconfigure((0, 1, 2, 3), weight=1)

        total_words = self.stats_mgr.stats.get("total_words", 0)
        time_saved = self.stats_mgr.get_time_saved_hours()
        avg_wpm = self.stats_mgr.get_avg_wpm()
        total_sessions = self.stats_mgr.stats.get("total_sessions", 0)

        card_data = [
            ("📝", "Words Dictated", f"{total_words:,}", ACCENT_CYAN),
            ("⚡", "Time Saved", f"{time_saved}h", ACCENT_GREEN),
            ("🚀", "Avg Speed", f"{avg_wpm} WPM", ACCENT_AMBER),
            ("🎙️", "Sessions", f"{total_sessions}", ACCENT_PURPLE),
        ]
        for idx, (icon, title, value, accent) in enumerate(card_data):
            card = ctk.CTkFrame(cards_row, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
            card.grid(row=0, column=idx, padx=6, pady=4, sticky="nsew")
            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="both", expand=True, padx=16, pady=16)

            hdr = ctk.CTkFrame(inner, fg_color="transparent")
            hdr.pack(fill="x")
            ctk.CTkLabel(hdr, text=icon, font=ctk.CTkFont(size=18)).pack(side="left")
            ctk.CTkLabel(hdr, text=title, font=ctk.CTkFont(family="Segoe UI", size=11), text_color=TEXT_MUTED).pack(side="left", padx=(6, 0))
            ctk.CTkLabel(inner, text=value, font=ctk.CTkFont(family="Segoe UI", size=28, weight="bold"), text_color=accent, anchor="w").pack(anchor="w", pady=(10, 0))

        if total_words > 0:
            typing_min = total_words / 40.0
            speaking_min = total_words / 150.0
            multiplier = round(typing_min / speaking_min, 1) if speaking_min > 0 else 1.0
            banner = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=ACCENT_GREEN)
            banner.pack(fill="x", pady=(0, 24))
            b_in = ctk.CTkFrame(banner, fg_color="transparent")
            b_in.pack(fill="x", padx=20, pady=16)
            ctk.CTkLabel(
                b_in, text=f"⚡ You're {multiplier}x faster with voice dictation!",
                font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
                text_color=ACCENT_GREEN, anchor="w",
            ).pack(anchor="w")
            ctk.CTkLabel(
                b_in, text=f"Typing {total_words:,} words at 40 WPM takes ~{round(typing_min)} min. Speaking took ~{round(speaking_min)} min.",
                font=ctk.CTkFont(family="Segoe UI", size=11), text_color=TEXT_MUTED, anchor="w",
            ).pack(anchor="w", pady=(4, 0))

        ctk.CTkLabel(
            page, text="Recent Activity",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color=TEXT_WHITE, anchor="w",
        ).pack(anchor="w", pady=(0, 10))

        if not self.stats_mgr.history:
            hold_key = self.config.get("hold_hotkey", "ctrl+win").upper()
            empty_card = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, height=120)
            empty_card.pack(fill="x", pady=4)
            ctk.CTkLabel(
                empty_card,
                text=f"🎙️  No dictation sessions yet.\n\nHold {hold_key} to record your first session!",
                font=ctk.CTkFont(family="Segoe UI", size=13),
                text_color=TEXT_DIM, justify="center",
            ).pack(expand=True, pady=30)
            return

        hdr_frame = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=8)
        hdr_frame.pack(fill="x", pady=(0, 2))
        headers = ["Timestamp", "App / Mode", "Words", "Engine", "Transcribed Text"]
        weights = [3, 2, 1, 2, 6]
        for ci, (h, w) in enumerate(zip(headers, weights)):
            hdr_frame.grid_columnconfigure(ci, weight=w)
            ctk.CTkLabel(hdr_frame, text=h, font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"), text_color=TEXT_DIM).grid(row=0, column=ci, padx=10, pady=8, sticky="w")

        for idx, item in enumerate(self.stats_mgr.history[:20]):
            row = ctk.CTkFrame(page, fg_color=BG_CARD if idx % 2 == 0 else BG_MAIN, corner_radius=4, height=36)
            row.pack(fill="x", pady=1)
            for ci, w in enumerate(weights):
                row.grid_columnconfigure(ci, weight=w)

            app_mode = f"{item.get('app', 'App')} ({item.get('mode', 'translate_en')})"
            vals = [
                item.get("timestamp", "—"),
                app_mode[:26],
                str(item.get("words", 0)),
                item.get("model", "—"),
                item.get("text", "")[:72],
            ]
            for ci, val in enumerate(vals):
                ctk.CTkLabel(
                    row, text=val, font=ctk.CTkFont(family="Segoe UI", size=11),
                    text_color=TEXT_LIGHT if ci == 4 else TEXT_MUTED, anchor="w",
                ).grid(row=0, column=ci, padx=10, pady=6, sticky="w")

    # ── PAGE: HISTORY ────────────────────────────────────────────────
    def _page_history(self) -> None:
        page = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        page.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(page, text="Transcript History", font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(page, text="Search past dictations by text, date, engine, or foreground app.", font=ctk.CTkFont(family="Segoe UI", size=12), text_color=TEXT_DIM, anchor="w").pack(anchor="w", pady=(0, 16))

        search_var = ctk.StringVar()
        ctk.CTkEntry(
            page, textvariable=search_var,
            placeholder_text="🔍  Search transcripts by text, app, mode, or model...",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            fg_color=BG_CARD, border_color=BORDER, text_color=TEXT_WHITE,
            height=40, corner_radius=10,
        ).pack(fill="x", pady=(0, 12))

        list_frame = ctk.CTkScrollableFrame(page, fg_color="transparent")
        list_frame.pack(fill="both", expand=True, pady=(4, 8))

        def _rebuild(*_args):
            for widget in list_frame.winfo_children():
                widget.destroy()

            q = search_var.get().lower().strip()
            matches = [
                entry for entry in self.stats_mgr.history
                if not q or any(
                    q in str(entry.get(k, "")).lower()
                    for k in ("text", "timestamp", "model", "app", "mode")
                )
            ]
            if not matches:
                ctk.CTkLabel(list_frame, text="No transcripts found.", font=ctk.CTkFont(family="Segoe UI", size=13), text_color=TEXT_DIM).pack(pady=40)
                return

            for entry in matches[:60]:
                row = ctk.CTkFrame(list_frame, fg_color=BG_CARD, corner_radius=10)
                row.pack(fill="x", pady=3)
                content = ctk.CTkFrame(row, fg_color="transparent")
                content.pack(fill="x", padx=14, pady=10)

                meta = ctk.CTkFrame(content, fg_color="transparent")
                meta.pack(fill="x")
                ctk.CTkLabel(meta, text=entry.get("timestamp", ""), font=ctk.CTkFont(family="Segoe UI", size=10), text_color=TEXT_DIM).pack(side="left")
                ctk.CTkLabel(meta, text=f"  ·  {entry.get('model', '')}", font=ctk.CTkFont(family="Segoe UI", size=10), text_color=ACCENT_BLUE).pack(side="left")
                if entry.get("app"):
                    ctk.CTkLabel(meta, text=f"  ·  {entry.get('app')}", font=ctk.CTkFont(family="Segoe UI", size=10), text_color=ACCENT_CYAN).pack(side="left")
                ctk.CTkLabel(meta, text=f"  ·  {entry.get('words', 0)} words · {entry.get('wpm', 0)} wpm", font=ctk.CTkFont(family="Segoe UI", size=10), text_color=TEXT_DIM).pack(side="left")

                txt = entry.get("text", "")
                ctk.CTkButton(
                    meta, text="📋", width=30, height=26, fg_color="transparent",
                    hover_color=BG_CARD_HOVER, corner_radius=6, font=ctk.CTkFont(size=14),
                    command=lambda t=txt: (pyperclip.copy(t), self._show_toast("✓ Copied transcript")),
                ).pack(side="right")

                ctk.CTkLabel(content, text=txt, font=ctk.CTkFont(family="Segoe UI", size=12), text_color=TEXT_LIGHT, anchor="w", wraplength=740, justify="left").pack(anchor="w", pady=(6, 0))

        search_var.trace_add("write", _rebuild)
        _rebuild()

    # ── PAGE: MODES & HOTKEYS ────────────────────────────────────────
    def _page_modes(self) -> None:
        page = ctk.CTkScrollableFrame(self.content_frame, fg_color="transparent")
        page.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(page, text="Dictation Modes & Custom Hotkeys", font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(page, text="Choose how AI formats your speech and customize your global keyboard shortcuts.", font=ctk.CTkFont(family="Segoe UI", size=12), text_color=TEXT_DIM, anchor="w").pack(anchor="w", pady=(0, 16))

        # Section 1: Prompt Modes
        sec_m = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec_m.pack(fill="x", pady=(0, 16))
        in_m = ctk.CTkFrame(sec_m, fg_color="transparent")
        in_m.pack(fill="x", padx=20, pady=16)

        ctk.CTkLabel(in_m, text="🎯  Active Prompt Mode", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w")
        ctk.CTkLabel(in_m, text="Pick a fixed writing profile or use Auto to detect VS Code / Word / Email / Chat automatically.", font=ctk.CTkFont(family="Segoe UI", size=11), text_color=TEXT_MUTED, anchor="w").pack(anchor="w", pady=(2, 10))

        self._mode_var = ctk.StringVar(value=self.config.get("prompt_mode", "translate_en"))
        for mode_key, meta in PROMPT_MODES.items():
            rb_f = ctk.CTkFrame(in_m, fg_color=BG_MAIN, corner_radius=8)
            rb_f.pack(fill="x", pady=3)
            rb_i = ctk.CTkFrame(rb_f, fg_color="transparent")
            rb_i.pack(fill="x", padx=12, pady=8)
            ctk.CTkRadioButton(
                rb_i, text=meta["label"], variable=self._mode_var, value=mode_key,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=TEXT_WHITE, fg_color=ACCENT_BLUE, hover_color="#2563eb",
            ).pack(anchor="w")
            ctk.CTkLabel(rb_i, text=meta["description"], font=ctk.CTkFont(family="Segoe UI", size=10), text_color=TEXT_DIM, anchor="w").pack(anchor="w", padx=(26, 0), pady=(1, 0))

        # Section 2: Global Hotkeys
        sec_h = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec_h.pack(fill="x", pady=(0, 16))
        in_h = ctk.CTkFrame(sec_h, fg_color="transparent")
        in_h.pack(fill="x", padx=20, pady=16)

        ctk.CTkLabel(in_h, text="⌨️  Configurable Global Hotkeys", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w")
        ctk.CTkLabel(in_h, text="Combine modifiers (ralt, lalt, ctrl, alt, shift, win) and keys (space, a-z, f1-f12, insert, pause), e.g. ralt, ctrl+win, or ctrl+alt+space.", font=ctk.CTkFont(family="Segoe UI", size=11), text_color=TEXT_MUTED, anchor="w", wraplength=740).pack(anchor="w", pady=(2, 12))

        grid_h = ctk.CTkFrame(in_h, fg_color="transparent")
        grid_h.pack(fill="x")
        grid_h.grid_columnconfigure((0, 1, 2), weight=1)

        self._hotkey_entries = {}
        hk_specs = [
            ("Hold-to-Talk", "hold_hotkey", "ralt"),
            ("Toggle Dictation", "toggle_hotkey", "f8"),
            ("Read Selected (TTS)", "tts_hotkey", "f9"),
        ]
        for idx, (lbl, cfg_key, default_val) in enumerate(hk_specs):
            ctk.CTkLabel(grid_h, text=lbl, font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT, anchor="w").grid(row=0, column=idx, sticky="w", padx=(0, 10))
            ent = ctk.CTkEntry(grid_h, font=ctk.CTkFont(family="Consolas", size=12), fg_color=BG_INPUT, border_color=BORDER, text_color=TEXT_WHITE, height=36, corner_radius=8)
            ent.insert(0, str(self.config.get(cfg_key, default_val)))
            ent.grid(row=1, column=idx, sticky="ew", padx=(0, 10), pady=(4, 4))
            self._hotkey_entries[cfg_key] = ent

        ctk.CTkButton(
            page, text="💾  Save Mode & Hotkeys",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color=ACCENT_BLUE, hover_color="#2563eb",
            text_color=TEXT_WHITE, corner_radius=10, height=44,
            command=self._save_modes_and_hotkeys,
        ).pack(fill="x", pady=(4, 16))

    def _save_modes_and_hotkeys(self) -> None:
        normalized = {}
        for cfg_key, ent in self._hotkey_entries.items():
            raw_val = ent.get().strip()
            try:
                normalized[cfg_key] = normalize_hotkey(raw_val)
            except ValueError as exc:
                self._show_toast(f"⚠️ Invalid hotkey ({cfg_key}): {exc}", error=True)
                return

        self.config["prompt_mode"] = self._mode_var.get()
        self.config.update(normalized)
        self.save_config_fn(self.config)
        if self.on_settings_updated:
            self.on_settings_updated()
        self._show_toast("✓  Prompt Mode & Hotkeys saved!")

    # ── PAGE: VOCABULARY ─────────────────────────────────────────────
    def _page_vocabulary(self) -> None:
        page = ctk.CTkScrollableFrame(self.content_frame, fg_color="transparent")
        page.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(page, text="Custom Vocabulary & Auto-Correction", font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(page, text="Prime STT for proper nouns and define exact phrase substitutions.", font=ctk.CTkFont(family="Segoe UI", size=12), text_color=TEXT_DIM, anchor="w").pack(anchor="w", pady=(0, 20))

        sec1 = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec1.pack(fill="x", pady=(0, 16))
        s1 = ctk.CTkFrame(sec1, fg_color="transparent")
        s1.pack(fill="x", padx=20, pady=16)
        ctk.CTkLabel(s1, text="📝  Vocabulary Priming Tags", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w")
        ctk.CTkLabel(s1, text="Passed directly into Whisper and LLM context prompts.", font=ctk.CTkFont(family="Segoe UI", size=11), text_color=TEXT_MUTED, anchor="w").pack(anchor="w", pady=(4, 10))
        self._vocab_textbox = ctk.CTkTextbox(s1, height=80, font=ctk.CTkFont(family="Consolas", size=12), fg_color=BG_INPUT, border_color=BORDER, text_color=TEXT_WHITE, corner_radius=8)
        self._vocab_textbox.insert("1.0", self.config.get("custom_vocabulary", ""))
        self._vocab_textbox.pack(fill="x")

        sec2 = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec2.pack(fill="x", pady=(0, 16))
        s2 = ctk.CTkFrame(sec2, fg_color="transparent")
        s2.pack(fill="x", padx=20, pady=16)
        ctk.CTkLabel(s2, text="🔄  Auto-Correction Dictionary", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w")
        ctk.CTkLabel(s2, text="Format: heard_phrase -> corrected_phrase (one per line).", font=ctk.CTkFont(family="Segoe UI", size=11), text_color=TEXT_MUTED, anchor="w").pack(anchor="w", pady=(4, 10))
        self._pairs_textbox = ctk.CTkTextbox(s2, height=160, font=ctk.CTkFont(family="Consolas", size=12), fg_color=BG_INPUT, border_color=BORDER, text_color=TEXT_WHITE, corner_radius=8)
        dict_pairs = self.config.get("dictionary", {})
        self._pairs_textbox.insert("1.0", "\n".join(f"{k} -> {v}" for k, v in dict_pairs.items()))
        self._pairs_textbox.pack(fill="x")

        ctk.CTkButton(
            page, text="💾  Save Vocabulary & Dictionary",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color=ACCENT_BLUE, hover_color="#2563eb", text_color=TEXT_WHITE, corner_radius=10, height=44,
            command=self._save_vocabulary,
        ).pack(pady=(8, 4))

    def _save_vocabulary(self) -> None:
        vocab_val = self._vocab_textbox.get("1.0", "end").strip()
        pairs_val = self._pairs_textbox.get("1.0", "end").strip()
        new_dict = {}
        for line in pairs_val.splitlines():
            if "->" in line:
                k, v = [p.strip() for p in line.split("->", 1)]
                if k and v:
                    new_dict[k] = v
        self.config["custom_vocabulary"] = vocab_val
        self.config["dictionary"] = new_dict
        self.save_config_fn(self.config)
        self._show_toast("✓  Vocabulary & Dictionary saved!")

    # ── PAGE: AI ENGINE, VAD & KEYS ──────────────────────────────────
    def _page_ai_keys(self) -> None:
        page = ctk.CTkScrollableFrame(self.content_frame, fg_color="transparent")
        page.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(page, text="AI Engines, Custom LLM, VAD & Keys", font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(page, text="Choose cloud or offline STT, connect any OpenAI-compatible post-processor, and manage VAD.", font=ctk.CTkFont(family="Segoe UI", size=12), text_color=TEXT_DIM, anchor="w").pack(anchor="w", pady=(0, 16))

        # Section 1: Active STT Engine
        sec_m = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec_m.pack(fill="x", pady=(0, 16))
        in_m = ctk.CTkFrame(sec_m, fg_color="transparent")
        in_m.pack(fill="x", padx=20, pady=16)
        ctk.CTkLabel(in_m, text="🧠  Active Speech-to-Text Engine", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w", pady=(0, 8))

        self._selected_model_var = ctk.StringVar(value=self.config.get("active_model", "groq-cloud"))
        model_options = [
            ("groq-cloud", "⚡ Groq Cloud (whisper-large-v3)", "Ultra-fast cloud Whisper + Groq LLM translation/formatting"),
            ("gemini-cloud", "🌟 Gemini Cloud (gemini-3.5-flash-lite)", "Direct multimodal audio understanding & Hindi/Odia/English translation"),
        ] + [(k, f"💻 Local {title}", desc) for k, title, desc in LOCAL_MODEL_SPECS]

        for m_key, m_title, m_desc in model_options:
            rb_f = ctk.CTkFrame(in_m, fg_color=BG_MAIN, corner_radius=8)
            rb_f.pack(fill="x", pady=2)
            rb_i = ctk.CTkFrame(rb_f, fg_color="transparent")
            rb_i.pack(fill="x", padx=12, pady=7)
            ctk.CTkRadioButton(
                rb_i, text=m_title, variable=self._selected_model_var, value=m_key,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                text_color=TEXT_WHITE, fg_color=ACCENT_BLUE, hover_color="#2563eb",
            ).pack(anchor="w")
            ctk.CTkLabel(rb_i, text=m_desc, font=ctk.CTkFont(family="Segoe UI", size=10), text_color=TEXT_DIM, anchor="w").pack(anchor="w", padx=(26, 0))

        # Section 2: Cloud Keys & OpenAI-Compatible Custom LLM
        sec_k = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec_k.pack(fill="x", pady=(0, 16))
        in_k = ctk.CTkFrame(sec_k, fg_color="transparent")
        in_k.pack(fill="x", padx=20, pady=16)

        ctk.CTkLabel(in_k, text="🔑  API Keys & Post-Processing LLM", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w")
        ctk.CTkLabel(in_k, text="Keys are saved locally inside %APPDATA%\\SiddhiVoiceFlow\\config.json (never committed to Git).", font=ctk.CTkFont(family="Segoe UI", size=11), text_color=TEXT_MUTED, anchor="w").pack(anchor="w", pady=(2, 10))

        self._secret_entries = {}
        self._plain_entries = {}

        for label, key_name, ph in [
            ("Groq API Key (gsk_...)", "GROQ_API_KEY", "gsk_..."),
            ("Gemini API Key (AIza...)", "GEMINI_API_KEY", "AIza..."),
            ("Custom OpenAI-Compatible API Key (optional for Ollama)", "custom_llm_api_key", "sk-... / empty for Ollama"),
        ]:
            ctk.CTkLabel(in_k, text=label, font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT, anchor="w").pack(anchor="w", pady=(4, 2))
            ef = ctk.CTkFrame(in_k, fg_color="transparent")
            ef.pack(fill="x", pady=(0, 6))
            ent = ctk.CTkEntry(ef, placeholder_text=ph, show="•", font=ctk.CTkFont(family="Consolas", size=12), fg_color=BG_INPUT, border_color=BORDER, text_color=TEXT_WHITE, height=34, corner_radius=8)
            if self.config.get(key_name):
                ent.insert(0, str(self.config.get(key_name)))
            ent.pack(side="left", fill="x", expand=True)
            ctk.CTkButton(
                ef, text="👁", width=34, height=34, fg_color=BG_MAIN, hover_color=BG_CARD_HOVER,
                corner_radius=8, command=lambda e=ent: e.configure(show="" if e.cget("show") == "•" else "•"),
            ).pack(side="right", padx=(6, 0))
            self._secret_entries[key_name] = ent

        # Post-Processing Provider + Custom Endpoint
        pp_grid = ctk.CTkFrame(in_k, fg_color="transparent")
        pp_grid.pack(fill="x", pady=(6, 4))
        pp_grid.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(pp_grid, text="Post-Processing LLM Provider:", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT, anchor="w").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self._pp_provider_var = ctk.StringVar(value=self.config.get("postprocess_provider", "auto"))
        ctk.CTkOptionMenu(
            pp_grid, values=["auto", "groq", "custom_openai", "none"],
            variable=self._pp_provider_var, fg_color=BG_INPUT, button_color=ACCENT_BLUE, height=34,
        ).grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(2, 8))

        ctk.CTkLabel(pp_grid, text="Groq LLM Formatting Model:", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT, anchor="w").grid(row=0, column=1, sticky="w")
        ent_gllm = ctk.CTkEntry(pp_grid, font=ctk.CTkFont(family="Consolas", size=12), fg_color=BG_INPUT, border_color=BORDER, text_color=TEXT_WHITE, height=34, corner_radius=8)
        ent_gllm.insert(0, str(self.config.get("groq_llm_model", "qwen/qwen3.8-27b")))
        ent_gllm.grid(row=1, column=1, sticky="ew", pady=(2, 8))
        self._plain_entries["groq_llm_model"] = ent_gllm

        ctk.CTkLabel(pp_grid, text="Custom Endpoint Base URL (Ollama / OpenRouter / LM Studio):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT, anchor="w").grid(row=2, column=0, sticky="w", padx=(0, 8))
        ent_url = ctk.CTkEntry(pp_grid, font=ctk.CTkFont(family="Consolas", size=12), fg_color=BG_INPUT, border_color=BORDER, text_color=TEXT_WHITE, height=34, corner_radius=8)
        ent_url.insert(0, str(self.config.get("custom_llm_base_url", "http://localhost:11434/v1")))
        ent_url.grid(row=3, column=0, sticky="ew", padx=(0, 8), pady=(2, 6))
        self._plain_entries["custom_llm_base_url"] = ent_url

        ctk.CTkLabel(pp_grid, text="Custom LLM Model Name:", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT, anchor="w").grid(row=2, column=1, sticky="w")
        ent_cmod = ctk.CTkEntry(pp_grid, font=ctk.CTkFont(family="Consolas", size=12), fg_color=BG_INPUT, border_color=BORDER, text_color=TEXT_WHITE, height=34, corner_radius=8)
        ent_cmod.insert(0, str(self.config.get("custom_llm_model", "qwen2.5:7b")))
        ent_cmod.grid(row=3, column=1, sticky="ew", pady=(2, 6))
        self._plain_entries["custom_llm_model"] = ent_cmod

        # Section 3: Local Offline Models Downloader
        sec_l = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec_l.pack(fill="x", pady=(0, 16))
        in_l = ctk.CTkFrame(sec_l, fg_color="transparent")
        in_l.pack(fill="x", padx=20, pady=16)

        ctk.CTkLabel(in_l, text="💻  Offline Local Models (%APPDATA%\\SiddhiVoiceFlow\\models)", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w")
        models_dir = get_models_dir()

        self._dl_status_label = ctk.CTkLabel(in_l, text="", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=ACCENT_CYAN, anchor="w")
        self._dl_status_label.pack(anchor="w", pady=(4, 6))

        for m_name, m_label, m_sub in LOCAL_MODEL_SPECS:
            row = ctk.CTkFrame(in_l, fg_color=BG_MAIN, corner_radius=8)
            row.pack(fill="x", pady=2)
            rf = ctk.CTkFrame(row, fg_color="transparent")
            rf.pack(fill="x", padx=12, pady=6)

            left = ctk.CTkFrame(rf, fg_color="transparent")
            left.pack(side="left")
            ctk.CTkLabel(left, text=m_label, font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w")
            ctk.CTkLabel(left, text=m_sub, font=ctk.CTkFont(family="Segoe UI", size=10), text_color=TEXT_DIM, anchor="w").pack(anchor="w")

            if _is_local_model_installed(models_dir, m_name):
                ctk.CTkLabel(rf, text="✓ Installed", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=ACCENT_GREEN).pack(side="right")
            else:
                ctk.CTkButton(
                    rf, text="⬇ Download", width=110, height=28,
                    font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
                    fg_color=ACCENT_BLUE, hover_color="#2563eb", corner_radius=6,
                    command=lambda mn=m_name: self._start_model_download(mn, models_dir),
                ).pack(side="right")

        # Section 4: VAD & Hardware Tuning
        sec_t = ctk.CTkFrame(page, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER)
        sec_t.pack(fill="x", pady=(0, 16))
        in_t = ctk.CTkFrame(sec_t, fg_color="transparent")
        in_t.pack(fill="x", padx=20, pady=16)

        ctk.CTkLabel(in_t, text="🎚️  Silero VAD & CPU Tuning", font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color=TEXT_WHITE, anchor="w").pack(anchor="w", pady=(0, 8))

        self._vad_var = ctk.BooleanVar(value=bool(self.config.get("vad_enabled", True)))
        ctk.CTkSwitch(
            in_t, text="Enable Silero ONNX VAD silence trimming before transcription (faster + prevents noise hallucinations)",
            variable=self._vad_var, font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_LIGHT, progress_color=ACCENT_GREEN,
        ).pack(anchor="w", pady=(0, 10))

        tg = ctk.CTkFrame(in_t, fg_color="transparent")
        tg.pack(fill="x")
        tg.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(tg, text="Compute Type:", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT).grid(row=0, column=0, sticky="w")
        self._compute_var = ctk.StringVar(value=self.config.get("compute_type", "int8"))
        ctk.CTkOptionMenu(tg, values=["int8", "float16", "int8_float16"], variable=self._compute_var, fg_color=BG_INPUT, button_color=ACCENT_BLUE, height=34).grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=(2, 6))

        ctk.CTkLabel(tg, text="CPU Worker Threads:", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=TEXT_LIGHT).grid(row=0, column=1, sticky="w")
        self._threads_var = ctk.StringVar(value=str(self.config.get("cpu_threads", 4)))
        ctk.CTkOptionMenu(tg, values=["2", "4", "8", "16"], variable=self._threads_var, fg_color=BG_INPUT, button_color=ACCENT_BLUE, height=34).grid(row=1, column=1, sticky="ew", pady=(2, 6))

        ctk.CTkButton(
            page, text="💾  Save & Apply AI Configuration",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            fg_color=ACCENT_BLUE, hover_color="#2563eb", text_color=TEXT_WHITE, corner_radius=10, height=46,
            command=self._save_model_configuration,
        ).pack(fill="x", pady=(4, 20))

    def _start_model_download(self, model_name: str, target_dir: str) -> None:
        self._dl_status_label.configure(text=f"⬇ Downloading {model_name} weights...")

        def _worker():
            try:
                from faster_whisper import WhisperModel
                WhisperModel(model_name, download_root=target_dir, device="cpu", compute_type="int8")
                if self.window and self.window.winfo_exists():
                    self.window.after(0, lambda: self._dl_status_label.configure(text=f"✓ {model_name} ready!"))
                    self.window.after(900, lambda: self._navigate_to("ai_keys", force=True))
            except Exception as exc:
                logger.error("Download failed for %s: %s", model_name, exc)
                if self.window and self.window.winfo_exists():
                    self.window.after(0, lambda e=exc: self._dl_status_label.configure(text=f"⚠️ Download failed: {e}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _save_model_configuration(self) -> None:
        sel_model = self._selected_model_var.get()
        self.config["active_model"] = sel_model
        for key_name, ent in self._secret_entries.items():
            self.config[key_name] = ent.get().strip()
        for key_name, ent in self._plain_entries.items():
            self.config[key_name] = ent.get().strip()

        self.config["postprocess_provider"] = self._pp_provider_var.get()
        self.config["vad_enabled"] = bool(self._vad_var.get())
        self.config["compute_type"] = self._compute_var.get()
        try:
            self.config["cpu_threads"] = int(self._threads_var.get())
        except ValueError:
            self.config["cpu_threads"] = 4

        self.save_config_fn(self.config)
        if self.on_switch_model:
            self.on_switch_model(sel_model)
        if self.on_settings_updated:
            self.on_settings_updated()
        self._show_toast(f"✓  Saved! Active engine: {sel_model}")

    def _show_toast(self, message: str, error: bool = False) -> None:
        if not self.window or not self.window.winfo_exists():
            return
        toast = ctk.CTkFrame(self.window, fg_color="#ef4444" if error else ACCENT_GREEN, corner_radius=10, height=40)
        toast.place(relx=0.5, rely=0.95, anchor="center")
        ctk.CTkLabel(toast, text=f"  {message}  ", font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"), text_color="#fff").pack(padx=16, pady=8)
        self.window.after(2500, toast.destroy)
