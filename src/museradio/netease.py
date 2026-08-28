from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .domain import MusicIntent, Track
from .provider import (
    MusicProvider,
    PlaybackKind,
    PlaybackResource,
    ProviderCandidate,
    ProviderUnavailableError,
)


class NeteaseGatewayError(ProviderUnavailableError):
    pass


class NeteaseMusicProvider(MusicProvider):
    """Read-only adapter for a user-operated NetEase Cloud Music API gateway.

    MuseRadio does not implement platform request signing or media unlocking. The configured
    gateway is responsible for authentication and must only expose content the account is
    allowed to play.
    """

    provider_id = "netease"

    def __init__(
        self,
        base_url: str,
        *,
        cookie: str | None = None,
        timeout_seconds: float = 10.0,
        playback_level: str = "standard",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.cookie = cookie
        self.timeout_seconds = timeout_seconds
        self.playback_level = playback_level
        self._tracks: dict[str, Track] = {}

    def _get(self, path: str, **params: object) -> dict[str, Any]:
        query = urlencode({key: value for key, value in params.items() if value is not None})
        url = f"{self.base_url}{path}{'?' + query if query else ''}"
        headers = {"Accept": "application/json", "User-Agent": "MuseRadio/0.1"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        try:
            with urlopen(
                Request(url, headers=headers), timeout=self.timeout_seconds
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
            raise NeteaseGatewayError(f"NetEase gateway request failed: {path}") from error
        if not isinstance(payload, dict):
            raise NeteaseGatewayError(f"NetEase gateway returned invalid JSON: {path}")
        code = payload.get("code")
        if code not in (None, 200):
            raise NeteaseGatewayError(
                f"NetEase gateway rejected {path}: code={code}, message={payload.get('message')}"
            )
        return payload

    @classmethod
    def _track_from_song(cls, song: dict[str, Any]) -> Track:
        song_id = str(song.get("id", "")).strip()
        if not song_id:
            raise ValueError("NetEase song has no id")
        artists = song.get("ar") or song.get("artists") or []
        artist = " / ".join(
            str(item.get("name", "")).strip()
            for item in artists
            if isinstance(item, dict) and item.get("name")
        )
        album = song.get("al") or song.get("album") or {}
        duration_ms = song.get("dt") or song.get("duration") or 0
        track = Track(
            track_id=f"netease:{song_id}",
            title=str(song.get("name") or "Unknown track"),
            artist=artist or "Unknown artist",
            duration_seconds=max(0, round(float(duration_ms) / 1000)),
            provider=cls.provider_id,
            album=str(album.get("name")) if isinstance(album, dict) and album.get("name") else None,
            artwork_url=(
                str(album.get("picUrl"))
                if isinstance(album, dict) and album.get("picUrl")
                else None
            ),
            quality=0.5,
        )
        return track

    def _remember_songs(self, songs: object) -> list[Track]:
        if not isinstance(songs, list):
            return []
        tracks: list[Track] = []
        for item in songs:
            if not isinstance(item, dict):
                continue
            try:
                track = self._track_from_song(item)
            except ValueError:
                continue
            self._tracks[track.track_id] = track
            tracks.append(track)
        return tracks

    def search(self, query: str, limit: int = 20) -> list[Track]:
        payload = self._get("/cloudsearch", keywords=query, type=1, limit=limit)
        result = payload.get("result") or {}
        return self._remember_songs(result.get("songs") if isinstance(result, dict) else [])

    def candidates(self, intent: MusicIntent, limit: int = 100) -> list[ProviderCandidate]:
        tracks: list[tuple[Track, float]] = []
        if self.cookie:
            try:
                personal = self._get("/personal_fm")
                for index, track in enumerate(self._remember_songs(personal.get("data"))):
                    tracks.append((track, max(0.65, 0.98 - index * 0.015)))
            except NeteaseGatewayError:
                pass
            try:
                recommended = self._get("/recommend/songs")
                data = recommended.get("data") or {}
                daily_songs = data.get("dailySongs") if isinstance(data, dict) else []
                for index, track in enumerate(self._remember_songs(daily_songs)):
                    tracks.append((track, max(0.62, 0.93 - index * 0.008)))
            except NeteaseGatewayError:
                pass
        try:
            new_music = self._get("/personalized/newsong", limit=min(limit, 100))
            rows = new_music.get("result")
            songs = [
                row.get("song", row)
                for row in rows
                if isinstance(row, dict)
            ] if isinstance(rows, list) else []
            for index, track in enumerate(self._remember_songs(songs)):
                tracks.append((track, max(0.45, 0.72 - index * 0.004)))
        except NeteaseGatewayError:
            pass
        query = intent.retrieval_query or intent.original_query
        try:
            for index, track in enumerate(self.search(query, limit)):
                tracks.append((track, max(0.35, 0.82 - index * 0.006)))
        except NeteaseGatewayError:
            if not tracks:
                raise
        merged: dict[str, ProviderCandidate] = {}
        for track, score in tracks:
            current = merged.get(track.track_id)
            if current is None or score > current.relevance:
                merged[track.track_id] = ProviderCandidate(track, score)
        return sorted(merged.values(), key=lambda item: item.relevance, reverse=True)[:limit]

    def get_track(self, track_id: str) -> Track | None:
        cached = self._tracks.get(track_id)
        if cached is not None:
            return cached
        _, separator, song_id = track_id.partition(":")
        if not separator or not song_id:
            return None
        payload = self._get("/song/detail", ids=song_id)
        tracks = self._remember_songs(payload.get("songs"))
        return tracks[0] if tracks else None

    def resolve_playback(self, track_id: str) -> PlaybackResource | None:
        _, separator, song_id = track_id.partition(":")
        if not separator or not song_id:
            return None
        payload = self._get("/song/url/v1", id=song_id, level=self.playback_level)
        rows = payload.get("data")
        row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
        if not row or not row.get("url"):
            return None
        valid_ms = row.get("time")
        expires_at = (
            datetime.now(UTC) + timedelta(milliseconds=float(valid_ms))
            if isinstance(valid_ms, (int, float)) and valid_ms > 0
            else None
        )
        return PlaybackResource(str(row["url"]), PlaybackKind.REMOTE_URL, expires_at)

    def account_user_id(self) -> str:
        payload = self._get("/login/status")
        data = payload.get("data") or payload
        profile = data.get("profile") if isinstance(data, dict) else None
        if not isinstance(profile, dict) or not profile.get("userId"):
            raise NeteaseGatewayError("NetEase account is not logged in")
        return str(profile["userId"])

    def liked_tracks(self, limit: int = 1000) -> list[Track]:
        user_id = self.account_user_id()
        payload = self._get("/likelist", uid=user_id)
        ids = payload.get("ids")
        if not isinstance(ids, list):
            return []
        selected = [str(value) for value in ids[:limit]]
        tracks: list[Track] = []
        for start in range(0, len(selected), 200):
            details = self._get("/song/detail", ids=",".join(selected[start : start + 200]))
            tracks.extend(self._remember_songs(details.get("songs")))
        return tracks

    def recent_tracks(self, limit: int = 1000) -> list[Track]:
        """Return the provider-visible play history used only as a familiarity signal."""

        user_id = self.account_user_id()
        payload = self._get("/user/record", uid=user_id, type=0)
        rows = payload.get("allData") or payload.get("weekData") or []
        songs = [
            row.get("song")
            for row in rows[:limit]
            if isinstance(row, dict) and isinstance(row.get("song"), dict)
        ] if isinstance(rows, list) else []
        return self._remember_songs(songs)
