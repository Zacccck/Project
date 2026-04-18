"""
CodeWeaver 2.0 — LangGraph workflow definition.

Key changes from v1:
- Parallel execution: Frontend and Backend agents run concurrently (fan-out from PM)
- New Integrator node: fan-in point that checks API consistency
- Conditional routing after QA with max 3 iterations
- MemorySaver checkpointer for Human-in-the-Loop state persistence
- interrupt() in PM node pauses graph for plan approval
"""

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from agents import (
    backend_coder_node,
    frontend_coder_node,
    integrator_node,
    project_manager_node,
    tester_node,
)
from state import AgentState


def _route_after_test(state: AgentState):
    """Route after QA testing: PASS → END, FAIL → retry the failing agent."""
    status = state.get("test_status", "")
    if status == "PASS":
        return END
    if status == "FAIL":
        if state.get("iteration_count", 0) >= 3:
            return END
        if state.get("last_error_type") == "frontend":
            return "frontend"
        return "backend"
    return END


def build_graph():
    """
    Build the CodeWeaver agent workflow graph.

    Workflow:
        PM → (interrupt: user approval) → [Frontend, Backend] (parallel) → Integrator → QA
              ↑___(FAIL: frontend)___↓                                       ↑__________↓
              ↑___(FAIL: backend)____↓

    The PM node uses LangGraph's `interrupt()` to pause the graph and wait
    for user approval of the project plan. The graph state is persisted via
    the MemorySaver checkpointer, allowing it to resume when the user responds.

    QA can route back to either Frontend or Backend agent for fixes,
    with a maximum of 3 iterations before returning best-effort code.
    """
    graph = StateGraph(AgentState)

    # Register nodes
    graph.add_node("pm", project_manager_node)
    graph.add_node("frontend", frontend_coder_node)
    graph.add_node("backend", backend_coder_node)
    graph.add_node("integrator", integrator_node)
    graph.add_node("tester", tester_node)

    # Set entry point
    graph.set_entry_point("pm")

    # PM → Frontend AND Backend (parallel fan-out)
    graph.add_edge("pm", "frontend")
    graph.add_edge("pm", "backend")

    # Frontend AND Backend → Integrator (fan-in)
    graph.add_edge("frontend", "integrator")
    graph.add_edge("backend", "integrator")

    # Integrator → QA
    graph.add_edge("integrator", "tester")

    # QA → conditional routing (PASS→END, FAIL→frontend/backend)
    graph.add_conditional_edges("tester", _route_after_test)

    # Compile with MemorySaver checkpointer for HITL state persistence
    # MemorySaver stores graph state in memory so the graph can pause
    # at interrupt() and resume when the user approves/rejects
    checkpointer = MemorySaver()

    return graph.compile(checkpointer=checkpointer)
