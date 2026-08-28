from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass(frozen=True, slots=True)
class SpeechClip:
    text: str
    voice_id: str
    uri: str | None = None
    media_type: str | None = None
    remote: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SpeechProvider(ABC):
    @abstractmethod
    def synthesize(self, text: str, voice_id: str) -> SpeechClip: ...


class BrowserSpeechProvider(SpeechProvider):
    """No-server fallback: the browser speaks the returned text with Web Speech."""

    def synthesize(self, text: str, voice_id: str) -> SpeechClip:
        return SpeechClip(text=text, voice_id=voice_id)


class HttpSpeechProvider(SpeechProvider):
    """Adapter for an authorized hosted or self-hosted voice-cloning gateway.

    The gateway receives ``{"text": ..., "voice_id": ...}`` and may return either audio
    bytes or JSON containing ``audio_url``. This keeps model training and voice rights outside
    the radio orchestration layer.
    """

    def __init__(
        self,
        endpoint: str,
        *,
        api_key: str | None = None,
        cache_dir: str | Path,
        timeout_seconds: float = 60.0,
        public_prefix: str = "/v1/speech",
    ) -> None:
        self.endpoint = endpoint
        self.api_key = api_key
        self.cache_dir = Path(cache_dir)
        self.timeout_seconds = timeout_seconds
        self.public_prefix = public_prefix.rstrip("/")

    def synthesize(self, text: str, voice_id: str) -> SpeechClip:
        digest = hashlib.sha256(f"{voice_id}\0{text}".encode()).hexdigest()
        cached = self.cache_dir / f"{digest}.mp3"
        if cached.is_file():
            return SpeechClip(
                text, voice_id, f"{self.public_prefix}/{cached.name}", "audio/mpeg"
            )
        headers = {"Content-Type": "application/json", "Accept": "audio/*, application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(
            self.endpoint,
            method="POST",
            headers=headers,
            data=json.dumps({"text": text, "voice_id": voice_id}, ensure_ascii=False).encode(),
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                content_type = response.headers.get_content_type()
                payload = response.read()
        except (HTTPError, URLError, TimeoutError) as error:
            raise RuntimeError("speech service is unavailable") from error
        if content_type == "application/json":
            try:
                value = json.loads(payload.decode("utf-8"))
                audio_url = value["audio_url"]
            except (KeyError, TypeError, json.JSONDecodeError) as error:
                raise RuntimeError("speech service returned invalid JSON") from error
            return SpeechClip(text, voice_id, str(audio_url), remote=True)
        if content_type not in {"audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav"}:
            raise RuntimeError(f"speech service returned unsupported content type: {content_type}")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        suffix = ".wav" if content_type in {"audio/wav", "audio/x-wav"} else ".mp3"
        cached = cached.with_suffix(suffix)
        cached.write_bytes(payload)
        return SpeechClip(
            text, voice_id, f"{self.public_prefix}/{cached.name}", content_type
        )


class FallbackSpeechProvider(SpeechProvider):
    def __init__(self, primary: SpeechProvider, fallback: SpeechProvider) -> None:
        self.primary = primary
        self.fallback = fallback

    def synthesize(self, text: str, voice_id: str) -> SpeechClip:
        try:
            return self.primary.synthesize(text, voice_id)
        except RuntimeError:
            return self.fallback.synthesize(text, voice_id)
