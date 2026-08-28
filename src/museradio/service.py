from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from .context import SystemContextProvider
from .domain import FeedbackEvent, RankedTrack, SessionState, Track, UserProfile
from .feedback import FeedbackUpdater
from .intent import IntentParser, RuleBasedIntentParser
from .program import ProgramPlanner, RadioPlan, RuleBasedProgramPlanner
from .provider import MusicProvider
from .queue import PlaybackQueueItem, ProgramQueueBuilder, QueueItemKind
from .recommendation import PersonalizedRanker, SequencePlanner
from .state import InMemoryRadioStateStore, RadioStateStore
from .vector import EmbeddingEncoder, HashingTextEncoder, InMemoryVectorStore, VectorStore


@dataclass(slots=True)
class RadioResult:
    session: SessionState
    queue: list[RankedTrack]
    playback_queue: list[PlaybackQueueItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "session_id": self.session.session_id,
            "intent": self.session.intent.to_dict(),
            "context": self.session.context_snapshot,
            "plan": self.session.radio_plan,
            "queue": [item.to_dict() for item in self.queue],
            "playback_queue": [item.to_dict() for item in self.playback_queue],
        }


class MuseRadioService:
    def __init__(
        self,
        provider: MusicProvider,
        encoder: EmbeddingEncoder | None = None,
        intent_parser: IntentParser | None = None,
        vector_store: VectorStore | None = None,
        state_store: RadioStateStore | None = None,
        context_provider: SystemContextProvider | None = None,
        program_planner: ProgramPlanner | None = None,
        queue_builder: ProgramQueueBuilder | None = None,
    ) -> None:
        self.provider = provider
        self.encoder = encoder or HashingTextEncoder()
        self.intent_parser = intent_parser or RuleBasedIntentParser()
        self.store = vector_store or InMemoryVectorStore()
        self.ranker = PersonalizedRanker()
        self.planner = SequencePlanner()
        self.feedback_updater = FeedbackUpdater()
        self.state_store = state_store or InMemoryRadioStateStore()
        self.context_provider = context_provider or SystemContextProvider()
        self.program_planner = program_planner or RuleBasedProgramPlanner()
        self.queue_builder = queue_builder
        # Backwards-compatible inspection hooks for the default in-memory store.
        self.users = getattr(self.state_store, "users", {})
        self.sessions = getattr(self.state_store, "sessions", {})
        self._index()

    def _index(self) -> None:
        tracks = list(self.provider.indexable_tracks())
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
        context = self.context_provider.capture()
        plan = self.program_planner.plan(query, intent, user, context)
        session = SessionState(
            session_id=uuid4().hex,
            user_id=user_id,
            intent=intent,
            query_embedding=query_embedding,
            context_snapshot=context.to_dict(),
            radio_plan=plan.to_dict(),
        )
        self.state_store.create_session(user, session)
        queue = self._recommend(user, session, length, candidate_limit)
        playback_queue = self._build_program_queue(plan, queue)
        session.playback_queue = [item.to_dict() for item in playback_queue]
        self.state_store.save_session(session)
        return RadioResult(session, queue, playback_queue)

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
        merged: dict[str, tuple[Track, float]] = {
            track.track_id: (track, score)
            for track, score in self.store.search(session.query_embedding, candidate_limit)
        }
        for candidate in self.provider.candidates(session.intent, candidate_limit):
            existing = merged.get(candidate.track.track_id)
            if existing is None or candidate.relevance > existing[1]:
                merged[candidate.track.track_id] = (candidate.track, candidate.relevance)
        candidates = list(merged.values())
        played = set(session.played_track_ids)
        candidates = [(track, score) for track, score in candidates if track.track_id not in played]
        ranked = self.ranker.rank(candidates, user, session.session_profile, session.intent)
        return self.planner.plan(ranked, session.intent, length)

    def import_liked_tracks(self, user_id: str, tracks: list[Track]) -> UserProfile:
        return self.import_provider_profile(user_id, tracks, [])

    def import_provider_profile(
        self,
        user_id: str,
        liked_tracks: list[Track],
        known_tracks: list[Track],
    ) -> UserProfile:
        user = self.state_store.load_user(user_id) or UserProfile(user_id=user_id)
        for track in liked_tracks:
            self.feedback_updater.import_liked_track(track, user)
        known_ids = set(user.known_track_ids)
        known_ids.update(track.track_id for track in known_tracks)
        user.known_track_ids = sorted(known_ids)
        self.state_store.save_user(user)
        return user

    def update_instruction(self, session_id: str, instruction: str, length: int = 8) -> RadioResult:
        session = self.state_store.load_session(session_id)
        if session is None:
            raise KeyError(f"unknown session: {session_id}")
        user = self.state_store.load_user(session.user_id)
        if user is None:
            raise KeyError(f"unknown user: {session.user_id}")
        combined_query = f"{session.intent.original_query}；实时调整：{instruction.strip()}"
        intent = self.intent_parser.parse(combined_query)
        context = self.context_provider.capture()
        plan = self.program_planner.plan(combined_query, intent, user, context)
        session.intent = intent
        session.query_embedding = self.encoder.encode_text(intent.retrieval_query)
        session.context_snapshot = context.to_dict()
        session.radio_plan = plan.to_dict()
        queue = self._recommend(user, session, length, 100)
        playback_queue = self._build_program_queue(plan, queue)
        session.playback_queue = [item.to_dict() for item in playback_queue]
        self.state_store.save_session(session)
        return RadioResult(session, queue, playback_queue)

    def _build_program_queue(
        self, plan: RadioPlan, tracks: list[RankedTrack]
    ) -> list[PlaybackQueueItem]:
        if self.queue_builder is not None:
            return self.queue_builder.build(plan, tracks)
        return [
            PlaybackQueueItem(uuid4().hex, QueueItemKind.TRACK, track=track)
            for track in tracks
        ]
