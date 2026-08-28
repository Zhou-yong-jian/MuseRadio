from __future__ import annotations

import unittest
from pathlib import Path

from museradio.domain import FeedbackEvent, FeedbackKind, MusicIntent, Track, UserProfile
from museradio.evaluation import (
    hit_rate_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from museradio.intent import RuleBasedIntentParser
from museradio.provider import LocalMusicProvider
from museradio.recommendation import PersonalizedRanker
from museradio.service import MuseRadioService
from museradio.vector import HashingTextEncoder

ROOT = Path(__file__).parents[1]


class IntentTests(unittest.TestCase):
    def test_parses_chinese_constraints_and_curve(self) -> None:
        intent = RuleBasedIntentParser().parse(
            "今晚写论文，想听安静的钢琴或轻电子，不能太催眠，后面慢慢有精神"
        )
        self.assertIn("calm", intent.moods)
        self.assertIn("focused", intent.moods)
        self.assertIn("electronic", intent.genres)
        self.assertIn("piano", intent.instruments)
        self.assertIn("sleepy", intent.avoid)
        self.assertGreater(intent.energy_end, intent.energy_start)
        self.assertEqual(intent.scene, "study")

    def test_parses_relaxing_as_calm(self) -> None:
        intent = RuleBasedIntentParser().parse("放松的原声民谣吉他音乐")
        self.assertIn("calm", intent.moods)
        self.assertIn("folk", intent.genres)
        self.assertIn("guitar", intent.instruments)

    def test_parses_discovery_request(self) -> None:
        intent = RuleBasedIntentParser().parse("多放一些我没听过的新歌")
        self.assertGreater(intent.exploration, 0.5)


class RadioTests(unittest.TestCase):
    def setUp(self) -> None:
        provider = LocalMusicProvider.from_json(ROOT / "data/sample_catalog.json")
        self.service = MuseRadioService(provider)

    def test_mismatched_embedding_space_is_rebuilt(self) -> None:
        track = self.service.provider.get_track("t01")
        assert track is not None
        track.embedding = [1.0, 0.0]
        track.embedding_space = "foreign-model"
        rebuilt = MuseRadioService(self.service.provider, encoder=HashingTextEncoder(32))
        rebuilt_track = rebuilt.provider.get_track("t01")
        assert rebuilt_track is not None
        self.assertEqual(rebuilt_track.embedding_space, "hashing-v1-32")
        self.assertEqual(len(rebuilt_track.embedding or []), 32)

    def test_end_to_end_radio_and_feedback(self) -> None:
        result = self.service.create_radio(
            "u1", "安静专注的钢琴电子音乐，后面慢慢有精神，不要太吵", length=6
        )
        self.assertEqual(len(result.queue), 6)
        energies = [item.track.energy for item in result.queue]
        self.assertLess(energies[0], energies[-1])
        first_id = result.queue[0].track.track_id

        updated = self.service.submit_feedback(
            result.session.session_id, FeedbackEvent(first_id, FeedbackKind.LIKE), length=6
        )
        self.assertNotIn(first_id, [item.track.track_id for item in updated.queue])
        self.assertIsNotNone(self.service.users["u1"].long_term)
        self.assertIsNotNone(result.session.session_profile)

    def test_skip_is_negative_update(self) -> None:
        result = self.service.create_radio("u2", "有力量的摇滚", length=3)
        first = result.queue[0].track
        self.service.submit_feedback(
            result.session.session_id, FeedbackEvent(first.track_id, FeedbackKind.SKIP), length=3
        )
        profile = result.session.session_profile
        self.assertIsNotNone(profile)
        similarity = sum(a * b for a, b in zip(profile or [], first.embedding or []))
        self.assertLess(similarity, 0)

    def test_library_import_warms_structured_profile(self) -> None:
        track = self.service.provider.get_track("t01")
        assert track is not None

        profile = self.service.import_liked_tracks("imported-user", [track])

        self.assertIn(track.track_id, profile.known_track_ids)
        self.assertGreater(profile.artist_affinity[track.artist.lower()], 0)

    def test_history_import_marks_known_without_creating_positive_affinity(self) -> None:
        track = self.service.provider.get_track("t01")
        assert track is not None

        profile = self.service.import_provider_profile("history-user", [], [track])

        self.assertIn(track.track_id, profile.known_track_ids)
        self.assertNotIn(track.artist.lower(), profile.artist_affinity)

    def test_exploration_boosts_an_unknown_track(self) -> None:
        known = Track("known", "Known", "Artist", 180, quality=0.5)
        unknown = Track("unknown", "Unknown", "Artist", 180, quality=0.5)
        user = UserProfile("explorer", known_track_ids=[known.track_id])
        ranker = PersonalizedRanker()

        low = ranker.rank(
            [(known, 0.5), (unknown, 0.5)],
            user,
            None,
            MusicIntent("熟悉的歌", exploration=0.0),
        )
        high = ranker.rank(
            [(known, 0.5), (unknown, 0.5)],
            user,
            None,
            MusicIntent("多放没听过的歌", exploration=1.0),
        )

        self.assertEqual(low[0].track.track_id, "unknown")
        self.assertEqual(high[0].track.track_id, "unknown")
        low_gap = low[0].score - low[1].score
        high_gap = high[0].score - high[1].score
        self.assertGreater(high_gap, low_gap)


class EvaluationTests(unittest.TestCase):
    def test_ranking_metrics(self) -> None:
        ranked = ["a", "b", "c", "d"]
        relevant = {"b", "d"}
        self.assertEqual(recall_at_k(ranked, relevant, 2), 0.5)
        self.assertEqual(precision_at_k(ranked, relevant, 2), 0.5)
        self.assertEqual(hit_rate_at_k(ranked, relevant, 1), 0.0)
        self.assertEqual(hit_rate_at_k(ranked, relevant, 2), 1.0)
        self.assertEqual(reciprocal_rank(ranked, relevant), 0.5)
        self.assertGreater(ndcg_at_k(ranked, relevant, 4), 0.5)


if __name__ == "__main__":
    unittest.main()
