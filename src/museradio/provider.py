from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import fields
from pathlib import Path

from .domain import Track


class MusicProvider(ABC):
    """Playback/catalog port. It deliberately exposes no audio-download method."""

    @abstractmethod
    def search(self, query: str, limit: int = 20) -> list[Track]: ...

    @abstractmethod
    def get_track(self, track_id: str) -> Track | None: ...

    @abstractmethod
    def playable_uri(self, track_id: str) -> str | None: ...


class LocalMusicProvider(MusicProvider):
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

    def search(self, query: str, limit: int = 20) -> list[Track]:
        terms = query.lower().split()
        return [
            track
            for track in self._tracks.values()
            if all(term in track.semantic_text.lower() for term in terms)
        ][:limit]

    def get_track(self, track_id: str) -> Track | None:
        return self._tracks.get(track_id)

    def playable_uri(self, track_id: str) -> str | None:
        track = self.get_track(track_id)
        return track.audio_path if track else None
