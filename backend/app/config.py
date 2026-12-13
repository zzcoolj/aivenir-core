"""
v2 Configuration Management
Centralize management of all configuration items
"""

from pydantic_settings import BaseSettings
from pydantic import field_validator
import re
from typing import List


class Settings(BaseSettings):
    """
    Application configuration
    Automatically load from environment variables using Pydantic Settings
    """

    # ============================================================================
    # Server Settings
    # ============================================================================
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    RELOAD: bool = True

    # ============================================================================
    # Explicit publication: public slug -> saved KG linear project ID. Empty disables publication.
    PUBLIC_LINEAR_CASES: dict[str, str] = {}

    # CORS Settings
    # ============================================================================
    CORS_ORIGINS: List[str] = ["http://localhost:3000", "http://localhost:8080"]

    # ============================================================================
    # Database Settings
    # ============================================================================
    DATABASE_URL: str = "sqlite:///./aivenir.db"

    # ============================================================================
    # LLM Settings
    # ============================================================================
    LLM_PROVIDER: str = "openrouter"  # "google" | "openrouter"; other branches remain placeholders

    # Explicit model IDs: no platform default or automatic model selection.
    OPENROUTER_API_KEY: str = ""
    # Website Demo traffic uses a separately limited OpenRouter key.
    DEMO_OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = ""
    OPENROUTER_JUDGMENT_MODEL: str = ""  # blank reuses OPENROUTER_MODEL
    OPENROUTER_JEV_MODEL: str = ""

    # Google AI Configuration (legacy LLM branch; not used for web search)
    GOOGLE_API_KEY: str = ""
    GOOGLE_MODEL: str = "gemini-2.5-flash"

    # ============================================================================
    # Web Search Settings
    # ============================================================================
    # Web search is deliberately separate from the generation-model provider.
    # Tavily is the default low-cost evidence retriever; Exa is an optional swap.
    WEB_SEARCH_PROVIDER: str = "tavily"  # "tavily" | "exa"
    TAVILY_API_KEY: str = ""
    EXA_API_KEY: str = ""

    # OpenAI Configuration (backup)
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4-turbo-preview"

    # Anthropic Configuration (backup)
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-20241022"

    # ============================================================================
    # Cost Control
    # ============================================================================
    MONTHLY_BUDGET_USD: float = 50.0  # Monthly budget (dollars)
    WARN_THRESHOLD_USD: float = 40.0  # Warning threshold

    @field_validator('PUBLIC_LINEAR_CASES')
    @classmethod
    def validate_public_cases(cls, value):
        if any(not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug) or not identifier.strip()
               for slug, identifier in value.items()):
            raise ValueError('Public cases require lowercase URL slugs and nonempty project IDs')
        return value

    # ============================================================================
    # Debug Settings
    # ============================================================================
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"  # "DEBUG" | "INFO" | "WARNING" | "ERROR"

    class Config:
        env_file = ".env"
        case_sensitive = True


# Global configuration examples
settings = Settings()


# ============================================================================
# Configuration verification
# ============================================================================

def validate_settings():
    """
    Configuration verification when starting up
    """
    issues = []

    # Check LLM API Key
    if settings.LLM_PROVIDER == "google" and not settings.GOOGLE_API_KEY:
        issues.append("⚠️  GOOGLE_API_KEY is not set. LLM features will not work.")

    if settings.LLM_PROVIDER == "openai" and not settings.OPENAI_API_KEY:
        issues.append("⚠️  OPENAI_API_KEY is not set. LLM features will not work.")

    if settings.LLM_PROVIDER == "anthropic" and not settings.ANTHROPIC_API_KEY:
        issues.append("⚠️  ANTHROPIC_API_KEY is not set. LLM features will not work.")

    if settings.LLM_PROVIDER == "openrouter":
        # Local runtime preferences can override the environment's model ID.
        # Import lazily because the runtime settings service imports this module.
        from app.services.runtime_settings import get_runtime_model_settings

        runtime_models = get_runtime_model_settings()
        if not settings.OPENROUTER_API_KEY:
            issues.append("⚠️  OPENROUTER_API_KEY is not set. LLM features will not work.")
        if not runtime_models.generation_model:
            issues.append("⚠️  OPENROUTER_MODEL is not set. Select a model before using LLM features.")

    if settings.WEB_SEARCH_PROVIDER not in {"tavily", "exa"}:
        issues.append("⚠️  WEB_SEARCH_PROVIDER must be 'tavily' or 'exa'.")
    elif settings.WEB_SEARCH_PROVIDER == "tavily" and not settings.TAVILY_API_KEY:
        issues.append("ℹ️  TAVILY_API_KEY is not set. Web Search features are disabled.")
    elif settings.WEB_SEARCH_PROVIDER == "exa" and not settings.EXA_API_KEY:
        issues.append("ℹ️  EXA_API_KEY is not set. Web Search features are disabled.")

    # Check CORS configuration
    if not settings.CORS_ORIGINS:
        issues.append("⚠️  CORS_ORIGINS is empty. Frontend may not be able to connect.")

    # Port check (removed v1/v2 port conflict check, because they are independent projects)

    return issues


# ============================================================================
# Auxiliary function
# ============================================================================

def get_llm_api_key(provider: str = None) -> str:
    """
    According to LLM_PROVIDER, return the corresponding API Key.
    """
    provider = provider or settings.LLM_PROVIDER
    if provider == "openrouter":
        return settings.OPENROUTER_API_KEY
    if provider == "google":
        return settings.GOOGLE_API_KEY
    elif provider == "openai":
        return settings.OPENAI_API_KEY
    elif provider == "anthropic":
        return settings.ANTHROPIC_API_KEY
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")


def get_llm_model(provider: str = None) -> str:
    """
    According to LLM_PROVIDER, return the corresponding model name.
    """
    provider = provider or settings.LLM_PROVIDER
    if provider == "openrouter":
        return settings.OPENROUTER_MODEL
    if provider == "google":
        return settings.GOOGLE_MODEL
    elif provider == "openai":
        return settings.OPENAI_MODEL
    elif provider == "anthropic":
        return settings.ANTHROPIC_MODEL
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")
