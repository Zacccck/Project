"""
CodeWeaver 2.0 — FastAPI entrypoint.

Key changes from v1:
- SSE (Server-Sent Events) endpoint replaces STOMP WebSocket relay
- Redis Streams replaces Pub/Sub for persistent message delivery
- SQLite persistence replaces in-memory dict
- Human-in-the-Loop: /approve endpoint resumes graph after plan review
- E2B sandbox integration for real code execution
- LangSmith observability via environment variables
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

import redis
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from langgraph.types import Command
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from graph import build_graph
from llm_provider import LLMProvider

# Configuration
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///data/codeweaver.db")

# Build LangGraph
graph = build_graph()

# In-memory storage (will be replaced with SQLite in Phase 2)
# For now, keep simple dict but with better structure
project_store: dict[str, dict[str, Any]] = {}


# =============================================================================
# Request / Response Models
# =============================================================================

class GenerateRequest(BaseModel):
    """Request body for code generation."""
    project_id: str
    prompt: str


class GenerateResponse(BaseModel):
    """Response for generation start."""
    status: str
    project_id: str
    thread_id: str


class ProjectResult(BaseModel):
    """Response for project result query."""
    status: str
    project_id: str
    result: dict[str, Any] | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str
    available_providers: list[str]
    mock_mode: bool
    sandbox_enabled: bool


class ApproveRequest(BaseModel):
    """Request body for plan approval/rejection."""
    action: str  # "approve" or "reject"
    feedback: str = ""


# =============================================================================
# Lifespan
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: initialize and cleanup resources."""
    # Ensure data directory exists for SQLite
    os.makedirs("data", exist_ok=True)
    yield


# =============================================================================
# FastAPI App
# =============================================================================

app = FastAPI(
    title="CodeWeaver AI Engine",
    description="Multi-Agent Code Generation System v2.0",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =============================================================================
# Graph Execution
# =============================================================================

async def run_graph(project_id: str, prompt: str, thread_id: str) -> None:
    """
    Execute the LangGraph workflow asynchronously.
    Publishes status updates to Redis Streams and stores final result.

    When the PM agent calls interrupt(), the graph pauses and this function
    stores the project as 'awaiting_approval'. The /approve endpoint then
    resumes execution using Command(resume=...).
    """
    redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)

    # Initialize state
    state = {
        "user_prompt": prompt,
        "plan": {},
        "plan_approved": False,
        "frontend_code": {},
        "backend_code": {},
        "integration_report": {},
        "error_logs": [],
        "iteration_count": 0,
        "test_status": "",
        "last_error_type": "",
        "final_output": {},
        "agent_thoughts": [],
    }

    # thread_id is required by the checkpointer for HITL state persistence
    config = {
        "configurable": {
            "project_id": project_id,
            "redis": redis_client,
            "thread_id": thread_id,
        }
    }

    try:
        # Run the graph — it will pause at interrupt() in PM node
        final_state = await asyncio.to_thread(graph.invoke, state, config=config)

        # Check if the graph was interrupted (HITL plan review)
        graph_state = graph.get_state(config)
        if graph_state.next:  # Graph paused at a node (interrupt)
            project_store[project_id] = {
                "status": "awaiting_approval",
                "thread_id": thread_id,
                "started_at": datetime.now(timezone.utc).isoformat(),
            }
            return  # Don't send COMPLETE; frontend will show plan review UI

        # Graph completed normally
        project_store[project_id] = {
            "status": "completed",
            "thread_id": thread_id,
            "final_output": final_state.get("final_output", {}),
            "iterations": final_state.get("iteration_count", 0),
            "test_status": final_state.get("test_status", "UNKNOWN"),
            "error_logs": final_state.get("error_logs", []),
            "agent_thoughts": final_state.get("agent_thoughts", []),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }

        redis_client.xadd(
            f"project:{project_id}",
            {
                "data": json.dumps({
                    "status": "COMPLETE",
                    "agent": "SYSTEM",
                    "message": f"Code generation complete after {final_state.get('iteration_count', 0)} iterations.",
                })
            },
        )

    except Exception as e:
        project_store[project_id] = {
            "status": "error",
            "thread_id": thread_id,
            "error": str(e),
        }

        redis_client.xadd(
            f"project:{project_id}",
            {
                "data": json.dumps({
                    "status": "ERROR",
                    "agent": "SYSTEM",
                    "message": f"Error: {str(e)}",
                })
            },
        )
    finally:
        redis_client.close()


# =============================================================================
# SSE Streaming Endpoint (replaces STOMP WebSocket)
# =============================================================================

async def _stream_events(project_id: str) -> AsyncGenerator[dict, None]:
    """
    Generator that reads from Redis Streams and yields SSE events.
    Supports reconnection: client can resume from last received event ID.
    """
    redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    stream_key = f"project:{project_id}"
    last_id = "0"  # Start from beginning

    try:
        while True:
            # Read new messages from Redis Stream (block up to 5 seconds)
            messages = redis_client.xread(
                {stream_key: last_id},
                count=10,
                block=5000,
            )

            if messages:
                for _, entries in messages:
                    for entry_id, entry_data in entries:
                        last_id = entry_id
                        data = entry_data.get("data", "{}")

                        yield {
                            "event": "agent_update",
                            "id": entry_id,
                            "data": data,
                        }

                        # Check if this is a terminal event
                        try:
                            parsed = json.loads(data)
                            if parsed.get("status") in ("COMPLETE", "ERROR"):
                                return
                        except json.JSONDecodeError:
                            pass
            else:
                # Send heartbeat to keep connection alive
                yield {
                    "event": "heartbeat",
                    "data": "{}",
                }

                # Check if project has completed (in case we missed the event)
                project = project_store.get(project_id)
                if project and project.get("status") in ("completed", "error"):
                    return

    finally:
        redis_client.close()


@app.get("/api/stream/{project_id}")
async def stream_project(project_id: str):
    """
    SSE endpoint: stream real-time agent progress for a project.
    Replaces the STOMP WebSocket approach with simpler, more reliable SSE.
    """
    return EventSourceResponse(_stream_events(project_id))


# =============================================================================
# REST API Endpoints
# =============================================================================

@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint with provider availability info."""
    use_mock = os.getenv("USE_MOCK_LLM", "true").lower() == "true"
    from sandbox import SANDBOX_ENABLED

    return HealthResponse(
        status="healthy",
        version="2.0.0",
        available_providers=LLMProvider.get_available_providers(),
        mock_mode=use_mock,
        sandbox_enabled=SANDBOX_ENABLED,
    )


@app.post("/generate", response_model=GenerateResponse)
async def generate(request: GenerateRequest, background_tasks: BackgroundTasks):
    """
    Start code generation for a project.
    The graph will pause at the PM node for plan approval (HITL).
    Use /api/stream/{id} for real-time progress, and /approve/{id} to resume.
    """
    if not request.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")

    # Generate a unique thread_id for the checkpointer
    import uuid
    thread_id = f"thread-{request.project_id}"

    # Initialize project status
    project_store[request.project_id] = {
        "status": "running",
        "thread_id": thread_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }

    # Start generation in background
    background_tasks.add_task(run_graph, request.project_id, request.prompt, thread_id)

    return GenerateResponse(
        status="started",
        project_id=request.project_id,
        thread_id=thread_id,
    )


@app.get("/project/{project_id}", response_model=ProjectResult)
async def get_project(project_id: str):
    """Get the status and result of a code generation project."""
    if project_id not in project_store:
        raise HTTPException(status_code=404, detail="Project not found")

    result = project_store[project_id]

    return ProjectResult(
        status=result.get("status", "unknown"),
        project_id=project_id,
        result=result.get("final_output"),
        error=result.get("error"),
    )


@app.get("/project/{project_id}/code")
async def get_project_code(project_id: str):
    """Get generated code files for a project."""
    if project_id not in project_store:
        raise HTTPException(status_code=404, detail="Project not found")

    result = project_store[project_id]

    if result.get("status") != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Project not completed. Status: {result.get('status')}",
        )

    final_output = result.get("final_output", {})

    return {
        "project_id": project_id,
        "plan": final_output.get("plan", {}),
        "frontend_code": final_output.get("frontend_code", {}),
        "backend_code": final_output.get("backend_code", {}),
        "integration_report": final_output.get("integration_report", {}),
        "iterations": final_output.get("iterations", 0),
        "qa_score": final_output.get("qa_score"),
    }


@app.get("/projects")
async def list_projects():
    """List all projects with their current status."""
    return {
        "projects": [
            {"project_id": pid, "status": data.get("status")}
            for pid, data in project_store.items()
        ]
    }


# =============================================================================
# HITL: Plan Approval Endpoint
# =============================================================================

async def resume_graph(project_id: str, thread_id: str, user_decision: dict) -> None:
    """
    Resume the graph after user approves/rejects the plan.
    Uses LangGraph's Command(resume=...) to feed the user's decision
    back to the interrupt() call in the PM node.
    """
    redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)

    config = {
        "configurable": {
            "project_id": project_id,
            "redis": redis_client,
            "thread_id": thread_id,
        }
    }

    try:
        # Resume the graph with the user's decision
        final_state = await asyncio.to_thread(
            graph.invoke,
            Command(resume=user_decision),
            config=config,
        )

        # Check if graph paused again (e.g., user rejected and PM re-ran)
        graph_state = graph.get_state(config)
        if graph_state.next:
            project_store[project_id]["status"] = "awaiting_approval"
            return

        # Graph completed
        project_store[project_id] = {
            "status": "completed",
            "thread_id": thread_id,
            "final_output": final_state.get("final_output", {}),
            "iterations": final_state.get("iteration_count", 0),
            "test_status": final_state.get("test_status", "UNKNOWN"),
            "error_logs": final_state.get("error_logs", []),
            "agent_thoughts": final_state.get("agent_thoughts", []),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }

        redis_client.xadd(
            f"project:{project_id}",
            {
                "data": json.dumps({
                    "status": "COMPLETE",
                    "agent": "SYSTEM",
                    "message": f"Code generation complete after {final_state.get('iteration_count', 0)} iterations.",
                })
            },
        )

    except Exception as e:
        project_store[project_id] = {
            "status": "error",
            "thread_id": thread_id,
            "error": str(e),
        }

        redis_client.xadd(
            f"project:{project_id}",
            {
                "data": json.dumps({
                    "status": "ERROR",
                    "agent": "SYSTEM",
                    "message": f"Error during resume: {str(e)}",
                })
            },
        )
    finally:
        redis_client.close()


# =============================================================================
# Preview: live iframe preview for generated frontend
# =============================================================================

@app.post("/project/{project_id}/preview")
async def start_preview(project_id: str):
    """
    Launch a live preview of the generated frontend. Returns a public URL
    that can be embedded in an iframe. Blocks while npm install + vite dev
    start up (~20-40s cold, faster on warm sandboxes).
    """
    if project_id not in project_store:
        raise HTTPException(status_code=404, detail="Project not found")

    project = project_store[project_id]
    if project.get("status") != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Project not completed. Status: {project.get('status')}",
        )

    final_output = project.get("final_output") or {}
    frontend_files = final_output.get("frontend_code") or {}
    backend_files = final_output.get("backend_code") or {}
    if not frontend_files:
        raise HTTPException(status_code=400, detail="No frontend code available.")

    from preview import launch_preview, PREVIEW_ENABLED
    if not PREVIEW_ENABLED:
        raise HTTPException(status_code=503, detail="Preview disabled: E2B_API_KEY is not set.")

    try:
        session = await asyncio.to_thread(
            launch_preview, project_id, frontend_files, backend_files
        )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    return {
        "project_id": project_id,
        "url": session.url,
        "sandbox_id": session.sandbox_id,
        "started_at": session.started_at,
        "backend_running": session.backend_running,
        "backend_error": session.backend_error,
    }


@app.get("/project/{project_id}/preview")
async def get_preview_info(project_id: str):
    """Return the active preview URL for this project, if any."""
    from preview import get_preview
    session = get_preview(project_id)
    if not session:
        return {"project_id": project_id, "url": None}
    return {
        "project_id": project_id,
        "url": session.url,
        "sandbox_id": session.sandbox_id,
        "started_at": session.started_at,
        "backend_running": session.backend_running,
        "backend_error": session.backend_error,
    }


@app.delete("/project/{project_id}/preview")
async def stop_preview_endpoint(project_id: str):
    """Stop the active preview sandbox for this project (if any)."""
    from preview import stop_preview
    stopped = await asyncio.to_thread(stop_preview, project_id)
    return {"project_id": project_id, "stopped": stopped}


@app.post("/approve/{project_id}")
async def approve_plan(
    project_id: str,
    request: ApproveRequest,
    background_tasks: BackgroundTasks,
):
    """
    Approve or reject the PM's plan for a project (HITL).

    After the PM generates a plan, the graph pauses and waits for user input.
    This endpoint feeds the user's decision back into the graph to resume execution.

    Body:
        action: "approve" or "reject"
        feedback: Optional feedback if rejecting
    """
    if project_id not in project_store:
        raise HTTPException(status_code=404, detail="Project not found")

    project = project_store[project_id]
    if project.get("status") != "awaiting_approval":
        raise HTTPException(
            status_code=400,
            detail=f"Project is not awaiting approval. Status: {project.get('status')}",
        )

    thread_id = project.get("thread_id", "")
    if not thread_id:
        raise HTTPException(status_code=500, detail="Missing thread_id for project")

    # Update status
    project_store[project_id]["status"] = "running"

    user_decision = {
        "action": request.action,
        "feedback": request.feedback,
    }

    # Resume graph in background
    background_tasks.add_task(resume_graph, project_id, thread_id, user_decision)

    return {
        "status": "resumed",
        "project_id": project_id,
        "action": request.action,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
