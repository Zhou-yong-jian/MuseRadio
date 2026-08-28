from __future__ import annotations

import re
from abc import ABC, abstractmethod

from .domain import MusicIntent

LEXICON: dict[str, dict[str, tuple[str, ...]]] = {
    "moods": {
        "calm": ("安静", "平静", "舒缓", "放松", "calm", "quiet", "relax"),
        "focused": ("专注", "学习", "写代码", "论文", "focused", "study", "coding"),
        "dreamy": ("梦幻", "朦胧", "dreamy", "ethereal"),
        "uplifting": ("振奋", "有力量", "有精神", "uplifting", "powerful"),
        "melancholic": ("忧郁", "伤感", "melancholic", "sad"),
        "happy": ("开心", "快乐", "愉快", "happy", "joyful"),
    },
    "genres": {
        "ambient": ("氛围", "环境音乐", "ambient"),
        "electronic": ("电子", "electronic", "synthwave"),
        "classical": ("古典", "classical"),
        "jazz": ("爵士", "jazz"),
        "rock": ("摇滚", "rock"),
        "folk": ("民谣", "folk"),
        "lofi": ("低保真", "lo-fi", "lofi"),
    },
    "instruments": {
        "piano": ("钢琴", "piano"),
        "synth": ("合成器", "synth"),
        "guitar": ("吉他", "guitar"),
        "strings": ("弦乐", "strings", "violin"),
        "saxophone": ("萨克斯", "saxophone"),
    },
    "scenes": {
        "study": ("学习", "论文", "写代码", "study", "coding"),
        "drive": ("开车", "驾驶", "drive", "driving"),
        "sleep": ("睡觉", "助眠", "sleep"),
        "workout": ("运动", "健身", "跑步", "workout", "running"),
        "cafe": ("咖啡馆", "咖啡厅", "cafe"),
    },
}

AVOID_TERMS: dict[str, tuple[str, ...]] = {
    "aggressive": ("不要太吵", "不要吵", "不吵", "不要激烈", "not aggressive", "not loud"),
    "sleepy": ("不能太催眠", "不要催眠", "不困", "not sleepy"),
    "very sad": ("不要太悲伤", "不要太压抑", "not too sad"),
    "heavy": ("不要太重", "not heavy"),
}


class IntentParser(ABC):
    @abstractmethod
    def parse(self, query: str) -> MusicIntent: ...


class RuleBasedIntentParser(IntentParser):
    """Deterministic fallback. A production LLM parser should implement the same port."""

    def _extract(self, query: str, section: str) -> list[str]:
        lowered = query.lower()
        return [
            canonical
            for canonical, phrases in LEXICON[section].items()
            if any(phrase in lowered for phrase in phrases)
        ]

    def parse(self, query: str) -> MusicIntent:
        query = query.strip()
        if not query:
            raise ValueError("music intent query must not be empty")

        moods = self._extract(query, "moods")
        genres = self._extract(query, "genres")
        instruments = self._extract(query, "instruments")
        scenes = self._extract(query, "scenes")
        lowered = query.lower()
        avoid = [key for key, phrases in AVOID_TERMS.items() if any(p in lowered for p in phrases)]

        calm_requested = any(
            term in lowered for term in ("安静", "舒缓", "低能量", "calm", "quiet")
        )
        energetic_requested = any(
            term in lowered for term in ("有力量", "有精神", "振奋", "powerful", "energetic")
        )
        building_requested = any(
            term in lowered for term in ("越来越", "慢慢", "渐强", "build", "building")
        )
        energy_start, energy_end = 0.4, 0.6
        if calm_requested:
            energy_start = 0.25
            energy_end = 0.4
        if energetic_requested:
            energy_start = 0.25 if calm_requested and building_requested else 0.55
            energy_end = 0.78
        if building_requested:
            energy_end = max(energy_start + 0.3, 0.65)
        if "睡" in lowered and "不要" not in lowered and "不能" not in lowered:
            energy_start, energy_end = 0.1, 0.2

        tempo_min = tempo_max = None
        match = re.search(r"(\d{2,3})\s*(?:-|到|~)\s*(\d{2,3})\s*bpm", lowered)
        if match:
            tempo_min, tempo_max = int(match.group(1)), int(match.group(2))

        positive = [*moods, *genres, *instruments]
        if scenes:
            positive.append(scenes[0])
        retrieval_query = " ".join(positive) if positive else query
        if avoid:
            retrieval_query += " avoid " + " ".join(avoid)

        exploration = 0.2
        if any(
            term in lowered
            for term in ("没听过", "陌生", "发现新", "新歌", "unheard", "discover")
        ):
            exploration = 0.8
        elif any(term in lowered for term in ("熟悉", "收藏", "常听", "familiar", "favorites")):
            exploration = 0.05

        return MusicIntent(
            original_query=query,
            moods=moods,
            genres=genres,
            instruments=instruments,
            energy_start=energy_start,
            energy_end=energy_end,
            tempo_min=tempo_min,
            tempo_max=tempo_max,
            scene=scenes[0] if scenes else None,
            avoid=avoid,
            exploration=exploration,
            retrieval_query=retrieval_query,
        )
