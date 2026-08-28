from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any
from uuid import uuid4

Vector = list[float]


@dataclass(slots=True)
class Track:
    track_id: str
    title: str
    artist: str
    duration_seconds: int
    genres: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    instruments: list[str] = field(default_factory=list)
    energy: float = 0.5
    tempo: float | None = None
    quality: float = 0.5
    audio_path: str | None = None
    provider: str = "local"
    album: str | None = None
    artwork_url: str | None = None
    license: str | None = None
    embedding: Vector | None = field(default=None, repr=False)
    embedding_space: str | None = field(default=None, repr=False)

    @property
    def semantic_text(self) -> str:
        parts = [self.title, *self.genres, *self.tags, *self.instruments]
        return " ".join(part for part in parts if part)

    def public_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value.pop("embedding", None)
        value.pop("embedding_space", None)
        return value


@dataclass(slots=True)
class MusicIntent:
    original_query: str
    moods: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    instruments: list[str] = field(default_factory=list)
    energy_start: float = 0.4
    energy_end: float = 0.6
    tempo_min: int | None = None
    tempo_max: int | None = None
    scene: str | None = None
    avoid: list[str] = field(default_factory=list)
    exploration: float = 0.2
    retrieval_query: str = ""

    def __post_init__(self) -> None:
        self.energy_start = min(1.0, max(0.0, self.energy_start))
        self.energy_end = min(1.0, max(0.0, self.energy_end))
        self.exploration = min(1.0, max(0.0, self.exploration))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class FeedbackKind(str, Enum):
    LIKE = "like"
    SKIP = "skip"
    COMPLETE = "complete"
    LISTEN = "listen"


FEEDBACK_WEIGHTS: dict[FeedbackKind, float] = {
    FeedbackKind.LIKE: 2.0,
    FeedbackKind.COMPLETE: 1.0,
    FeedbackKind.LISTEN: 0.3,
    FeedbackKind.SKIP: -1.0,
}


@dataclass(slots=True)
class FeedbackEvent:
    track_id: str
    kind: FeedbackKind
    listened_seconds: float | None = None
    event_id: str = field(default_factory=lambda: uuid4().hex)


@dataclass(slots=True)
class UserProfile:
    user_id: str
    long_term: Vector | None = None
    artist_affinity: dict[str, float] = field(default_factory=dict)
    genre_affinity: dict[str, float] = field(default_factory=dict)
    provider_affinity: dict[str, float] = field(default_factory=dict)
    known_track_ids: list[str] = field(default_factory=list)
    exploration_ratio: float = 0.2


@dataclass(slots=True)
class SessionState:
    session_id: str
    user_id: str
    intent: MusicIntent
    query_embedding: Vector
    session_profile: Vector | None = None
    played_track_ids: list[str] = field(default_factory=list)
    context_snapshot: dict[str, Any] | None = None
    radio_plan: dict[str, Any] | None = None
    playback_queue: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class RankedTrack:
    track: Track
    score: float
    semantic_score: float
    profile_score: float
    session_score: float
    quality_score: float
    structured_score: float = 0.0
    novelty_score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "track": self.track.public_dict(),
            "score": round(self.score, 6),
            "score_components": {
                "semantic": round(self.semantic_score, 6),
                "profile": round(self.profile_score, 6),
                "session": round(self.session_score, 6),
                "quality": round(self.quality_score, 6),
                "structured": round(self.structured_score, 6),
                "novelty": round(self.novelty_score, 6),
            },
        }
