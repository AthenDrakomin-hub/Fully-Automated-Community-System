"""Google Antigravity SDK worker factory (GEMINI_API_KEY + per-account isolation)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

from matrix.adapters.base import BaseAdapter
from matrix.agents.hooks import build_anti_risk_hook
from matrix.agents.tools import build_bridge_tools
from matrix.core.orchestrator import AgentSessionHandle
from matrix.models import AccountSpec, PersonaSpec
from matrix.policy.persona_engine import PersonaEngine
from matrix.policy.rate_limiter import RateLimiter


class _SDKAgentSession:
    """Wraps a google.antigravity.Agent async context for LRU lifecycle management."""

    def __init__(self, agent: Any, conversation_id: str) -> None:
        self._agent = agent
        self._conversation_id = conversation_id

    @property
    def conversation_id(self) -> str:
        return getattr(self._agent, "conversation_id", None) or self._conversation_id

    async def chat(self, prompt: str) -> str:
        response = await self._agent.chat(prompt)
        return await response.text()

    async def close(self) -> None:
        await self._agent.__aexit__(None, None, None)


class AntigravityAgentFactory:
    """Builds isolated LocalAgentConfig instances authenticated via GEMINI_API_KEY."""

    def __init__(
        self,
        adapter: BaseAdapter,
        persona_engine: PersonaEngine,
        rate_limiter: RateLimiter,
        api_key: str | None = None,
        model: str | None = None,
    ) -> None:
        self._adapter = adapter
        self._persona_engine = persona_engine
        self._rate_limiter = rate_limiter
        self._api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self._model = model

    async def open_session(
        self,
        account: AccountSpec,
        persona: PersonaSpec,
        chat_id: str,
        save_dir: str,
        app_data_dir: str,
        conversation_id: str | None,
    ) -> AgentSessionHandle:
        if not self._api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is required for google-antigravity SDK authentication."
            )

        try:
            from google.antigravity import Agent, LocalAgentConfig, types
        except ImportError as exc:
            raise RuntimeError(
                "google-antigravity package is not installed. Run `pip install google-antigravity`."
            ) from exc

        abs_save_dir = str(Path(save_dir).resolve())
        abs_data_dir = str(Path(app_data_dir).resolve())
        tools = build_bridge_tools(self._adapter, account.account_id, chat_id)
        hook = build_anti_risk_hook(
            account=account,
            persona=persona,
            persona_engine=self._persona_engine,
            rate_limiter=self._rate_limiter,
        )

        config_kwargs: dict[str, Any] = {
            "api_key": self._api_key,
            "system_instructions": types.TemplatedSystemInstructions(
                identity=(
                    f"{persona.agents_md}\n\n"
                    f"[Account Context] account_id={account.account_id}, "
                    f"region={account.region.value}, locale={account.locale}, chat_id={chat_id}"
                )
            ),
            "tools": tools,
            "hooks": [hook],
            "save_dir": abs_save_dir,
            "app_data_dir": abs_data_dir,
            "capabilities": types.CapabilitiesConfig(
                agent_behavior=types.AgentBehavior.AUTONOMOUS,
            ),
            "env": {
                "MATRIX_ACCOUNT_ID": account.account_id,
                "MATRIX_REGION": account.region.value,
                "MATRIX_CHAT_ID": chat_id,
            },
        }
        if conversation_id:
            config_kwargs["conversation_id"] = conversation_id
        if self._model:
            config_kwargs["model"] = self._model

        config = LocalAgentConfig(**config_kwargs)
        agent = Agent(config=config)
        await agent.__aenter__()
        resolved_conv_id = getattr(agent, "conversation_id", None) or conversation_id or str(uuid.uuid4())
        return _SDKAgentSession(agent=agent, conversation_id=resolved_conv_id)


class _DryRunSession:
    """In-memory mock session used for --dry-run and unit tests without GEMINI_API_KEY."""

    def __init__(
        self,
        account: AccountSpec,
        persona: PersonaSpec,
        chat_id: str,
        save_dir: str,
        conversation_id: str,
    ) -> None:
        self.account = account
        self.persona = persona
        self.chat_id = chat_id
        self.save_dir = save_dir
        self._conversation_id = conversation_id
        self.closed = False
        self.turn_count = 0

    @property
    def conversation_id(self) -> str:
        return self._conversation_id

    async def chat(self, prompt: str) -> str:
        self.turn_count += 1
        return (
            f"[dry-run:{self.account.account_id}:{self.persona.persona_id}:"
            f"{self.chat_id}:turn={self.turn_count}] {prompt[:80]}"
        )

    async def close(self) -> None:
        self.closed = True


class DryRunMockAgentFactory:
    """Creates lightweight mock sessions preserving save_dir & conversation_id semantics."""

    def __init__(self) -> None:
        self.created_count = 0
        self.sessions: list[_DryRunSession] = []

    async def open_session(
        self,
        account: AccountSpec,
        persona: PersonaSpec,
        chat_id: str,
        save_dir: str,
        app_data_dir: str,
        conversation_id: str | None,
    ) -> AgentSessionHandle:
        self.created_count += 1
        conv_id = conversation_id or f"conv-{account.account_id}-{chat_id}-{uuid.uuid4().hex[:8]}"
        session = _DryRunSession(
            account=account,
            persona=persona,
            chat_id=chat_id,
            save_dir=save_dir,
            conversation_id=conv_id,
        )
        self.sessions.append(session)
        return session
