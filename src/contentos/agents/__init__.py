"""Agent factory, role policy and the reusable gate subgraph.

``build_agent(role)`` is the only supported construction path.  The policies in
:mod:`contentos.agents.policy` are the reviewable table of models, tools,
middleware and limits.  :func:`contentos.agents.gate_graph.build_gate_subgraph`
is the one gate shape used by every stage.
"""

from contentos.agents.factory import build_agent
from contentos.agents.gate_graph import GateState, build_gate_subgraph
from contentos.agents.manager import (
    ManagerDecision,
    ManagerRun,
    build_manager,
    manager_system_prompt,
    run_manager,
)
from contentos.agents.policy import (
    ROLE_POLICIES,
    RolePolicy,
    assert_no_trifecta,
    canonical_role,
    policy_for,
    policy_table,
)

__all__ = [
    "ROLE_POLICIES",
    "GateState",
    "ManagerDecision",
    "ManagerRun",
    "RolePolicy",
    "assert_no_trifecta",
    "build_agent",
    "build_gate_subgraph",
    "build_manager",
    "canonical_role",
    "manager_system_prompt",
    "policy_for",
    "policy_table",
    "run_manager",
]
