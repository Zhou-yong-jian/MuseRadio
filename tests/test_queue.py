from __future__ import annotations

from museradio.domain import RankedTrack, Track
from museradio.program import RadioPlan, RadioSegment
from museradio.queue import ProgramQueueBuilder, QueueItemKind
from museradio.speech import BrowserSpeechProvider


def test_program_queue_starts_with_dj_speech_then_tracks() -> None:
    plan = RadioPlan(
        opening_script="晚上好",
        segments=[RadioSegment("夜晚", 20, "calm", 0.2, 0.5)],
    )
    track = Track("t1", "Song", "Artist", 180)
    ranked = RankedTrack(track, 0.8, 0.8, 0.0, 0.0, 0.5)

    queue = ProgramQueueBuilder(BrowserSpeechProvider(), "test-voice").build(plan, [ranked])

    assert [item.kind for item in queue] == [QueueItemKind.SPEECH, QueueItemKind.TRACK]
    assert queue[0].speech == {
        "text": "晚上好",
        "voice_id": "test-voice",
        "uri": None,
        "media_type": None,
        "remote": False,
    }
