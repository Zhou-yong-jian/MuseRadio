from __future__ import annotations

import os

from fastapi.testclient import TestClient

from museradio.api import app, create_app

client = TestClient(app)


def test_health_and_radio_feedback_contract() -> None:
    assert client.get("/health").json() == {"status": "ok"}
    response = client.post(
        "/v1/radio",
        json={"user_id": "api-user", "query": "安静的钢琴电子音乐，慢慢有精神", "length": 4},
    )
    assert response.status_code == 200
    result = response.json()
    assert len(result["queue"]) == 4

    first_id = result["queue"][0]["track"]["track_id"]
    feedback = client.post(
        f"/v1/sessions/{result['session_id']}/feedback",
        json={"track_id": first_id, "kind": "like", "length": 4},
    )
    assert feedback.status_code == 200
    assert first_id not in [item["track"]["track_id"] for item in feedback.json()["queue"]]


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
