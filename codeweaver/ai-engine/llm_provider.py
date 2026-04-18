"""
CodeWeaver 2.0 — LLM Provider abstraction layer.
Supports multiple LLM providers with per-agent model configuration.

Key changes from v1:
- Updated default models: GPT-5.4 Thinking, Gemini 3.1 Pro, Claude Opus 4.6, Codex
- Added Structured Output support via with_structured_output()
- Added streaming support via astream()
- Simplified provider lookup
"""

from __future__ import annotations

import os
from typing import Any, Literal

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel

# Provider type definitions
LLMProviderType = Literal["openai", "google", "anthropic", "mock"]


class LLMProvider:
    """
    Unified interface for different LLM providers.

    Usage:
        llm = LLMProvider.get_model("openai", "gpt-5.4-thinking")
        response = llm.invoke([HumanMessage(content="Hello")])

        # With structured output:
        structured_llm = llm.with_structured_output(ProjectPlan)
        plan: ProjectPlan = structured_llm.invoke(messages)
    """

    _instances: dict[str, BaseChatModel] = {}

    @classmethod
    def get_model(
        cls,
        provider: LLMProviderType,
        model: str,
        temperature: float = 0.7,
        **kwargs: Any,
    ) -> BaseChatModel:
        """
        Get or create an LLM instance.

        Args:
            provider: One of "openai", "google", "anthropic", "mock"
            model: Model name (e.g., "gpt-5.4-thinking", "gemini-3.1-pro")
            temperature: Sampling temperature
            **kwargs: Additional provider-specific arguments

        Returns:
            Configured LLM instance
        """
        cache_key = f"{provider}:{model}:{temperature}"

        if cache_key in cls._instances:
            return cls._instances[cache_key]

        llm = cls._create_model(provider, model, temperature, **kwargs)
        cls._instances[cache_key] = llm
        return llm

    # Aliases for user-facing provider names → canonical internal ID.
    # Users frequently set FRONTEND_PROVIDER=gemini (the brand), but the
    # LangChain integration package is google-genai, so internally we key on "google".
    _PROVIDER_ALIASES = {
        "gemini": "google",
        "claude": "anthropic",
        "gpt": "openai",
    }

    @classmethod
    def _create_model(
        cls,
        provider: LLMProviderType,
        model: str,
        temperature: float,
        **kwargs: Any,
    ) -> BaseChatModel:
        """Create a new LLM instance based on provider."""
        # Normalize common aliases so users can write "gemini" for Google, etc.
        normalized = cls._PROVIDER_ALIASES.get(provider, provider)
        if normalized == "openai":
            return cls._create_openai(model, temperature, **kwargs)
        elif normalized == "google":
            return cls._create_google(model, temperature, **kwargs)
        elif normalized == "anthropic":
            return cls._create_anthropic(model, temperature, **kwargs)
        elif normalized == "mock":
            return cls._create_mock(model, temperature, **kwargs)
        else:
            raise ValueError(f"Unknown provider: {provider}")

    @classmethod
    def _create_openai(
        cls, model: str, temperature: float, **kwargs: Any
    ) -> BaseChatModel:
        """Create OpenAI chat model."""
        try:
            from langchain_openai import ChatOpenAI
        except ImportError:
            raise ImportError(
                "Please install langchain-openai: pip install langchain-openai"
            )

        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable not set")

        return ChatOpenAI(
            model=model,
            temperature=temperature,
            api_key=api_key,
            **kwargs,
        )

    @classmethod
    def _create_google(
        cls, model: str, temperature: float, **kwargs: Any
    ) -> BaseChatModel:
        """Create Google Gemini chat model."""
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError:
            raise ImportError(
                "Please install langchain-google-genai: pip install langchain-google-genai"
            )

        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY environment variable not set")

        return ChatGoogleGenerativeAI(
            model=model,
            temperature=temperature,
            google_api_key=api_key,
            **kwargs,
        )

    # Claude 4.7+ models deprecate the `temperature` parameter — the API
    # rejects requests that include it. Keep the list narrow so older
    # Claude models (e.g. sonnet-4-20250514) still receive temperature normally.
    _ANTHROPIC_NO_TEMPERATURE_PREFIXES = ("claude-opus-4-7",)

    @classmethod
    def _create_anthropic(
        cls, model: str, temperature: float, **kwargs: Any
    ) -> BaseChatModel:
        """Create Anthropic Claude chat model."""
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError:
            raise ImportError(
                "Please install langchain-anthropic: pip install langchain-anthropic"
            )

        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set")

        params: dict[str, Any] = {"model": model, "api_key": api_key, **kwargs}
        if not any(model.startswith(p) for p in cls._ANTHROPIC_NO_TEMPERATURE_PREFIXES):
            params["temperature"] = temperature
        return ChatAnthropic(**params)

    @classmethod
    def _create_mock(
        cls, model: str, temperature: float, **kwargs: Any
    ) -> BaseChatModel:
        """Create mock LLM for testing without API calls."""
        from langchain_core.language_models import FakeListChatModel

        return FakeListChatModel(
            responses=[
                "This is a mock response. Configure real API keys to use actual LLMs."
            ]
        )

    @classmethod
    def is_available(cls, provider: LLMProviderType) -> bool:
        """Check if a provider is configured (has API key)."""
        normalized = cls._PROVIDER_ALIASES.get(provider, provider)
        key_mapping = {
            "openai": "OPENAI_API_KEY",
            "google": "GOOGLE_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "mock": None,
        }

        key_name = key_mapping.get(normalized)
        if key_name is None and normalized == "mock":
            return True  # Mock is always available
        if key_name is None:
            return False  # Unknown provider

        return bool(os.getenv(key_name))

    @classmethod
    def get_available_providers(cls) -> list[str]:
        """Get list of available providers (those with configured API keys)."""
        providers: list[str] = ["mock"]

        if os.getenv("OPENAI_API_KEY"):
            providers.append("openai")
        if os.getenv("GOOGLE_API_KEY"):
            providers.append("google")
        if os.getenv("ANTHROPIC_API_KEY"):
            providers.append("anthropic")

        return providers


# =============================================================================
# Agent-specific model configuration (updated for 2026 models)
# =============================================================================

class AgentModels:
    """
    Configuration for which models each agent uses.
    Each agent uses the best-in-class model for its role.

    Defaults:
      - PM: GPT-5.4 Thinking (strong reasoning for architecture planning)
      - Frontend: Gemini 3.1 Pro (large context window for multi-file generation)
      - Backend: Claude Opus 4.6 (top-tier code generation quality)
      - Integrator: Claude Opus 4.6 (precise cross-reference analysis)
      - QA: Codex (code execution & analysis optimized)
    """

    @classmethod
    def get_pm_model(cls) -> tuple[str, str]:
        """Get model for Project Manager agent."""
        provider = os.getenv("PM_PROVIDER", "openai")
        model = os.getenv("PM_MODEL", "gpt-5.4-thinking")
        return provider, model

    @classmethod
    def get_frontend_model(cls) -> tuple[str, str]:
        """Get model for Frontend Coder agent."""
        provider = os.getenv("FRONTEND_PROVIDER", "google")
        model = os.getenv("FRONTEND_MODEL", "gemini-3.1-pro")
        return provider, model

    @classmethod
    def get_backend_model(cls) -> tuple[str, str]:
        """Get model for Backend Coder agent."""
        provider = os.getenv("BACKEND_PROVIDER", "anthropic")
        model = os.getenv("BACKEND_MODEL", "claude-opus-4-6")
        return provider, model

    @classmethod
    def get_integrator_model(cls) -> tuple[str, str]:
        """Get model for Integrator agent (API consistency checker)."""
        provider = os.getenv("INTEGRATOR_PROVIDER", "anthropic")
        model = os.getenv("INTEGRATOR_MODEL", "claude-opus-4-6")
        return provider, model

    @classmethod
    def get_qa_model(cls) -> tuple[str, str]:
        """Get model for QA/Tester agent."""
        provider = os.getenv("QA_PROVIDER", "openai")
        model = os.getenv("QA_MODEL", "codex-latest")
        return provider, model
