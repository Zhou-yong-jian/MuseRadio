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
        weight = FEEDBACK_WEIGHTS[event.kind]
        if track.embedding is not None:
            session.session_profile = blend(
                session.session_profile, track.embedding, weight, self.session_rate
            )
            user.long_term = blend(user.long_term, track.embedding, weight, self.long_term_rate)
        self._adjust(user.artist_affinity, track.artist, weight, self.long_term_rate)
        for genre in track.genres:
            self._adjust(user.genre_affinity, genre, weight, self.long_term_rate)
        self._adjust(user.provider_affinity, track.provider, weight, self.long_term_rate)
        if track.track_id not in user.known_track_ids:
            user.known_track_ids.append(track.track_id)
        if track.track_id not in session.played_track_ids:
            session.played_track_ids.append(track.track_id)

    @staticmethod
    def _adjust(values: dict[str, float], key: str, weight: float, rate: float) -> None:
        normalized = key.strip().lower()
        if not normalized:
            return
        values[normalized] = max(-1.0, min(1.0, values.get(normalized, 0.0) + weight * rate))

    def import_liked_track(self, track: Track, user: UserProfile) -> None:
        """Warm a profile from a provider library without fabricating feedback."""

        if track.embedding is not None:
            user.long_term = blend(user.long_term, track.embedding, 1.0, self.long_term_rate)
        self._adjust(user.artist_affinity, track.artist, 1.0, self.long_term_rate)
        for genre in track.genres:
            self._adjust(user.genre_affinity, genre, 1.0, self.long_term_rate)
        self._adjust(user.provider_affinity, track.provider, 1.0, self.long_term_rate)
        if track.track_id not in user.known_track_ids:
            user.known_track_ids.append(track.track_id)

