from __future__ import annotations

from pathlib import Path

from museradio.domain import Track
from offline.build_clap_embeddings import append_checkpoint, load_checkpoint, select_tracks


def make_track(track_id: str, genre: str) -> Track:
    return Track(track_id, track_id, "artist", 30, genres=[genre])


def test_balanced_selection_round_robins_genres() -> None:
    tracks = [
        make_track("r1", "Rock"),
        make_track("r2", "Rock"),
        make_track("f1", "Folk"),
        make_track("f2", "Folk"),
        make_track("e1", "Electronic"),
        make_track("e2", "Electronic"),
    ]
    selected = select_tracks(tracks, 5, balanced_by_genre=True)
    assert [track.track_id for track in selected] == ["e1", "f1", "r1", "e2", "f2"]


def test_checkpoint_ignores_other_embedding_spaces(tmp_path: Path) -> None:
    checkpoint = tmp_path / "checkpoint.jsonl"
    append_checkpoint(checkpoint, "one", [1.0, 0.0], "clap:model-a")
    append_checkpoint(checkpoint, "two", [0.0, 1.0], "clap:model-b")
    assert load_checkpoint(checkpoint, "clap:model-a") == {"one": [1.0, 0.0]}
