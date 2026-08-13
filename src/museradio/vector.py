from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod
from collections.abc import Iterable

from .domain import Track, Vector


def normalize(vector: Vector) -> Vector:
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector] if norm else list(vector)


def cosine(left: Vector | None, right: Vector | None) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True))


def blend(base: Vector | None, observation: Vector, weight: float, rate: float) -> Vector:
    if base is None:
        base = [0.0] * len(observation)
    updated = [(1.0 - rate) * old + rate * weight * new for old, new in zip(base, observation)]
    return normalize(updated)


class EmbeddingEncoder(ABC):
    @property
    @abstractmethod
    def space_id(self) -> str: ...

    @abstractmethod
    def encode_text(self, text: str) -> Vector: ...

    def encode_track(self, track: Track) -> Vector:
        return self.encode_text(track.semantic_text)


class HashingTextEncoder(EmbeddingEncoder):
    """Deterministic development encoder, not a replacement for CLAP.

    It uses feature hashing over words, CJK characters and adjacent CJK pairs. This
    makes the full recommendation loop testable on CPU with zero dependencies.
    """

    def __init__(self, dimensions: int = 256) -> None:
        self.dimensions = dimensions

    @property
    def space_id(self) -> str:
        return f"hashing-v1-{self.dimensions}"

    def _tokens(self, text: str) -> Iterable[str]:
        lowered = text.lower()
        words = re.findall(r"[a-z0-9_+-]+", lowered)
        cjk = re.findall(r"[\u3400-\u9fff]", lowered)
        yield from words
        yield from cjk
        yield from ("".join(cjk[index : index + 2]) for index in range(len(cjk) - 1))

    def encode_text(self, text: str) -> Vector:
        vector = [0.0] * self.dimensions
        for token in self._tokens(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        return normalize(vector)


class VectorStore(ABC):
    @abstractmethod
    def upsert(self, tracks: Iterable[Track]) -> None: ...

    @abstractmethod
    def search(self, query: Vector, limit: int) -> list[tuple[Track, float]]: ...


class InMemoryVectorStore(VectorStore):
    def __init__(self) -> None:
        self._tracks: dict[str, Track] = {}

    def upsert(self, tracks: Iterable[Track]) -> None:
        for track in tracks:
            if track.embedding is None:
                raise ValueError(f"track {track.track_id!r} has no embedding")
            self._tracks[track.track_id] = track

    def search(self, query: Vector, limit: int) -> list[tuple[Track, float]]:
        scored = ((track, cosine(query, track.embedding)) for track in self._tracks.values())
        return sorted(scored, key=lambda item: item[1], reverse=True)[:limit]

    def get(self, track_id: str) -> Track | None:
        return self._tracks.get(track_id)

    def all(self) -> list[Track]:
        return list(self._tracks.values())
