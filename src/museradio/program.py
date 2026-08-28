from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .context import ContextSnapshot
from .domain import MusicIntent, UserProfile


@dataclass(frozen=True, slots=True)
class RadioSegment:
    title: str
    duration_minutes: int
    music_prompt: str
    energy_start: float
    energy_end: float
    dj_script: str | None = None


@dataclass(frozen=True, slots=True)
class RadioPlan:
    opening_script: str
    segments: list[RadioSegment] = field(default_factory=list)
    planner: str = "rules"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ProgramPlanner(ABC):
    @abstractmethod
    def plan(
        self,
        query: str,
        intent: MusicIntent,
        user: UserProfile,
        context: ContextSnapshot,
    ) -> RadioPlan: ...


class FallbackProgramPlanner(ProgramPlanner):
    def __init__(self, primary: ProgramPlanner, fallback: ProgramPlanner) -> None:
        self.primary = primary
        self.fallback = fallback

    def plan(
        self,
        query: str,
        intent: MusicIntent,
        user: UserProfile,
        context: ContextSnapshot,
    ) -> RadioPlan:
        try:
            return self.primary.plan(query, intent, user, context)
        except (RuntimeError, TypeError):
            return self.fallback.plan(query, intent, user, context)


class RuleBasedProgramPlanner(ProgramPlanner):
    def plan(
        self,
        query: str,
        intent: MusicIntent,
        user: UserProfile,
        context: ContextSnapshot,
    ) -> RadioPlan:
        weather_text = ""
        if context.weather is not None:
            weather_text = (
                f"，{context.weather.location}现在{context.weather.description}，"
                f"{context.weather.temperature_c:g}度"
            )
        discovery = "，也会穿插一些你可能没听过的声音" if intent.exploration >= 0.5 else ""
        opening = (
            f"{context.period}好，这里是 MuseRadio{weather_text}。"
            f"接下来按照你的想法，准备了一段{query}的音乐旅程{discovery}。"
        )
        return RadioPlan(
            opening_script=opening,
            segments=[
                RadioSegment(
                    title="此刻的声音",
                    duration_minutes=30,
                    music_prompt=intent.retrieval_query,
                    energy_start=intent.energy_start,
                    energy_end=intent.energy_end,
                )
            ],
        )


class AnthropicProgramPlanner(ProgramPlanner):
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str = "https://api.anthropic.com",
        timeout_seconds: float = 30.0,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def _request(self, body: dict[str, Any]) -> dict[str, Any]:
        request = Request(
            f"{self.base_url}/v1/messages",
            method="POST",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
            raise RuntimeError("AI program planner is unavailable") from error
        if not isinstance(payload, dict):
            raise TypeError("AI program planner returned invalid JSON")
        return payload

    def plan(
        self,
        query: str,
        intent: MusicIntent,
        user: UserProfile,
        context: ContextSnapshot,
    ) -> RadioPlan:
        prompt = {
            "listener_request": query,
            "music_intent": intent.to_dict(),
            "context": context.to_dict(),
            "taste": {
                "favorite_artists": sorted(
                    user.artist_affinity, key=user.artist_affinity.get, reverse=True
                )[:20],
                "favorite_genres": sorted(
                    user.genre_affinity, key=user.genre_affinity.get, reverse=True
                )[:10],
                "exploration_ratio": user.exploration_ratio,
            },
        }
        body = {
            "model": self.model,
            "max_tokens": 1200,
            "system": (
                "你是 MuseRadio 节目策划。只输出 JSON，不要指定具体歌曲，不要编造天气。"
                "输出 opening_script 和 segments；每个 segment 包含 title、duration_minutes、"
                "music_prompt、energy_start、energy_end、dj_script。串词简洁自然。"
            ),
            "messages": [
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}
            ],
        }
        response = self._request(body)
        blocks = response.get("content")
        text = "".join(
            str(block.get("text", ""))
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ) if isinstance(blocks, list) else ""
        return self._parse_plan(text)

    @staticmethod
    def _parse_plan(text: str) -> RadioPlan:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
        try:
            value = json.loads(cleaned)
            segments = [
                RadioSegment(
                    title=str(item["title"]),
                    duration_minutes=max(1, int(item["duration_minutes"])),
                    music_prompt=str(item["music_prompt"]),
                    energy_start=min(1.0, max(0.0, float(item["energy_start"]))),
                    energy_end=min(1.0, max(0.0, float(item["energy_end"]))),
                    dj_script=(str(item["dj_script"]) if item.get("dj_script") else None),
                )
                for item in value["segments"]
            ]
            if not segments:
                raise ValueError("plan has no segments")
            return RadioPlan(str(value["opening_script"]), segments, planner="anthropic")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise RuntimeError("AI program planner returned an invalid plan") from error
