"""Configuration defaults, prompt modes, secret lookup, and dictionary post-processing."""

import copy
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from paths import get_config_file

logger = logging.getLogger("SiddhiVoiceFlow.Config")

# Supported Faster-Whisper local model presets shown in Studio Dashboard.
LOCAL_MODEL_SPECS: List[Tuple[str, str, str]] = [
    ("tiny", "Tiny (~75 MB)", "Featherweight · Ultra fast offline English"),
    ("base", "Base (~145 MB)", "Lightweight · Everyday casual dictation"),
    ("small", "Small (~480 MB)", "Balanced speed & accuracy"),
    ("medium", "Medium (~1.5 GB)", "High accuracy · Multilingual Indian speech"),
    ("large-v3-turbo", "Large-v3-Turbo (~1.6 GB)", "Fast Turbo accuracy · Great speed/quality ratio"),
    ("distil-large-v3", "Distil-Large-v3 (~1.5 GB)", "Distilled fast English accuracy"),
    ("large-v3", "Large-v3 (~3.1 GB)", "Maximum precision offline neural model"),
]

# Prompt profiles controlling tone, translation, and formatting.
PROMPT_MODES: Dict[str, Dict[str, str]] = {
    "auto": {
        "label": "Auto (App-Aware)",
        "description": "Adapts prompt automatically to your active foreground window (Code / Email / Chat).",
        "system_prompt": "",
    },
    "translate_en": {
        "label": "Translate -> Fluent English",
        "description": "Converts Hindi, Odia, Hinglish, or Indian English directly into natural English.",
        "system_prompt": (
            "You are an expert real-time voice translator and transcriber. "
            "The speaker may speak Hindi, Odia, English, or mixed Hinglish/Odia-English. "
            "RULES: 1) Always output clean, natural ENGLISH only (never Devanagari or Odia script). "
            "2) Translate Hindi/Odia meaning accurately into fluent English. "
            "3) Remove filler stutters and fix punctuation while preserving meaning. "
            "4) Ignore Whisper subtitle artifacts ('Amara.org', 'Thank you for watching', 'Subscribe'). "
            "5) Output ONLY the final clean text with no quotes or commentary."
        ),
    },
    "polish_en": {
        "label": "Polish English",
        "description": "Keeps your exact English phrasing while removing filler words and fixing grammar.",
        "system_prompt": (
            "You are a concise voice dictation editor. Preserve the speaker's exact intent and "
            "vocabulary, remove verbal fillers ('um', 'uh', stutters), and apply clean punctuation "
            "and capitalization. Output ONLY the cleaned English text without commentary."
        ),
    },
    "formal_email": {
        "label": "Formal Email / Letter",
        "description": "Polishes spoken thoughts into structured, formal institutional correspondence.",
        "system_prompt": (
            "You are a formal administrative writing assistant. If the speaker spoke Hindi, Odia, "
            "or mixed English, express their complete intent in polished, formal, professional English "
            "suitable for official letters, emails, and reports. Preserve all names, numbers, dates, "
            "and acronyms verbatim. Output ONLY the formatted text."
        ),
    },
    "coding": {
        "label": "Technical & Coding",
        "description": "Preserves camelCase, snake_case, API names, CLI flags, and technical terms.",
        "system_prompt": (
            "You are a technical voice transcription assistant for software engineering. Preserve "
            "programming identifiers, symbols, CLI commands, acronyms, camelCase/snake_case names, "
            "and translate any non-English explanation into crisp English. Output ONLY the final text."
        ),
    },
    "raw": {
        "label": "Raw Verbatim",
        "description": "Skips LLM rewriting and outputs raw STT text (+ dictionary fixes only).",
        "system_prompt": "",
    },
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "active_model": "groq-cloud",
    "prompt_mode": "translate_en",
    "GROQ_API_KEY": "",
    "GEMINI_API_KEY": "",
    "groq_llm_model": "qwen/qwen3.8-27b",
    "gemini_model": "gemini-3.5-flash-lite",
    "postprocess_provider": "auto",  # auto | groq | gemini | custom_openai | none
    "custom_llm_base_url": "http://localhost:11434/v1",
    "custom_llm_api_key": "",
    "custom_llm_model": "qwen2.5:7b",
    "vad_enabled": True,
    "vad_threshold": 0.38,
    "hold_hotkey": "ctrl+win",
    "toggle_hotkey": "f8",
    "tts_hotkey": "f9",
    "tts_voice": "en-US-AvaNeural",
    "dictionary": {
        "siddhi voice": "Siddhi Voice",
    },
    "custom_vocabulary": "Siddhi Voice Flow",
    "cpu_threads": 4,
    "compute_type": "int8",
}


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """Load persisted config merged cleanly with default schema fields."""
    path = config_path or get_config_file()
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception as exc:
            logger.error("Failed to load config from %s: %s", path, exc)

    if cfg.get("prompt_mode") not in PROMPT_MODES:
        cfg["prompt_mode"] = DEFAULT_CONFIG["prompt_mode"]
    return cfg


def save_config(cfg: Dict[str, Any], config_path: Optional[str] = None) -> bool:
    """Persist configuration dictionary to disk safely."""
    path = config_path or get_config_file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, indent=2, ensure_ascii=False)
        return True
    except Exception as exc:
        logger.error("Save config error (%s): %s", path, exc)
        return False


def resolve_secret(cfg: Dict[str, Any], key_name: str, env_name: Optional[str] = None) -> str:
    """Resolve an API key from config first, then environment variables."""
    val = str(cfg.get(key_name) or "").strip()
    if val:
        return val
    return str(os.environ.get(env_name or key_name, "")).strip()


def apply_custom_dictionary(text: str, dictionary: Optional[Dict[str, str]]) -> str:
    """Apply case-insensitive deterministic word/phrase replacements."""
    if not text or not dictionary:
        return text
    processed = text
    # Sort longest phrases first so specific multi-word mappings win over substrings.
    for key in sorted(dictionary.keys(), key=len, reverse=True):
        replacement = dictionary[key]
        if key:
            pattern = re.compile(re.escape(key), re.IGNORECASE)
            processed = pattern.sub(lambda _: replacement, processed)
    return processed
