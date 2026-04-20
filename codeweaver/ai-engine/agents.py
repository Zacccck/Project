"""
CodeWeaver 2.0 — Agent implementations.
Each agent is a node in the LangGraph workflow.

Key changes from v1:
- Structured Output (Pydantic models) replaces regex JSON parsing
- New Integrator agent for API consistency checks
- Agents publish events via Redis Streams (not Pub/Sub)
- Mock mode uses realistic structured mock data
- All agents designed for parallel execution where applicable
- Human-in-the-Loop: PM node pauses for user plan approval
- E2B Sandbox: QA node runs real builds before LLM review
"""

from __future__ import annotations

import json
import os
import random
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from llm_provider import AgentModels, LLMProvider
from models import (
    AgentEvent,
    AgentEventType,
    CodeFile,
    CodeGenerationResult,
    IntegrationReport,
    ProjectPlan,
    QAResult,
)
from prompts import (
    BACKEND_SYSTEM_PROMPT,
    FRONTEND_SYSTEM_PROMPT,
    INTEGRATOR_SYSTEM_PROMPT,
    PM_SYSTEM_PROMPT,
    QA_SYSTEM_PROMPT,
    build_backend_prompt,
    build_frontend_prompt,
    build_integrator_prompt,
    build_pm_prompt,
    build_qa_prompt,
)
from sandbox import verify_frontend_code, verify_backend_code, SANDBOX_ENABLED
from state import AgentState

# Environment variable to control mock mode
USE_MOCK = os.getenv("USE_MOCK_LLM", "true").lower() == "true"


def _publish(config: RunnableConfig, status: str, agent: str, message: str, data: dict | None = None) -> None:
    """
    Publish status update to Redis Streams for SSE broadcast.
    Uses XADD for persistent, replayable message delivery.
    """
    cfg = (config or {}).get("configurable", {})
    redis_client = cfg.get("redis")
    project_id = cfg.get("project_id")
    if not redis_client or not project_id:
        return

    event = AgentEvent(
        status=status,
        agent=agent,
        message=message,
        data=data,
    )

    # Use Redis Streams (XADD) instead of Pub/Sub (PUBLISH)
    redis_client.xadd(
        f"project:{project_id}",
        {"data": event.model_dump_json()},
    )


def _code_files_to_dict(files: list[CodeFile]) -> dict[str, str]:
    """Convert list of CodeFile objects to {filepath: content} dict."""
    return {f.filepath: f.content for f in files}


# =============================================================================
# PROJECT MANAGER AGENT
# =============================================================================

def project_manager_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """
    Project Manager agent: Analyzes requirements and creates technical plan.
    Uses Structured Output to guarantee valid ProjectPlan JSON.
    """
    _publish(config, "THINKING", "PM", "Analyzing requirements...")

    user_prompt = state.get("user_prompt", "")

    if USE_MOCK:
        # Mock mode for testing without API keys
        time.sleep(2)
        plan = ProjectPlan(
            project_name="generated-app",
            description="A web application based on user requirements",
            tech_stack={
                "frontend": {
                    "framework": "React",
                    "language": "TypeScript",
                    "styling": "Tailwind CSS",
                },
                "backend": {
                    "framework": "Spring Boot",
                    "language": "Java 17",
                    "database": "None",
                },
            },
            file_structure={
                "frontend": [
                    "src/App.tsx",
                    "src/components/Header.tsx",
                    "src/components/MainContent.tsx",
                    "src/App.css",
                ],
                "backend": [
                    "src/main/java/com/app/Application.java",
                    "src/main/java/com/app/controller/ApiController.java",
                    "src/main/java/com/app/service/AppService.java",
                ],
            },
            api_endpoints=[
                {
                    "method": "GET",
                    "path": "/api/data",
                    "description": "Get application data",
                    "request_body": None,
                    "response_body": '{"items": [{"id": int, "name": string}]}',
                },
                {
                    "method": "POST",
                    "path": "/api/data",
                    "description": "Create new data",
                    "request_body": '{"name": string}',
                    "response_body": '{"id": int, "name": string}',
                },
            ],
            implementation_order=[
                "Step 1: Set up project structure",
                "Step 2: Implement backend models and DTOs",
                "Step 3: Implement backend API controllers and services",
                "Step 4: Create frontend type definitions",
                "Step 5: Build frontend components",
                "Step 6: Connect frontend to backend API",
            ],
        )
        _publish(config, "THINKING", "PM", "Architecture plan ready.")
    else:
        # Real LLM mode with Structured Output
        _publish(config, "THINKING", "PM", "Planning architecture with AI...")

        provider, model = AgentModels.get_pm_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.3)

        # Use Structured Output — guaranteed valid ProjectPlan
        structured_llm = llm.with_structured_output(ProjectPlan)

        messages = [
            SystemMessage(content=PM_SYSTEM_PROMPT),
            HumanMessage(content=build_pm_prompt(user_prompt)),
        ]

        plan = structured_llm.invoke(messages)

        _publish(
            config,
            "THINKING",
            "PM",
            f"Plan created: {plan.project_name}",
        )

    plan_dict = plan.model_dump() if hasattr(plan, "model_dump") else plan

    # ─── Human-in-the-Loop: pause for user approval ───────────────────
    # Send plan to frontend and wait for user to approve or reject.
    # The graph will freeze here until the user responds via /approve.
    #
    # IMPORTANT: On resume, LangGraph re-executes this entire node from the top,
    # so any side-effects above this point run twice. We use a Redis marker keyed
    # by project_id to emit PLAN_REVIEW exactly once — otherwise the modal would
    # reappear on the frontend immediately after the user clicks "Approve".
    cfg = (config or {}).get("configurable", {})
    redis_client = cfg.get("redis")
    project_id = cfg.get("project_id")
    plan_review_marker = f"plan_review_sent:{project_id}" if project_id else None
    already_sent = False
    if redis_client and plan_review_marker:
        try:
            # SET NX returns True only on first set — atomic "publish once" guard.
            already_sent = not redis_client.set(plan_review_marker, "1", nx=True, ex=3600)
        except Exception:
            already_sent = False

    if not already_sent:
        _publish(config, "PLAN_REVIEW", "PM", "Plan ready for review.", data=plan_dict)

    user_decision = interrupt({
        "type": "plan_review",
        "plan": plan_dict,
        "message": "Please review the technical plan. Approve to proceed with code generation.",
    })

    # Handle user response
    action = user_decision.get("action", "approve") if isinstance(user_decision, dict) else "approve"
    feedback = user_decision.get("feedback", "") if isinstance(user_decision, dict) else ""

    if action == "reject":
        _publish(config, "INFO", "PM", f"Plan rejected. Revising based on feedback: {feedback}")
        # Re-run PM with feedback appended
        return {
            "plan": {},
            "user_prompt": state.get("user_prompt", "") + f"\n\nUser feedback: {feedback}",
            "plan_approved": False,
            "agent_thoughts": state.get("agent_thoughts", []) + [
                f"PM: Plan rejected. User feedback: {feedback}"
            ],
        }

    _publish(config, "INFO", "PM", "Plan approved. Starting code generation...")

    return {
        "plan": plan_dict,
        "plan_approved": True,
        "agent_thoughts": state.get("agent_thoughts", []) + [
            f"PM: Created plan '{plan_dict.get('project_name')}' with "
            f"{len(plan_dict.get('file_structure', {}).get('frontend', []))} frontend files and "
            f"{len(plan_dict.get('file_structure', {}).get('backend', []))} backend files. ✅ Approved by user."
        ],
    }


# =============================================================================
# FRONTEND CODER AGENT
# =============================================================================

def frontend_coder_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """
    Frontend Coder agent: Generates React/frontend code.
    Uses Structured Output for reliable file extraction.
    """
    _publish(config, "THINKING", "FRONTEND", "Generating frontend code...")

    plan = state.get("plan", {})
    user_prompt = state.get("user_prompt", "")

    if USE_MOCK:
        time.sleep(2)
        code = {
            "src/App.tsx": '''import React, { useState, useEffect } from "react";
import "./App.css";

interface DataItem {
  id: number;
  name: string;
}

function App() {
  const [data, setData] = useState<DataItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch("/api/data")
      .then(res => res.json())
      .then((result: { items: DataItem[] }) => {
        setData(result.items);
        setLoading(false);
      })
      .catch(err => {
        console.error(err);
        setLoading(false);
      });
  }, []);

  if (loading) return <div className="loading">Loading...</div>;

  return (
    <div className="app">
      <header className="header">
        <h1>Generated App</h1>
      </header>
      <main className="main">
        <p>Welcome to your generated application!</p>
        <div className="data-container">
          {data.map((item) => (
            <div key={item.id} className="data-item">{item.name}</div>
          ))}
        </div>
      </main>
    </div>
  );
}

export default App;''',
            "src/App.css": '''* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}

.app {
  min-height: 100vh;
  font-family: system-ui, sans-serif;
}

.header {
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  color: white;
  padding: 2rem;
  text-align: center;
}

.main {
  max-width: 1200px;
  margin: 0 auto;
  padding: 2rem;
}

.loading {
  display: flex;
  justify-content: center;
  align-items: center;
  height: 100vh;
  font-size: 1.5rem;
}

.data-container {
  margin-top: 2rem;
  display: grid;
  gap: 1rem;
}

.data-item {
  background: #f5f5f5;
  padding: 1rem;
  border-radius: 8px;
}''',
        }
        _publish(config, "THINKING", "FRONTEND", "Frontend code generated.")
    else:
        _publish(config, "THINKING", "FRONTEND", "Generating code with AI...")

        provider, model = AgentModels.get_frontend_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.5)

        # Use Structured Output for reliable file extraction
        structured_llm = llm.with_structured_output(CodeGenerationResult)

        messages = [
            SystemMessage(content=FRONTEND_SYSTEM_PROMPT),
            HumanMessage(content=build_frontend_prompt(plan, user_prompt)),
        ]

        result: CodeGenerationResult = structured_llm.invoke(messages)
        code = _code_files_to_dict(result.files)

        if not code:
            # Fallback — should rarely happen with structured output
            code = {
                "src/App.tsx": (
                    f"// Generated for: {user_prompt}\n"
                    "export default function App() { return <div>App</div>; }"
                )
            }

        _publish(config, "THINKING", "FRONTEND", f"Generated {len(code)} frontend files.")

    return {
        "frontend_code": code,
        "agent_thoughts": state.get("agent_thoughts", []) + [
            f"FRONTEND: Generated {len(code)} files: {', '.join(code.keys())}"
        ],
    }


# =============================================================================
# BACKEND CODER AGENT
# =============================================================================

def backend_coder_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """
    Backend Coder agent: Generates Spring Boot/backend code.
    Uses Structured Output for reliable file extraction.
    """
    _publish(config, "THINKING", "BACKEND", "Generating backend code...")

    plan = state.get("plan", {})
    user_prompt = state.get("user_prompt", "")

    if USE_MOCK:
        time.sleep(2)
        code = {
            "src/main/java/com/app/Application.java": '''package com.app;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class Application {
    public static void main(String[] args) {
        SpringApplication.run(Application.class, args);
    }
}''',
            "src/main/java/com/app/controller/ApiController.java": '''package com.app.controller;

import org.springframework.web.bind.annotation.*;
import java.util.*;

@RestController
@RequestMapping("/api")
@CrossOrigin(origins = "*")
public class ApiController {

    @GetMapping("/data")
    public Map<String, Object> getData() {
        List<Map<String, Object>> items = new ArrayList<>();
        Map<String, Object> item = new HashMap<>();
        item.put("id", 1);
        item.put("name", "Hello from Spring Boot!");
        items.add(item);
        return Map.of("items", items);
    }

    @PostMapping("/data")
    public Map<String, Object> createData(@RequestBody Map<String, Object> payload) {
        return Map.of("id", 2, "name", payload.get("name"));
    }
}''',
        }
        _publish(config, "THINKING", "BACKEND", "Backend code generated.")
    else:
        _publish(config, "THINKING", "BACKEND", "Generating code with AI...")

        provider, model = AgentModels.get_backend_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.3)

        # Use Structured Output for reliable file extraction
        structured_llm = llm.with_structured_output(CodeGenerationResult)

        messages = [
            SystemMessage(content=BACKEND_SYSTEM_PROMPT),
            HumanMessage(content=build_backend_prompt(plan, user_prompt)),
        ]

        result: CodeGenerationResult = structured_llm.invoke(messages)
        code = _code_files_to_dict(result.files)

        if not code:
            code = {"src/main/java/Application.java": "// Generated placeholder"}

        _publish(config, "THINKING", "BACKEND", f"Generated {len(code)} backend files.")

    return {
        "backend_code": code,
        "agent_thoughts": state.get("agent_thoughts", []) + [
            f"BACKEND: Generated {len(code)} files: {', '.join(code.keys())}"
        ],
    }


# =============================================================================
# INTEGRATOR AGENT (NEW in v2)
# =============================================================================

def integrator_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """
    Integrator agent: Checks API contract consistency between frontend and backend.
    This agent runs AFTER both frontend and backend code is generated (fan-in point).
    """
    _publish(config, "THINKING", "INTEGRATOR", "Checking API compatibility...")

    plan = state.get("plan", {})
    frontend_code = state.get("frontend_code", {})
    backend_code = state.get("backend_code", {})

    if USE_MOCK:
        time.sleep(1)
        report = IntegrationReport(
            is_compatible=True,
            issues=[],
            summary="Frontend and backend APIs are fully compatible. All endpoint paths, methods, and response shapes match.",
        )
        _publish(config, "THINKING", "INTEGRATOR", "APIs are compatible.")
    else:
        _publish(config, "THINKING", "INTEGRATOR", "Analyzing with AI...")

        provider, model = AgentModels.get_integrator_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.2)

        # Use Structured Output
        structured_llm = llm.with_structured_output(IntegrationReport)

        messages = [
            SystemMessage(content=INTEGRATOR_SYSTEM_PROMPT),
            HumanMessage(content=build_integrator_prompt(plan, frontend_code, backend_code)),
        ]

        report: IntegrationReport = structured_llm.invoke(messages)

        if report.is_compatible:
            _publish(config, "THINKING", "INTEGRATOR", "APIs are compatible.")
        else:
            issues_summary = "; ".join(
                f"{i.issue_type} mismatch in {i.frontend_file}" for i in report.issues
            )
            _publish(config, "THINKING", "INTEGRATOR", f"Found issues: {issues_summary}")

    report_dict = report.model_dump() if hasattr(report, "model_dump") else {}

    return {
        "integration_report": report_dict,
        "agent_thoughts": state.get("agent_thoughts", []) + [
            f"INTEGRATOR: {'Compatible' if report_dict.get('is_compatible') else 'Issues found'} - {report_dict.get('summary', '')[:100]}"
        ],
    }


# =============================================================================
# QA / TESTER AGENT
# =============================================================================

def tester_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """
    QA/Tester agent: Reviews code quality using:
    1. E2B sandbox (real build/compile) when available
    2. LLM-based code review (always)
    """
    _publish(config, "THINKING", "QA", "Running quality review...")

    # ─── Sandbox Execution Step ───────────────────────────────────────
    frontend_code = state.get("frontend_code", {})
    backend_code = state.get("backend_code", {})
    sandbox_results = ""

    if SANDBOX_ENABLED or not USE_MOCK:
        import asyncio

        # The graph runs via asyncio.to_thread → no event loop in this worker
        # thread, so asyncio.get_event_loop() fails on Python 3.12+.
        # Use asyncio.run() to create a fresh loop per call.
        if frontend_code:
            _publish(config, "THINKING", "QA", "🔨 Building frontend in sandbox...")
            fe_result = asyncio.run(verify_frontend_code(frontend_code))
            sandbox_results += f"\n--- Frontend Build ---\n{fe_result.summary}\n"
            if fe_result.stderr:
                sandbox_results += f"Errors:\n{fe_result.stderr[:500]}\n"
            _publish(config, "THINKING", "QA", fe_result.summary)

        if backend_code:
            _publish(config, "THINKING", "QA", "🔨 Compiling backend in sandbox...")
            be_result = asyncio.run(verify_backend_code(backend_code))
            sandbox_results += f"\n--- Backend Build ---\n{be_result.summary}\n"
            if be_result.stderr:
                sandbox_results += f"Errors:\n{be_result.stderr[:500]}\n"
            _publish(config, "THINKING", "QA", be_result.summary)

    iteration_count = state.get("iteration_count", 0) + 1
    max_iterations = 3

    if USE_MOCK:
        time.sleep(2)
        # Higher pass rate in mock mode
        if iteration_count == 1:
            result = random.choices(["PASS", "FAIL"], weights=[75, 25])[0]
        else:
            result = random.choices(["PASS", "FAIL"], weights=[90, 10])[0]

        qa_score = 85 if result == "PASS" else 55

        update: dict[str, Any] = {
            "iteration_count": iteration_count,
            "test_status": result,
        }

        if result == "FAIL":
            error_type = random.choice(["frontend", "backend"])
            update["last_error_type"] = error_type
            errors = list(state.get("error_logs", []))
            errors.append(f"{error_type} error detected at iteration {iteration_count}")
            update["error_logs"] = errors

            if iteration_count >= max_iterations:
                _publish(config, "FAIL", "QA", "Max iterations reached. Returning best effort code.")
            else:
                _publish(config, "FAIL", "QA", f"Tests failed, routing to {error_type}.")
        else:
            update["last_error_type"] = ""
            _publish(config, "PASS", "QA", f"All tests passed. Score: {qa_score}/100")

    else:
        _publish(config, "THINKING", "QA", "Reviewing code with AI...")

        provider, model = AgentModels.get_qa_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.2)

        # Use Structured Output
        structured_llm = llm.with_structured_output(QAResult)

        # Include sandbox results in the prompt for the LLM to analyze.
        # Pass the iteration number so QA knows whether to be stricter (1st
        # pass) or more lenient (retries — only NEW Critical/Major fails).
        qa_prompt = build_qa_prompt(
            state.get("user_prompt", ""),
            state.get("plan", {}),
            state.get("frontend_code", {}),
            state.get("backend_code", {}),
            state.get("integration_report"),
            iteration=iteration_count,
        )
        if sandbox_results:
            qa_prompt += f"\n\n## Sandbox Build Results:\n{sandbox_results}"

        messages = [
            SystemMessage(content=QA_SYSTEM_PROMPT),
            HumanMessage(content=qa_prompt),
        ]

        review: QAResult = structured_llm.invoke(messages)

        result = review.status
        qa_score = review.score

        update: dict[str, Any] = {
            "iteration_count": iteration_count,
            "test_status": result,
        }

        if result == "FAIL":
            # Determine error type from issues
            frontend_issues = [i for i in review.issues if i.location.value == "frontend"]
            backend_issues = [i for i in review.issues if i.location.value == "backend"]

            error_type = "frontend" if len(frontend_issues) >= len(backend_issues) else "backend"

            update["last_error_type"] = error_type
            errors = list(state.get("error_logs", []))
            errors.append(review.summary)
            update["error_logs"] = errors

            if iteration_count >= max_iterations:
                _publish(config, "FAIL", "QA", "Max iterations reached. Returning best effort code.")
            else:
                _publish(config, "FAIL", "QA", f"Issues found, routing to {error_type}.")
        else:
            update["last_error_type"] = ""
            _publish(config, "PASS", "QA", f"All tests passed. Score: {qa_score}/100")

    # ALWAYS set final_output so code is available for display
    update["final_output"] = {
        "plan": state.get("plan", {}),
        "frontend_code": state.get("frontend_code", {}),
        "backend_code": state.get("backend_code", {}),
        "integration_report": state.get("integration_report", {}),
        "iterations": iteration_count,
        "test_status": result,
        "qa_score": qa_score,
    }

    update["agent_thoughts"] = state.get("agent_thoughts", []) + [
        f"QA: Iteration {iteration_count} - {result} (Score: {qa_score}/100)"
    ]

    return update
