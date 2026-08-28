from __future__ import annotations

from dataclasses import dataclass

from .domain import MusicIntent, RankedTrack, Track, UserProfile, Vector
from .vector import cosine


@dataclass(frozen=True, slots=True)
class RankingWeights:
    semantic: float = 0.52
    profile: float = 0.14
    session: float = 0.14
    structured: float = 0.14
    quality: float = 0.04
    novelty: float = 0.02


class PersonalizedRanker:
    def __init__(self, weights: RankingWeights | None = None) -> None:
        self.weights = weights or RankingWeights()

    def rank(
        self,
        candidates: list[tuple[Track, float]],
        user: UserProfile,
        session_profile: Vector | None,
        intent: MusicIntent | None = None,
    ) -> list[RankedTrack]:
        ranked: list[RankedTrack] = []
        for track, semantic in candidates:
            profile = cosine(user.long_term, track.embedding)
            session = cosine(session_profile, track.embedding)
            structured = self._structured_score(user, track)
            novelty = 0.0 if track.track_id in user.known_track_ids else 1.0
            exploration = intent.exploration if intent is not None else user.exploration_ratio
            score = (
                self.weights.semantic * semantic
                + self.weights.profile * profile
                + self.weights.session * session
                + self.weights.structured * structured
                + self.weights.quality * track.quality
                + self.weights.novelty * novelty * (0.5 + exploration * 2.5)
            )
            ranked.append(
                RankedTrack(
                    track,
                    score,
                    semantic,
                    profile,
                    session,
                    track.quality,
                    structured,
                    novelty,
                )
            )
        return sorted(ranked, key=lambda item: item.score, reverse=True)

    @staticmethod
    def _structured_score(user: UserProfile, track: Track) -> float:
        values = [
            user.artist_affinity.get(track.artist.strip().lower(), 0.0),
            user.provider_affinity.get(track.provider.strip().lower(), 0.0),
        ]
        values.extend(
            user.genre_affinity.get(genre.strip().lower(), 0.0) for genre in track.genres
        )
        active = [value for value in values if value != 0.0]
        return sum(active) / len(active) if active else 0.0


@dataclass(frozen=True, slots=True)
class SequenceWeights:
    relevance: float = 0.52
    transition: float = 0.18
    energy_curve: float = 0.25
    repeat_penalty: float = 0.20
    avoid_penalty: float = 0.25


class SequencePlanner:
    def __init__(self, weights: SequenceWeights | None = None) -> None:
        self.weights = weights or SequenceWeights()

    def plan(
        self, ranked: list[RankedTrack], intent: MusicIntent, length: int
    ) -> list[RankedTrack]:
        if length <= 0:
            return []
        remaining = list(ranked)
        result: list[RankedTrack] = []
        artist_counts: dict[str, int] = {}
        score_scale = max((abs(item.score) for item in ranked), default=1.0) or 1.0

        for position in range(min(length, len(remaining))):
            fraction = position / max(length - 1, 1)
            target_energy = intent.energy_start + fraction * (intent.energy_end - intent.energy_start)
            previous = result[-1].track if result else None

            def sequence_score(
                item: RankedTrack,
                previous_track: Track | None = previous,
                expected_energy: float = target_energy,
            ) -> float:
                track = item.track
                relevance = item.score / score_scale
                transition = (
                    cosine(previous_track.embedding, track.embedding) if previous_track else 0.5
                )
                curve_fit = 1.0 - abs(track.energy - expected_energy)
                repeat = artist_counts.get(track.artist, 0)
                text = track.semantic_text.lower()
                avoided = sum(term in text for term in intent.avoid)
                return (
                    self.weights.relevance * relevance
                    + self.weights.transition * transition
                    + self.weights.energy_curve * curve_fit
                    - self.weights.repeat_penalty * repeat
                    - self.weights.avoid_penalty * avoided
                )

            selected = max(remaining, key=sequence_score)
            remaining.remove(selected)
            result.append(selected)
            artist_counts[selected.track.artist] = artist_counts.get(selected.track.artist, 0) + 1
        return result
