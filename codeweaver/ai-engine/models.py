"""
CodeWeaver 2.0 — Pydantic models for LLM Structured Output.
These models enforce type-safe, schema-validated responses from LLMs,
eliminating fragile regex-based JSON parsing.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# =============================================================================
# PM Agent Output Models
# =============================================================================

class FrameworkChoice(str, Enum):
    """Supported frontend frameworks for generated projects."""
    REACT = "React"
    VUE = "Vue"
    NEXTJS = "Next.js"
    ANGULAR = "Angular"


class BackendFramework(str, Enum):
    """Supported backend frameworks for generated projects."""
    SPRING_BOOT = "Spring Boot"
    FASTAPI = "FastAPI"
    EXPRESS = "Express"
    GO_GIN = "Go Gin"


class FrontendTechStack(BaseModel):
    """Frontend technology choices."""
    framework: FrameworkChoice = Field(description="Frontend framework to use")
    language: str = Field(description="Programming language, e.g. TypeScript or JavaScript")
    styling: str = Field(description="CSS approach, e.g. Tailwind CSS, CSS Modules")


class BackendTechStack(BaseModel):
    """Backend technology choices."""
    framework: BackendFramework = Field(description="Backend framework to use")
    language: str = Field(description="Programming language, e.g. Java 17, Python 3.12")
    database: str = Field(default="None", description="Database choice, e.g. PostgreSQL, None")


class TechStack(BaseModel):
    """Complete tech stack for a project."""
    frontend: FrontendTechStack
    backend: BackendTechStack


class APIEndpoint(BaseModel):
    """A single API endpoint definition."""
    method: str = Field(description="HTTP method: GET, POST, PUT, DELETE")
    path: str = Field(description="URL path, e.g. /api/users")
    description: str = Field(description="What this endpoint does")
    request_body: str | None = Field(default=None, description="Request body shape if applicable")
    response_body: str | None = Field(default=None, description="Response body shape")


class FileStructure(BaseModel):
    """File lists for frontend and backend."""
    frontend: list[str] = Field(description="List of frontend file paths to generate")
    backend: list[str] = Field(description="List of backend file paths to generate")


class ProjectPlan(BaseModel):
    """
    Complete project plan output by the PM Agent.
    This is the structured output schema that replaces raw JSON parsing.
    """
    project_name: str = Field(description="kebab-case project name")
    description: str = Field(description="One-sentence project description")
    tech_stack: TechStack = Field(description="Technology choices for frontend and backend")
    file_structure: FileStructure = Field(description="Files to generate for each layer")
    api_endpoints: list[APIEndpoint] = Field(description="API endpoint definitions")
    implementation_order: list[str] = Field(description="Step-by-step implementation plan")
    aesthetic_reference: str = Field(
        default="Apple iOS (SF Pro via Inter, vivid system accent, grouped cards, spring motion)",
        description=(
            "Aesthetic north star for the Frontend Agent. PRIORITY ORDER: "
            "(1) if the user's prompt mentions any visual direction — an adjective "
            "('colorful', 'brutalist', 'retro'), a brand reference ('like Spotify', "
            "'Notion-style'), a design vocabulary ('glassmorphism', 'skeuomorphic'), "
            "or an audience cue ('for kids', 'luxury') — capture it verbatim here. "
            "(2) otherwise pick an Apple-family flavor (iOS / macOS Sonoma / visionOS / "
            "Apple Marketing / Apple Intelligence) matching the product's job. "
            "NEVER default to 'generic minimal' or 'clean modern' — specificity is "
            "what produces craft, vagueness produces flat-black generic AI UI."
        ),
    )


# =============================================================================
# Code Generation Output Models
# =============================================================================

class CodeFile(BaseModel):
    """A single generated code file."""
    filepath: str = Field(description="Relative file path, e.g. src/App.tsx")
    content: str = Field(description="Complete file content, production-ready")
    language: str = Field(description="Programming language for syntax highlighting")


class CodeGenerationResult(BaseModel):
    """Output from Frontend or Backend Coder agents."""
    files: list[CodeFile] = Field(description="List of generated code files")
    notes: str = Field(default="", description="Any notes about implementation decisions")


# =============================================================================
# QA Agent Output Models
# =============================================================================

class IssueSeverity(str, Enum):
    """Issue severity levels."""
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


class IssueLocation(str, Enum):
    """Where the issue is located."""
    FRONTEND = "frontend"
    BACKEND = "backend"
    INTEGRATION = "integration"


class CodeIssue(BaseModel):
    """A single issue found during QA review."""
    severity: IssueSeverity = Field(description="How severe this issue is")
    location: IssueLocation = Field(description="Which part of the codebase")
    file: str = Field(description="File path where the issue is")
    description: str = Field(description="What the issue is")
    suggestion: str = Field(description="How to fix it")


class QAResult(BaseModel):
    """QA Agent review output."""
    status: str = Field(description="PASS or FAIL")
    score: int = Field(ge=0, le=100, description="Quality score 0-100")
    issues: list[CodeIssue] = Field(default_factory=list, description="Issues found")
    summary: str = Field(description="Overall assessment paragraph")


# =============================================================================
# Integrator Agent Output Models
# =============================================================================

class APIContractIssue(BaseModel):
    """A mismatch between frontend API call and backend endpoint."""
    frontend_file: str = Field(description="Frontend file with the API call")
    backend_file: str = Field(description="Backend file with the endpoint")
    issue_type: str = Field(description="Type of mismatch: path, method, request_body, response_body")
    frontend_expects: str = Field(description="What the frontend code expects")
    backend_provides: str = Field(description="What the backend code provides")
    fix_recommendation: str = Field(description="How to resolve the mismatch")


class IntegrationReport(BaseModel):
    """Integrator Agent output."""
    is_compatible: bool = Field(description="Whether frontend and backend APIs are fully compatible")
    issues: list[APIContractIssue] = Field(default_factory=list, description="API contract mismatches")
    summary: str = Field(description="Overall integration assessment")


# =============================================================================
# SSE Event Models
# =============================================================================

class AgentEventType(str, Enum):
    """Types of SSE events sent to the frontend."""
    THINKING = "THINKING"
    STREAMING = "STREAMING"
    PASS = "PASS"
    FAIL = "FAIL"
    COMPLETE = "COMPLETE"
    ERROR = "ERROR"
    INFO = "INFO"
    PLAN_REVIEW = "PLAN_REVIEW"


class AgentEvent(BaseModel):
    """A single event published via Redis Streams and sent via SSE."""
    status: AgentEventType
    agent: str = Field(description="Agent name: PM, FRONTEND, BACKEND, INTEGRATOR, QA, SYSTEM")
    message: str
    data: dict[str, Any] | None = Field(default=None, description="Optional structured data payload")
