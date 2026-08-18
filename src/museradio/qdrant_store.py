from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .domain import Track, Vector
from .vector import VectorStore


class QdrantVectorStore(VectorStore):
    """Qdrant-backed vector store for local persistence or a remote server."""

    def __init__(
        self,
        collection_name: str,
        *,
        path: str | Path | None = None,
        url: str | None = None,
        api_key: str | None = None,
        batch_size: int = 256,
        reuse_existing: bool = False,
    ) -> None:
        try:
            from qdrant_client import QdrantClient
        except ImportError as error:
            raise RuntimeError(
                "Install MuseRadio with the 'vector' extra to use Qdrant"
            ) from error

        if bool(path) == bool(url):
            raise ValueError("configure exactly one of Qdrant path or URL")
        self.collection_name = collection_name
        self.batch_size = batch_size
        self.reuse_existing = reuse_existing
        self._tracks: dict[str, Track] = {}
        self._client = (
            QdrantClient(url=url, api_key=api_key)
            if url
            else QdrantClient(path=str(Path(path).expanduser().resolve()))
        )

    @staticmethod
    def _point_id(track_id: str) -> str:
        return str(uuid5(NAMESPACE_URL, f"museradio:{track_id}"))

    def _ensure_collection(self, dimensions: int) -> None:
        from qdrant_client import models

        if not self._client.collection_exists(self.collection_name):
            self._client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=dimensions,
                    distance=models.Distance.COSINE,
                ),
            )
            return

        vectors = self._client.get_collection(self.collection_name).config.params.vectors
        stored_dimensions = getattr(vectors, "size", None)
        if stored_dimensions != dimensions:
            raise ValueError(
                f"Qdrant collection {self.collection_name!r} has {stored_dimensions} dimensions, "
                f"but the current encoder produces {dimensions}; use a different collection name"
            )

    def upsert(self, tracks: Iterable[Track]) -> None:
        from qdrant_client import models

        rows = list(tracks)
        if not rows:
            return
        for track in rows:
            if track.embedding is None:
                raise ValueError(f"track {track.track_id!r} has no embedding")
        dimensions = len(rows[0].embedding or [])
        if not dimensions:
            raise ValueError("track embeddings must not be empty")
        if any(len(track.embedding or []) != dimensions for track in rows):
            raise ValueError("all track embeddings must have the same dimensions")

        self._ensure_collection(dimensions)
        self._tracks.update((track.track_id, track) for track in rows)
        if self.reuse_existing and self.count() == len(rows):
            return
        for offset in range(0, len(rows), self.batch_size):
            batch = rows[offset : offset + self.batch_size]
            points = [
                models.PointStruct(
                    id=self._point_id(track.track_id),
                    vector=track.embedding,
                    payload={"track_id": track.track_id},
                )
                for track in batch
            ]
            self._client.upsert(self.collection_name, points=points, wait=True)

    def search(self, query: Vector, limit: int) -> list[tuple[Track, float]]:
        if not self._tracks or limit <= 0:
            return []
        response = self._client.query_points(
            collection_name=self.collection_name,
            query=query,
            limit=limit,
            with_payload=True,
        )
        results: list[tuple[Track, float]] = []
        for point in response.points:
            track_id = (point.payload or {}).get("track_id")
            track = self._tracks.get(str(track_id))
            if track is not None:
                results.append((track, float(point.score)))
        return results

    def close(self) -> None:
        self._client.close()

    def count(self) -> int:
        points_count = self._client.get_collection(self.collection_name).points_count
        return int(points_count or 0)
