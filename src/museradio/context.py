from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

WMO_DESCRIPTIONS = {
    0: "晴朗",
    1: "大部晴朗",
    2: "局部多云",
    3: "阴天",
    45: "有雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "较强毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    80: "小阵雨",
    81: "阵雨",
    82: "强阵雨",
    95: "雷雨",
    96: "雷雨伴小冰雹",
    99: "雷雨伴冰雹",
}


@dataclass(frozen=True, slots=True)
class WeatherSnapshot:
    location: str
    temperature_c: float
    apparent_temperature_c: float | None
    weather_code: int
    description: str
    is_day: bool | None


@dataclass(frozen=True, slots=True)
class ContextSnapshot:
    captured_at: datetime
    local_hour: int
    period: str
    weekday: str
    weather: WeatherSnapshot | None = None

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["captured_at"] = self.captured_at.isoformat()
        return value


class WeatherProvider(ABC):
    @abstractmethod
    def current(self) -> WeatherSnapshot: ...


class OpenMeteoWeatherProvider(WeatherProvider):
    def __init__(
        self,
        latitude: float,
        longitude: float,
        *,
        location: str,
        timeout_seconds: float = 5.0,
        cache_minutes: int = 15,
    ) -> None:
        self.latitude = latitude
        self.longitude = longitude
        self.location = location
        self.timeout_seconds = timeout_seconds
        self.cache_duration = timedelta(minutes=cache_minutes)
        self._cached: tuple[datetime, WeatherSnapshot] | None = None

    def current(self) -> WeatherSnapshot:
        now = datetime.now(UTC)
        if self._cached is not None and now - self._cached[0] < self.cache_duration:
            return self._cached[1]
        query = urlencode(
            {
                "latitude": self.latitude,
                "longitude": self.longitude,
                "current": (
                    "temperature_2m,apparent_temperature,weather_code,is_day"
                ),
                "timezone": "auto",
            }
        )
        url = f"https://api.open-meteo.com/v1/forecast?{query}"
        try:
            with urlopen(
                Request(url, headers={"User-Agent": "MuseRadio/0.1"}),
                timeout=self.timeout_seconds,
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
            raise RuntimeError("weather service is unavailable") from error
        current = payload.get("current")
        if not isinstance(current, dict):
            raise TypeError("weather service returned no current conditions")
        code = int(current.get("weather_code", -1))
        snapshot = WeatherSnapshot(
            location=self.location,
            temperature_c=float(current["temperature_2m"]),
            apparent_temperature_c=(
                float(current["apparent_temperature"])
                if current.get("apparent_temperature") is not None
                else None
            ),
            weather_code=code,
            description=WMO_DESCRIPTIONS.get(code, "天气状况未知"),
            is_day=(bool(current["is_day"]) if current.get("is_day") is not None else None),
        )
        self._cached = (now, snapshot)
        return snapshot


class SystemContextProvider:
    def __init__(self, weather_provider: WeatherProvider | None = None) -> None:
        self.weather_provider = weather_provider

    @staticmethod
    def _period(hour: int) -> str:
        if 5 <= hour < 9:
            return "清晨"
        if 9 <= hour < 12:
            return "上午"
        if 12 <= hour < 14:
            return "中午"
        if 14 <= hour < 18:
            return "下午"
        if 18 <= hour < 23:
            return "晚上"
        return "深夜"

    def capture(self, now: datetime | None = None) -> ContextSnapshot:
        current_time = now or datetime.now().astimezone()
        weather = None
        if self.weather_provider is not None:
            try:
                weather = self.weather_provider.current()
            except (RuntimeError, TypeError):
                weather = None
        return ContextSnapshot(
            captured_at=current_time,
            local_hour=current_time.hour,
            period=self._period(current_time.hour),
            weekday=current_time.strftime("%A"),
            weather=weather,
        )
