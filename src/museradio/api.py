import os
from contextlib import asynccontextmanager
from pathlib import Path

from .clap import TransformersClapEncoder
from .context import OpenMeteoWeatherProvider, SystemContextProvider
from .domain import FeedbackEvent, FeedbackKind
from .netease import NeteaseGatewayError, NeteaseMusicProvider
from .program import AnthropicProgramPlanner, FallbackProgramPlanner, RuleBasedProgramPlanner
from .provider import CompositeMusicProvider, LocalMusicProvider, PlaybackKind
from .qdrant_store import QdrantVectorStore
from .queue import ProgramQueueBuilder
from .service import MuseRadioService
from .speech import BrowserSpeechProvider, FallbackSpeechProvider, HttpSpeechProvider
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

    class LibraryImportRequest(BaseModel):
        limit: int = Field(default=1000, ge=1, le=10000)
        history_limit: int = Field(default=1000, ge=0, le=10000)

    class InstructionRequest(BaseModel):
        instruction: str = Field(min_length=1, max_length=1000)
        length: int = Field(default=8, ge=1, le=50)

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
    local_provider = LocalMusicProvider.from_json(path)
    netease_base_url = os.getenv("MUSERADIO_NETEASE_BASE_URL")
    netease_provider = (
        NeteaseMusicProvider(
            netease_base_url,
            cookie=os.getenv("MUSERADIO_NETEASE_COOKIE"),
            playback_level=os.getenv("MUSERADIO_NETEASE_LEVEL", "standard"),
        )
        if netease_base_url
        else None
    )
    provider = (
        CompositeMusicProvider([local_provider, netease_provider])
        if netease_provider is not None
        else local_provider
    )
    latitude = os.getenv("MUSERADIO_LATITUDE")
    longitude = os.getenv("MUSERADIO_LONGITUDE")
    weather_provider = (
        OpenMeteoWeatherProvider(
            float(latitude),
            float(longitude),
            location=os.getenv("MUSERADIO_LOCATION", "当前位置"),
        )
        if latitude and longitude
        else None
    )
    context_provider = SystemContextProvider(weather_provider)
    fallback_planner = RuleBasedProgramPlanner()
    anthropic_api_key = os.getenv("MUSERADIO_ANTHROPIC_API_KEY")
    anthropic_model = os.getenv("MUSERADIO_ANTHROPIC_MODEL")
    program_planner = (
        FallbackProgramPlanner(
            AnthropicProgramPlanner(
                anthropic_api_key,
                anthropic_model,
                base_url=os.getenv("MUSERADIO_ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
            ),
            fallback_planner,
        )
        if anthropic_api_key and anthropic_model
        else fallback_planner
    )
    tts_cache_dir = Path(
        os.getenv("MUSERADIO_TTS_CACHE_DIR", PROJECT_ROOT / "data" / "tts")
    ).expanduser().resolve()
    browser_speech = BrowserSpeechProvider()
    tts_endpoint = os.getenv("MUSERADIO_TTS_ENDPOINT")
    speech_provider = (
        FallbackSpeechProvider(
            HttpSpeechProvider(
                tts_endpoint,
                api_key=os.getenv("MUSERADIO_TTS_API_KEY"),
                cache_dir=tts_cache_dir,
            ),
            browser_speech,
        )
        if tts_endpoint
        else browser_speech
    )
    queue_builder = ProgramQueueBuilder(
        speech_provider,
        voice_id=os.getenv("MUSERADIO_TTS_VOICE_ID", "default"),
    )
    service = MuseRadioService(
        provider,
        encoder=encoder,
        vector_store=vector_store,
        state_store=state_store,
        context_provider=context_provider,
        program_planner=program_planner,
        queue_builder=queue_builder,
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

    def netease_connection_status() -> dict[str, object]:
        status: dict[str, object] = {
            "configured": netease_provider is not None,
            "authenticated": False,
        }
        if netease_provider is not None:
            try:
                netease_provider.account_user_id()
                status["authenticated"] = True
            except NeteaseGatewayError as error:
                status["error"] = str(error)
        return status

    @app.get("/health", summary="服务健康检查")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/providers", summary="查看音乐源连接状态")
    def provider_status() -> dict[str, object]:
        return {
            "local": {"configured": True},
            "netease": netease_connection_status(),
        }

    @app.get("/v1/readiness", summary="查看最终产品外部集成就绪状态")
    def integration_readiness() -> dict[str, object]:
        netease_status = netease_connection_status()
        checks = {
            "local_radio": True,
            "netease": netease_status.get("authenticated") is True,
            "weather": weather_provider is not None,
            "ai_planner": bool(anthropic_api_key and anthropic_model),
            "custom_voice": bool(tts_endpoint),
        }
        missing = [name for name, ready in checks.items() if not ready and name != "local_radio"]
        return {
            "ready_for_local_radio": True,
            "ready_for_online_ai_radio": all(checks.values()),
            "checks": checks,
            "missing": missing,
        }

    @app.get(
        "/v1/tracks/{track_id}/audio",
        summary="播放本地曲目音频",
        description="以支持浏览器 Range 请求的文件响应返回当前 Catalog 中的本地音频。",
    )
    def track_audio(track_id: str):
        resource = service.provider.resolve_playback(track_id)
        if not resource:
            raise HTTPException(status_code=404, detail=f"unknown track: {track_id}")
        if resource.kind is PlaybackKind.REMOTE_URL:
            from fastapi.responses import RedirectResponse

            return RedirectResponse(resource.uri, status_code=307)
        audio_path = Path(resource.uri)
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

    @app.get("/v1/speech/{filename}", summary="播放已生成的 DJ 串词音频")
    def speech_audio(filename: str):
        if Path(filename).name != filename or Path(filename).suffix.lower() not in {".mp3", ".wav"}:
            raise HTTPException(status_code=404, detail="unknown speech clip")
        audio_path = (tts_cache_dir / filename).resolve()
        if audio_path.parent != tts_cache_dir.resolve() or not audio_path.is_file():
            raise HTTPException(status_code=404, detail="unknown speech clip")
        media_type = "audio/wav" if audio_path.suffix.lower() == ".wav" else "audio/mpeg"
        return FileResponse(audio_path, media_type=media_type)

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

    @app.post(
        "/v1/users/{user_id}/providers/netease/import",
        summary="从网易云喜欢列表初始化用户画像",
    )
    def import_netease_library(
        user_id: str, request: LibraryImportRequest
    ) -> dict[str, object]:
        if netease_provider is None:
            raise HTTPException(status_code=503, detail="NetEase provider is not configured")
        try:
            liked_tracks = netease_provider.liked_tracks(request.limit)
            recent_tracks = (
                netease_provider.recent_tracks(request.history_limit)
                if request.history_limit
                else []
            )
            profile = service.import_provider_profile(
                user_id, liked_tracks, recent_tracks
            )
        except NeteaseGatewayError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        return {
            "provider": "netease",
            "liked_tracks": len(liked_tracks),
            "history_tracks": len(recent_tracks),
            "known_tracks": len(profile.known_track_ids),
            "artists": len(profile.artist_affinity),
            "genres": len(profile.genre_affinity),
        }

    @app.post(
        "/v1/sessions/{session_id}/instructions",
        summary="使用实时指令调整后续节目",
    )
    def update_instruction(
        session_id: str, request: InstructionRequest
    ) -> dict[str, object]:
        try:
            return service.update_instruction(
                session_id, request.instruction, request.length
            ).to_dict()
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    return app


app = create_app()
