from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from museradio.fma import import_fma_small, write_catalog


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert an extracted FMA-small dataset")
    parser.add_argument("--root", default="datasets/fma", help="directory containing extracted FMA data")
    parser.add_argument("--output", default="datasets/fma/museradio_catalog.json")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    tracks, stats = import_fma_small(
        root / "fma_metadata" / "tracks.csv",
        root / "fma_metadata" / "genres.csv",
        root / "fma_small",
        limit=args.limit,
    )
    write_catalog(tracks, args.output)
    print(json.dumps(asdict(stats), ensure_ascii=False, indent=2))
    print(f"catalog: {Path(args.output).resolve()}")


if __name__ == "__main__":
    main()

