from langgraph.graph import END, StateGraph

from agents import backend_coder_node, frontend_coder_node, project_manager_node, tester_node
from state import AgentState


def _route_after_test(state: AgentState):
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
    graph = StateGraph(AgentState)
    graph.add_node("pm", project_manager_node)
    graph.add_node("frontend", frontend_coder_node)
    graph.add_node("backend", backend_coder_node)
    graph.add_node("tester", tester_node)

    graph.set_entry_point("pm")
    # Sequential execution: PM -> Frontend -> Backend -> Tester
    # Note: Parallel execution can be implemented in future iterations using LangGraph's fan-out pattern
    graph.add_edge("pm", "frontend")
    graph.add_edge("frontend", "backend")
    graph.add_edge("backend", "tester")

    graph.add_conditional_edges("tester", _route_after_test)

    return graph.compile()
