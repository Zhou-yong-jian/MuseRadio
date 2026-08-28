from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import datetime
from enum import Enum
from pathlib import Path

from .domain import MusicIntent, Track


class ProviderUnavailableError(RuntimeError):
    pass


class PlaybackKind(str, Enum):
    LOCAL_FILE = "local_file"
    REMOTE_URL = "remote_url"


@dataclass(frozen=True, slots=True)
class PlaybackResource:
    """A just-in-time playback target returned by a music provider.

    Online providers should resolve expiring URLs immediately before playback instead of
    persisting them on ``Track``.
    """

    uri: str
    kind: PlaybackKind
    expires_at: datetime | None = None
    headers: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class ProviderCandidate:
    """A provider-recalled candidate and its provider-local relevance score."""

    track: Track
    relevance: float


class MusicProvider(ABC):
    """Catalog and playback port shared by local and online music sources.

    The port deliberately exposes no audio-download method. Large online catalogs return
    dynamic candidates and just-in-time playback resources; only legal, locally analyzable
    catalogs need to expose tracks for vector indexing.
    """

    provider_id = "unknown"

    def indexable_tracks(self) -> Iterable[Track]:
        return ()

    def candidates(self, intent: MusicIntent, limit: int = 100) -> list[ProviderCandidate]:
        return []

    @abstractmethod
    def search(self, query: str, limit: int = 20) -> list[Track]: ...

    @abstractmethod
    def get_track(self, track_id: str) -> Track | None: ...

    @abstractmethod
    def resolve_playback(self, track_id: str) -> PlaybackResource | None: ...

    def playable_uri(self, track_id: str) -> str | None:
        """Compatibility helper for callers that only need the resolved URI."""

        resource = self.resolve_playback(track_id)
        return resource.uri if resource else None


class LocalMusicProvider(MusicProvider):
    provider_id = "local"

    def __init__(self, tracks: list[Track]) -> None:
        self._tracks = {track.track_id: track for track in tracks}

    @classmethod
    def from_json(cls, path: str | Path) -> LocalMusicProvider:
        path = Path(path).resolve()
        allowed = {field.name for field in fields(Track)}
        rows = json.loads(path.read_text(encoding="utf-8"))
        tracks: list[Track] = []
        for row in rows:
            values = {key: value for key, value in row.items() if key in allowed}
            audio_path = values.get("audio_path")
            if audio_path and not Path(audio_path).is_absolute():
                values["audio_path"] = str((path.parent / audio_path).resolve())
            tracks.append(Track(**values))
        return cls(tracks)

    def all_tracks(self) -> list[Track]:
        return list(self._tracks.values())

    def indexable_tracks(self) -> Iterable[Track]:
        return self._tracks.values()

    def search(self, query: str, limit: int = 20) -> list[Track]:
        terms = query.lower().split()
        return [
            track
            for track in self._tracks.values()
            if all(term in track.semantic_text.lower() for term in terms)
        ][:limit]

    def get_track(self, track_id: str) -> Track | None:
        return self._tracks.get(track_id)

    def resolve_playback(self, track_id: str) -> PlaybackResource | None:
        track = self.get_track(track_id)
        if track is None or not track.audio_path:
            return None
        return PlaybackResource(track.audio_path, PlaybackKind.LOCAL_FILE)


class CompositeMusicProvider(MusicProvider):
    """Combines providers while preserving provider-owned lookup and playback."""

    provider_id = "composite"

    def __init__(self, providers: Iterable[MusicProvider]) -> None:
        self.providers = list(providers)
        if not self.providers:
            raise ValueError("CompositeMusicProvider requires at least one provider")
        self._tracks: dict[str, Track] = {}

    def get_provider(self, provider_id: str) -> MusicProvider | None:
        return next(
            (provider for provider in self.providers if provider.provider_id == provider_id), None
        )

    def indexable_tracks(self) -> Iterable[Track]:
        for provider in self.providers:
            for track in provider.indexable_tracks():
                self._tracks[track.track_id] = track
                yield track

    def candidates(self, intent: MusicIntent, limit: int = 100) -> list[ProviderCandidate]:
        merged: dict[str, ProviderCandidate] = {}
        per_provider = max(limit, 1)
        for provider in self.providers:
            try:
                candidates = provider.candidates(intent, per_provider)
            except ProviderUnavailableError:
                continue
            for candidate in candidates:
                self._tracks[candidate.track.track_id] = candidate.track
                existing = merged.get(candidate.track.track_id)
                if existing is None or candidate.relevance > existing.relevance:
                    merged[candidate.track.track_id] = candidate
        return sorted(merged.values(), key=lambda item: item.relevance, reverse=True)[:limit]

    def search(self, query: str, limit: int = 20) -> list[Track]:
        results: list[Track] = []
        seen: set[str] = set()
        for provider in self.providers:
            for track in provider.search(query, limit):
                self._tracks[track.track_id] = track
                if track.track_id not in seen:
                    results.append(track)
                    seen.add(track.track_id)
                if len(results) >= limit:
                    return results
        return results

    def _provider_for(self, track_id: str) -> MusicProvider | None:
        cached = self._tracks.get(track_id)
        if cached is not None:
            return next(
                (provider for provider in self.providers if provider.provider_id == cached.provider),
                None,
            )
        prefix = track_id.partition(":")[0]
        return next(
            (provider for provider in self.providers if provider.provider_id == prefix), None
        )

    def get_track(self, track_id: str) -> Track | None:
        cached = self._tracks.get(track_id)
        if cached is not None:
            return cached
        owner = self._provider_for(track_id)
        if owner is not None:
            track = owner.get_track(track_id)
            if track is not None:
                self._tracks[track_id] = track
            return track
        for provider in self.providers:
            track = provider.get_track(track_id)
            if track is not None:
                self._tracks[track_id] = track
                return track
        return None

    def resolve_playback(self, track_id: str) -> PlaybackResource | None:
        owner = self._provider_for(track_id)
        if owner is not None:
            return owner.resolve_playback(track_id)
        for provider in self.providers:
            resource = provider.resolve_playback(track_id)
            if resource is not None:
                return resource
        return None
