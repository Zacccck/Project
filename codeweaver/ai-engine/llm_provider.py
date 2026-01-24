"""
LLM Provider abstraction layer for CodeWeaver.
Supports multiple LLM providers: OpenAI, Google (Gemini), Anthropic (Claude).
"""

import os
from typing import Any, Dict, Literal, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

# Provider type definitions
LLMProviderType = Literal["openai", "google", "anthropic", "mock"]


class LLMProvider:
    """
    Unified interface for different LLM providers.
    
    Usage:
        llm = LLMProvider.get_model("openai", "gpt-4o")
        response = llm.invoke([HumanMessage(content="Hello")])
    """
    
    _instances: Dict[str, BaseChatModel] = {}
    
    @classmethod
    def get_model(
        cls,
        provider: LLMProviderType,
        model: str,
        temperature: float = 0.7,
        **kwargs: Any
    ) -> BaseChatModel:
        """
        Get or create an LLM instance.
        
        Args:
            provider: One of "openai", "google", "anthropic", "mock"
            model: Model name (e.g., "gpt-4o", "gemini-2.0-flash", "claude-3-opus")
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
    
    @classmethod
    def _create_model(
        cls,
        provider: LLMProviderType,
        model: str,
        temperature: float,
        **kwargs: Any
    ) -> BaseChatModel:
        """Create a new LLM instance based on provider."""
        
        if provider == "openai":
            return cls._create_openai(model, temperature, **kwargs)
        elif provider == "google":
            return cls._create_google(model, temperature, **kwargs)
        elif provider == "anthropic":
            return cls._create_anthropic(model, temperature, **kwargs)
        elif provider == "mock":
            return cls._create_mock(model, temperature, **kwargs)
        else:
            raise ValueError(f"Unknown provider: {provider}")
    
    @classmethod
    def _create_openai(cls, model: str, temperature: float, **kwargs: Any) -> BaseChatModel:
        """Create OpenAI chat model."""
        try:
            from langchain_openai import ChatOpenAI
        except ImportError:
            raise ImportError("Please install langchain-openai: pip install langchain-openai")
        
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable not set")
        
        return ChatOpenAI(
            model=model,
            temperature=temperature,
            api_key=api_key,
            **kwargs
        )
    
    @classmethod
    def _create_google(cls, model: str, temperature: float, **kwargs: Any) -> BaseChatModel:
        """Create Google Gemini chat model."""
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError:
            raise ImportError("Please install langchain-google-genai: pip install langchain-google-genai")
        
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY environment variable not set")
        
        return ChatGoogleGenerativeAI(
            model=model,
            temperature=temperature,
            google_api_key=api_key,
            **kwargs
        )
    
    @classmethod
    def _create_anthropic(cls, model: str, temperature: float, **kwargs: Any) -> BaseChatModel:
        """Create Anthropic Claude chat model."""
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError:
            raise ImportError("Please install langchain-anthropic: pip install langchain-anthropic")
        
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set")
        
        return ChatAnthropic(
            model=model,
            temperature=temperature,
            api_key=api_key,
            **kwargs
        )
    
    @classmethod
    def _create_mock(cls, model: str, temperature: float, **kwargs: Any) -> BaseChatModel:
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
        key_mapping = {
            "openai": "OPENAI_API_KEY",
            "google": "GOOGLE_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "mock": None,
        }
        
        key_name = key_mapping.get(provider)
        if key_name is None:
            return True  # Mock is always available
        
        return bool(os.getenv(key_name))
    
    @classmethod
    def get_available_providers(cls) -> list[LLMProviderType]:
        """Get list of available providers (those with configured API keys)."""
        providers: list[LLMProviderType] = ["mock"]
        
        if os.getenv("OPENAI_API_KEY"):
            providers.append("openai")
        if os.getenv("GOOGLE_API_KEY"):
            providers.append("google")
        if os.getenv("ANTHROPIC_API_KEY"):
            providers.append("anthropic")
        
        return providers


# Agent-specific model configuration
class AgentModels:
    """
    Configuration for which models each agent uses.
    Can be customized via environment variables.
    """
    
    @classmethod
    def get_pm_model(cls) -> tuple[LLMProviderType, str]:
        """Get model for Project Manager agent."""
        provider = os.getenv("PM_PROVIDER", "openai")
        model = os.getenv("PM_MODEL", "gpt-4o")
        return provider, model  # type: ignore
    
    @classmethod
    def get_frontend_model(cls) -> tuple[LLMProviderType, str]:
        """Get model for Frontend Coder agent."""
        provider = os.getenv("FRONTEND_PROVIDER", "google")
        model = os.getenv("FRONTEND_MODEL", "gemini-2.0-flash")
        return provider, model  # type: ignore
    
    @classmethod
    def get_backend_model(cls) -> tuple[LLMProviderType, str]:
        """Get model for Backend Coder agent."""
        provider = os.getenv("BACKEND_PROVIDER", "anthropic")
        model = os.getenv("BACKEND_MODEL", "claude-sonnet-4-20250514")
        return provider, model  # type: ignore
    
    @classmethod
    def get_qa_model(cls) -> tuple[LLMProviderType, str]:
        """Get model for QA/Tester agent."""
        provider = os.getenv("QA_PROVIDER", "openai")
        model = os.getenv("QA_MODEL", "gpt-4o")
        return provider, model  # type: ignore
