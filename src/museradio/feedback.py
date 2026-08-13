from __future__ import annotations

from .domain import FEEDBACK_WEIGHTS, FeedbackEvent, SessionState, Track, UserProfile
from .vector import blend


class FeedbackUpdater:
    def __init__(self, session_rate: float = 0.35, long_term_rate: float = 0.08) -> None:
        self.session_rate = session_rate
        self.long_term_rate = long_term_rate

    def apply(
        self, event: FeedbackEvent, track: Track, user: UserProfile, session: SessionState
    ) -> None:
        if track.embedding is None:
            raise ValueError("feedback track must have an embedding")
        weight = FEEDBACK_WEIGHTS[event.kind]
        session.session_profile = blend(
            session.session_profile, track.embedding, weight, self.session_rate
        )
        user.long_term = blend(user.long_term, track.embedding, weight, self.long_term_rate)
        if track.track_id not in session.played_track_ids:
            session.played_track_ids.append(track.track_id)

