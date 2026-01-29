"""
CodeWeaver Agent implementations.
Each agent is a node in the LangGraph workflow.
"""

import json
import os
import random
import re
import time
from typing import Any, Dict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from llm_provider import AgentModels, LLMProvider
from prompts import (
    BACKEND_SYSTEM_PROMPT,
    FRONTEND_SYSTEM_PROMPT,
    PM_SYSTEM_PROMPT,
    QA_SYSTEM_PROMPT,
    build_backend_prompt,
    build_frontend_prompt,
    build_pm_prompt,
    build_qa_prompt,
)
from state import AgentState

# Environment variable to control mock mode
USE_MOCK = os.getenv("USE_MOCK_LLM", "true").lower() == "true"


def _publish(config: RunnableConfig, status: str, agent: str, message: str) -> None:
    """Publish status update to Redis for WebSocket broadcast."""
    cfg = (config or {}).get("configurable", {})
    redis_client = cfg.get("redis")
    project_id = cfg.get("project_id")
    if not redis_client or not project_id:
        return
    payload = json.dumps({"status": status, "agent": agent, "message": message})
    redis_client.publish(f"project:{project_id}", payload)


def _parse_json_from_response(text: str) -> Dict[str, Any]:
    """Extract JSON from LLM response, handling markdown code blocks."""
    # Try to find JSON in code blocks first
    json_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if json_match:
        text = json_match.group(1)
    
    # Clean up and parse
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to extract any JSON object
        brace_match = re.search(r"\{[\s\S]*\}", text)
        if brace_match:
            try:
                return json.loads(brace_match.group(0))
            except json.JSONDecodeError:
                pass
    
    return {}


def _parse_code_files_from_response(text: str) -> Dict[str, str]:
    """
    Extract code files from LLM response.
    Expected format: ```filename:path/to/file.ext\n...code...\n```
    """
    files = {}
    
    # Pattern to match code blocks with filename
    pattern = r"```(?:filename:)?([^\n]+)\n([\s\S]*?)```"
    matches = re.findall(pattern, text)
    
    for filename, code in matches:
        filename = filename.strip().rstrip(":")
        # Skip if filename looks like a language identifier
        if filename.lower() in ["javascript", "typescript", "java", "python", "json", "yaml", "css", "html", "jsx", "tsx"]:
            continue
        files[filename] = code.strip()
    
    # If no files found, try alternate pattern
    if not files:
        alt_pattern = r"(?:File|file)[:\s]+`?([^`\n]+)`?\n```[a-z]*\n([\s\S]*?)```"
        matches = re.findall(alt_pattern, text)
        for filename, code in matches:
            files[filename.strip()] = code.strip()
    
    return files


# =============================================================================
# PROJECT MANAGER AGENT
# =============================================================================

def project_manager_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """
    Project Manager agent: Analyzes requirements and creates technical plan.
    """
    _publish(config, "THINKING", "PM", "Analyzing requirements...")
    
    user_prompt = state.get("user_prompt", "")
    
    if USE_MOCK:
        # Mock mode for testing without API keys
        time.sleep(2)
        plan = {
            "project_name": "generated-app",
            "description": "A web application based on user requirements",
            "tech_stack": {
                "frontend": {
                    "framework": "React",
                    "language": "JavaScript",
                    "styling": "CSS"
                },
                "backend": {
                    "framework": "Spring Boot",
                    "language": "Java 17",
                    "database": "None"
                }
            },
            "file_structure": {
                "frontend": [
                    "src/App.jsx",
                    "src/components/Header.jsx",
                    "src/components/MainContent.jsx",
                    "src/App.css"
                ],
                "backend": [
                    "src/main/java/com/app/controller/ApiController.java",
                    "src/main/java/com/app/service/AppService.java",
                    "src/main/java/com/app/Application.java"
                ]
            },
            "api_endpoints": [
                {
                    "method": "GET",
                    "path": "/api/data",
                    "description": "Get application data"
                },
                {
                    "method": "POST",
                    "path": "/api/data",
                    "description": "Create new data"
                }
            ],
            "implementation_order": [
                "Step 1: Set up project structure",
                "Step 2: Implement backend API",
                "Step 3: Create frontend components",
                "Step 4: Connect frontend to backend"
            ]
        }
        _publish(config, "THINKING", "PM", "Architecture plan ready.")
    else:
        # Real LLM mode
        _publish(config, "THINKING", "PM", "Planning architecture with AI...")
        
        provider, model = AgentModels.get_pm_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.3)
        
        messages = [
            SystemMessage(content=PM_SYSTEM_PROMPT),
            HumanMessage(content=build_pm_prompt(user_prompt))
        ]
        
        response = llm.invoke(messages)
        plan = _parse_json_from_response(response.content)
        
        if not plan:
            # Fallback to basic plan if parsing fails
            plan = {
                "project_name": "generated-app",
                "description": user_prompt[:100],
                "tech_stack": {"frontend": {"framework": "React"}, "backend": {"framework": "Spring Boot"}},
                "file_structure": {"frontend": ["src/App.jsx"], "backend": ["src/main/java/Application.java"]},
                "api_endpoints": [],
                "implementation_order": ["Generate code"]
            }
        
        _publish(config, "THINKING", "PM", f"Plan created: {plan.get('project_name', 'app')}")
    
    return {
        "plan": plan,
        "agent_thoughts": state.get("agent_thoughts", []) + [
            f"PM: Analyzed requirements and created plan with {len(plan.get('file_structure', {}).get('frontend', []))} frontend files and {len(plan.get('file_structure', {}).get('backend', []))} backend files."
        ]
    }


# =============================================================================
# FRONTEND CODER AGENT
# =============================================================================

def frontend_coder_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """
    Frontend Coder agent: Generates React/frontend code.
    """
    _publish(config, "THINKING", "FRONTEND", "Generating React UI...")
    
    plan = state.get("plan", {})
    user_prompt = state.get("user_prompt", "")
    
    if USE_MOCK:
        time.sleep(2)
        code = {
            "src/App.jsx": '''import React, { useState, useEffect } from "react";
import "./App.css";

function App() {
  const [data, setData] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch("/api/data")
      .then(res => res.json())
      .then(data => {
        setData(data);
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
          {data.map((item, index) => (
            <div key={index} className="data-item">{JSON.stringify(item)}</div>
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
}'''
        }
        _publish(config, "THINKING", "FRONTEND", "React UI draft complete.")
    else:
        _publish(config, "THINKING", "FRONTEND", "Generating code with AI...")
        
        provider, model = AgentModels.get_frontend_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.5)
        
        messages = [
            SystemMessage(content=FRONTEND_SYSTEM_PROMPT),
            HumanMessage(content=build_frontend_prompt(plan, user_prompt))
        ]
        
        response = llm.invoke(messages)
        code = _parse_code_files_from_response(response.content)
        
        if not code:
            # Fallback
            code = {"src/App.jsx": f"// Generated for: {user_prompt}\nexport default function App() {{ return <div>App</div>; }}"}
        
        _publish(config, "THINKING", "FRONTEND", f"Generated {len(code)} frontend files.")
    
    return {
        "frontend_code": code,
        "agent_thoughts": state.get("agent_thoughts", []) + [
            f"FRONTEND: Generated {len(code)} files: {', '.join(code.keys())}"
        ]
    }


# =============================================================================
# BACKEND CODER AGENT
# =============================================================================

def backend_coder_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """
    Backend Coder agent: Generates Spring Boot/backend code.
    """
    _publish(config, "THINKING", "BACKEND", "Generating Spring Boot API...")
    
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
    public List<Map<String, Object>> getData() {
        List<Map<String, Object>> data = new ArrayList<>();
        Map<String, Object> item = new HashMap<>();
        item.put("id", 1);
        item.put("message", "Hello from Spring Boot!");
        data.add(item);
        return data;
    }

    @PostMapping("/data")
    public Map<String, Object> createData(@RequestBody Map<String, Object> payload) {
        return Map.of("status", "created", "data", payload);
    }
}'''
        }
        _publish(config, "THINKING", "BACKEND", "API draft complete.")
    else:
        _publish(config, "THINKING", "BACKEND", "Generating code with AI...")
        
        provider, model = AgentModels.get_backend_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.3)
        
        messages = [
            SystemMessage(content=BACKEND_SYSTEM_PROMPT),
            HumanMessage(content=build_backend_prompt(plan, user_prompt))
        ]
        
        response = llm.invoke(messages)
        code = _parse_code_files_from_response(response.content)
        
        if not code:
            code = {"src/main/java/Application.java": "// Generated placeholder"}
        
        _publish(config, "THINKING", "BACKEND", f"Generated {len(code)} backend files.")
    
    return {
        "backend_code": code,
        "agent_thoughts": state.get("agent_thoughts", []) + [
            f"BACKEND: Generated {len(code)} files: {', '.join(code.keys())}"
        ]
    }


# =============================================================================
# QA / TESTER AGENT
# =============================================================================

def tester_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """
    QA/Tester agent: Reviews code and determines if it passes quality checks.
    """
    _publish(config, "THINKING", "QA", "Running tests...")
    
    iteration_count = state.get("iteration_count", 0) + 1
    max_iterations = 3
    
    if USE_MOCK:
        time.sleep(2)
        # 70% chance of passing after first iteration
        if iteration_count == 1:
            result = random.choices(["PASS", "FAIL"], weights=[70, 30])[0]
        else:
            result = random.choices(["PASS", "FAIL"], weights=[85, 15])[0]
        
        update: Dict[str, Any] = {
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
                _publish(config, "FAIL", "QA", f"Max iterations reached. Returning best effort code.")
            else:
                _publish(config, "FAIL", "QA", f"Tests failed, routing to {error_type}.")
        else:
            update["last_error_type"] = ""
            _publish(config, "PASS", "QA", "All tests passed.")
    else:
        _publish(config, "THINKING", "QA", "Reviewing code with AI...")
        
        provider, model = AgentModels.get_qa_model()
        llm = LLMProvider.get_model(provider, model, temperature=0.2)
        
        messages = [
            SystemMessage(content=QA_SYSTEM_PROMPT),
            HumanMessage(content=build_qa_prompt(
                state.get("user_prompt", ""),
                state.get("plan", {}),
                state.get("frontend_code", {}),
                state.get("backend_code", {})
            ))
        ]
        
        response = llm.invoke(messages)
        review = _parse_json_from_response(response.content)
        
        result = review.get("status", "PASS")
        update: Dict[str, Any] = {
            "iteration_count": iteration_count,
            "test_status": result,
        }
        
        if result == "FAIL":
            issues = review.get("issues", [])
            # Determine error type from issues
            frontend_issues = [i for i in issues if i.get("location") == "frontend"]
            backend_issues = [i for i in issues if i.get("location") == "backend"]
            
            if len(frontend_issues) >= len(backend_issues):
                error_type = "frontend"
            else:
                error_type = "backend"
            
            update["last_error_type"] = error_type
            errors = list(state.get("error_logs", []))
            errors.append(review.get("summary", f"{error_type} issues found"))
            update["error_logs"] = errors
            
            if iteration_count >= max_iterations:
                _publish(config, "FAIL", "QA", f"Max iterations reached. Returning best effort code.")
            else:
                _publish(config, "FAIL", "QA", f"Issues found, routing to {error_type}.")
        else:
            update["last_error_type"] = ""
            _publish(config, "PASS", "QA", f"All tests passed. Score: {review.get('score', 100)}/100")
    
    # ALWAYS set final_output so code is available for display
    qa_score = 100 if result == "PASS" else 50
    if not USE_MOCK and 'review' in dir():
        qa_score = review.get("score", qa_score)
    
    update["final_output"] = {
        "plan": state.get("plan", {}),
        "frontend_code": state.get("frontend_code", {}),
        "backend_code": state.get("backend_code", {}),
        "iterations": iteration_count,
        "test_status": result,
        "qa_score": qa_score
    }
    
    update["agent_thoughts"] = state.get("agent_thoughts", []) + [
        f"QA: Iteration {iteration_count} - {result}"
    ]
    
    return update
