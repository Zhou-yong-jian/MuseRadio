from __future__ import annotations

from typing import Any

from museradio.domain import MusicIntent
from museradio.netease import NeteaseMusicProvider
from museradio.provider import PlaybackKind


def _song(song_id: int, name: str) -> dict[str, Any]:
    return {
        "id": song_id,
        "name": name,
        "ar": [{"name": "Test Artist"}],
        "al": {"name": "Test Album", "picUrl": "https://image.test/cover.jpg"},
        "dt": 180000,
    }


class StubNeteaseProvider(NeteaseMusicProvider):
    def __init__(self) -> None:
        super().__init__("http://gateway.test", cookie="MUSIC_U=test")
        self.responses: dict[str, dict[str, Any]] = {
            "/personal_fm": {"code": 200, "data": [_song(1, "Discovery")]},
            "/recommend/songs": {
                "code": 200,
                "data": {"dailySongs": [_song(3, "Daily Recommendation")]},
            },
            "/personalized/newsong": {
                "code": 200,
                "result": [{"song": _song(4, "New Release")}],
            },
            "/cloudsearch": {
                "code": 200,
                "result": {"songs": [_song(2, "Search Result")]},
            },
            "/song/url/v1": {
                "code": 200,
                "data": [{"id": 1, "url": "https://audio.test/1.mp3", "time": 60000}],
            },
            "/login/status": {"code": 200, "data": {"profile": {"userId": 99}}},
            "/likelist": {"code": 200, "ids": [1, 2]},
            "/user/record": {
                "code": 200,
                "allData": [{"song": _song(5, "Previously Heard")}],
            },
            "/song/detail": {
                "code": 200,
                "songs": [_song(1, "Discovery"), _song(2, "Search Result")],
            },
        }

    def _get(self, path: str, **params: object) -> dict[str, Any]:
        return self.responses[path]


def test_netease_candidates_playback_and_library_import() -> None:
    provider = StubNeteaseProvider()
    intent = MusicIntent(original_query="new music", retrieval_query="new music", exploration=0.8)

    candidates = provider.candidates(intent)
    playback = provider.resolve_playback("netease:1")
    liked = provider.liked_tracks()
    recent = provider.recent_tracks()

    assert [item.track.track_id for item in candidates] == [
        "netease:1",
        "netease:3",
        "netease:2",
        "netease:4",
    ]
    assert candidates[0].track.album == "Test Album"
    assert playback is not None and playback.kind is PlaybackKind.REMOTE_URL
    assert [track.track_id for track in liked] == ["netease:1", "netease:2"]
    assert [track.track_id for track in recent] == ["netease:5"]
