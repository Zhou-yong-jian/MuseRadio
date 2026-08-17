"""Build resumable CLAP embeddings for legally analyzable local audio."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path

from museradio.clap import TransformersClapEncoder
from museradio.provider import LocalMusicProvider


def select_tracks(tracks, limit: int | None, balanced_by_genre: bool):
    if limit is None:
        return tracks
    if not balanced_by_genre:
        return tracks[:limit]

    groups: dict[str, list] = {}
    for track in tracks:
        genre = track.genres[0] if track.genres else "Unknown"
        groups.setdefault(genre, []).append(track)
    selected = []
    offset = 0
    genres = sorted(groups)
    while len(selected) < limit:
        added = False
        for genre in genres:
            if offset < len(groups[genre]):
                selected.append(groups[genre][offset])
                added = True
                if len(selected) == limit:
                    break
        if not added:
            break
        offset += 1
    return selected


def load_checkpoint(path: Path, space_id: str) -> dict[str, list[float]]:
    completed: dict[str, list[float]] = {}
    if not path.exists():
        return completed
    with path.open(encoding="utf-8") as file:
        for line in file:
            row = json.loads(line)
            if row.get("embedding_space") == space_id:
                completed[row["track_id"]] = row["embedding"]
    return completed


def append_checkpoint(path: Path, track_id: str, embedding: list[float], space_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(
            json.dumps(
                {"track_id": track_id, "embedding_space": space_id, "embedding": embedding}
            )
            + "\n"
        )
        file.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build resumable CLAP audio embeddings")
    parser.add_argument("catalog")
    parser.add_argument("output")
    parser.add_argument("--model", default="laion/clap-htsat-unfused")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--failure-log", default=None)
    parser.add_argument("--offline", action="store_true", help="only use cached model files")
    parser.add_argument(
        "--balanced-by-genre",
        action="store_true",
        help="round-robin the top-level genres when --limit is used",
    )
    args = parser.parse_args()

    if args.limit is not None and args.limit <= 0:
        parser.error("--limit must be positive")
    if args.batch_size <= 0:
        parser.error("--batch-size must be positive")

    catalog_path = Path(args.catalog).resolve()
    output_path = Path(args.output).resolve()
    checkpoint_path = Path(args.checkpoint or f"{output_path}.jsonl").resolve()
    failure_path = Path(args.failure_log or f"{output_path}.failures.jsonl").resolve()
    tracks = LocalMusicProvider.from_json(catalog_path).all_tracks()
    selected = select_tracks(tracks, args.limit, args.balanced_by_genre)

    model_started = time.perf_counter()
    encoder = TransformersClapEncoder(
        args.model, device=args.device, local_files_only=args.offline
    )
    model_load_seconds = time.perf_counter() - model_started
    completed = load_checkpoint(checkpoint_path, encoder.space_id)

    try:
        from tqdm import tqdm
    except ImportError:
        tqdm = lambda value, **_: value  # type: ignore[assignment]

    pending = [track for track in selected if track.track_id not in completed]
    started = time.perf_counter()
    progress = tqdm(total=len(selected), initial=len(selected) - len(pending), unit="track")
    failures = 0
    for offset in range(0, len(pending), args.batch_size):
        batch = pending[offset : offset + args.batch_size]
        try:
            paths = [track.audio_path for track in batch]
            if any(path is None for path in paths):
                raise ValueError("batch contains a missing audio_path")
            embeddings = encoder.encode_audio_paths([path for path in paths if path])
            if len(embeddings) != len(batch):
                raise RuntimeError("CLAP returned an unexpected batch size")
            for track, embedding in zip(batch, embeddings, strict=True):
                completed[track.track_id] = embedding
                append_checkpoint(checkpoint_path, track.track_id, embedding, encoder.space_id)
                progress.update(1)
        except Exception as batch_error:  # noqa: BLE001 - retry each failed batch item
            for track in batch:
                try:
                    if not track.audio_path:
                        raise ValueError("missing audio_path")
                    embedding = encoder.encode_audio_paths([track.audio_path])[0]
                    completed[track.track_id] = embedding
                    append_checkpoint(checkpoint_path, track.track_id, embedding, encoder.space_id)
                except Exception as error:  # noqa: BLE001 - log and continue the offline job
                    failures += 1
                    failure_path.parent.mkdir(parents=True, exist_ok=True)
                    with failure_path.open("a", encoding="utf-8") as file:
                        file.write(
                            json.dumps(
                                {
                                    "track_id": track.track_id,
                                    "error": str(error),
                                    "batch_error": str(batch_error),
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )
                finally:
                    progress.update(1)
    progress.close()

    rows = []
    for track in selected:
        embedding = completed.get(track.track_id)
        if embedding is None:
            continue
        row = asdict(track)
        row["embedding"] = embedding
        row["embedding_space"] = encoder.space_id
        rows.append(row)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    elapsed = time.perf_counter() - started
    summary = {
        "model": args.model,
        "device": encoder.device,
        "model_load_seconds": round(model_load_seconds, 3),
        "selected": len(selected),
        "genres": sorted({track.genres[0] if track.genres else "Unknown" for track in selected}),
        "embedded": len(rows),
        "resumed": len(selected) - len(pending),
        "failures": failures,
        "embedding_dimensions": len(rows[0]["embedding"]) if rows else None,
        "encoding_seconds": round(elapsed, 3),
        "seconds_per_new_track": round(elapsed / len(pending), 3) if pending else 0,
        "output": str(output_path),
        "checkpoint": str(checkpoint_path),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
