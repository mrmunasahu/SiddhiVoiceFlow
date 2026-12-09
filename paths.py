"""Filesystem path resolution and legacy AppData migration for Siddhi Voice Flow."""

import logging
import os
import shutil
import sys
from typing import Optional

APP_NAME = "SiddhiVoiceFlow"
logger = logging.getLogger("SiddhiVoiceFlow.Paths")


def get_bundle_dir() -> str:
    """Return the directory containing bundled code and static assets."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return str(meipass)
    return os.path.dirname(os.path.abspath(__file__))


def get_app_dir() -> str:
    """Return the installation root directory (next to the exe or source)."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        if os.path.basename(exe_dir).lower() == "dist":
            return os.path.dirname(exe_dir)
        return exe_dir
    return os.path.dirname(os.path.abspath(__file__))


def get_data_dir() -> str:
    """Return the writable per-user data directory outside the source repository."""
    override = os.environ.get("SIDDHI_DATA_DIR", "").strip()
    if override:
        os.makedirs(override, exist_ok=True)
        return override

    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        data_dir = os.path.join(base, APP_NAME)
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        data_dir = os.path.join(xdg, "siddhi-voice-flow")

    os.makedirs(data_dir, exist_ok=True)
    return data_dir


def get_config_file() -> str:
    """Return path to the user's persisted configuration JSON."""
    return os.path.join(get_data_dir(), "config.json")


def get_stats_file() -> str:
    """Return path to the user's aggregated dictation statistics JSON."""
    return os.path.join(get_data_dir(), "stats.json")


def get_history_file() -> str:
    """Return path to the user's transcript history JSON."""
    return os.path.join(get_data_dir(), "history.json")


def get_log_file() -> str:
    """Return path to the runtime application log."""
    return os.path.join(get_data_dir(), "voice_flow.log")


def get_models_dir() -> str:
    """Return path to locally downloaded offline neural models."""
    models_dir = os.path.join(get_data_dir(), "models")
    os.makedirs(models_dir, exist_ok=True)
    return models_dir


def get_temp_wav_file() -> str:
    """Return temporary WAV recording path inside user data storage."""
    return os.path.join(get_data_dir(), "temp_rec.wav")


def get_temp_tts_file() -> str:
    """Return temporary MP3 TTS path inside user data storage."""
    return os.path.join(get_data_dir(), "temp_tts.mp3")


def resolve_asset(filename: str) -> Optional[str]:
    """Locate a bundled UI icon or static asset by checking runtime locations."""
    candidates = [
        os.path.join(get_bundle_dir(), filename),
        os.path.join(get_app_dir(), filename),
        os.path.join(get_bundle_dir(), "assets", filename),
        os.path.join(get_app_dir(), "assets", filename),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def migrate_legacy_files(legacy_dir: Optional[str] = None) -> None:
    """Safely migrate legacy config/history/stats/models from app_dir to AppData."""
    src_root = legacy_dir or get_app_dir()
    dst_root = get_data_dir()
    if os.path.abspath(src_root) == os.path.abspath(dst_root):
        return

    for filename in ("config.json", "history.json", "stats.json"):
        src = os.path.join(src_root, filename)
        dst = os.path.join(dst_root, filename)
        if os.path.exists(src) and not os.path.exists(dst):
            try:
                shutil.copy2(src, dst)
                logger.info("Migrated %s to %s", filename, dst_root)
            except OSError as exc:
                logger.warning("Could not migrate %s: %s", filename, exc)
