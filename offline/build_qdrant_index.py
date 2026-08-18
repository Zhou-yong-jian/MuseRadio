from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from museradio.provider import LocalMusicProvider
from museradio.qdrant_store import QdrantVectorStore


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a persistent local Qdrant index from an embedded MuseRadio catalog"
    )
    parser.add_argument("catalog")
    parser.add_argument("qdrant_path")
    parser.add_argument("--collection", default="museradio_tracks")
    parser.add_argument("--batch-size", type=int, default=256)
    args = parser.parse_args()

    if args.batch_size <= 0:
        parser.error("--batch-size must be positive")

    catalog_path = Path(args.catalog).resolve()
    qdrant_path = Path(args.qdrant_path).resolve()
    tracks = LocalMusicProvider.from_json(catalog_path).all_tracks()
    if not tracks:
        raise SystemExit("catalog is empty")

    missing = [track.track_id for track in tracks if track.embedding is None]
    if missing:
        raise SystemExit(
            f"catalog contains {len(missing)} tracks without embeddings; first={missing[0]}"
        )

    spaces = {track.embedding_space for track in tracks}
    dimensions = {len(track.embedding or []) for track in tracks}
    if len(spaces) != 1 or None in spaces:
        raise SystemExit(f"catalog must use one non-empty embedding space, got {spaces}")
    if len(dimensions) != 1 or 0 in dimensions:
        raise SystemExit(f"catalog must use one non-empty embedding dimension, got {dimensions}")

    started = time.perf_counter()
    store = QdrantVectorStore(
        args.collection,
        path=qdrant_path,
        batch_size=args.batch_size,
    )
    try:
        store.upsert(tracks)
        points = store.count()
    finally:
        store.close()

    print(
        json.dumps(
            {
                "catalog": str(catalog_path),
                "qdrant_path": str(qdrant_path),
                "collection": args.collection,
                "embedding_space": next(iter(spaces)),
                "embedding_dimensions": next(iter(dimensions)),
                "catalog_tracks": len(tracks),
                "indexed_points": points,
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
