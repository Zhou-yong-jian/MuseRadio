from __future__ import annotations

import pytest

pytest.importorskip("qdrant_client")

from museradio.domain import Track
from museradio.qdrant_store import QdrantVectorStore


def make_track(track_id: str, embedding: list[float]) -> Track:
    return Track(
        track_id=track_id,
        title=track_id,
        artist="test",
        duration_seconds=30,
        embedding=embedding,
        embedding_space="test",
    )


def test_qdrant_upsert_and_search(tmp_path) -> None:
    store = QdrantVectorStore("tracks", path=tmp_path / "qdrant")
    tracks = [
        make_track("near", [1.0, 0.0, 0.0]),
        make_track("middle", [0.7, 0.7, 0.0]),
        make_track("far", [0.0, 1.0, 0.0]),
    ]
    try:
        store.upsert(tracks)
        assert store.count() == 3
        results = store.search([1.0, 0.0, 0.0], limit=2)
    finally:
        store.close()

    assert [track.track_id for track, _ in results] == ["near", "middle"]
    assert results[0][1] == pytest.approx(1.0)


def test_qdrant_rejects_collection_dimension_mismatch(tmp_path) -> None:
    store = QdrantVectorStore("tracks", path=tmp_path / "qdrant")
    try:
        store.upsert([make_track("two-dimensional", [1.0, 0.0])])
        with pytest.raises(ValueError, match="different collection name"):
            store.upsert([make_track("three-dimensional", [1.0, 0.0, 0.0])])
    finally:
        store.close()


def test_qdrant_reuses_persisted_collection_and_attaches_tracks(tmp_path) -> None:
    path = tmp_path / "qdrant"
    tracks = [
        make_track("near", [1.0, 0.0]),
        make_track("far", [0.0, 1.0]),
    ]
    initial = QdrantVectorStore("tracks", path=path)
    initial.upsert(tracks)
    initial.close()

    reused = QdrantVectorStore("tracks", path=path, reuse_existing=True)
    try:
        reused.upsert(tracks)
        results = reused.search([1.0, 0.0], limit=1)
    finally:
        reused.close()

    assert results[0][0].track_id == "near"
