"""Embedding providers.

Embeddings are computed only by the explicit indexing command (``python -m app.cli
index-policies``), never at application start-up. Each stored vector records the model name
and version so that it can be reproduced.

- ``FastEmbedEmbedder``: ``BAAI/bge-small-en-v1.5`` (384 dimensions) through the optional
  ``fastembed`` package (install with ``uv sync --extra embeddings``). The model is downloaded
  on first use.
- ``HashingEmbedder``: deterministic feature hashing of tokens. It has no semantic
  knowledge; it exists so tests can exercise the pgvector path without downloading a model.
  Never use it for real retrieval quality claims.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from app.db.models.policy import EMBEDDING_DIMENSIONS
from app.policy.retrieval.text import tokenize

FASTEMBED_MODEL = "BAAI/bge-small-en-v1.5"


class EmbeddingUnavailable(RuntimeError):
    """The embedding backend cannot be loaded or used; callers fall back to keywords."""


class Embedder(Protocol):
    @property
    def model_name(self) -> str: ...

    @property
    def model_version(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def weights_revision(model_dir: object) -> str:
    """The Hugging Face snapshot hash in a cache path, or ``unknown``."""
    if model_dir is None:
        return "unknown"
    path = Path(str(model_dir))
    if path.parent.name == "snapshots" and re.fullmatch(r"[0-9a-f]{40}", path.name):
        return path.name
    return "unknown"


class FastEmbedEmbedder:
    # bge models expect this prefix on queries, not on passages.
    QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model_name: str = FASTEMBED_MODEL) -> None:
        try:
            import fastembed  # type: ignore[import-not-found,unused-ignore]
            from fastembed import TextEmbedding
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise EmbeddingUnavailable(
                "fastembed is not installed (uv sync --extra embeddings)"
            ) from exc
        try:
            self._model = TextEmbedding(model_name=model_name)
        except Exception as exc:  # pragma: no cover - network or cache failure
            raise EmbeddingUnavailable(f"could not load {model_name}: {exc}") from exc
        self._name = model_name
        # The library version alone does not pin the weights, so record their revision too.
        directory = getattr(getattr(self._model, "model", None), "_model_dir", None)
        self._version = f"fastembed=={fastembed.__version__};weights={weights_revision(directory)}"

    @property
    def model_name(self) -> str:
        return self._name

    @property
    def model_version(self) -> str:
        return self._version

    @property
    def dimensions(self) -> int:
        return EMBEDDING_DIMENSIONS

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(x) for x in vec] for vec in self._model.embed(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([self.QUERY_PREFIX + text])[0]


class HashingEmbedder:
    """Deterministic, model-free test embedder (signed feature hashing, L2-normalised)."""

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self._dims = dimensions

    @property
    def model_name(self) -> str:
        return "opsledger-hashing-test"

    @property
    def model_version(self) -> str:
        return f"sha256-signed-hash/{self._dims}"

    @property
    def dimensions(self) -> int:
        return self._dims

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self._dims
        for token in tokenize(text):
            digest = hashlib.sha256(token.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self._dims
            vec[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in vec))
        return [x / norm for x in vec] if norm else vec

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)
