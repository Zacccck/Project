from typing import Dict, List, TypedDict


class AgentState(TypedDict):
    user_prompt: str
    plan: Dict[str, str]
    frontend_code: Dict[str, str]
    backend_code: Dict[str, str]
    error_logs: List[str]
    iteration_count: int
    test_status: str
    last_error_type: str
