from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .domain import FeedbackEvent, MusicIntent, SessionState, UserProfile


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class UserRecord(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    long_term: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class RadioSessionRecord(Base):
    __tablename__ = "radio_sessions"

    session_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("users.user_id", ondelete="CASCADE"), index=True
    )
    intent: Mapped[dict[str, Any]] = mapped_column(JSON)
    query_embedding: Mapped[list[float]] = mapped_column(JSON)
    session_profile: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    played_track_ids: Mapped[list[str]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class FeedbackEventRecord(Base):
    __tablename__ = "feedback_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    session_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("radio_sessions.session_id", ondelete="CASCADE"), index=True
    )
    track_id: Mapped[str] = mapped_column(String(255), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    listened_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SqlAlchemyRadioStateStore:
    """SQLAlchemy-backed state store for SQLite development and PostgreSQL production."""

    def __init__(
        self,
        database_url: str,
        *,
        create_schema: bool = False,
        engine: Engine | None = None,
    ) -> None:
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = engine or create_engine(database_url, connect_args=connect_args)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)
        if create_schema:
            Base.metadata.create_all(self.engine)

    def load_user(self, user_id: str) -> UserProfile | None:
        with self._sessions() as database:
            record = database.get(UserRecord, user_id)
            if record is None:
                return None
            return UserProfile(
                user_id=record.user_id,
                long_term=list(record.long_term) if record.long_term is not None else None,
            )

    def load_session(self, session_id: str) -> SessionState | None:
        with self._sessions() as database:
            record = database.get(RadioSessionRecord, session_id)
            if record is None:
                return None
            return self._to_session_state(record)

    def create_session(self, user: UserProfile, session: SessionState) -> None:
        with self._sessions.begin() as database:
            self._save_user(database, user)
            self._save_session(database, session)

    def feedback_exists(self, event_id: str) -> bool:
        with self._sessions() as database:
            statement = select(FeedbackEventRecord.id).where(
                FeedbackEventRecord.event_id == event_id
            )
            return database.scalar(statement) is not None

    def commit_feedback(
        self,
        event: FeedbackEvent,
        user: UserProfile,
        session: SessionState,
    ) -> bool:
        try:
            with self._sessions.begin() as database:
                existing = database.scalar(
                    select(FeedbackEventRecord.id).where(
                        FeedbackEventRecord.event_id == event.event_id
                    )
                )
                if existing is not None:
                    return False
                self._save_user(database, user)
                self._save_session(database, session)
                database.add(
                    FeedbackEventRecord(
                        event_id=event.event_id,
                        session_id=session.session_id,
                        track_id=event.track_id,
                        kind=event.kind.value,
                        listened_seconds=event.listened_seconds,
                    )
                )
        except IntegrityError:
            if self.feedback_exists(event.event_id):
                return False
            raise
        return True

    def close(self) -> None:
        self.engine.dispose()

    @staticmethod
    def _save_user(database: Session, user: UserProfile) -> None:
        record = database.get(UserRecord, user.user_id)
        if record is None:
            database.add(UserRecord(user_id=user.user_id, long_term=user.long_term))
            return
        record.long_term = user.long_term
        record.updated_at = _utcnow()

    @staticmethod
    def _save_session(database: Session, session: SessionState) -> None:
        record = database.get(RadioSessionRecord, session.session_id)
        if record is None:
            database.add(
                RadioSessionRecord(
                    session_id=session.session_id,
                    user_id=session.user_id,
                    intent=session.intent.to_dict(),
                    query_embedding=session.query_embedding,
                    session_profile=session.session_profile,
                    played_track_ids=session.played_track_ids,
                )
            )
            return
        record.intent = session.intent.to_dict()
        record.query_embedding = session.query_embedding
        record.session_profile = session.session_profile
        record.played_track_ids = session.played_track_ids
        record.updated_at = _utcnow()

    @staticmethod
    def _to_session_state(record: RadioSessionRecord) -> SessionState:
        return SessionState(
            session_id=record.session_id,
            user_id=record.user_id,
            intent=MusicIntent(**dict(record.intent)),
            query_embedding=list(record.query_embedding),
            session_profile=(
                list(record.session_profile) if record.session_profile is not None else None
            ),
            played_track_ids=list(record.played_track_ids),
        )
