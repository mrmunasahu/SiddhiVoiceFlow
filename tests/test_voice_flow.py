"""Unit tests for Siddhi Voice Flow core modules."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from config_manager import (
    DEFAULT_CONFIG,
    PROMPT_MODES,
    apply_custom_dictionary,
    load_config,
    resolve_secret,
    save_config,
)
from context_detector import AppContext, classify_app
from hotkey_manager import HotkeyPoller, is_combo_pressed, normalize_hotkey, parse_hotkey
from paths import get_config_file, get_data_dir, migrate_legacy_files
from stats_manager import StatsManager
from transcriber import (
    TranscriptionEngine,
    build_system_prompt,
    call_openai_compatible,
    filter_hallucinations,
    resample_audio,
    resolve_effective_mode,
)
from vad_processor import trim_silence


class TestPathsAndConfig(unittest.TestCase):
    def test_appdata_override_and_migration(self):
        with tempfile.TemporaryDirectory() as tmp_data, tempfile.TemporaryDirectory() as tmp_legacy:
            legacy_cfg = os.path.join(tmp_legacy, "config.json")
            with open(legacy_cfg, "w", encoding="utf-8") as handle:
                json.dump({"active_model": "medium", "GROQ_API_KEY": "test_key"}, handle)

            with patch.dict(os.environ, {"SIDDHI_DATA_DIR": tmp_data}):
                self.assertEqual(get_data_dir(), tmp_data)
                migrate_legacy_files(tmp_legacy)
                migrated = os.path.join(tmp_data, "config.json")
                self.assertTrue(os.path.exists(migrated))
                loaded = load_config(get_config_file())
                self.assertEqual(loaded["active_model"], "medium")
                self.assertEqual(resolve_secret(loaded, "GROQ_API_KEY"), "test_key")

    def test_env_secret_fallback_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = DEFAULT_CONFIG.copy()
            cfg["hold_hotkey"] = "ctrl+alt+space"
            self.assertTrue(save_config(cfg, cfg_path))
            reloaded = load_config(cfg_path)
            self.assertEqual(reloaded["hold_hotkey"], "ctrl+alt+space")

            with patch.dict(os.environ, {"GROQ_API_KEY": "env_secret"}):
                self.assertEqual(resolve_secret(reloaded, "GROQ_API_KEY"), "env_secret")

    def test_apply_custom_dictionary_longest_first(self):
        dictionary = {
            "acme": "ACME",
            "acme campus": "ACME Main Campus",
            "old town": "New Town",
        }
        out = apply_custom_dictionary("Visit ACME campus in old town or acme.", dictionary)
        self.assertEqual(out, "Visit ACME Main Campus in New Town or ACME.")


class TestHotkeys(unittest.TestCase):
    def test_parse_and_normalize(self):
        self.assertEqual(normalize_hotkey(" Ctrl + Win "), "ctrl+win")
        groups = parse_hotkey("ctrl+alt+space")
        self.assertEqual(len(groups), 3)
        with self.assertRaises(ValueError):
            parse_hotkey("")
        with self.assertRaises(ValueError):
            parse_hotkey("ctrl+notakey")

    def test_poller_hold_toggle_and_tts(self):
        pressed = set()
        events = []
        poller = HotkeyPoller(
            on_hold_start=lambda: events.append("hold_start"),
            on_hold_stop=lambda: events.append("hold_stop"),
            on_toggle=lambda: events.append("toggle"),
            on_tts=lambda: events.append("tts"),
            key_down_fn=lambda vk: vk in pressed,
        )
        poller.update_hotkeys("ctrl+win", "f8", "f9")

        # Hold Ctrl+Win -> triggers start once, stop on release
        pressed.update({0x11, 0x5B})
        poller.step()
        poller.step()
        pressed.clear()
        poller.step()

        # Edge trigger F8 & F9
        pressed.add(0x77)  # F8
        poller.step()
        poller.step()
        pressed.clear()
        pressed.add(0x78)  # F9
        poller.step()

        self.assertEqual(events, ["hold_start", "hold_stop", "toggle", "tts"])
        self.assertFalse(is_combo_pressed(parse_hotkey("ctrl+win"), lambda vk: vk in pressed))

    def test_right_alt_single_key_hotkey(self):
        self.assertEqual(parse_hotkey("ralt"), ((0xA5,),))
        self.assertEqual(parse_hotkey("right_alt"), ((0xA5,),))
        self.assertEqual(normalize_hotkey(" Right Alt "), "right alt")

        events = []
        pressed = set()
        poller = HotkeyPoller(
            on_hold_start=lambda: events.append("hold_start"),
            on_hold_stop=lambda: events.append("hold_stop"),
            on_toggle=lambda: events.append("toggle"),
            on_tts=lambda: events.append("tts"),
            key_down_fn=lambda vk: vk in pressed,
        )
        poller.update_hotkeys("ralt", "f8", "f9")

        # Left Alt must NOT trigger ralt
        pressed.add(0xA4)
        poller.step()
        self.assertEqual(events, [])
        pressed.clear()

        # Right Alt (0xA5) triggers hold_start and release triggers hold_stop
        pressed.add(0xA5)
        poller.step()
        poller.step()
        pressed.clear()
        poller.step()
        self.assertEqual(events, ["hold_start", "hold_stop"])


class TestContextDetector(unittest.TestCase):
    def test_classify_known_apps_and_browser_hints(self):
        vs = classify_app("Code.exe", "transcriber.py - Visual Studio Code")
        self.assertEqual(vs.app_name, "VS Code")
        self.assertEqual(vs.suggested_mode, "coding")

        word = classify_app("WINWORD.EXE", "Official Letter - Word")
        self.assertEqual(word.app_name, "Microsoft Word")
        self.assertEqual(word.suggested_mode, "formal_email")

        gmail = classify_app("chrome.exe", "Inbox - Gmail")
        self.assertEqual(gmail.app_name, "Google Chrome")
        self.assertEqual(gmail.suggested_mode, "formal_email")

        gh = classify_app("msedge.exe", "Issues · user/repo - GitHub")
        self.assertEqual(gh.suggested_mode, "coding")


class TestVadAndTranscriber(unittest.TestCase):
    def test_vad_rejects_silence_and_passes_when_disabled(self):
        silence = np.zeros(16000, dtype=np.float32)
        res_vad = trim_silence(silence, sample_rate=16000, enabled=True)
        self.assertFalse(res_vad.has_speech)

        res_off = trim_silence(silence, sample_rate=16000, enabled=False)
        self.assertTrue(res_off.has_speech)
        self.assertEqual(len(res_off.audio), 16000)

    def test_hallucinations_and_resample(self):
        self.assertEqual(filter_hallucinations("Subtitles by the Amara.org community"), "")
        self.assertEqual(filter_hallucinations("Hello world. Thank you for watching."), "Hello world.")
        resampled = resample_audio(np.ones(44100, dtype=np.float32), 44100, 16000)
        self.assertEqual(len(resampled), 16000)

    def test_prompt_mode_resolution_and_openai_custom_postprocess(self):
        ctx = AppContext("VS Code", "code.exe", "main.py", "coding")
        cfg = DEFAULT_CONFIG.copy()
        cfg["prompt_mode"] = "auto"
        self.assertEqual(resolve_effective_mode(cfg, ctx), "coding")
        prompt = build_system_prompt("coding", ctx, cfg)
        self.assertIn("VS Code", prompt)
        self.assertIn("Siddhi Voice Flow", prompt)

        cfg["prompt_mode"] = "raw"
        self.assertEqual(resolve_effective_mode(cfg, ctx), "raw")
        self.assertIn("raw", PROMPT_MODES)

        class _FakeResp:
            def raise_for_status(self):
                return None

            def json(self):
                return {"choices": [{"message": {"content": "Clean formatted output."}}]}

        with patch("transcriber.requests.post", return_value=_FakeResp()) as mock_post:
            out = call_openai_compatible(
                "http://localhost:11434/v1",
                "",
                "qwen2.5:7b",
                prompt,
                "uh clean formatted output",
            )
            self.assertEqual(out, "Clean formatted output.")
            self.assertTrue(mock_post.call_args[0][0].endswith("/chat/completions"))

    def test_engine_missing_key_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"SIDDHI_DATA_DIR": tmp, "GROQ_API_KEY": ""}, clear=False):
                eng = TranscriptionEngine()
                cfg = DEFAULT_CONFIG.copy()
                cfg["vad_enabled"] = False
                cfg["GROQ_API_KEY"] = ""
                ctx = AppContext("Notepad", "notepad.exe", "Untitled", "translate_en")
                res = eng.process_audio([np.ones(16000, dtype=np.float32)], 16000, cfg, ctx)
                self.assertEqual(res.status, "missing_key")
                self.assertEqual(res.missing_key_for, "GROQ_API_KEY")


class TestStatsManager(unittest.TestCase):
    def test_log_session_records_app_and_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = StatsManager(
                stats_path=os.path.join(tmp, "stats.json"),
                history_path=os.path.join(tmp, "history.json"),
            )
            mgr.log_session("One two three four five", duration_sec=2.0, model_used="groq-cloud", app_name="VS Code", prompt_mode="coding")
            self.assertEqual(mgr.stats["total_words"], 5)
            self.assertEqual(mgr.stats["total_sessions"], 1)
            self.assertEqual(mgr.history[0]["app"], "VS Code")
            self.assertEqual(mgr.history[0]["mode"], "coding")
            self.assertGreaterEqual(mgr.get_avg_wpm(), 100.0)


if __name__ == "__main__":
    unittest.main()
