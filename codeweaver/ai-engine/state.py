"""
State definition for CodeWeaver LangGraph workflow.
Uses TypedDict for type-safe shared state across agents.
"""

from typing import Any, Dict, List, TypedDict


class AgentState(TypedDict, total=False):
    """
    Shared state passed between agents in the LangGraph workflow.
    
    Attributes:
        user_prompt: Original user request
        plan: Project plan from PM agent (tech stack, file structure, etc.)
        frontend_code: Generated frontend files {filename: code}
        backend_code: Generated backend files {filename: code}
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
    plan: Dict[str, Any]
    
    # Coder Agent outputs
    frontend_code: Dict[str, str]
    backend_code: Dict[str, str]
    
    # QA Agent state
    error_logs: List[str]
    iteration_count: int
    test_status: str
    last_error_type: str
    
    # Final output
    final_output: Dict[str, Any]
    
    # Debugging/observability
    agent_thoughts: List[str]
