"""Persistent usage analytics and searchable transcript history manager."""

import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

from paths import get_history_file, get_stats_file

logger = logging.getLogger("SiddhiVoiceFlow.Stats")


class StatsManager:
    """Manages persistent usage analytics and searchable transcript history."""

    def __init__(
        self,
        stats_path: Optional[str] = None,
        history_path: Optional[str] = None,
    ):
        self._stats_path = stats_path or get_stats_file()
        self._history_path = history_path or get_history_file()
        self.stats: Dict[str, Any] = {
            "total_words": 0,
            "total_sessions": 0,
            "total_duration_sec": 0.0,
            "estimated_typing_wpm": 40,
            "estimated_speaking_wpm": 150,
        }
        self.history: List[Dict[str, Any]] = []
        self.load()

    def load(self) -> None:
        """Load stats and transcript history JSON files if present."""
        if os.path.exists(self._stats_path):
            try:
                with open(self._stats_path, "r", encoding="utf-8") as handle:
                    self.stats.update(json.load(handle))
            except Exception as exc:
                logger.error("Failed to load stats: %s", exc)

        if os.path.exists(self._history_path):
            try:
                with open(self._history_path, "r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                    if isinstance(loaded, list):
                        self.history = loaded
            except Exception as exc:
                logger.error("Failed to load history: %s", exc)

    def save(self) -> None:
        """Persist stats and transcript history JSON files safely."""
        try:
            os.makedirs(os.path.dirname(self._stats_path), exist_ok=True)
            with open(self._stats_path, "w", encoding="utf-8") as handle:
                json.dump(self.stats, handle, indent=2)
            with open(self._history_path, "w", encoding="utf-8") as handle:
                json.dump(self.history, handle, ensure_ascii=False, indent=2)
        except Exception as exc:
            logger.error("Failed to save stats/history: %s", exc)

    def log_session(
        self,
        text: str,
        duration_sec: float,
        model_used: str,
        app_name: str = "Active Application",
        prompt_mode: str = "translate_en",
    ) -> None:
        """Record a completed dictation session and update cumulative totals."""
        if not text or not text.strip():
            return

        words = len(text.strip().split())
        if words == 0:
            return

        self.stats["total_words"] += words
        self.stats["total_sessions"] += 1
        self.stats["total_duration_sec"] = round(self.stats["total_duration_sec"] + duration_sec, 2)

        entry = {
            "id": len(self.history) + 1,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "text": text.strip(),
            "words": words,
            "duration_sec": round(duration_sec, 2),
            "wpm": round((words / (duration_sec / 60.0)), 1) if duration_sec > 0 else 150.0,
            "model": model_used,
            "app": app_name,
            "mode": prompt_mode,
        }
        self.history.insert(0, entry)
        if len(self.history) > 500:
            self.history = self.history[:500]
        self.save()

    def get_time_saved_hours(self) -> float:
        """Estimate hours saved speaking vs typing at baseline 40 WPM."""
        total_words = self.stats.get("total_words", 0)
        typing_min = total_words / self.stats.get("estimated_typing_wpm", 40)
        speaking_min = total_words / self.stats.get("estimated_speaking_wpm", 150)
        saved_min = max(0.0, typing_min - speaking_min)
        return round(saved_min / 60.0, 1)

    def get_avg_wpm(self) -> float:
        """Return cumulative spoken WPM across recorded sessions."""
        total_words = self.stats.get("total_words", 0)
        total_sec = self.stats.get("total_duration_sec", 0)
        if total_sec <= 0 or total_words <= 0:
            return 150.0
        return round((total_words / (total_sec / 60.0)), 1)
