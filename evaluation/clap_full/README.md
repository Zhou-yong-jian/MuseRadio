# CLAP Full-Catalog Retrieval Baseline

## Purpose

This run expands the real CLAP pipeline from a 200-track stratified sample to every decodable
track in the imported FMA-small catalog. It validates full offline embedding, checkpoint resume,
persistent Qdrant indexing, weak-label evaluation, and a real FastAPI query.

FMA top-level genres remain weak labels rather than human relevance ground truth. The metrics
below are useful for regression tracking, not a final claim about semantic retrieval quality.

## Embedding run

- Model: `laion/clap-htsat-unfused`
- Device: CPU
- Selected catalog rows: 7,995
- Successfully embedded tracks: 7,989
- Failed source audio files: 6
- Embedding dimension: 512
- Cached model load: 5.245 seconds
- Encoding time: 1,214.723 seconds
- Mean time per new track: 0.152 seconds
- Date: 2026-08-18

The output Catalog is about 93.9 MB and the JSONL checkpoint is about 90.7 MB. A second run
resumed all 7,989 successful rows and retried only the six failures.

## Damaged source files

| Track ID | Result |
| --- | --- |
| `fma-098565` | MPEG stream cannot be resynchronized |
| `fma-098567` | MPEG stream cannot be resynchronized |
| `fma-098569` | MPEG decoding/dequantization failure |
| `fma-099134` | 1,298-byte file with no usable audio stream |
| `fma-108925` | 1,371-byte file with no usable audio stream |
| `fma-133297` | 1,752-byte file with no usable audio stream |

No synthetic or replacement vectors were created for these files.

## Weak-label results

| Metric | 200-track baseline | 7,989-track catalog |
| --- | ---: | ---: |
| Precision@5 | 0.2000 | 0.4750 |
| Precision@10 | 0.2875 | 0.4625 |
| Recall@5 | 0.0400 | 0.0024 |
| Recall@10 | 0.1150 | 0.0046 |
| Hit Rate@5 | 0.7500 | 0.8750 |
| Hit Rate@10 | 1.0000 | 1.0000 |
| MRR@10 | 0.4491 | 0.6344 |
| nDCG@10 | 0.2691 | 0.4660 |
| Mean brute-force query latency | 21.806 ms | 230.235 ms |

Recall values are not directly comparable: each full-catalog genre has about 1,000 relevant
weak-label tracks, while the 200-track baseline has 25. Retrieving ten results therefore caps
full-catalog Recall@10 at roughly 1% even for a perfect top ten.

## Qdrant and API result

- Persistent collection: `clap_full_7989`
- Indexed points: 7,989
- Initial local index build: 37.369 seconds
- API/model/catalog startup while reusing the collection: 6.762 seconds
- Full-catalog radio request: 108 ms, HTTP 200, five returned tracks

## Reproduction

```powershell
python offline/build_clap_embeddings.py `
  datasets/fma/museradio_catalog.json `
  datasets/fma/clap_full_7995.json `
  --batch-size 4 --device cpu --offline

python offline/build_qdrant_index.py `
  datasets/fma/clap_full_7995.json `
  datasets/qdrant_clap_full_7989 `
  --collection clap_full_7989

python offline/evaluate_genre_retrieval.py `
  datasets/fma/clap_full_7995.json `
  --device cpu --offline `
  --output datasets/fma/genre_weak_label_report_full_7989.json
```
