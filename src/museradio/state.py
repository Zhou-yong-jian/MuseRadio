from __future__ import annotations

from typing import Protocol

from .domain import FeedbackEvent, SessionState, UserProfile


class RadioStateStore(Protocol):
    """Persistence boundary for user profiles, radio sessions, and feedback events."""

    def load_user(self, user_id: str) -> UserProfile | None: ...

    def load_session(self, session_id: str) -> SessionState | None: ...

    def create_session(self, user: UserProfile, session: SessionState) -> None: ...

    def save_user(self, user: UserProfile) -> None: ...

    def save_session(self, session: SessionState) -> None: ...

    def feedback_exists(self, event_id: str) -> bool: ...

    def commit_feedback(
        self,
        event: FeedbackEvent,
        user: UserProfile,
        session: SessionState,
    ) -> bool:
        """Atomically save a feedback event and the resulting profile updates.

        Returns ``False`` when ``event.event_id`` has already been committed.
        """

        ...

    def close(self) -> None: ...


class InMemoryRadioStateStore:
    def __init__(self) -> None:
        self.users: dict[str, UserProfile] = {}
        self.sessions: dict[str, SessionState] = {}
        self.feedback_events: dict[str, FeedbackEvent] = {}

    def load_user(self, user_id: str) -> UserProfile | None:
        return self.users.get(user_id)

    def load_session(self, session_id: str) -> SessionState | None:
        return self.sessions.get(session_id)

    def create_session(self, user: UserProfile, session: SessionState) -> None:
        self.users[user.user_id] = user
        self.sessions[session.session_id] = session

    def save_user(self, user: UserProfile) -> None:
        self.users[user.user_id] = user

    def save_session(self, session: SessionState) -> None:
        self.sessions[session.session_id] = session

    def feedback_exists(self, event_id: str) -> bool:
        return event_id in self.feedback_events

    def commit_feedback(
        self,
        event: FeedbackEvent,
        user: UserProfile,
        session: SessionState,
    ) -> bool:
        if self.feedback_exists(event.event_id):
            return False
        self.feedback_events[event.event_id] = event
        self.users[user.user_id] = user
        self.sessions[session.session_id] = session
        return True

    def close(self) -> None:
        return None
