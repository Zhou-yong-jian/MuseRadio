# CLAP Small-Scale Retrieval Smoke Test

## Purpose

This is an integration smoke test, not a benchmark. It verifies that MuseRadio can load real FMA audio, produce CLAP audio embeddings, encode text in the same space, and rank tracks by cosine similarity.

## Setup

- Model: `laion/clap-htsat-unfused`
- Device: CPU (`torch 2.13.0+cpu`)
- Dataset: 20 FMA-small tracks selected round-robin across 8 top-level genres
- Audio preprocessing: mono float32, resampled from 44.1 kHz to 48 kHz with polyphase filtering
- Embedding dimension: 512
- Date: 2026-08-17

## Measured timings

| Measurement | Result |
| --- | ---: |
| First model download + load | 248.676 s |
| Cached offline model load | 4.726 s |
| Encode 20 tracks | 3.135 s |
| Mean per new track | 0.157 s |
| First text query | 100.041 ms |
| Warm text queries | 13.1–15.0 ms |

The checkpoint resume test recovered all 20 embeddings and performed no audio re-encoding.

The FastAPI end-to-end smoke test also returned HTTP 200 using the embedded catalog: Chinese input was parsed into a retrieval query, encoded by the cached CLAP text tower, and used to retrieve five real FMA audio tracks. Cached application/model startup took about 5.0 seconds on CPU.

## Retrieval observations

| Query | Top metadata labels | Observation |
| --- | --- | --- |
| `calm electronic music for studying` | Folk, Folk, Pop, International, Electronic | Weak on this tiny candidate set; the only Electronic label appears at rank 5. |
| `energetic rock with distorted electric guitars` | Pop, International, International, Rock, Electronic | Mixed; the Rock-labelled track appears at rank 4. Audio content may not align with FMA's coarse top-level label. |
| `relaxing acoustic folk guitar` | Folk, Folk, Pop, Electronic, Folk | Strongest qualitative result: three Folk-labelled tracks in the top 5. |
| `instrumental experimental soundscape` | Folk, Folk, Experimental, International, Electronic | Mixed; the Experimental-labelled track appears at rank 3. |

## Interpretation

The pipeline is technically valid: all 20 real audio files produced normalized 512-dimensional embeddings with zero failures, and text/audio cosine retrieval returns non-constant scores. The sample is far too small for Recall@K or MRR claims, and FMA top-level genres are not ground-truth text-to-audio relevance labels.

The next valid experiment is a larger stratified sample plus a manually labelled query set. Results must be evaluated by listening or human relevance labels rather than assuming that the top-level genre is always correct.
