"""Google Antigravity SDK integration: tools, hooks, worker factory, swarm coord."""

from matrix.agents.hooks import build_anti_risk_hook
from matrix.agents.swarm_coord import build_swarm_coordinator_config, plan_matrix_campaign
from matrix.agents.tools import build_bridge_tools
from matrix.agents.worker import AntigravityAgentFactory, DryRunMockAgentFactory

__all__ = [
    "AntigravityAgentFactory",
    "DryRunMockAgentFactory",
    "build_anti_risk_hook",
    "build_bridge_tools",
    "build_swarm_coordinator_config",
    "plan_matrix_campaign",
]
