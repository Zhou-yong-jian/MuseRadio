"""Build CLAP embeddings for legally analyzable local audio.

This is intentionally isolated from the zero-dependency core. Install the `clap`
extra and provide a catalog whose audio_path values point to real audio files.
The script writes a new catalog rather than mutating the source file.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("catalog")
    parser.add_argument("output")
    parser.add_argument("--model", default="laion/clap-htsat-unfused")
    args = parser.parse_args()

    try:
        import librosa
        import torch
        from transformers import ClapModel, ClapProcessor
    except ImportError as error:
        raise SystemExit("Install with: pip install -e .[clap]") from error

    rows = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    processor = ClapProcessor.from_pretrained(args.model)
    model = ClapModel.from_pretrained(args.model).eval()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)

    for row in rows:
        audio, _ = librosa.load(row["audio_path"], sr=48_000, mono=True)
        inputs = processor(audios=audio, sampling_rate=48_000, return_tensors="pt")
        inputs = {key: value.to(device) for key, value in inputs.items()}
        with torch.inference_mode():
            embedding = model.get_audio_features(**inputs)
            embedding = torch.nn.functional.normalize(embedding, dim=-1)[0]
        row["embedding"] = embedding.cpu().tolist()
        row["embedding_space"] = f"clap:{args.model}"

    Path(args.output).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
