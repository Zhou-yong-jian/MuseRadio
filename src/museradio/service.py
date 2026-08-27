from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from .domain import FeedbackEvent, RankedTrack, SessionState, UserProfile
from .feedback import FeedbackUpdater
from .intent import IntentParser, RuleBasedIntentParser
from .provider import LocalMusicProvider
from .recommendation import PersonalizedRanker, SequencePlanner
from .state import InMemoryRadioStateStore, RadioStateStore
from .vector import EmbeddingEncoder, HashingTextEncoder, InMemoryVectorStore, VectorStore


@dataclass(slots=True)
class RadioResult:
    session: SessionState
    queue: list[RankedTrack]

    def to_dict(self) -> dict[str, object]:
        return {
            "session_id": self.session.session_id,
            "intent": self.session.intent.to_dict(),
            "queue": [item.to_dict() for item in self.queue],
        }


class MuseRadioService:
    def __init__(
        self,
        provider: LocalMusicProvider,
        encoder: EmbeddingEncoder | None = None,
        intent_parser: IntentParser | None = None,
        vector_store: VectorStore | None = None,
        state_store: RadioStateStore | None = None,
    ) -> None:
        self.provider = provider
        self.encoder = encoder or HashingTextEncoder()
        self.intent_parser = intent_parser or RuleBasedIntentParser()
        self.store = vector_store or InMemoryVectorStore()
        self.ranker = PersonalizedRanker()
        self.planner = SequencePlanner()
        self.feedback_updater = FeedbackUpdater()
        self.state_store = state_store or InMemoryRadioStateStore()
        # Backwards-compatible inspection hooks for the default in-memory store.
        self.users = getattr(self.state_store, "users", {})
        self.sessions = getattr(self.state_store, "sessions", {})
        self._index()

    def _index(self) -> None:
        tracks = self.provider.all_tracks()
        for track in tracks:
            if track.embedding is None or track.embedding_space != self.encoder.space_id:
                track.embedding = self.encoder.encode_track(track)
                track.embedding_space = self.encoder.space_id
        self.store.upsert(tracks)

    def create_radio(
        self, user_id: str, query: str, length: int = 8, candidate_limit: int = 100
    ) -> RadioResult:
        intent = self.intent_parser.parse(query)
        query_embedding = self.encoder.encode_text(intent.retrieval_query)
        user = self.state_store.load_user(user_id) or UserProfile(user_id=user_id)
        session = SessionState(
            session_id=uuid4().hex,
            user_id=user_id,
            intent=intent,
            query_embedding=query_embedding,
        )
        self.state_store.create_session(user, session)
        queue = self._recommend(user, session, length, candidate_limit)
        return RadioResult(session, queue)

    def submit_feedback(
        self, session_id: str, event: FeedbackEvent, length: int = 8
    ) -> RadioResult:
        session = self.state_store.load_session(session_id)
        if session is None:
            raise KeyError(f"unknown session: {session_id}")
        user = self.state_store.load_user(session.user_id)
        if user is None:
            raise KeyError(f"unknown user: {session.user_id}")
        if self.state_store.feedback_exists(event.event_id):
            return RadioResult(session, self._recommend(user, session, length, 100))
        track = self.provider.get_track(event.track_id)
        if track is None:
            raise KeyError(f"unknown track: {event.track_id}")
        self.feedback_updater.apply(event, track, user, session)
        if not self.state_store.commit_feedback(event, user, session):
            session = self.state_store.load_session(session_id) or session
            user = self.state_store.load_user(session.user_id) or user
        return RadioResult(session, self._recommend(user, session, length, 100))

    def close(self) -> None:
        close_vector_store = getattr(self.store, "close", None)
        if close_vector_store is not None:
            close_vector_store()
        self.state_store.close()

    def _recommend(
        self, user: UserProfile, session: SessionState, length: int, candidate_limit: int
    ) -> list[RankedTrack]:
        candidates = self.store.search(session.query_embedding, candidate_limit)
        played = set(session.played_track_ids)
        candidates = [(track, score) for track, score in candidates if track.track_id not in played]
        ranked = self.ranker.rank(candidates, user, session.session_profile)
        return self.planner.plan(ranked, session.intent, length)
