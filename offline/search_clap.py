from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from museradio.clap import TransformersClapEncoder
from museradio.provider import LocalMusicProvider
from museradio.vector import cosine


def main() -> None:
    parser = argparse.ArgumentParser(description="Search a CLAP-embedded MuseRadio catalog")
    parser.add_argument("catalog")
    parser.add_argument("queries", nargs="+")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--model", default="laion/clap-htsat-unfused")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--output", default=None)
    parser.add_argument("--offline", action="store_true", help="only use cached model files")
    args = parser.parse_args()

    tracks = LocalMusicProvider.from_json(args.catalog).all_tracks()
    if not tracks:
        raise SystemExit("catalog is empty")

    started = time.perf_counter()
    encoder = TransformersClapEncoder(
        args.model, device=args.device, local_files_only=args.offline
    )
    model_load_ms = (time.perf_counter() - started) * 1000
    invalid = [
        track.track_id
        for track in tracks
        if track.embedding is None or track.embedding_space != encoder.space_id
    ]
    if invalid:
        raise SystemExit(
            f"{len(invalid)} tracks do not have embeddings in {encoder.space_id}; first={invalid[0]}"
        )

    reports = []
    for query in args.queries:
        query_started = time.perf_counter()
        query_embedding = encoder.encode_text(query)
        ranked = sorted(
            ((track, cosine(query_embedding, track.embedding)) for track in tracks),
            key=lambda item: item[1],
            reverse=True,
        )[: args.top_k]
        result = {
            "query": query,
            "latency_ms": round((time.perf_counter() - query_started) * 1000, 3),
            "results": [
                {
                    "rank": rank,
                    "track_id": track.track_id,
                    "title": track.title,
                    "artist": track.artist,
                    "genres": track.genres,
                    "score": round(score, 6),
                    "audio_path": track.audio_path,
                }
                for rank, (track, score) in enumerate(ranked, start=1)
            ],
        }
        reports.append(result)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    report = {
        "model": args.model,
        "device": encoder.device,
        "model_load_ms": round(model_load_ms, 3),
        "catalog_tracks": len(tracks),
        "embedding_dimensions": len(tracks[0].embedding or []),
        "queries": reports,
    }
    if args.output:
        destination = Path(args.output).resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"report: {destination}")


if __name__ == "__main__":
    main()
