from __future__ import annotations

import hashlib
import math
import os
from abc import ABC, abstractmethod

from autohire.utils import tokenize


def vector_cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class EmbeddingProvider(ABC):
    @abstractmethod
    def embed(self, text: str) -> list[float]:
        raise NotImplementedError

    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError


class HashEmbeddingProvider(EmbeddingProvider):
    """
    Deterministic local fallback embedding.

    This is not semantically rich like neural embeddings, but it is stable and
    useful as a baseline without external services.
    """

    def __init__(self, dims: int = 256) -> None:
        self.dims = dims

    @property
    def name(self) -> str:
        return "hash_embedding"

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dims
        toks = tokenize(text)
        if not toks:
            return vec
        for tok in toks:
            digest = hashlib.sha256(tok.encode("utf-8")).hexdigest()
            idx = int(digest[:8], 16) % self.dims
            sign = -1.0 if (int(digest[8:10], 16) % 2 == 0) else 1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0:
            return vec
        return [v / norm for v in vec]


class OpenAIEmbeddingProvider(EmbeddingProvider):
    def __init__(self, model: str = "text-embedding-3-large") -> None:
        self.model = model
        self._client = None
        self._init_client()

    @property
    def name(self) -> str:
        return f"openai:{self.model}"

    def _init_client(self) -> None:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            return
        try:
            from openai import OpenAI
        except ImportError:
            return
        try:
            self._client = OpenAI(api_key=api_key)
        except Exception:
            self._client = None

    def embed(self, text: str) -> list[float]:
        if not self._client:
            return []
        try:
            res = self._client.embeddings.create(model=self.model, input=text[:12000])
            if res.data and res.data[0].embedding:
                return list(res.data[0].embedding)
        except Exception:
            return []
        return []


def build_embedding_provider(model: str = "text-embedding-3-large") -> EmbeddingProvider:
    provider = OpenAIEmbeddingProvider(model=model)
    # Test once with a lightweight probe; if unavailable fallback to hash.
    probe = provider.embed("embedding probe")
    if probe:
        return provider
    return HashEmbeddingProvider()
