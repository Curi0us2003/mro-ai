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
nothing else in the project talks to a model provider directly.

Provider
--------
Hugging Face Inference API, via huggingface_hub.InferenceClient.
The model is HF_EMBEDDING_MODEL (BAAI/bge-base-en-v1.5 by
default, 768 dimensions), reached through the `feature-extraction`
task.

IMPORTANT
---------
No os.getenv() here - everything comes from backend.config.

Install
-------
    pip install huggingface_hub
==============================================================
"""

from __future__ import annotations

import logging
import time
from typing import Iterable, Sequence

from backend.config import (
    HF_TOKEN,
    HF_EMBEDDING_MODEL,
    EMBEDDING_DIM,
    EMBEDDING_BATCH_SIZE,
    LOG_LEVEL,
)

logger = logging.getLogger("mro_copilot.embeddings")
logger.setLevel(LOG_LEVEL)

_MAX_RETRIES = 4
_RETRY_BACKOFF = 2.0  # seconds, doubled each attempt


class EmbeddingError(RuntimeError):
    """Raised when the embedding provider fails after all retries."""


# ==========================================================
# Provider client
# ==========================================================

_client = None


def _get_client():
    """Lazily build the shared InferenceClient - one per process."""
    global _client
    if _client is None:
        from huggingface_hub import InferenceClient

        _client = InferenceClient(token=HF_TOKEN or None)
    return _client


def _pool(vector) -> list[float]:
    """
    Reduce one model output to a single embedding vector.

    huggingface_hub's feature_extraction() returns an np.ndarray. A
    sentence-transformers model (the default) already returns one
    pooled vector per input - shape (dim,). A plain encoder without a
    pooling head instead returns one vector per token - shape
    (tokens, dim) - so that case is mean-pooled over the token axis
    into the same shape everything downstream expects.
    """
    import numpy as np

    arr = np.asarray(vector, dtype=float)
    if arr.ndim == 1:
        return arr.tolist()
    if arr.ndim == 2:
        return arr.mean(axis=0).tolist()
    raise EmbeddingError(f"Unexpected embedding shape from provider: {arr.shape}")


# ==========================================================
# Provider call
# ==========================================================

def _embed_batch(texts: Sequence[str]) -> list[list[float]]:
    """One request per text (the Inference API's feature-extraction
    endpoint takes a single string), returned in input order."""
    client = _get_client()
    vectors: list[list[float]] = []
    for text in texts:
        result = client.feature_extraction(text, model=HF_EMBEDDING_MODEL)
        vectors.append(_pool(result))
    return vectors


def _embed_batch_with_retry(texts: Sequence[str]) -> list[list[float]]:
    delay = _RETRY_BACKOFF
    last_error: Exception | None = None

    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            return _embed_batch(texts)
        except Exception as exc:  # noqa: BLE001 - provider SDK exceptions vary
            last_error = exc
            if attempt == _MAX_RETRIES:
                break
            logger.warning(
                "Embedding attempt %d/%d failed (%s). Retrying in %.0fs.",
                attempt, _MAX_RETRIES, exc, delay,
            )
            time.sleep(delay)
            delay *= 2

    raise EmbeddingError(
        f"Embedding failed after {_MAX_RETRIES} attempts: {last_error}"
    ) from last_error


# ==========================================================
# Public API
# ==========================================================

def embed_texts(texts: Iterable[str]) -> list[list[float]]:
    """
    Embed many texts (manual chunks). Returns one vector per input,
    in the same order, batched to keep request sizes sane.
    """
    items = list(texts)
    if not items:
        return []

    vectors: list[list[float]] = []
    for start in range(0, len(items), EMBEDDING_BATCH_SIZE):
        batch = items[start:start + EMBEDDING_BATCH_SIZE]
        vectors.extend(_embed_batch_with_retry(batch))
        logger.info("Embedded %d/%d chunks", len(vectors), len(items))

    sizes = {len(v) for v in vectors}
    if len(sizes) > 1:
        raise EmbeddingError(f"Provider returned mixed vector sizes: {sorted(sizes)}")

    return vectors


def embed_query(text: str) -> list[float]:
    """Embed a single technician question for semantic search."""
    return _embed_batch_with_retry([text])[0]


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
    print(f"Model     : {HF_EMBEDDING_MODEL}")
    print(f"Configured: {EMBEDDING_DIM}")
    print(f"Actual    : {get_embedding_dimension()}")
