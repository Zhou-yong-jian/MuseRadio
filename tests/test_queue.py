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


def test_program_queue_inserts_transition_speech_between_segments() -> None:
    plan = RadioPlan(
        opening_script="开场",
        segments=[
            RadioSegment("第一段", 20, "calm", 0.2, 0.4),
            RadioSegment("第二段", 20, "uplifting", 0.4, 0.7, "接下来慢慢升温。"),
        ],
    )
    tracks = [
        RankedTrack(Track(f"t{index}", f"Song {index}", "Artist", 180), 0.8, 0.8, 0, 0, 0.5)
        for index in range(4)
    ]

    queue = ProgramQueueBuilder(BrowserSpeechProvider(), "test-voice").build(plan, tracks)

    assert [item.kind for item in queue] == [
        QueueItemKind.SPEECH,
        QueueItemKind.TRACK,
        QueueItemKind.TRACK,
        QueueItemKind.SPEECH,
        QueueItemKind.TRACK,
        QueueItemKind.TRACK,
    ]
    assert queue[3].speech is not None
    assert queue[3].speech["text"] == "接下来慢慢升温。"
