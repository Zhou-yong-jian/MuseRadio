from __future__ import annotations

import math
from collections.abc import Iterable, Sequence


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids:
        return 0.0
    return len(set(ranked_ids[:k]) & relevant_ids) / len(relevant_ids)


def precision_at_k(ranked_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    if k <= 0:
        return 0.0
    return len(set(ranked_ids[:k]) & relevant_ids) / k


def hit_rate_at_k(ranked_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    return float(bool(set(ranked_ids[:k]) & relevant_ids))


def reciprocal_rank(ranked_ids: Sequence[str], relevant_ids: set[str], k: int | None = None) -> float:
    candidates = ranked_ids[:k] if k else ranked_ids
    for rank, track_id in enumerate(candidates, start=1):
        if track_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, track_id in enumerate(ranked_ids[:k], start=1)
        if track_id in relevant_ids
    )
    ideal_hits = min(k, len(relevant_ids))
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / ideal if ideal else 0.0


def catalog_coverage(recommendations: Iterable[Sequence[str]], catalog_ids: set[str]) -> float:
    if not catalog_ids:
        return 0.0
    used = {track_id for result in recommendations for track_id in result}
    return len(used & catalog_ids) / len(catalog_ids)


def intra_list_diversity(embeddings: Sequence[Sequence[float]]) -> float:
    if len(embeddings) < 2:
        return 0.0
    similarities: list[float] = []
    for left_index in range(len(embeddings)):
        for right_index in range(left_index + 1, len(embeddings)):
            similarities.append(
                sum(a * b for a, b in zip(embeddings[left_index], embeddings[right_index]))
            )
    return 1.0 - sum(similarities) / len(similarities)
