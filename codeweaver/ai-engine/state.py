"""
CodeWeaver 2.0 — State definition for LangGraph workflow.
Uses TypedDict for type-safe shared state across agents.

Key changes from v1:
- Uses Pydantic models instead of raw dicts
- Supports parallel execution (fan-out/fan-in) for frontend/backend agents
- Added integrator agent state
- Added human-in-the-loop support fields
"""

from __future__ import annotations

from typing import Any, Annotated

from langgraph.graph import add_messages
from typing_extensions import TypedDict


def _merge_dict(left: dict, right: dict) -> dict:
    """Merge two dicts, with right overwriting left for overlapping keys."""
    merged = {**left}
    merged.update(right)
    return merged


def _merge_code_files(left: dict[str, str], right: dict[str, str]) -> dict[str, str]:
    """Merge code file dicts. Right overwrites left for same file paths."""
    merged = {**left}
    merged.update(right)
    return merged


def _concat_thoughts(left: list[str], right: list[str]) -> list[str]:
    """Concatenate thought lists so parallel nodes (frontend + backend) can both append."""
    return [*(left or []), *(right or [])]


class AgentState(TypedDict, total=False):
    """
    Shared state passed between agents in the LangGraph workflow.

    Attributes:
        user_prompt: Original user request
        plan: Project plan from PM agent (structured ProjectPlan dict)
        plan_approved: Whether the user approved the plan (for HITL)
        frontend_code: Generated frontend files {filepath: code_content}
        backend_code: Generated backend files {filepath: code_content}
        integration_report: Report from Integrator agent
        error_logs: List of error messages from failed QA iterations
        iteration_count: Number of QA iterations performed
        test_status: Current test status ("PASS", "FAIL", or "")
        last_error_type: Type of last error ("frontend" or "backend")
        final_output: Complete output when tests pass
        agent_thoughts: List of agent decision explanations for debugging
    """

    # Input
    user_prompt: str

    # PM Agent output
    plan: dict[str, Any]
    plan_approved: bool

    # Coder Agent outputs — use Annotated with merge reducer for parallel fan-in
    frontend_code: Annotated[dict[str, str], _merge_code_files]
    backend_code: Annotated[dict[str, str], _merge_code_files]

    # Integrator Agent output
    integration_report: dict[str, Any]

    # QA Agent state
    error_logs: list[str]
    iteration_count: int
    test_status: str
    last_error_type: str

    # Final output
    final_output: dict[str, Any]

    # Debugging/observability — Annotated so parallel fan-out nodes can each append.
    agent_thoughts: Annotated[list[str], _concat_thoughts]
