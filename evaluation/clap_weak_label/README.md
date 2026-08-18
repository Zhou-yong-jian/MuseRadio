# CLAP 200-Track Weak-Label Baseline

## Purpose

This experiment is the first repeatable retrieval baseline beyond the 20-track smoke test.
It uses FMA top-level genres as weak relevance labels so development can continue before a
human-labelled query set exists.

The labels are a coarse proxy, not human relevance ground truth. A track can be relevant to a
text query while carrying another top-level genre, or have the requested genre without matching
the query's mood and instrumentation. These results must not be presented as final semantic
retrieval quality.

## Setup

- Model: `laion/clap-htsat-unfused`
- Device: CPU
- Dataset: 200 FMA-small tracks, 25 from each of 8 top-level genres
- Embedding dimension: 512
- Audio embedding failures: 0
- Queries: one English query per top-level genre
- Date: 2026-08-18

Embedding the 200 tracks took 28.178 seconds after model load, or 0.141 seconds per track.

## Macro results

| Metric | Result |
| --- | ---: |
| Precision@5 | 0.2000 |
| Precision@10 | 0.2875 |
| Recall@5 | 0.0400 |
| Recall@10 | 0.1150 |
| Hit Rate@5 | 0.7500 |
| Hit Rate@10 | 1.0000 |
| MRR@10 | 0.4491 |
| nDCG@10 | 0.2691 |
| Mean query latency | 21.806 ms |

Because every genre has exactly 25 relevant tracks, low Recall@K is partly a consequence of
evaluating only the first 5 or 10 results. Hit Rate@10 shows that every genre query retrieved at
least one same-label track in its first ten results. The variation across genres still shows why
human listening judgements will eventually be needed.

## API and Qdrant smoke result

The same catalog was indexed into a local persistent Qdrant collection. A FastAPI request using
the Chinese query `适合学习的安静电子音乐，后面稍微有精神` returned HTTP 200 and five tracks.
Cached CPU application/model startup was 6.307 seconds and the request completed in 78 ms. The
first three returned tracks carried Electronic-related FMA metadata.

## Reproduction

```powershell
python offline/evaluate_genre_retrieval.py `
  datasets/fma/clap_balanced_200.json `
  --device cpu --offline `
  --output datasets/fma/genre_weak_label_report_200.json
```
