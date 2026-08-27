import os
from contextlib import asynccontextmanager
from pathlib import Path

from .clap import TransformersClapEncoder
from .domain import FeedbackEvent, FeedbackKind
from .provider import LocalMusicProvider
from .qdrant_store import QdrantVectorStore
from .service import MuseRadioService
from .state import RadioStateStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG = PROJECT_ROOT / "data" / "sample_catalog.json"


def create_app(
    catalog_path: str | Path | None = None,
    state_store: RadioStateStore | None = None,
):
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import FileResponse
        from pydantic import BaseModel, Field
    except ImportError as error:
        raise RuntimeError("Install MuseRadio with the 'api' extra to run FastAPI") from error

    class RadioRequest(BaseModel):
        user_id: str = Field(
            min_length=1,
            max_length=255,
            description="用户唯一标识，用于读取和更新该用户的长期音乐偏好。",
            examples=["demo-user"],
        )
        query: str = Field(
            min_length=1,
            description="用户用自然语言描述的音乐需求。",
            examples=["今晚写论文，想听安静的钢琴和轻电子，后面慢慢有精神"],
        )
        length: int = Field(
            default=8,
            ge=1,
            le=50,
            description="本次创建的播放队列包含多少首歌曲，取值范围为 1–50。",
            examples=[8],
        )

    class FeedbackRequest(BaseModel):
        event_id: str | None = Field(
            default=None,
            min_length=1,
            max_length=255,
            description="客户端生成的幂等键；重试同一反馈时应复用该值。",
            examples=["feedback-01"],
        )
        track_id: str = Field(
            description="发生反馈的歌曲 ID，应来自当前 Session 的推荐结果。",
            examples=["t01"],
        )
        kind: FeedbackKind = Field(
            description="反馈类型：like=点赞，skip=跳过，complete=完播，listen=一般播放。",
            examples=[FeedbackKind.LIKE],
        )
        listened_seconds: float | None = Field(
            default=None,
            ge=0,
            description="实际播放秒数；目前用于记录，后续可用于推导隐式反馈强度。",
            examples=[120],
        )
        length: int = Field(
            default=8,
            ge=1,
            le=50,
            description="提交反馈后，希望重新返回的后续播放队列长度，取值范围为 1–50。",
            examples=[8],
        )

    configured_catalog = os.getenv("MUSERADIO_CATALOG")
    path = Path(catalog_path or configured_catalog or DEFAULT_CATALOG).expanduser().resolve()
    encoder_name = os.getenv("MUSERADIO_ENCODER", "hashing").lower()
    clap_offline = os.getenv("MUSERADIO_CLAP_OFFLINE", "0").lower() in {"1", "true", "yes"}
    clap_device = os.getenv("MUSERADIO_CLAP_DEVICE", "auto").lower()
    clap_model = os.getenv("MUSERADIO_CLAP_MODEL", "laion/clap-htsat-unfused")
    encoder = (
        TransformersClapEncoder(
            clap_model,
            device=clap_device,
            local_files_only=clap_offline,
        )
        if encoder_name == "clap"
        else None
    )
    vector_store_name = os.getenv("MUSERADIO_VECTOR_STORE", "memory").lower()
    if vector_store_name == "qdrant":
        qdrant_url = os.getenv("MUSERADIO_QDRANT_URL")
        qdrant_path = os.getenv("MUSERADIO_QDRANT_PATH")
        vector_store = QdrantVectorStore(
            collection_name=os.getenv("MUSERADIO_QDRANT_COLLECTION", "museradio_tracks"),
            path=None if qdrant_url else qdrant_path or PROJECT_ROOT / "datasets" / "qdrant",
            url=qdrant_url,
            api_key=os.getenv("MUSERADIO_QDRANT_API_KEY"),
            reuse_existing=os.getenv("MUSERADIO_QDRANT_REUSE_EXISTING", "1").lower()
            in {"1", "true", "yes"},
        )
    elif vector_store_name == "memory":
        vector_store = None
    else:
        raise ValueError(
            f"unsupported MUSERADIO_VECTOR_STORE={vector_store_name!r}; use 'memory' or 'qdrant'"
        )
    configured_database_url = os.getenv("MUSERADIO_DATABASE_URL")
    if state_store is None and configured_database_url:
        from .persistence import SqlAlchemyRadioStateStore

        state_store = SqlAlchemyRadioStateStore(
            configured_database_url,
            create_schema=os.getenv("MUSERADIO_DATABASE_AUTO_CREATE", "0").lower()
            in {"1", "true", "yes"},
        )
    service = MuseRadioService(
        LocalMusicProvider.from_json(path),
        encoder=encoder,
        vector_store=vector_store,
        state_store=state_store,
    )

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            service.close()

    app = FastAPI(title="MuseRadio API", version="0.1.0", lifespan=lifespan)
    cors_origins = [
        origin.strip()
        for origin in os.getenv(
            "MUSERADIO_CORS_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000",
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
        expose_headers=["Accept-Ranges", "Content-Length", "Content-Range"],
    )

    @app.get("/health", summary="服务健康检查")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(
        "/v1/tracks/{track_id}/audio",
        summary="播放本地曲目音频",
        description="以支持浏览器 Range 请求的文件响应返回当前 Catalog 中的本地音频。",
    )
    def track_audio(track_id: str):
        playable_uri = service.provider.playable_uri(track_id)
        if not playable_uri:
            raise HTTPException(status_code=404, detail=f"unknown track: {track_id}")
        audio_path = Path(playable_uri)
        if not audio_path.is_file():
            raise HTTPException(status_code=404, detail=f"audio file unavailable: {track_id}")
        media_types = {
            ".mp3": "audio/mpeg",
            ".wav": "audio/wav",
            ".flac": "audio/flac",
            ".ogg": "audio/ogg",
            ".m4a": "audio/mp4",
        }
        return FileResponse(audio_path, media_type=media_types.get(audio_path.suffix.lower()))

    @app.post(
        "/v1/radio",
        summary="根据自然语言创建音乐电台",
        description="解析音乐意图，完成语义召回、个性化排序和播放序列规划。",
    )
    def create_radio(request: RadioRequest) -> dict[str, object]:
        try:
            return service.create_radio(request.user_id, request.query, request.length).to_dict()
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.post(
        "/v1/sessions/{session_id}/feedback",
        summary="提交歌曲反馈并重排后续队列",
        description="使用点赞、跳过或完播等反馈更新偏好，并返回新的后续播放队列。",
    )
    def feedback(session_id: str, request: FeedbackRequest) -> dict[str, object]:
        try:
            event = FeedbackEvent(
                request.track_id,
                request.kind,
                request.listened_seconds,
                **({"event_id": request.event_id} if request.event_id else {}),
            )
            return service.submit_feedback(session_id, event, request.length).to_dict()
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    return app


app = create_app()
