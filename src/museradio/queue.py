from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import ceil
from uuid import uuid4

from .domain import RankedTrack
from .program import RadioPlan
from .speech import SpeechProvider


class QueueItemKind(str, Enum):
    SPEECH = "speech"
    TRACK = "track"


@dataclass(frozen=True, slots=True)
class PlaybackQueueItem:
    item_id: str
    kind: QueueItemKind
    track: RankedTrack | None = None
    speech: dict[str, object] | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "item_id": self.item_id,
            "kind": self.kind.value,
            "track": self.track.to_dict() if self.track else None,
            "speech": self.speech,
        }


class ProgramQueueBuilder:
    def __init__(self, speech_provider: SpeechProvider, voice_id: str = "default") -> None:
        self.speech_provider = speech_provider
        self.voice_id = voice_id

    def build(self, plan: RadioPlan, tracks: list[RankedTrack]) -> list[PlaybackQueueItem]:
        opening = self.speech_provider.synthesize(plan.opening_script, self.voice_id)
        result = [
            PlaybackQueueItem(
                item_id=uuid4().hex,
                kind=QueueItemKind.SPEECH,
                speech=opening.to_dict(),
            )
        ]
        if not plan.segments:
            return [*result, *self._track_items(tracks)]
        cursor = 0
        for index, segment in enumerate(plan.segments):
            if index > 0 and segment.dj_script:
                transition = self.speech_provider.synthesize(segment.dj_script, self.voice_id)
                result.append(
                    PlaybackQueueItem(
                        item_id=uuid4().hex,
                        kind=QueueItemKind.SPEECH,
                        speech=transition.to_dict(),
                    )
                )
            remaining_segments = len(plan.segments) - index
            count = ceil((len(tracks) - cursor) / remaining_segments)
            result.extend(self._track_items(tracks[cursor : cursor + count]))
            cursor += count
        return result

    @staticmethod
    def _track_items(tracks: list[RankedTrack]) -> list[PlaybackQueueItem]:
        return [
            PlaybackQueueItem(uuid4().hex, QueueItemKind.TRACK, track=track)
            for track in tracks
        ]
