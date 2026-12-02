"""
==============================================================
AI Maintenance Voice Assistant
Configuration Module
--------------------------------------------------------------

Purpose
-------
Central configuration file for the entire application.

Responsibilities
----------------
• Load environment variables from .env
• Define project directories
• Create required folders if they don't exist
• Store SAP HANA Cloud configuration
• Store local-model configuration (weights sourced from Hugging Face)
• Store Piper text-to-speech configuration
• Store application constants

IMPORTANT
---------
No other file should directly use os.getenv().

Every module should simply import from config.py.

Example:

    from backend.config import HANA_HOST

Model hosting
-------------
Every model's weights come from the Hugging Face Hub, but every model
now RUNS LOCALLY on this machine rather than through a hosted API:

    chat            LOCAL_CHAT_MODEL       (backend/local_llm.py,
                                             transformers + PyTorch)
    embeddings      LOCAL_EMBEDDING_MODEL  (backend/embeddings.py,
                                             sentence-transformers)
    speech-to-text  LOCAL_STT_MODEL        (backend/speech_to_text.py,
                                             faster-whisper)

This is deliberate: Hugging Face's hosted Inference Providers now
require a paid balance for every model and provider, including HF's
own infra - there is no free hosted option any more. Running the
weights locally is genuinely free and has no per-turn network call.
Text-to-speech runs locally with Piper for the same reason it always
did - no hosted TTS model existed for this project to call either way.
Nothing in this application talks to SAP AI Core or Azure OpenAI.
==============================================================
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# ==========================================================
# Project Root
# ==========================================================

# backend/
BACKEND_DIR = Path(__file__).resolve().parent

# mro-voice-copilot/
PROJECT_ROOT = BACKEND_DIR.parent

# ==========================================================
# Load .env
# ==========================================================

ENV_FILE = PROJECT_ROOT / ".env"

load_dotenv(dotenv_path=ENV_FILE)

# ==========================================================
# Project Folders
# ==========================================================

MANUALS_FOLDER = PROJECT_ROOT / "manuals"

REPORTS_FOLDER = PROJECT_ROOT / "generated_reports"

UPLOADS_FOLDER = PROJECT_ROOT / "uploads"

LOG_FOLDER = PROJECT_ROOT / "logs"

FRONTEND_FOLDER = PROJECT_ROOT / "frontend"

# Generated voice replies (text-to-speech output) live here,
# separate from technician-uploaded recordings in UPLOADS_FOLDER.
AUDIO_OUTPUT_FOLDER = PROJECT_ROOT / "audio_output"

# Piper voice models (.onnx + .onnx.json) live here.
VOICES_FOLDER = PROJECT_ROOT / "voices"

# Self-signed dev HTTPS certificate (see HTTPS_ADHOC below) lives here,
# generated once and reused - not regenerated on every server restart.
CERTS_FOLDER = PROJECT_ROOT / "certs"

# Create folders automatically

for folder in (
    MANUALS_FOLDER,
    REPORTS_FOLDER,
    UPLOADS_FOLDER,
    LOG_FOLDER,
    AUDIO_OUTPUT_FOLDER,
    VOICES_FOLDER,
    CERTS_FOLDER,
):
    folder.mkdir(parents=True, exist_ok=True)

# ==========================================================
# Application
# ==========================================================

APP_NAME = "AI Maintenance Voice Assistant"

APP_VERSION = "2.0.0"

DEBUG = os.getenv("DEBUG", "true").lower() == "true"

HOST = "0.0.0.0"

PORT = int(os.getenv("PORT", "5000"))

SECRET_KEY = os.getenv("SECRET_KEY", "")

# ==========================================================
# Authentication / Sessions
# ==========================================================
# Login sessions are signed cookies (Flask's own session, signed
# with SECRET_KEY). There is no self-service registration: user
# accounts are created only by an administrator running
#     python -m backend.scripts.manage_users add ...

SESSION_LIFETIME_HOURS = int(os.getenv("SESSION_LIFETIME_HOURS", "12"))

# Set to true once you serve the app over HTTPS.
SESSION_COOKIE_SECURE = (
    os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
)

# Browsers only expose the microphone (getUserMedia/MediaRecorder) on
# a "secure context" - HTTPS, or http://localhost on the same machine.
# A technician reaching this app from a phone/tablet over the hangar
# LAN needs HTTPS, so `python -m backend.app` serves over a self-signed
# certificate by default, generated once into CERTS_FOLDER and reused.
#
# Deliberately NOT Werkzeug's ssl_context="adhoc": that regenerates a
# brand-new certificate every time the process (re)starts, and with
# DEBUG=true the reloader restarts on its own - each restart would
# invalidate the "proceed anyway" exception the browser just remembered,
# so the page would look like it never loads.
#
# Browsers still show a one-time certificate warning to click through,
# but only once per certificate (i.e. until CERTS_FOLDER is deleted).
# Set to false to fall back to plain HTTP (fine for same-machine/
# localhost use, where the browser already treats it as secure).
HTTPS_ADHOC = os.getenv("HTTPS_ADHOC", "true").lower() == "true"

# ==========================================================
# Startup warmup
# ==========================================================
# Three things are expensive exactly once per process and were
# being paid for by whoever happened to send the first voice turn:
#
#   Piper voice load          ~4.0s  (parses a ~50 MB ONNX graph)
#   Piper first synthesis     ~5.2s  (ONNX runtime warmup; ~0.1s after)
#   AI Core proxy client init ~4.2s  (OAuth token + deployment lookup)
#
# Doing them in a background thread at startup moves ~13s off the
# first reply. The thread is a daemon and swallows its own errors -
# a warmup failure must never stop the app from serving.
WARMUP_ON_STARTUP = os.getenv("WARMUP_ON_STARTUP", "true").lower() == "true"

ROLE_TECHNICIAN = "TECHNICIAN"

ROLE_SUPERVISOR = "SUPERVISOR"

VALID_ROLES = (ROLE_TECHNICIAN, ROLE_SUPERVISOR)

# ==========================================================
# SAP HANA Cloud
# ==========================================================

HANA_HOST = os.getenv("HANA_HOST", "")

HANA_PORT = int(os.getenv("HANA_PORT", "443"))

HANA_USER = os.getenv("HANA_USER", "")

HANA_PASSWORD = os.getenv("HANA_PASSWORD", "")

HANA_SCHEMA = os.getenv("HANA_SCHEMA", "")

HANA_ENCRYPT = (
    os.getenv("HANA_ENCRYPT", "true").lower() == "true"
)

# How many open connections backend.database keeps in its pool.
#
# Opening a connection to HANA Cloud costs a TCP connect plus a full
# TLS handshake - measured at ~3.7s from a developer machine, versus
# ~0.2s for a query on an already-open connection. Since a single
# voice turn hits the database several times, connections are pooled
# and reused rather than dialled per query.
#
# Size this at or above the number of concurrent request threads that
# touch the database; anything beyond that is just idle sockets.
HANA_POOL_SIZE = int(os.getenv("HANA_POOL_SIZE", "8"))

# Optional

HANA_DRIVER = os.getenv("HANA_DRIVER", "")

HANA_URL = os.getenv("HANA_URL", "")

HANA_HDI_USER = os.getenv("HANA_HDI_USER", "")

HANA_HDI_PASSWORD = os.getenv("HANA_HDI_PASSWORD", "")

# ==========================================================
# Local AI models (weights from the Hugging Face Hub, run here)
# ==========================================================
# Every model call - chat, embeddings, speech-to-text - runs locally
# with no per-request cost and no network dependency once the weights
# are cached, rather than against a hosted API. This is a deliberate
# change from calling Hugging Face's hosted Inference Providers: as of
# this writing that service requires a paid balance (pre-paid credits
# or a PRO subscription) for every model and every provider, including
# HF's own always-on-HF-infra models - confirmed live against this
# project's own account, where every call returned 402 Payment
# Required. Running the weights locally is what actually gets this to
# $0, and it also means no per-turn network round trip.
#
# HF_TOKEN is optional here (unlike when calling the hosted API) -
# none of the default models are gated, so it only matters for a
# higher Hub download rate limit or if you swap in a gated model.
# Create one at https://huggingface.co/settings/tokens if needed.

HF_TOKEN = os.getenv("HF_TOKEN", "")

# ----------------------------------------------------------
# Models
# ----------------------------------------------------------
# Any model id from https://huggingface.co/models. The first use of
# each downloads and caches its weights (huggingface_hub's usual
# cache, ~/.cache/huggingface by default) - everything after that is
# a local load, no network call.

# An instruct model whose chat template supports tool/function calling
# (backend/local_llm.py parses Qwen's <tool_call> block format - a
# different model family may need that parsing adjusted). Kept small
# on purpose: this runs on CPU, and a 1.5B model answers in a few
# seconds where a 70B model would take minutes.
LOCAL_CHAT_MODEL = os.getenv("LOCAL_CHAT_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")

# Upper bound on a single reply's length. The system prompt already
# asks for short, spoken-style replies (see backend/agent.py), so this
# is a safety cap, not a target - raising it mostly costs CPU time on
# runs that hit it. At the ~3.6 tok/s this model manages on a typical
# CPU, the old default of 512 bounded a worst-case runaway reply at
# nearly 2.5 minutes; 220 keeps that ceiling closer to a minute while
# still comfortably covering a normal reply or a tool-call's JSON.
LOCAL_CHAT_MAX_NEW_TOKENS = int(os.getenv("LOCAL_CHAT_MAX_NEW_TOKENS", "220"))

# A sentence-transformers-compatible embedding model, run locally via
# the sentence-transformers library (backend/embeddings.py).
LOCAL_EMBEDDING_MODEL = os.getenv("LOCAL_EMBEDDING_MODEL", "BAAI/bge-base-en-v1.5")

# A faster-whisper model size/name (tiny, base, small, medium, large-v3,
# or a specific Systran/faster-whisper-* repo id). "small" balances
# accuracy against CPU latency; drop to "base" if turns feel slow, or
# raise to "medium"/"large-v3" if transcripts need more accuracy and
# the extra latency is acceptable.
LOCAL_STT_MODEL = os.getenv("LOCAL_STT_MODEL", "small")

# ----------------------------------------------------------
# Embedding vector width
# ----------------------------------------------------------
# BAAI/bge-base-en-v1.5 (the default LOCAL_EMBEDDING_MODEL) produces
# 768-dimensional vectors. This value MUST match the width of
# MANUAL_CHUNKS.EMBEDDING in HANA - REAL_VECTOR width cannot be
# altered after the table is created, so changing either
# LOCAL_EMBEDDING_MODEL or EMBEDDING_DIM means dropping/recreating
# MANUAL_CHUNKS at the new width and re-running
# `python -m backend.scripts.ingest_manuals --force`.

EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))

# How many chunks to embed per batch during ingestion.
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "64"))

# ==========================================================
# Voice Configuration
# ==========================================================

AUDIO_SAMPLE_RATE = 16000

AUDIO_CHANNELS = 1

MAX_RECORDING_DURATION = 120  # seconds

SUPPORTED_AUDIO_FORMATS = [
    "wav",
    "mp3",
    "m4a",
    "ogg",
    "webm",
]

# ----------------------------------------------------------
# Piper text-to-speech (runs locally, no cloud call)
# ----------------------------------------------------------
# Download a voice from the Piper voices release and drop both
# files into the voices/ folder:
#     en_US-lessac-medium.onnx
#     en_US-lessac-medium.onnx.json

PIPER_VOICE_NAME = os.getenv("PIPER_VOICE_NAME", "en_US-lessac-medium")

PIPER_MODEL_PATH = Path(
    os.getenv("PIPER_MODEL_PATH", str(VOICES_FOLDER / f"{PIPER_VOICE_NAME}.onnx"))
)

PIPER_CONFIG_PATH = Path(
    os.getenv("PIPER_CONFIG_PATH", str(PIPER_MODEL_PATH) + ".json")
)

# Speaking rate. Piper's length_scale is inverse to speed:
# higher = slower. 1.0 is the voice's natural pace.
PIPER_LENGTH_SCALE = float(os.getenv("PIPER_LENGTH_SCALE", "1.0"))

# Extra silence inserted at sentence boundaries, in seconds.
PIPER_SENTENCE_SILENCE = float(os.getenv("PIPER_SENTENCE_SILENCE", "0.35"))

# Piper writes WAV. Keep it - the browser plays it natively and
# there is no transcoding dependency.
TTS_OUTPUT_FORMAT = "wav"

# ==========================================================
# Damage Photos
# ==========================================================
# Optional evidence a technician attaches to a finding, either from
# the device camera or a file. Stored in HANA (RECORD_PHOTOS - see
# schema_record_photos.sql) and reproduced in the PDF report.

SUPPORTED_PHOTO_FORMATS = {"jpg", "jpeg", "png", "webp", "heic", "heif", "bmp", "gif"}

# Cap on what a client may post, before processing. Phone cameras
# produce 3-8 MB per shot; this leaves room for a couple of those
# while still rejecting an accidental video upload.
PHOTO_MAX_UPLOAD_BYTES = int(os.getenv("PHOTO_MAX_UPLOAD_BYTES", str(12 * 1024 * 1024)))

# Long-edge limit after processing. 1600px is plenty for judging
# corrosion on screen and for a full-width PDF plate, at a fraction
# of the storage and transfer of the original.
PHOTO_MAX_DIMENSION = int(os.getenv("PHOTO_MAX_DIMENSION", "1600"))

PHOTO_JPEG_QUALITY = int(os.getenv("PHOTO_JPEG_QUALITY", "82"))

# How many photos one finding may carry.
PHOTO_MAX_PER_RECORD = int(os.getenv("PHOTO_MAX_PER_RECORD", "8"))

# ==========================================================
# Manual Ingestion
# ==========================================================

CHUNK_SIZE = 1200

CHUNK_OVERLAP = 200

TOP_K_RESULTS = 5

# Retrieved chunks scoring below this are treated as irrelevant.
# Cosine similarity always returns the top-k, even when nothing
# in the manuals is actually related to the question.
MIN_RELEVANCE_SCORE = float(os.getenv("MIN_RELEVANCE_SCORE", "0.30"))

# ==========================================================
# PDF Settings
# ==========================================================

PDF_FONT = "Helvetica"

PDF_TITLE = "Aircraft Maintenance Report"

# ==========================================================
# Azure Blob Storage (SAP posting)
# ==========================================================
# Where a COMPLETE record's PDF report is uploaded when a supervisor posts
# it to SAP - after which the record becomes CLOSED and immutable. Same
# storage account/container as the OnM-MRP-Data-Loading loader
# (github.com/Curi0us2003/OnM-MRP-Data-Loading), which calls this
# connection "SFTP" even though the transport is the Azure Blob SDK, not
# the SFTP protocol - kept consistent with that naming here too. That
# loader's SAS token is read-only; this one needs write permission.
#
# Optional at import time (unlike HANA/AI Core below): the rest of the app
# works without it, and Post to SAP simply reports it isn't configured yet.

AZURE_STORAGE_ACCOUNT_NAME = os.getenv("AZURE_STORAGE_ACCOUNT_NAME", "")

AZURE_STORAGE_CONTAINER = os.getenv("AZURE_STORAGE_CONTAINER", "")

AZURE_STORAGE_SAS_TOKEN = os.getenv("AZURE_STORAGE_SAS_TOKEN", "")

# Keeps posted PDFs separate from the MRP loader's own files in the same
# container.
AZURE_STORAGE_SAP_PREFIX = os.getenv("AZURE_STORAGE_SAP_PREFIX", "sap-postings/")

# ==========================================================
# Logging
# ==========================================================

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

LOG_FILE = LOG_FOLDER / "application.log"

# ==========================================================
# Validate Required Environment Variables
# ==========================================================

REQUIRED_ENV_VARS = {
    "HANA_HOST": HANA_HOST,
    "HANA_USER": HANA_USER,
    "HANA_PASSWORD": HANA_PASSWORD,
    "HANA_SCHEMA": HANA_SCHEMA,
    "SECRET_KEY": SECRET_KEY,
}
# HF_TOKEN is intentionally not required - every model now runs locally
# (see "Local AI models" above), and none of the defaults are gated.

missing = [
    key
    for key, value in REQUIRED_ENV_VARS.items()
    if not value
]

if missing:
    raise EnvironmentError(
        f"Missing required environment variables: "
        f"{', '.join(missing)}"
    )