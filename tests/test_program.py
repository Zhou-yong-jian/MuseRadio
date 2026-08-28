from __future__ import annotations

from datetime import UTC, datetime

from museradio.context import ContextSnapshot, SystemContextProvider, WeatherSnapshot
from museradio.domain import MusicIntent, UserProfile
from museradio.program import AnthropicProgramPlanner, RuleBasedProgramPlanner


def test_system_context_periods_are_deterministic() -> None:
    provider = SystemContextProvider()

    context = provider.capture(datetime(2026, 8, 29, 22, 0, tzinfo=UTC))

    assert context.period == "晚上"
    assert context.local_hour == 22


def test_rule_planner_uses_weather_and_discovery_without_inventing_tracks() -> None:
    context = ContextSnapshot(
        captured_at=datetime(2026, 8, 29, 20, 0, tzinfo=UTC),
        local_hour=20,
        period="晚上",
        weekday="Saturday",
        weather=WeatherSnapshot("上海", 24.0, 25.0, 61, "小雨", False),
    )
    intent = MusicIntent(
        original_query="安静的新歌", retrieval_query="calm", exploration=0.8
    )

    plan = RuleBasedProgramPlanner().plan(
        intent.original_query, intent, UserProfile("u1"), context
    )

    assert "上海" in plan.opening_script and "小雨" in plan.opening_script
    assert "没听过" in plan.opening_script
    assert plan.segments[0].music_prompt == "calm"


def test_anthropic_plan_json_is_strictly_parsed() -> None:
    plan = AnthropicProgramPlanner._parse_plan(
        """```json
        {"opening_script":"晚上好", "segments":[{"title":"夜色", "duration_minutes":20,
        "music_prompt":"calm electronic", "energy_start":0.2, "energy_end":0.5,
        "dj_script":"接下来慢慢升温"}]}
        ```"""
    )

    assert plan.planner == "anthropic"
    assert plan.segments[0].energy_end == 0.5
