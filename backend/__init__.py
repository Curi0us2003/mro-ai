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
    embeddings.py       Text -> vectors via the Hugging Face Inference API
    agent.py            Conversational agent (chat model via Hugging Face)
    speech_to_text.py   Speech recognition (Whisper via Hugging Face)
    text_to_speech.py   Speech synthesis (Piper, local)
    pdf_service.py      Maintenance report (PDF) generation
    scripts/            One-off / operational scripts

Model hosting
-------------
Embeddings, chat and speech-to-text are all served by the Hugging
Face Inference API. Text-to-speech runs locally with Piper, since
that API isn't used for speech synthesis here. Nothing here talks
to SAP AI Core or Azure OpenAI.

Only config.py is allowed to read environment variables directly
(via os.getenv). Every other module - including this one - should
import already-resolved settings from backend.config.
==============================================================
"""

from backend.config import APP_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_VERSION"]

__version__ = APP_VERSION