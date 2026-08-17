from __future__ import annotations

import csv
from pathlib import Path

from museradio.fma import fma_audio_path, import_fma_small


def test_fma_audio_path() -> None:
    assert fma_audio_path(Path("audio"), 2) == Path("audio/000/000002.mp3")
    assert fma_audio_path(Path("audio"), 155066) == Path("audio/155/155066.mp3")


def test_import_fma_small_fixture(tmp_path: Path) -> None:
    audio_root = tmp_path / "fma_small"
    audio = fma_audio_path(audio_root, 2)
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"fixture")

    genres = tmp_path / "genres.csv"
    genres.write_text("genre_id,#tracks,parent,title,top_level\n21,1,0,Hip-Hop,21\n", encoding="utf-8")

    tracks_csv = tmp_path / "tracks.csv"
    groups = ["", "set", "track", "artist", "track", "track", "track", "track", "album", "track"]
    fields = ["", "subset", "title", "name", "duration", "genre_top", "genres_all", "tags", "tags", "license"]
    with tracks_csv.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(groups)
        writer.writerow(fields)
        writer.writerow(["track_id", "", "", "", "", "", "", "", "", ""])
        writer.writerow(
            [
                "2",
                "small",
                "Test Song",
                "Test Artist",
                "30",
                "Hip-Hop",
                "[21]",
                "['beat']",
                "['demo']",
                "CC BY 4.0",
            ]
        )

    imported, stats = import_fma_small(tracks_csv, genres, audio_root)
    assert stats.tracks_imported == 1
    assert stats.missing_audio == 0
    assert stats.missing_license == 0
    assert imported[0].track_id == "fma-000002"
    assert imported[0].genres == ["Hip-Hop"]
    assert imported[0].tags == ["beat", "demo"]
    assert imported[0].license == "CC BY 4.0"
