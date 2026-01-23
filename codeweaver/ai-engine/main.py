import asyncio
import os

import redis
from fastapi import FastAPI
from pydantic import BaseModel

from graph import build_graph

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

app = FastAPI()
graph = build_graph()


class GenerateRequest(BaseModel):
    project_id: str
    prompt: str


async def run_graph(project_id: str, prompt: str) -> None:
    redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    state = {
        "user_prompt": prompt,
        "plan": {},
        "frontend_code": {},
        "backend_code": {},
        "error_logs": [],
        "iteration_count": 0,
        "test_status": "",
        "last_error_type": "",
    }
    config = {"configurable": {"project_id": project_id, "redis": redis_client}}

    try:
        await asyncio.to_thread(graph.invoke, state, config=config)
    finally:
        redis_client.close()


@app.post("/generate")
async def generate(request: GenerateRequest):
    asyncio.create_task(run_graph(request.project_id, request.prompt))
    return {"status": "started", "project_id": request.project_id}
