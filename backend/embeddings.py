"""
==============================================================
AI Maintenance Voice Assistant
Embeddings Module
--------------------------------------------------------------

Purpose
-------
Single point of access for turning text into vectors.

Ingestion, the agent's knowledge-search tool, and anything else
that needs a vector calls embed_texts() / embed_query() here -
nothing else in the project talks to a model directly.

Provider
--------
Runs entirely locally via sentence-transformers. The model
(LOCAL_EMBEDDING_MODEL, BAAI/bge-base-en-v1.5 by default, 768
dimensions) is downloaded once from the Hugging Face Hub and cached;
every call after that is a local forward pass, no network call and
no cost. This replaced a hosted-API version after Hugging Face's
Inference Providers started requiring a paid balance for every
model/provider, confirmed live against this project's own account.

IMPORTANT
---------
No os.getenv() here - everything comes from backend.config.

Install
-------
    pip install sentence-transformers
==============================================================
"""

from __future__ import annotations

import logging
import threading
from typing import Iterable

from backend.config import LOCAL_EMBEDDING_MODEL, EMBEDDING_DIM, LOG_LEVEL

logger = logging.getLogger("mro_copilot.embeddings")
logger.setLevel(LOG_LEVEL)


class EmbeddingError(RuntimeError):
    """Raised when local embedding generation fails."""


# ==========================================================
# Model loading - a singleton, loaded once per process.
# ==========================================================

_model = None
_load_lock = threading.Lock()


def _get_model():
    global _model
    if _model is not None:
        return _model

    with _load_lock:
        if _model is not None:
            return _model

        from sentence_transformers import SentenceTransformer

        logger.info("Loading local embedding model '%s' (first call only)...", LOCAL_EMBEDDING_MODEL)
        _model = SentenceTransformer(LOCAL_EMBEDDING_MODEL)
        logger.info("Local embedding model ready")

    return _model


def warm_up() -> None:
    """Load (and cache) the embedding model without embedding anything real."""
    _get_model()


# ==========================================================
# Public API
# ==========================================================

def embed_texts(texts: Iterable[str]) -> list[list[float]]:
    """
    Embed many texts (manual chunks). Returns one vector per input,
    in the same order.
    """
    items = list(texts)
    if not items:
        return []

    model = _get_model()
    try:
        vectors = model.encode(items, show_progress_bar=False, convert_to_numpy=True)
    except Exception as exc:  # noqa: BLE001 - surfaced as our own error type
        raise EmbeddingError(f"Local embedding failed: {exc}") from exc

    return [vector.tolist() for vector in vectors]


def embed_query(text: str) -> list[float]:
    """Embed a single technician question for semantic search."""
    return embed_texts([text])[0]


def get_embedding_dimension() -> int:
    """
    Resolve the vector width this configuration actually produces.

    Worth calling once at startup: a mismatch against the
    REAL_VECTOR width in HANA surfaces as a confusing type error
    halfway through an ingest otherwise.
    """
    return len(embed_query("dimension probe"))


if __name__ == "__main__":
    logging.basicConfig(level=LOG_LEVEL)
    print(f"Model     : {LOCAL_EMBEDDING_MODEL}")
    print(f"Configured: {EMBEDDING_DIM}")
    print(f"Actual    : {get_embedding_dimension()}")
