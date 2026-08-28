from __future__ import annotations

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any
from urllib.parse import urlparse

from fastapi.testclient import TestClient

from museradio.api import create_app
from museradio.state import InMemoryRadioStateStore


def _song(song_id: int, name: str) -> dict[str, Any]:
    return {
        "id": song_id,
        "name": name,
        "ar": [{"name": "Integration Artist"}],
        "al": {"name": "Integration Album", "picUrl": "https://image.test/cover.jpg"},
        "dt": 180000,
    }


class IntegrationHandler(BaseHTTPRequestHandler):
    def _json(self, value: dict[str, Any]) -> None:
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/login/status":
            self._json({"code": 200, "data": {"profile": {"userId": 42}}})
        elif path == "/personal_fm":
            self._json({"code": 200, "data": [_song(1, "Online Discovery")]})
        elif path == "/recommend/songs":
            self._json({"code": 200, "data": {"dailySongs": [_song(2, "Daily Mix")]}})
        elif path == "/personalized/newsong":
            self._json({"code": 200, "result": [{"song": _song(3, "New Release")}]})
        elif path == "/cloudsearch":
            self._json({"code": 200, "result": {"songs": [_song(4, "Search Match")]}})
        elif path == "/likelist":
            self._json({"code": 200, "ids": [1]})
        elif path == "/song/detail":
            self._json({"code": 200, "songs": [_song(1, "Online Discovery")]})
        elif path == "/user/record":
            self._json({"code": 200, "allData": [{"song": _song(9, "Previously Heard")}]})
        elif path == "/song/url/v1":
            host, port = self.server.server_address
            self._json(
                {
                    "code": 200,
                    "data": [{"url": f"http://{host}:{port}/audio.mp3", "time": 60000}],
                }
            )
        elif path == "/audio.mp3":
            payload = b"ID3-online-audio"
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length:
            self.rfile.read(content_length)
        if path == "/v1/messages":
            plan = {
                "opening_script": "欢迎来到联调电台。",
                "segments": [
                    {
                        "title": "在线发现",
                        "duration_minutes": 20,
                        "music_prompt": "calm discovery",
                        "energy_start": 0.2,
                        "energy_end": 0.5,
                        "dj_script": None,
                    }
                ],
            }
            self._json(
                {
                    "content": [
                        {"type": "text", "text": json.dumps(plan, ensure_ascii=False)}
                    ]
                }
            )
        elif path == "/tts":
            payload = b"ID3-speech-audio"
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        return None


@contextmanager
def integration_gateway():
    server = ThreadingHTTPServer(("127.0.0.1", 0), IntegrationHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_online_ai_radio_contract(monkeypatch, tmp_path) -> None:
    with integration_gateway() as gateway:
        monkeypatch.setenv("MUSERADIO_NETEASE_BASE_URL", gateway)
        monkeypatch.setenv("MUSERADIO_NETEASE_COOKIE", "MUSIC_U=integration")
        monkeypatch.setenv("MUSERADIO_ANTHROPIC_API_KEY", "integration-key")
        monkeypatch.setenv("MUSERADIO_ANTHROPIC_MODEL", "integration-model")
        monkeypatch.setenv("MUSERADIO_ANTHROPIC_BASE_URL", gateway)
        monkeypatch.setenv("MUSERADIO_TTS_ENDPOINT", f"{gateway}/tts")
        monkeypatch.setenv("MUSERADIO_TTS_VOICE_ID", "authorized-test-voice")
        monkeypatch.setenv("MUSERADIO_TTS_CACHE_DIR", str(tmp_path / "tts"))
        monkeypatch.setenv("MUSERADIO_ENCODER", "hashing")
        monkeypatch.setenv("MUSERADIO_VECTOR_STORE", "memory")

        with TestClient(
            create_app(state_store=InMemoryRadioStateStore())
        ) as client:
            readiness = client.get("/v1/readiness").json()
            imported = client.post(
                "/v1/users/integration-user/providers/netease/import",
                json={"limit": 100, "history_limit": 100},
            ).json()
            radio = client.post(
                "/v1/radio",
                json={
                    "user_id": "integration-user",
                    "query": "播放一些我没听过的安静音乐",
                    "length": 4,
                },
            ).json()

            speech_uri = radio["playback_queue"][0]["speech"]["uri"]
            speech = client.get(speech_uri)
            online_track = next(
                item["track"]
                for item in radio["queue"]
                if item["track"]["provider"] == "netease"
            )
            playback = client.get(
                f"/v1/tracks/{online_track['track_id']}/audio",
                follow_redirects=False,
            )

    assert readiness["checks"]["netease"] is True
    assert readiness["checks"]["ai_planner"] is True
    assert readiness["checks"]["custom_voice"] is True
    assert imported["liked_tracks"] == 1
    assert imported["history_tracks"] == 1
    assert radio["plan"]["planner"] == "anthropic"
    assert speech.content == b"ID3-speech-audio"
    assert playback.status_code == 307
    assert playback.headers["location"].endswith("/audio.mp3")
