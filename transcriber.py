"""Unified speech-to-text, Silero VAD trimming, and LLM post-processing engine."""

from dataclasses import dataclass
import logging
import os
import re
from typing import Any, Dict, Optional

import numpy as np
import requests
import soundfile as sf

from config_manager import PROMPT_MODES, apply_custom_dictionary, resolve_secret
from context_detector import AppContext
from paths import get_models_dir, get_temp_wav_file
from vad_processor import trim_silence

logger = logging.getLogger("SiddhiVoiceFlow.Transcriber")

try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None  # type: ignore[assignment]

try:
    from groq import Groq
except ImportError:
    Groq = None  # type: ignore[assignment]

try:
    from google import genai
except ImportError:
    genai = None  # type: ignore[assignment]

FALLBACK_LOCAL_MODEL = "small"

_HALLUCINATIONS = (
    "subtitles by the amara.org community",
    "subtitles by the amara",
    "amara.org",
    "thank you for watching",
    "thank you very much for watching",
    "please subscribe",
    "subscribe to my channel",
    "thanks for watching",
)


@dataclass
class TranscriptionResult:
    """Output bundle returned from a full dictation transcription pass."""

    text: str
    raw_text: str
    mode_used: str
    app_name: str
    speech_seconds: float
    original_seconds: float
    status: str = "ok"          # ok | no_speech | missing_key | error
    missing_key_for: str = ""
    error_message: str = ""


def filter_hallucinations(text: str) -> str:
    """Strip well-known Whisper subtitle hallucination phrases cleanly."""
    if not text:
        return ""
    cleaned = text.strip()
    for phrase in _HALLUCINATIONS:
        if phrase in cleaned.lower():
            cleaned = re.sub(re.escape(phrase) + r"[.!?]*", "", cleaned, flags=re.IGNORECASE).strip()
    if not re.sub(r"[\s.,!?;:]+", "", cleaned):
        return ""
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def resolve_effective_mode(config: Dict[str, Any], app_ctx: AppContext) -> str:
    """Return the active prompt mode key, resolving 'auto' from foreground context."""
    configured = str(config.get("prompt_mode") or "translate_en").strip()
    if configured == "auto":
        return app_ctx.suggested_mode if app_ctx.suggested_mode in PROMPT_MODES else "translate_en"
    return configured if configured in PROMPT_MODES else "translate_en"


def build_system_prompt(mode_key: str, app_ctx: AppContext, config: Dict[str, Any]) -> str:
    """Construct the LLM post-processing / translation prompt for the active context."""
    base = PROMPT_MODES.get(mode_key, PROMPT_MODES["translate_en"])["system_prompt"]
    vocab = str(config.get("custom_vocabulary") or "").strip()
    extras = []
    if app_ctx.app_name and app_ctx.app_name != "Active Application":
        extras.append(f"Active application: {app_ctx.app_name}.")
    if vocab:
        extras.append(f"Preferred terms & spellings: {vocab}.")
    return f"{base} {' '.join(extras)}".strip()


def call_openai_compatible(
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_text: str,
    timeout_sec: int = 25,
) -> str:
    """Send raw STT text to any OpenAI-compatible /chat/completions endpoint."""
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = f"{url}/chat/completions"

    headers = {"Content-Type": "application/json"}
    token = api_key.strip() or "local-placeholder"
    headers["Authorization"] = f"Bearer {token}"

    payload = {
        "model": model,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=timeout_sec)
    resp.raise_for_status()
    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    return str(msg.get("content") or "").strip()


def resample_audio(raw: np.ndarray, native_rate: int, target_rate: int = 16000) -> np.ndarray:
    """Linearly resample mono float32 audio from native microphone rate to 16 kHz."""
    mono = np.asarray(raw, dtype=np.float32).flatten()
    if native_rate == target_rate or len(mono) == 0 or native_rate <= 0:
        return mono
    dur = len(mono) / float(native_rate)
    orig_t = np.linspace(0.0, dur, len(mono), endpoint=False)
    target_n = max(1, int(dur * target_rate))
    tgt_t = np.linspace(0.0, dur, target_n, endpoint=False)
    return np.interp(tgt_t, orig_t, mono).astype(np.float32)


class TranscriptionEngine:
    """Manages local Faster-Whisper model caching, VAD trimming, and cloud STT/LLM backends."""

    def __init__(self, target_samplerate: int = 16000):
        self.target_samplerate = target_samplerate
        self.local_model: Any = None
        self.loaded_local_name: Optional[str] = None

    def load_local_model(self, model_name: str, config: Dict[str, Any]) -> str:
        """Load a local Faster-Whisper model, falling back cleanly if unavailable."""
        if WhisperModel is None:
            raise RuntimeError("faster-whisper is not installed.")

        threads = int(config.get("cpu_threads", 4) or 4)
        compute = str(config.get("compute_type") or "int8")
        models_dir = get_models_dir()

        for candidate in (model_name, FALLBACK_LOCAL_MODEL):
            local_dir = os.path.join(models_dir, candidate)
            has_direct = os.path.exists(os.path.join(local_dir, "model.bin"))
            try:
                target = local_dir if has_direct else candidate
                self.local_model = WhisperModel(
                    target,
                    device="cpu",
                    compute_type=compute,
                    cpu_threads=threads,
                    download_root=models_dir,
                    local_files_only=has_direct,
                )
                self.loaded_local_name = candidate
                return candidate
            except Exception as exc:
                logger.warning("Could not load local model '%s': %s", candidate, exc)
                if candidate == FALLBACK_LOCAL_MODEL:
                    raise
        raise RuntimeError(f"Failed to load local model '{model_name}'.")

    def process_audio(
        self,
        raw_frames: list,
        native_samplerate: int,
        config: Dict[str, Any],
        app_ctx: AppContext,
    ) -> TranscriptionResult:
        """Resample, apply VAD, transcribe via selected engine, post-process, and map vocabulary."""
        if not raw_frames:
            return TranscriptionResult("", "", "raw", app_ctx.app_name, 0.0, 0.0, status="no_speech")

        raw = np.concatenate(raw_frames, axis=0).flatten()
        audio_16k = resample_audio(raw, native_samplerate, self.target_samplerate)

        vad_res = trim_silence(
            audio_16k,
            sample_rate=self.target_samplerate,
            enabled=bool(config.get("vad_enabled", True)),
            threshold=float(config.get("vad_threshold", 0.38)),
        )
        if not vad_res.has_speech:
            return TranscriptionResult(
                "", "", resolve_effective_mode(config, app_ctx),
                app_ctx.app_name, 0.0, vad_res.original_seconds, status="no_speech",
            )

        engine_name = str(config.get("active_model") or "groq-cloud")
        mode_key = resolve_effective_mode(config, app_ctx)
        raw_text = ""

        if engine_name == "groq-cloud":
            groq_key = resolve_secret(config, "GROQ_API_KEY")
            if not groq_key or Groq is None:
                return TranscriptionResult(
                    "", "", mode_key, app_ctx.app_name, vad_res.speech_seconds,
                    vad_res.original_seconds, status="missing_key", missing_key_for="GROQ_API_KEY",
                )
            try:
                raw_text = self._transcribe_groq(vad_res.audio, groq_key, config, mode_key)
            except Exception as exc:
                logger.error("Groq STT error (%s); falling back to local.", exc)
                raw_text = self._transcribe_local_fallback(vad_res.audio, config, mode_key)

        elif engine_name == "gemini-cloud":
            gem_key = resolve_secret(config, "GEMINI_API_KEY")
            if not gem_key or genai is None:
                return TranscriptionResult(
                    "", "", mode_key, app_ctx.app_name, vad_res.speech_seconds,
                    vad_res.original_seconds, status="missing_key", missing_key_for="GEMINI_API_KEY",
                )
            try:
                raw_text = self._transcribe_gemini(vad_res.audio, gem_key, config, app_ctx, mode_key)
            except Exception as exc:
                logger.error("Gemini audio error (%s); falling back to local.", exc)
                raw_text = self._transcribe_local_fallback(vad_res.audio, config, mode_key)

        else:
            if self.local_model is None:
                self.load_local_model(engine_name, config)
            raw_text = self._transcribe_local(vad_res.audio, mode_key, config)

        cleaned = filter_hallucinations(raw_text)
        if not cleaned:
            return TranscriptionResult(
                "", raw_text, mode_key, app_ctx.app_name,
                vad_res.speech_seconds, vad_res.original_seconds, status="no_speech",
            )

        # Gemini multimodal prompt already formatted the output unless user overrides with custom_openai.
        provider = str(config.get("postprocess_provider") or "auto").lower()
        should_skip_llm = (mode_key == "raw") or (provider == "none") or (
            engine_name == "gemini-cloud" and provider == "auto"
        )

        final_text = cleaned
        if not should_skip_llm:
            final_text = self._postprocess_text(cleaned, engine_name, mode_key, app_ctx, config)
            final_text = filter_hallucinations(final_text) or cleaned

        final_text = apply_custom_dictionary(final_text, config.get("dictionary"))
        return TranscriptionResult(
            text=final_text.strip(),
            raw_text=raw_text,
            mode_used=mode_key,
            app_name=app_ctx.app_name,
            speech_seconds=vad_res.speech_seconds,
            original_seconds=vad_res.original_seconds,
            status="ok" if final_text.strip() else "no_speech",
        )

    def _write_temp_wav(self, audio: np.ndarray) -> str:
        wav_path = get_temp_wav_file()
        os.makedirs(os.path.dirname(wav_path), exist_ok=True)
        sf.write(wav_path, audio, self.target_samplerate, format="WAV", subtype="PCM_16")
        return wav_path

    def _transcribe_groq(self, audio: np.ndarray, api_key: str, config: Dict[str, Any], mode_key: str) -> str:
        wav_path = self._write_temp_wav(audio)
        client = Groq(api_key=api_key)
        vocab = str(config.get("custom_vocabulary") or "").strip()
        vocab_hint = f" Vocabulary: {vocab}." if vocab else ""
        prompt = "Hindi, Odia, and Indian English speech dictation." + vocab_hint

        with open(wav_path, "rb") as handle:
            res = client.audio.transcriptions.create(
                file=(os.path.basename(wav_path), handle.read()),
                model="whisper-large-v3",
                prompt=prompt,
                temperature=0.0,
            )
        return str(res.text or "").strip()

    def _transcribe_gemini(
        self,
        audio: np.ndarray,
        api_key: str,
        config: Dict[str, Any],
        app_ctx: AppContext,
        mode_key: str,
    ) -> str:
        wav_path = self._write_temp_wav(audio)
        client = genai.Client(api_key=api_key)
        uploaded_file = client.files.upload(file=wav_path)

        if mode_key == "raw":
            prompt = (
                "Transcribe the spoken audio verbatim in clean English Latin script "
                "(romanized if non-English words). Output ONLY the transcript."
            )
        else:
            prompt = build_system_prompt(mode_key, app_ctx, config)

        primary = str(config.get("gemini_model") or "gemini-3.5-flash-lite").strip()
        candidates = [
            m
            for m in (
                primary,
                "gemini-3.5-flash-lite",
                "gemini-3-flash-preview",
                "gemini-flash-lite-latest",
                "gemini-flash-latest",
            )
            if m
        ]
        seen = []
        for model_id in candidates:
            if model_id in seen:
                continue
            seen.append(model_id)
            try:
                res = client.models.generate_content(model=model_id, contents=[uploaded_file, prompt])
                if res and res.text:
                    return str(res.text).strip()
            except Exception as exc:
                logger.warning("Gemini model '%s' failed: %s", model_id, exc)
        raise RuntimeError("All configured Gemini models failed.")

    def _transcribe_local(self, audio: np.ndarray, mode_key: str, config: Dict[str, Any]) -> str:
        vocab = str(config.get("custom_vocabulary") or "").strip() or None
        task = "transcribe" if mode_key in ("raw", "polish_en") else "translate"
        segments, _ = self.local_model.transcribe(
            audio,
            beam_size=5,
            task=task,
            initial_prompt=vocab,
            vad_filter=False,  # VAD already ran cleanly in vad_processor.
            condition_on_previous_text=False,
        )
        return " ".join(seg.text for seg in segments).strip()

    def _transcribe_local_fallback(self, audio: np.ndarray, config: Dict[str, Any], mode_key: str) -> str:
        if self.local_model is None:
            self.load_local_model("medium", config)
        return self._transcribe_local(audio, mode_key, config)

    def _postprocess_text(
        self,
        raw_text: str,
        engine_name: str,
        mode_key: str,
        app_ctx: AppContext,
        config: Dict[str, Any],
    ) -> str:
        provider = str(config.get("postprocess_provider") or "auto").lower()
        if provider == "auto":
            provider = "groq" if engine_name == "groq-cloud" else "none"

        if provider == "none":
            return raw_text

        system_prompt = build_system_prompt(mode_key, app_ctx, config)

        if provider == "custom_openai":
            base_url = str(config.get("custom_llm_base_url") or "").strip()
            model = str(config.get("custom_llm_model") or "").strip()
            api_key = resolve_secret(config, "custom_llm_api_key", "CUSTOM_LLM_API_KEY")
            if not base_url or not model:
                return raw_text
            try:
                formatted = call_openai_compatible(base_url, api_key, model, system_prompt, raw_text)
                return formatted or raw_text
            except Exception as exc:
                logger.warning("Custom OpenAI post-processing fallback: %s", exc)
                return raw_text

        if provider == "groq":
            groq_key = resolve_secret(config, "GROQ_API_KEY")
            if not groq_key or Groq is None:
                return raw_text
            llm_model = str(config.get("groq_llm_model") or "qwen/qwen3.8-27b").strip()
            try:
                client = Groq(api_key=groq_key)
                res = client.chat.completions.create(
                    model=llm_model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": raw_text},
                    ],
                    temperature=0.0,
                )
                content = res.choices[0].message.content
                return str(content or "").strip() or raw_text
            except Exception as exc:
                logger.warning("Groq LLM post-processing fallback: %s", exc)
                return raw_text

        return raw_text
