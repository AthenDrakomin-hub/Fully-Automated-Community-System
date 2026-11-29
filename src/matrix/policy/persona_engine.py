"""Persona loader ensuring a single account shares one persona across all chats."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from matrix.models import AccountSpec, PersonaSpec, RateLimitPolicy


class PersonaEngine:
    """Loads AGENTS.md + persona.yaml and evaluates account-timezone active windows."""

    def __init__(self, personas_dir: Path) -> None:
        self.personas_dir = Path(personas_dir).resolve()
        self._cache: dict[str, PersonaSpec] = {}

    def get_persona(self, persona_id: str) -> PersonaSpec:
        """Return cached PersonaSpec so every chat under an account shares the same persona."""
        cached = self._cache.get(persona_id)
        if cached is not None:
            return cached

        folder = self.personas_dir / persona_id
        yaml_path = folder / "persona.yaml"
        agents_path = folder / "AGENTS.md"

        if not yaml_path.exists():
            spec = PersonaSpec(
                persona_id=persona_id,
                display_name=persona_id,
                agents_md=(
                    agents_path.read_text(encoding="utf-8")
                    if agents_path.exists()
                    else "Be natural, concise, and helpful in group discussions."
                ),
            )
            self._cache[persona_id] = spec
            return spec

        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        agents_md = (
            agents_path.read_text(encoding="utf-8")
            if agents_path.exists()
            else str(raw.get("system_prompt", ""))
        )
        active = raw.get("active_hours", {})
        humanize = raw.get("humanize", {})
        rl = raw.get("rate_limit", {})

        spec = PersonaSpec(
            persona_id=str(raw.get("persona_id", persona_id)),
            display_name=str(raw.get("display_name", persona_id)),
            agents_md=agents_md,
            active_start_hour=int(active.get("start_hour", 9)),
            active_end_hour=int(active.get("end_hour", 23)),
            min_delay_sec=float(humanize.get("min_delay_sec", 1.0)),
            max_delay_sec=float(humanize.get("max_delay_sec", 3.0)),
            reply_probability=float(humanize.get("reply_probability", 0.85)),
            rate_limit=RateLimitPolicy(
                per_minute_max=int(rl.get("per_minute_max", 3)),
                per_hour_max=int(rl.get("per_hour_max", 25)),
                per_day_max=int(rl.get("per_day_max", 120)),
                chat_cooldown_sec=float(rl.get("chat_cooldown_sec", 8.0)),
                circuit_breaker_failures=int(rl.get("circuit_breaker_failures", 3)),
                circuit_breaker_cooldown_sec=float(
                    rl.get("circuit_breaker_cooldown_sec", 600.0)
                ),
            ),
        )
        self._cache[persona_id] = spec
        return spec

    def is_within_active_hours(
        self,
        account: AccountSpec,
        persona: PersonaSpec,
        now_utc: datetime | None = None,
    ) -> bool:
        """Check whether current local hour in account.timezone is inside persona active window."""
        current = now_utc or datetime.now(ZoneInfo("UTC"))
        local_hour = current.astimezone(ZoneInfo(account.timezone)).hour
        start = persona.active_start_hour
        end = persona.active_end_hour
        if start <= end:
            return start <= local_hour < end
        return local_hour >= start or local_hour < end
