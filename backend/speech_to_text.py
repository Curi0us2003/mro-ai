"""
==============================================================
AI Maintenance Voice Assistant
Voice Processing Layer - Speech-to-Text
--------------------------------------------------------------

Purpose
-------
Convert technician speech (recorded audio) into text so it can
be handed to backend.agent.MaintenanceAgent for understanding.

Provider
--------
Whisper, run locally via faster-whisper (CTranslate2) - no network
call, no cost. LOCAL_STT_MODEL defaults to "small"; the model's
weights are downloaded once from the Hugging Face Hub and cached.
This replaced a hosted-API version after Hugging Face's Inference
Providers started requiring a paid balance for every model/provider,
confirmed live against this project's own account.

faster-whisper's transcribe() takes no free-text system instruction -
there is no way to prime it with the domain vocabulary below.
TRANSCRIPTION_VOCABULARY is kept purely as documentation of what
accurate transcripts need to preserve; the only priming actually
applied is the light post-processing in _transcribe_bytes() that
strips a stray preamble or quoting Whisper occasionally adds.

Responsibilities
----------------
• Validate incoming audio (format, duration where determinable)
• Transcribe audio files/bytes with a local faster-whisper model
• Persist uploaded recordings under UPLOADS_FOLDER

IMPORTANT
---------
This module never reads environment variables directly.
All settings come from backend.config.

Example
-------
    from backend.speech_to_text import transcribe_audio_file

    text = transcribe_audio_file("uploads/note_001.wav")
    print(text)
==============================================================
"""

from __future__ import annotations

import logging
import mimetypes
import threading
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional, Union

from backend.config import (
    LOCAL_STT_MODEL,
    UPLOADS_FOLDER,
    SUPPORTED_AUDIO_FORMATS,
    MAX_RECORDING_DURATION,
    LOG_LEVEL,
)

logger = logging.getLogger("mro_copilot.speech_to_text")
logger.setLevel(LOG_LEVEL)


class UnsupportedAudioFormatError(ValueError):
    """Raised when an audio file's extension is not in SUPPORTED_AUDIO_FORMATS."""


class RecordingTooLongError(ValueError):
    """Raised when a recording exceeds MAX_RECORDING_DURATION seconds."""


class TranscriptionError(RuntimeError):
    """Raised when the speech-to-text provider fails."""


# ==========================================================
# Domain vocabulary (documentation only - see module docstring)
# ==========================================================

TRANSCRIPTION_VOCABULARY = """\
Aircraft maintenance speech, often recorded in a noisy hangar, typically
contains:
- Aircraft registrations: two to three letters, hyphen, letters, e.g. VT-ABC, N737QA
- ATA chapter references spoken as digits, e.g. "ATA 32-41", "chapter 27 dash 51"
- Part numbers mixing letters and digits with no spaces, e.g. MS21042L3, NAS1149F0332P
- Torque values with units, e.g. "45 newton metres", "120 inch pounds"
- Component names: actuator, bushing, fairing, spar, stringer, longeron, nacelle,
  pylon, empennage, aileron, elevator, rudder, slat, flap, strut, bogie
- Defect terms: corrosion, delamination, fretting, chafing, crazing, spalling,
  scoring, pitting, exfoliation, hydraulic seepage, fuel weep
"""


# ==========================================================
# Validation
# ==========================================================

def validate_audio_format(file_name: str) -> str:
    """
    Confirm the file extension is one we accept. Returns the
    normalised (lowercase, no dot) extension on success.
    """
    suffix = Path(file_name).suffix.lower().lstrip(".")
    if suffix not in SUPPORTED_AUDIO_FORMATS:
        raise UnsupportedAudioFormatError(
            f"'.{suffix}' is not a supported audio format. "
            f"Supported formats: {', '.join(SUPPORTED_AUDIO_FORMATS)}"
        )
    return suffix


def get_wav_duration_seconds(path: Path) -> Optional[float]:
    """
    Best-effort duration check. Only works for .wav files, since
    that's the one format the stdlib can inspect without extra
    dependencies. Returns None for any other format (duration is
    simply not enforced in that case).
    """
    if path.suffix.lower() != ".wav":
        return None
    try:
        with wave.open(str(path), "rb") as wav_file:
            frames = wav_file.getnframes()
            rate = wav_file.getframerate()
            return frames / float(rate) if rate else None
    except wave.Error:
        logger.warning("Could not read WAV header for %s to check duration", path.name)
        return None


def validate_recording_duration(path: Path) -> None:
    duration = get_wav_duration_seconds(path)
    if duration is not None and duration > MAX_RECORDING_DURATION:
        raise RecordingTooLongError(
            f"Recording is {duration:.1f}s, which exceeds the "
            f"{MAX_RECORDING_DURATION}s limit."
        )


def guess_mime_type(file_name: str) -> str:
    """Map an audio file name to a MIME type, for logging."""
    suffix = Path(file_name).suffix.lower().lstrip(".")
    explicit = {
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
        "ogg": "audio/ogg",
        "webm": "audio/webm",
    }
    if suffix in explicit:
        return explicit[suffix]
    guessed, _ = mimetypes.guess_type(file_name)
    return guessed or "application/octet-stream"


# ==========================================================
# Persisting uploaded audio
# ==========================================================

def save_uploaded_audio(audio_bytes: bytes, original_file_name: str) -> Path:
    """
    Save raw uploaded audio bytes under UPLOADS_FOLDER with a
    unique file name, preserving the original extension.
    """
    suffix = validate_audio_format(original_file_name)
    destination = UPLOADS_FOLDER / f"{uuid.uuid4()}.{suffix}"
    destination.write_bytes(audio_bytes)
    logger.info("Saved uploaded audio to %s", destination)
    return destination


# Archiving the upload is for auditing and replay - the transcript does
# not depend on it, so it must not sit in front of the technician's reply.
_archive_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="audioarchive")


def _persist_audio_async(audio_bytes: bytes, original_file_name: str) -> None:
    """Archive an upload under UPLOADS_FOLDER without blocking the caller."""

    def _report(future):
        exc = future.exception()
        if exc:
            logger.warning("Could not archive an uploaded recording: %s", exc)

    _archive_writer.submit(
        save_uploaded_audio, audio_bytes, original_file_name
    ).add_done_callback(_report)


# ==========================================================
# Model loading - a singleton, loaded once per process.
# ==========================================================

_model = None
_load_lock = threading.Lock()


def _get_model():
    """
    Shared faster-whisper model, built once per process.

    compute_type="int8" is faster-whisper's CPU-friendly quantization -
    noticeably faster than the default float32 with only a small
    accuracy cost, which matters more here than raw transcription
    fidelity (see LOCAL_STT_MODEL's sizing tradeoff in backend/config.py).

    cpu_threads is capped at 8 rather than left at its "use every core"
    default: measured on an 8/14-core machine, 8 threads transcribed a
    4s clip faster than both the default (0, ~7.2s) and the full core
    count (14, ~6.4s) at ~6.1s - more threads than that adds scheduling
    overhead without more real work to split.
    """
    global _model
    if _model is not None:
        return _model

    with _load_lock:
        if _model is not None:
            return _model

        import os

        from faster_whisper import WhisperModel

        logger.info("Loading local speech-to-text model '%s' (first call only)...", LOCAL_STT_MODEL)
        _model = WhisperModel(
            LOCAL_STT_MODEL,
            device="cpu",
            compute_type="int8",
            cpu_threads=min(os.cpu_count() or 4, 8),
        )
        logger.info("Local speech-to-text model ready")

    return _model


def warm_up_transcriber() -> None:
    """Load (and cache) the Whisper model without transcribing anything."""
    _get_model()


def _transcribe_bytes(audio_bytes: bytes, mime_type: str, language: Optional[str]) -> str:
    """Transcribe audio locally with faster-whisper and return the transcript."""
    import io

    model = _get_model()

    logger.info("Transcribing %d bytes (%s) via local %s", len(audio_bytes), mime_type, LOCAL_STT_MODEL)

    try:
        segments, _info = model.transcribe(
            io.BytesIO(audio_bytes),
            language=language,
            beam_size=1,
            vad_filter=True,
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
    except Exception as exc:  # noqa: BLE001 - decoder/model errors vary
        raise TranscriptionError(f"Speech-to-text failed: {exc}") from exc

    # Whisper occasionally wraps its answer in quotes or a preamble despite
    # being a plain transcription model. Strip the common cases.
    if text.startswith(("Transcript:", "TRANSCRIPT:")):
        text = text.split(":", 1)[1].strip()
    text = text.strip('"').strip()

    logger.info("Transcription complete (%d characters)", len(text))
    return text


# ==========================================================
# Transcription
# ==========================================================

def transcribe_audio_file(path: Union[str, Path], language: Optional[str] = None) -> str:
    """
    Transcribe an audio file already on disk and return the
    recognised text.
    """
    path = Path(path)
    validate_audio_format(path.name)
    validate_recording_duration(path)

    return _transcribe_bytes(
        path.read_bytes(),
        guess_mime_type(path.name),
        language,
    )


def transcribe_audio_bytes(
    audio_bytes: bytes,
    original_file_name: str,
    persist: bool = True,
    language: Optional[str] = None,
) -> str:
    """
    Transcribe raw audio bytes (e.g. straight from an HTTP upload
    or a browser microphone capture) without requiring the caller
    to manage a temp file themselves.

    If `persist` is True (default), the audio is also saved under
    UPLOADS_FOLDER for auditing/replay purposes - but on a background
    thread, and transcription starts from the bytes already in memory.
    Previously this wrote the upload to disk and then read the very
    same bytes back before sending them, so the technician waited on
    two file operations that the transcript never depended on.
    """
    validate_audio_format(original_file_name)

    if persist:
        _persist_audio_async(audio_bytes, original_file_name)

    return _transcribe_bytes(
        audio_bytes,
        guess_mime_type(original_file_name),
        language,
    )
