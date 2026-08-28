from __future__ import annotations

import json
import os

from fastapi.testclient import TestClient

from museradio.api import app, create_app

client = TestClient(app)


def test_health_and_radio_feedback_contract() -> None:
    assert client.get("/health").json() == {"status": "ok"}
    providers = client.get("/v1/providers").json()
    assert providers["local"]["configured"] is True
    assert providers["netease"]["configured"] is False
    readiness = client.get("/v1/readiness").json()
    assert readiness["ready_for_local_radio"] is True
    assert readiness["ready_for_online_ai_radio"] is False
    assert "netease" in readiness["missing"]
    response = client.post(
        "/v1/radio",
        json={"user_id": "api-user", "query": "安静的钢琴电子音乐，慢慢有精神", "length": 4},
    )
    assert response.status_code == 200
    result = response.json()
    assert len(result["queue"]) == 4
    assert result["plan"]["opening_script"]
    assert result["playback_queue"][0]["kind"] == "speech"

    instruction = client.post(
        f"/v1/sessions/{result['session_id']}/instructions",
        json={"instruction": "多放一些我没听过的新歌", "length": 4},
    )
    assert instruction.status_code == 200
    assert instruction.json()["intent"]["exploration"] > 0.5

    first_id = result["queue"][0]["track"]["track_id"]
    feedback = client.post(
        f"/v1/sessions/{result['session_id']}/feedback",
        json={
            "event_id": "api-feedback-01",
            "track_id": first_id,
            "kind": "like",
            "length": 4,
        },
    )
    assert feedback.status_code == 200
    assert first_id not in [item["track"]["track_id"] for item in feedback.json()["queue"]]

    duplicate = client.post(
        f"/v1/sessions/{result['session_id']}/feedback",
        json={
            "event_id": "api-feedback-01",
            "track_id": first_id,
            "kind": "like",
            "length": 4,
        },
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["queue"] == feedback.json()["queue"]


def test_default_catalog_does_not_depend_on_working_directory(tmp_path) -> None:
    previous = os.getcwd()
    try:
        os.chdir(tmp_path)
        isolated_client = TestClient(create_app())
        response = isolated_client.post(
            "/v1/radio",
            json={"user_id": "cwd-user", "query": "calm piano", "length": 2},
        )
    finally:
        os.chdir(previous)
    assert response.status_code == 200
    assert len(response.json()["queue"]) == 2


def test_audio_endpoint_serves_local_file_with_cors(tmp_path) -> None:
    audio_path = tmp_path / "sample.mp3"
    audio_path.write_bytes(b"ID3-test-audio")
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(
        json.dumps(
            [
                {
                    "track_id": "playable",
                    "title": "Playable",
                    "artist": "MuseRadio",
                    "duration_seconds": 30,
                    "audio_path": "sample.mp3",
                }
            ]
        ),
        encoding="utf-8",
    )
    with TestClient(create_app(catalog_path)) as isolated_client:
        response = isolated_client.get(
            "/v1/tracks/playable/audio",
            headers={"Origin": "http://localhost:3000"},
        )

    assert response.status_code == 200
    assert response.content == b"ID3-test-audio"
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
