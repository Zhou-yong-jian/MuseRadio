from __future__ import annotations

import argparse
import json

from .domain import FeedbackEvent, FeedbackKind
from .provider import LocalMusicProvider
from .service import MuseRadioService


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a MuseRadio session")
    parser.add_argument("query", help="natural-language music request")
    parser.add_argument("--user", default="demo-user")
    parser.add_argument("--length", type=int, default=6)
    parser.add_argument("--catalog", default="data/sample_catalog.json")
    parser.add_argument("--like-first", action="store_true", help="demo feedback and reranking")
    args = parser.parse_args()

    service = MuseRadioService(LocalMusicProvider.from_json(args.catalog))
    result = service.create_radio(args.user, args.query, args.length)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    if args.like_first and result.queue:
        event = FeedbackEvent(result.queue[0].track.track_id, FeedbackKind.LIKE)
        updated = service.submit_feedback(result.session.session_id, event, args.length)
        print("\n--- after like feedback ---")
        print(json.dumps(updated.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

