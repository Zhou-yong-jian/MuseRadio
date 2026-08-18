from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

from museradio.clap import TransformersClapEncoder
from museradio.evaluation import (
    hit_rate_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from museradio.provider import LocalMusicProvider
from museradio.vector import cosine

GENRE_QUERIES = {
    "Electronic": "electronic music with synthesizers",
    "Experimental": "experimental avant-garde music",
    "Folk": "acoustic folk music",
    "Hip-Hop": "hip-hop music with rap beats",
    "Instrumental": "instrumental music without vocals",
    "International": "international world music",
    "Pop": "catchy pop music",
    "Rock": "rock music with electric guitars and drums",
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate CLAP retrieval using coarse FMA top-genre weak labels"
    )
    parser.add_argument("catalog")
    parser.add_argument("--model", default="laion/clap-htsat-unfused")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    tracks = LocalMusicProvider.from_json(args.catalog).all_tracks()
    if not tracks:
        raise SystemExit("catalog is empty")
    by_genre: dict[str, set[str]] = defaultdict(set)
    for track in tracks:
        if track.genres:
            by_genre[track.genres[0]].add(track.track_id)

    encoder = TransformersClapEncoder(
        args.model, device=args.device, local_files_only=args.offline
    )
    invalid = [
        track.track_id
        for track in tracks
        if track.embedding is None or track.embedding_space != encoder.space_id
    ]
    if invalid:
        raise SystemExit(f"invalid embedding space for {len(invalid)} tracks; first={invalid[0]}")

    per_query = []
    for genre, query in GENRE_QUERIES.items():
        relevant = by_genre.get(genre, set())
        if not relevant:
            continue
        started = time.perf_counter()
        query_embedding = encoder.encode_text(query)
        ranked = sorted(
            tracks,
            key=lambda track: cosine(query_embedding, track.embedding),
            reverse=True,
        )
        latency_ms = (time.perf_counter() - started) * 1000
        ranked_ids = [track.track_id for track in ranked]
        result = {
            "genre": genre,
            "query": query,
            "relevant_tracks": len(relevant),
            "precision_at_5": precision_at_k(ranked_ids, relevant, 5),
            "precision_at_10": precision_at_k(ranked_ids, relevant, 10),
            "recall_at_5": recall_at_k(ranked_ids, relevant, 5),
            "recall_at_10": recall_at_k(ranked_ids, relevant, 10),
            "hit_rate_at_5": hit_rate_at_k(ranked_ids, relevant, 5),
            "hit_rate_at_10": hit_rate_at_k(ranked_ids, relevant, 10),
            "mrr_at_10": reciprocal_rank(ranked_ids, relevant, 10),
            "ndcg_at_10": ndcg_at_k(ranked_ids, relevant, 10),
            "latency_ms": round(latency_ms, 3),
            "top_10": [
                {
                    "track_id": track.track_id,
                    "title": track.title,
                    "label": track.genres[0] if track.genres else None,
                    "score": round(cosine(query_embedding, track.embedding), 6),
                }
                for track in ranked[:10]
            ],
        }
        per_query.append(result)

    metric_names = [
        "precision_at_5",
        "precision_at_10",
        "recall_at_5",
        "recall_at_10",
        "hit_rate_at_5",
        "hit_rate_at_10",
        "mrr_at_10",
        "ndcg_at_10",
        "latency_ms",
    ]
    macro = {
        name: round(statistics.mean(float(row[name]) for row in per_query), 6)
        for name in metric_names
    }
    report = {
        "benchmark": "FMA top-genre weak-label baseline",
        "warning": (
            "FMA genre metadata is a coarse proxy, not human relevance ground truth. "
            "Do not report these numbers as final semantic retrieval quality."
        ),
        "model": args.model,
        "device": encoder.device,
        "catalog_tracks": len(tracks),
        "queries": len(per_query),
        "macro": macro,
        "per_query": per_query,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.output:
        destination = Path(args.output).resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"report: {destination}")


if __name__ == "__main__":
    main()
