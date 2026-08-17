from __future__ import annotations

import ast
import csv
import json
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from .domain import Track


@dataclass(slots=True)
class FmaImportStats:
    rows_scanned: int = 0
    small_rows: int = 0
    tracks_imported: int = 0
    missing_audio: int = 0
    missing_license: int = 0
    invalid_rows: int = 0


def fma_audio_path(audio_root: Path, track_id: int) -> Path:
    padded = f"{track_id:06d}"
    return audio_root / padded[:3] / f"{padded}.mp3"


def load_genres(path: str | Path) -> dict[int, str]:
    with Path(path).open(encoding="utf-8", newline="") as file:
        return {int(row["genre_id"]): row["title"] for row in csv.DictReader(file)}


def _parse_list(value: str) -> list[object]:
    if not value:
        return []
    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _unique_text(values: Iterable[object]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value).strip()
        key = text.casefold()
        if text and key not in seen:
            result.append(text)
            seen.add(key)
    return result


def import_fma_small(
    tracks_csv: str | Path,
    genres_csv: str | Path,
    audio_root: str | Path,
    *,
    limit: int | None = None,
) -> tuple[list[Track], FmaImportStats]:
    """Read FMA's multi-header tracks CSV and map the small subset to Track entities."""

    audio_root = Path(audio_root).resolve()
    genres_by_id = load_genres(genres_csv)
    tracks: list[Track] = []
    stats = FmaImportStats()

    with Path(tracks_csv).open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        groups = next(reader)
        fields = next(reader)
        next(reader)  # index-name row ("track_id", then empty cells)
        columns = {(group, field): index for index, (group, field) in enumerate(zip(groups, fields))}

        required = {
            "track_id": ("", ""),
            "subset": ("set", "subset"),
            "title": ("track", "title"),
            "artist": ("artist", "name"),
            "duration": ("track", "duration"),
            "genre_top": ("track", "genre_top"),
            "genres_all": ("track", "genres_all"),
            "track_tags": ("track", "tags"),
            "album_tags": ("album", "tags"),
            "license": ("track", "license"),
        }
        missing = [name for name, column in required.items() if column not in columns]
        if missing:
            raise ValueError(f"tracks.csv is missing required columns: {', '.join(missing)}")
        indexes = {name: columns[column] for name, column in required.items()}

        for row in reader:
            stats.rows_scanned += 1
            if not row or row[indexes["subset"]] != "small":
                continue
            stats.small_rows += 1
            try:
                numeric_id = int(row[indexes["track_id"]])
                duration = int(float(row[indexes["duration"]] or 0))
            except (ValueError, IndexError):
                stats.invalid_rows += 1
                continue

            license_name = row[indexes["license"]].strip()
            if not license_name:
                stats.missing_license += 1
                continue

            path = fma_audio_path(audio_root, numeric_id)
            if not path.is_file():
                stats.missing_audio += 1
                continue

            genre_ids = [value for value in _parse_list(row[indexes["genres_all"]]) if isinstance(value, int)]
            genre_names = [genres_by_id[value] for value in genre_ids if value in genres_by_id]
            top_genre = row[indexes["genre_top"]].strip()
            track_tags = _parse_list(row[indexes["track_tags"]])
            album_tags = _parse_list(row[indexes["album_tags"]])

            tracks.append(
                Track(
                    track_id=f"fma-{numeric_id:06d}",
                    title=row[indexes["title"]].strip() or f"FMA Track {numeric_id}",
                    artist=row[indexes["artist"]].strip() or "Unknown Artist",
                    duration_seconds=duration,
                    genres=_unique_text([top_genre, *genre_names]),
                    tags=_unique_text([*track_tags, *album_tags]),
                    energy=0.5,
                    tempo=None,
                    quality=0.5,
                    audio_path=str(path),
                    provider="local",
                    license=license_name,
                )
            )
            stats.tracks_imported += 1
            if limit is not None and len(tracks) >= limit:
                break

    return tracks, stats


def write_catalog(tracks: Iterable[Track], output: str | Path) -> None:
    destination = Path(output).resolve()
    rows = []
    for track in tracks:
        row = asdict(track)
        row.pop("embedding", None)
        row.pop("embedding_space", None)
        audio_path = row.get("audio_path")
        if audio_path:
            row["audio_path"] = os.path.relpath(Path(audio_path).resolve(), destination.parent)
        rows.append(row)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
