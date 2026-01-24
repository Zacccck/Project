"""
CodeWeaver AI Engine - FastAPI entrypoint.
Provides REST API for triggering multi-agent code generation.
"""

import asyncio
import json
import os
from typing import Any, Dict, Optional

import redis
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from graph import build_graph
from llm_provider import LLMProvider

# Configuration
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Initialize FastAPI app
app = FastAPI(
    title="CodeWeaver AI Engine",
    description="Multi-Agent Code Generation System",
    version="2.0.0"
)

# CORS middleware for frontend access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Build LangGraph
graph = build_graph()

# In-memory storage for completed projects (replace with DB in production)
project_results: Dict[str, Dict[str, Any]] = {}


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
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    available_providers: list[str]
    mock_mode: bool


async def run_graph(project_id: str, prompt: str) -> None:
    """
    Execute the LangGraph workflow asynchronously.
    Publishes status updates to Redis and stores final result.
    """
    redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    
    # Initialize state
    state = {
        "user_prompt": prompt,
        "plan": {},
        "frontend_code": {},
        "backend_code": {},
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
            "redis": redis_client
        }
    }
    
    try:
        # Run the graph synchronously in a thread pool
        final_state = await asyncio.to_thread(graph.invoke, state, config=config)
        
        # Store result
        project_results[project_id] = {
            "status": "completed",
            "final_output": final_state.get("final_output", {}),
            "iterations": final_state.get("iteration_count", 0),
            "test_status": final_state.get("test_status", "UNKNOWN"),
            "error_logs": final_state.get("error_logs", []),
            "agent_thoughts": final_state.get("agent_thoughts", []),
        }
        
        # Publish completion
        redis_client.publish(
            f"project:{project_id}",
            json.dumps({
                "status": "COMPLETE",
                "agent": "SYSTEM",
                "message": f"Code generation complete after {final_state.get('iteration_count', 0)} iterations."
            })
        )
        
    except Exception as e:
        project_results[project_id] = {
            "status": "error",
            "error": str(e)
        }
        
        redis_client.publish(
            f"project:{project_id}",
            json.dumps({
                "status": "ERROR",
                "agent": "SYSTEM",
                "message": f"Error: {str(e)}"
            })
        )
    finally:
        redis_client.close()


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint with provider availability info."""
    use_mock = os.getenv("USE_MOCK_LLM", "true").lower() == "true"
    
    return HealthResponse(
        status="healthy",
        available_providers=LLMProvider.get_available_providers(),
        mock_mode=use_mock
    )


@app.post("/generate", response_model=GenerateResponse)
async def generate(request: GenerateRequest, background_tasks: BackgroundTasks):
    """
    Start code generation for a project.
    Runs asynchronously, use /project/{id} to get results.
    """
    if not request.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")
    
    # Initialize project status
    project_results[request.project_id] = {"status": "running"}
    
    # Start generation in background
    background_tasks.add_task(run_graph, request.project_id, request.prompt)
    
    return GenerateResponse(
        status="started",
        project_id=request.project_id
    )


@app.get("/project/{project_id}", response_model=ProjectResult)
async def get_project(project_id: str):
    """
    Get the result of a code generation project.
    """
    if project_id not in project_results:
        raise HTTPException(status_code=404, detail="Project not found")
    
    result = project_results[project_id]
    
    return ProjectResult(
        status=result.get("status", "unknown"),
        project_id=project_id,
        result=result.get("final_output"),
        error=result.get("error")
    )


@app.get("/project/{project_id}/code")
async def get_project_code(project_id: str):
    """
    Get generated code files for a project.
    Returns all frontend and backend files.
    """
    if project_id not in project_results:
        raise HTTPException(status_code=404, detail="Project not found")
    
    result = project_results[project_id]
    
    if result.get("status") != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Project not completed. Status: {result.get('status')}"
        )
    
    final_output = result.get("final_output", {})
    
    return {
        "project_id": project_id,
        "plan": final_output.get("plan", {}),
        "frontend_code": final_output.get("frontend_code", {}),
        "backend_code": final_output.get("backend_code", {}),
        "iterations": final_output.get("iterations", 0),
        "qa_score": final_output.get("qa_score", None)
    }


@app.get("/projects")
async def list_projects():
    """List all projects with their current status."""
    return {
        "projects": [
            {"project_id": pid, "status": data.get("status")}
            for pid, data in project_results.items()
        ]
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
