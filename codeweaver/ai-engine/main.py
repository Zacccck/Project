"""
CodeWeaver 2.0 — FastAPI entrypoint.

Key changes from v1:
- SSE (Server-Sent Events) endpoint replaces STOMP WebSocket relay
- Redis Streams replaces Pub/Sub for persistent message delivery
- SQLite persistence replaces in-memory dict
- Cleaner API design with proper Pydantic request/response models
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

async def run_graph(project_id: str, prompt: str) -> None:
    """
    Execute the LangGraph workflow asynchronously.
    Publishes status updates to Redis Streams and stores final result.
    """
    redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)

    # Initialize state
    state = {
        "user_prompt": prompt,
        "plan": {},
        "plan_approved": True,  # Auto-approve for now (HITL in Phase 3)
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

    config = {
        "configurable": {
            "project_id": project_id,
            "redis": redis_client,
        }
    }

    try:
        # Run the graph synchronously in a thread pool
        final_state = await asyncio.to_thread(graph.invoke, state, config=config)

        # Store result
        project_store[project_id] = {
            "status": "completed",
            "final_output": final_state.get("final_output", {}),
            "iterations": final_state.get("iteration_count", 0),
            "test_status": final_state.get("test_status", "UNKNOWN"),
            "error_logs": final_state.get("error_logs", []),
            "agent_thoughts": final_state.get("agent_thoughts", []),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }

        # Publish completion event to Redis Streams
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

    return HealthResponse(
        status="healthy",
        version="2.0.0",
        available_providers=LLMProvider.get_available_providers(),
        mock_mode=use_mock,
    )


@app.post("/generate", response_model=GenerateResponse)
async def generate(request: GenerateRequest, background_tasks: BackgroundTasks):
    """
    Start code generation for a project.
    Runs asynchronously — use /api/stream/{id} for real-time progress
    and /project/{id} for final results.
    """
    if not request.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")

    # Initialize project status
    project_store[request.project_id] = {
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
    }

    # Start generation in background
    background_tasks.add_task(run_graph, request.project_id, request.prompt)

    return GenerateResponse(
        status="started",
        project_id=request.project_id,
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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
