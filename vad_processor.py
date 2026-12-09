"""Silero ONNX Voice Activity Detection (VAD) audio trimming for clean STT inputs."""

from dataclasses import dataclass
import logging
import numpy as np

logger = logging.getLogger("SiddhiVoiceFlow.VAD")


@dataclass
class VadResult:
    """Outcome of silence trimming on a mono 16 kHz float32 audio buffer."""

    audio: np.ndarray
    has_speech: bool
    original_seconds: float
    speech_seconds: float


def trim_silence(
    audio: np.ndarray,
    sample_rate: int = 16000,
    enabled: bool = True,
    threshold: float = 0.38,
    min_speech_ms: int = 100,
    min_silence_ms: int = 450,
    speech_pad_ms: int = 250,
) -> VadResult:
    """Trim leading/trailing/long-pause silence using Silero VAD when available.

    Returns the trimmed waveform and whether real human speech was detected,
    so blank background-noise clips skip cloud/local STT cleanly.
    """
    mono = np.asarray(audio, dtype=np.float32).flatten()
    orig_sec = round(len(mono) / float(sample_rate), 3) if sample_rate > 0 else 0.0

    if len(mono) < int(sample_rate * 0.2):
        return VadResult(audio=mono, has_speech=False, original_seconds=orig_sec, speech_seconds=0.0)

    if not enabled:
        return VadResult(audio=mono, has_speech=True, original_seconds=orig_sec, speech_seconds=orig_sec)

    try:
        from faster_whisper.vad import VadOptions, collect_chunks, get_speech_timestamps

        opts = VadOptions(
            threshold=float(threshold),
            min_speech_duration_ms=min_speech_ms,
            min_silence_duration_ms=min_silence_ms,
            speech_pad_ms=speech_pad_ms,
        )
        timestamps = get_speech_timestamps(mono, vad_options=opts, sampling_rate=sample_rate)
        if not timestamps:
            return VadResult(audio=np.array([], dtype=np.float32), has_speech=False, original_seconds=orig_sec, speech_seconds=0.0)

        chunks, _ = collect_chunks(mono, timestamps, sampling_rate=sample_rate)
        trimmed = np.concatenate(chunks) if chunks else np.array([], dtype=np.float32)
        speech_sec = round(len(trimmed) / float(sample_rate), 3)
        return VadResult(
            audio=trimmed.astype(np.float32),
            has_speech=len(trimmed) > 0,
            original_seconds=orig_sec,
            speech_seconds=speech_sec,
        )
    except Exception as exc:
        # Fail open: never block dictation if VAD ONNX asset is unavailable.
        logger.warning("Silero VAD unavailable (%s); falling back to untrimmed audio.", exc)
        rms = float(np.sqrt(np.mean(mono ** 2)))
        return VadResult(
            audio=mono,
            has_speech=rms > 0.002,
            original_seconds=orig_sec,
            speech_seconds=orig_sec if rms > 0.002 else 0.0,
        )
