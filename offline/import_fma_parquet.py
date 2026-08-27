"""Extract the Hugging Face FMA-small repack and build a MuseRadio catalog."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from museradio.domain import Track
from museradio.fma import write_catalog

try:
    import pyarrow.parquet as pq
except ImportError as exc:  # pragma: no cover - exercised only without the data extra
    raise SystemExit("install the data extra first: pip install -e '.[data]'") from exc


FMA_FILENAME = re.compile(r"^(?P<track_id>\d{6})\.mp3$")


@dataclass(slots=True)
class ParquetImportStats:
    shards: int = 0
    rows_scanned: int = 0
    tracks_imported: int = 0
    audio_extracted: int = 0
    audio_reused: int = 0
    invalid_rows: int = 0
    duplicate_tracks: int = 0


def _class_names(feature: dict[str, object]) -> list[str]:
    names = feature.get("names")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError("Parquet schema is missing Hugging Face class-label names")
    return names


def _labels(values: list[int] | None, names: list[str]) -> list[str]:
    if not values:
        return []
    return list(dict.fromkeys(names[value] for value in values if 0 <= value < len(names)))


def _schema_labels(parquet_file: pq.ParquetFile) -> tuple[list[str], list[str]]:
    metadata = parquet_file.schema_arrow.metadata or {}
    raw = metadata.get(b"huggingface")
    if raw is None:
        raise ValueError("Parquet schema has no Hugging Face metadata")
    features = json.loads(raw)["info"]["features"]
    return (
        _class_names(features["genres"]["feature"]),
        _class_names(features["license"]),
    )


def import_fma_parquet(
    shards: list[Path],
    audio_root: Path,
    *,
    limit: int | None = None,
) -> tuple[list[Track], ParquetImportStats]:
    if not shards:
        raise FileNotFoundError("no train-*.parquet shards found")

    audio_root = audio_root.resolve()
    tracks: list[Track] = []
    seen: set[str] = set()
    stats = ParquetImportStats()
    genre_names: list[str] | None = None
    license_names: list[str] | None = None
    columns = ["audio", "title", "artist", "genres", "tags", "license"]

    for shard in shards:
        parquet_file = pq.ParquetFile(shard)
        shard_genres, shard_licenses = _schema_labels(parquet_file)
        if genre_names is None:
            genre_names, license_names = shard_genres, shard_licenses
        elif (genre_names, license_names) != (shard_genres, shard_licenses):
            raise ValueError(f"class-label schema differs in {shard}")
        stats.shards += 1

        for batch in parquet_file.iter_batches(batch_size=16, columns=columns, use_threads=False):
            for row in batch.to_pylist():
                stats.rows_scanned += 1
                audio = row.get("audio") or {}
                filename = Path(str(audio.get("path") or "")).name
                match = FMA_FILENAME.fullmatch(filename)
                audio_bytes = audio.get("bytes")
                license_index = row.get("license")
                if (
                    match is None
                    or not isinstance(audio_bytes, bytes)
                    or not isinstance(license_index, int)
                    or license_names is None
                    or not 0 <= license_index < len(license_names)
                ):
                    stats.invalid_rows += 1
                    continue

                numeric_id = match.group("track_id")
                track_id = f"fma-{numeric_id}"
                if track_id in seen:
                    stats.duplicate_tracks += 1
                    continue
                seen.add(track_id)

                destination = audio_root / numeric_id[:3] / filename
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.is_file() and destination.stat().st_size == len(audio_bytes):
                    stats.audio_reused += 1
                else:
                    destination.write_bytes(audio_bytes)
                    stats.audio_extracted += 1

                tracks.append(
                    Track(
                        track_id=track_id,
                        title=str(row.get("title") or f"FMA Track {numeric_id}").strip(),
                        artist=str(row.get("artist") or "Unknown Artist").strip(),
                        duration_seconds=30,
                        genres=_labels(row.get("genres"), genre_names),
                        tags=list(dict.fromkeys(row.get("tags") or [])),
                        energy=0.5,
                        tempo=None,
                        quality=0.5,
                        audio_path=str(destination),
                        provider="local",
                        license=license_names[license_index],
                    )
                )
                stats.tracks_imported += 1
                if limit is not None and len(tracks) >= limit:
                    return tracks, stats

    return tracks, stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract an FMA-small Parquet repack")
    parser.add_argument("--root", default="datasets/fma")
    parser.add_argument("--output", default="datasets/fma/museradio_catalog.json")
    parser.add_argument("--audio-root", default=None)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    audio_root = Path(args.audio_root).resolve() if args.audio_root else root / "audio"
    tracks, stats = import_fma_parquet(
        sorted(root.glob("train-*.parquet")), audio_root, limit=args.limit
    )
    write_catalog(tracks, args.output)
    print(json.dumps(asdict(stats), ensure_ascii=False, indent=2))
    print(f"catalog: {Path(args.output).resolve()}")


if __name__ == "__main__":
    main()
