from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

from museradio.domain import FeedbackEvent, FeedbackKind
from museradio.persistence import SqlAlchemyRadioStateStore
from museradio.provider import LocalMusicProvider
from museradio.service import MuseRadioService

ROOT = Path(__file__).parents[1]


def _migrated_database(tmp_path: Path) -> str:
    database_path = tmp_path / "museradio.sqlite3"
    database_url = f"sqlite+pysqlite:///{database_path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")
    return database_url


def _service(database_url: str) -> MuseRadioService:
    provider = LocalMusicProvider.from_json(ROOT / "data/sample_catalog.json")
    return MuseRadioService(provider, state_store=SqlAlchemyRadioStateStore(database_url))


def test_session_and_profiles_survive_restart_and_feedback_is_idempotent(tmp_path) -> None:
    database_url = _migrated_database(tmp_path)
    first_service = _service(database_url)
    initial = first_service.create_radio("persistent-user", "calm piano", length=4)
    first_track_id = initial.queue[0].track.track_id
    first_event = FeedbackEvent(
        first_track_id,
        FeedbackKind.LIKE,
        listened_seconds=120,
        event_id="persistent-feedback-01",
    )
    after_first_feedback = first_service.submit_feedback(
        initial.session.session_id, first_event, length=4
    )
    first_service.close()

    second_service = _service(database_url)
    restored_session = second_service.state_store.load_session(initial.session.session_id)
    restored_user = second_service.state_store.load_user("persistent-user")
    assert restored_session is not None
    assert restored_user is not None
    assert restored_user.long_term is not None
    assert restored_session.session_profile is not None
    assert restored_session.played_track_ids == [first_track_id]

    second_track_id = after_first_feedback.queue[0].track.track_id
    second_event = FeedbackEvent(
        second_track_id,
        FeedbackKind.SKIP,
        listened_seconds=5,
        event_id="persistent-feedback-02",
    )
    second_service.submit_feedback(initial.session.session_id, second_event, length=4)
    profile_after_second_feedback = second_service.state_store.load_user("persistent-user")
    assert profile_after_second_feedback is not None
    assert second_service.state_store.feedback_exists(second_event.event_id)

    second_service.submit_feedback(initial.session.session_id, second_event, length=4)
    profile_after_duplicate = second_service.state_store.load_user("persistent-user")
    restored_after_duplicate = second_service.state_store.load_session(initial.session.session_id)
    assert profile_after_duplicate == profile_after_second_feedback
    assert restored_after_duplicate is not None
    assert restored_after_duplicate.played_track_ids == [first_track_id, second_track_id]
    second_service.close()
