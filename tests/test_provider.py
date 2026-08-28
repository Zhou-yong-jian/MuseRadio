from __future__ import annotations

from museradio.domain import MusicIntent, Track
from museradio.provider import (
    CompositeMusicProvider,
    MusicProvider,
    PlaybackKind,
    PlaybackResource,
    ProviderCandidate,
    ProviderUnavailableError,
)


class DynamicProvider(MusicProvider):
    provider_id = "online"

    def __init__(self) -> None:
        self.track = Track(
            track_id="online:42",
            title="Unheard Signal",
            artist="Remote Artist",
            duration_seconds=180,
            provider=self.provider_id,
            embedding=[1.0, 0.0],
            embedding_space="test",
        )

    def candidates(self, intent: MusicIntent, limit: int = 100) -> list[ProviderCandidate]:
        return [ProviderCandidate(self.track, 0.91)][:limit]

    def search(self, query: str, limit: int = 20) -> list[Track]:
        return [self.track] if "signal" in query.lower() else []

    def get_track(self, track_id: str) -> Track | None:
        return self.track if track_id == self.track.track_id else None

    def resolve_playback(self, track_id: str) -> PlaybackResource | None:
        if track_id != self.track.track_id:
            return None
        return PlaybackResource("https://music.example/42", PlaybackKind.REMOTE_URL)


class OfflineProvider(DynamicProvider):
    provider_id = "offline"

    def candidates(self, intent: MusicIntent, limit: int = 100) -> list[ProviderCandidate]:
        raise ProviderUnavailableError("offline")


def test_composite_provider_routes_dynamic_track_and_playback() -> None:
    provider = CompositeMusicProvider([DynamicProvider()])
    intent = MusicIntent(original_query="signal", retrieval_query="signal")

    candidates = provider.candidates(intent)

    assert [item.track.track_id for item in candidates] == ["online:42"]
    assert provider.get_track("online:42") is candidates[0].track
    resource = provider.resolve_playback("online:42")
    assert resource is not None
    assert resource.kind is PlaybackKind.REMOTE_URL


def test_composite_provider_keeps_working_when_one_source_is_offline() -> None:
    provider = CompositeMusicProvider([OfflineProvider(), DynamicProvider()])
    intent = MusicIntent(original_query="signal", retrieval_query="signal")

    candidates = provider.candidates(intent)

    assert [item.track.track_id for item in candidates] == ["online:42"]
