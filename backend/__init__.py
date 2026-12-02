"""
==============================================================
AI Maintenance Voice Assistant
Backend Package
--------------------------------------------------------------

This package contains the full backend implementation of the
AI Maintenance Voice Assistant:

    config.py           Central configuration (env vars, folders, constants)
    database.py         SAP HANA Cloud connection + queries
    auth.py             Login, password hashing, role gating
    embeddings.py       Text -> vectors, locally via sentence-transformers
    agent.py            Conversational agent (chat model in local_llm.py)
    local_llm.py         Local chat completion (transformers + PyTorch)
    speech_to_text.py   Speech recognition, locally via faster-whisper
    text_to_speech.py   Speech synthesis (Piper, local)
    pdf_service.py      Maintenance report (PDF) generation
    scripts/            One-off / operational scripts

Model hosting
-------------
Embeddings, chat and speech-to-text all run locally on this machine -
weights are sourced from the Hugging Face Hub, but every call is a
local forward pass, not a hosted API request. Text-to-speech runs
locally with Piper too. Nothing here talks to a paid inference API,
SAP AI Core, or Azure OpenAI.

Only config.py is allowed to read environment variables directly
(via os.getenv). Every other module - including this one - should
import already-resolved settings from backend.config.
==============================================================
"""

from backend.config import APP_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_VERSION"]

__version__ = APP_VERSION