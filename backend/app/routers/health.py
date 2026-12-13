"""
Health Check Router
System health check and status monitoring
"""

from fastapi import APIRouter
from datetime import datetime
from typing import Dict, Any

from app.config import settings
from app.config_llm import GenerationConfig
from app.services.runtime_settings import get_runtime_model_settings, is_openrouter_key_configured
import re
from pathlib import Path

from app.prompts import (
    PROMPT_VERSION,
    PROMPT_CHANGELOG,
    get_prompt_info,
    # End state priority mode
    PROMPT_GENERATE_END_STATES,
    PROMPT_GENERATE_PATHS,
    PROMPT_REGENERATE_FROM_REALITY,
    PROMPT_MERGE_SIMILAR_NODES,
    # Linear reasoning mode
    PROMPT_LINEAR_GENERATE_NEXT_STEPS,
    PROMPT_LINEAR_DETECT_END_STATE,
    # AI Guided Creation
    PROMPT_PROJECT_GUIDE_CONVERSATION,
    PROMPT_PROJECT_EXTRACTION,
    # Public information mode
    PROMPT_PUBLIC_INFO_GUIDE_CONVERSATION,
    PROMPT_PUBLIC_INFO_EXTRACTION,
    # Search and monitoring
    PROMPT_SEARCH_AND_ANALYZE,
    PROMPT_ANALYZE_FRONTIER_MATCH,
)

router = APIRouter()


def _read_demo_gateway_prefixes() -> Dict[str, str]:
    """
    Dynamically read all style prefixes of demo-gateway
    Return to dictionary: {prefix_name: content}
    """
    try:
        # Relative to the path of the backend directory
        config_path = Path(__file__).parent.parent.parent.parent / "demo-gateway" / "app" / "config.py"
        if not config_path.exists():
            return {"error": "(demo-gateway/app/config.py file does not exist)"}

        content = config_path.read_text(encoding="utf-8")

        prefixes = {}
        # Match all DEMO_*_PREFIX variables (multi-line string)
        pattern = r'(DEMO_\w+_PREFIX):\s*str\s*=\s*"""(.+?)"""'
        for match in re.finditer(pattern, content, re.DOTALL):
            prefixes[match.group(1)] = match.group(2)

        # Also matches the prefix in the form of an empty string.
        empty_pattern = r'(DEMO_\w+_PREFIX):\s*str\s*=\s*""'
        for match in re.finditer(empty_pattern, content):
            name = match.group(1)
            if name not in prefixes:  # Avoid covering multiple lines of text
                prefixes[name] = "(Empty string)"

        return prefixes
    except Exception as e:
        return {"error": f"(Reading failed: {e})"}


@router.get("/health")
async def health_check() -> Dict[str, Any]:
    """
    Health check endpoint

    Return to system status, configuration information, and Prompt version
    """
    # API key is intentionally reported only as a boolean.
    llm_configured = is_openrouter_key_configured()

    runtime_model_settings = get_runtime_model_settings()

    return {
        "status": "healthy",
        "version": "2.0.0",
        "timestamp": datetime.utcnow().isoformat(),
        "environment": {
            "port": settings.PORT,
            "debug": settings.DEBUG,
            "database": settings.DATABASE_URL,
        },
        "llm": {
            "provider": runtime_model_settings.provider,
            "model": runtime_model_settings.generation_model or None,
            "configured": llm_configured,
            "rate_limit": f"{GenerationConfig.RATE_LIMIT_PER_MINUTE} calls/min",
        },
        "prompts": {
            "version": PROMPT_VERSION,
            "templates": get_prompt_info()["available_prompts"],
        },
        "simulation_limits": {
            "max_end_states": GenerationConfig.MAX_END_STATES,
            "max_paths_per_end_state": GenerationConfig.MAX_PATHS_PER_END_STATE,
            "max_path_depth": GenerationConfig.MAX_PATH_DEPTH,
        },
        "cost_control": {
            "monthly_budget_usd": settings.MONTHLY_BUDGET_USD,
            "warn_threshold_usd": settings.WARN_THRESHOLD_USD,
        }
    }


@router.get("/health/prompts")
async def prompt_info() -> Dict[str, Any]:
    """
    Prompt system information

    Return to the Prompt version, change log, and available templates
    """
    return get_prompt_info()


@router.get("/health/prompts/all")
async def all_prompts() -> Dict[str, Any]:
    """
    Return the complete content of all prompts

    Used for the Prompt Viewer Admin tool
    """
    # Define all prompts and their metadata
    prompts_metadata = {
        # End state priority mode
        "PROMPT_GENERATE_END_STATES": {
            "category": "End state priority mode",
            "category_en": "End State First",
            "used_in": "langgraph_service.py",
            "description": "Generate 3-5 possible endings",
            "template": PROMPT_GENERATE_END_STATES,
        },
        "PROMPT_GENERATE_PATHS": {
            "category": "End state priority mode",
            "category_en": "End State First",
            "used_in": "langgraph_service.py",
            "description": "Generate a path for each endpoint",
            "template": PROMPT_GENERATE_PATHS,
        },
        "PROMPT_REGENERATE_FROM_REALITY": {
            "category": "End state priority mode",
            "category_en": "End State First",
            "used_in": "langgraph_service.py",
            "description": "Reassess probabilities based on reality",
            "template": PROMPT_REGENERATE_FROM_REALITY,
        },
        "PROMPT_MERGE_SIMILAR_NODES": {
            "category": "End state priority mode",
            "category_en": "End State First",
            "used_in": "node_merger_service.py",
            "description": "Merge similar nodes (post-processing)",
            "template": PROMPT_MERGE_SIMILAR_NODES,
        },
        # Linear reasoning mode
        "PROMPT_LINEAR_GENERATE_NEXT_STEPS": {
            "category": "Linear reasoning mode",
            "category_en": "Linear Reasoning",
            "used_in": "linear_reasoning_service.py",
            "description": "Generate the next step from the current node",
            "template": PROMPT_LINEAR_GENERATE_NEXT_STEPS,
        },
        "PROMPT_LINEAR_DETECT_END_STATE": {
            "category": "Linear reasoning mode",
            "category_en": "Linear Reasoning",
            "used_in": "linear_reasoning_service.py",
            "description": "Check whether you have reached the end.",
            "template": PROMPT_LINEAR_DETECT_END_STATE,
        },
        # AI Guided Creation
        "PROMPT_PROJECT_GUIDE_CONVERSATION": {
            "category": "AI Guided Creation",
            "category_en": "Project Creation",
            "used_in": "ai_guide.py",
            "description": "Multiple round dialogue guidance to collect information",
            "template": PROMPT_PROJECT_GUIDE_CONVERSATION,
        },
        "PROMPT_PROJECT_EXTRACTION": {
            "category": "AI Guided Creation",
            "category_en": "Project Creation",
            "used_in": "ai_guide.py, demo.py",
            "description": "Extract structured project data",
            "template": PROMPT_PROJECT_EXTRACTION,
        },
        # Public information mode
        "PROMPT_PUBLIC_INFO_GUIDE_CONVERSATION": {
            "category": "Public information mode",
            "category_en": "Public Info",
            "used_in": "ai_guide.py",
            "description": "Public event tracking dialogue",
            "template": PROMPT_PUBLIC_INFO_GUIDE_CONVERSATION,
        },
        "PROMPT_PUBLIC_INFO_EXTRACTION": {
            "category": "Public information mode",
            "category_en": "Public Info",
            "used_in": "ai_guide.py",
            "description": "Extraction of public event data",
            "template": PROMPT_PUBLIC_INFO_EXTRACTION,
        },
        # Search and monitoring
        "PROMPT_SEARCH_AND_ANALYZE": {
            "category": "Search and monitoring",
            "category_en": "Search & Monitoring",
            "used_in": "search_service.py",
            "description": "Search and analyze the latest information",
            "template": PROMPT_SEARCH_AND_ANALYZE,
        },
        "PROMPT_ANALYZE_FRONTIER_MATCH": {
            "category": "Search and monitoring",
            "category_en": "Search & Monitoring",
            "used_in": "reality_watcher_service.py",
            "description": "Match real events with predicted nodes",
            "template": PROMPT_ANALYZE_FRONTIER_MATCH,
        },
    }

    # External Prompt (not in templates.py, managed independently)
    # Dynamic reading of demo-gateway configuration
    demo_prefixes = _read_demo_gateway_prefixes()

    external_prompts = {
        "DEMO_FRIENDLY_PREFIX": {
            "category": "Demo dialogue style",
            "category_en": "Demo Conversation Style",
            "used_in": "demo-gateway → /api/demo/chat",
            "description": "A warm and friendly dialogue style",
            "content": demo_prefixes.get("DEMO_FRIENDLY_PREFIX", "(Not found)"),
            "is_external": True,
        },
        "DEMO_PROFESSIONAL_PREFIX": {
            "category": "Demo dialogue style",
            "category_en": "Demo Conversation Style",
            "used_in": "demo-gateway → /api/demo/chat",
            "description": "A calm, professional dialogue style",
            "content": demo_prefixes.get("DEMO_PROFESSIONAL_PREFIX", "(Not found)"),
            "is_external": True,
        },
        "DEMO_GRAPH_FRIENDLY_PREFIX": {
            "category": "Demo picture and text style",
            "category_en": "Demo Graph Style",
            "used_in": "demo-gateway → /api/demo/simulate",
            "description": "Warm and friendly text style of picture nodes",
            "content": demo_prefixes.get("DEMO_GRAPH_FRIENDLY_PREFIX", "(Not found)"),
            "is_external": True,
        },
        "DEMO_GRAPH_PROFESSIONAL_PREFIX": {
            "category": "Demo picture and text style",
            "category_en": "Demo Graph Style",
            "used_in": "demo-gateway → /api/demo/simulate",
            "description": "Calm professional diagram node text style",
            "content": demo_prefixes.get("DEMO_GRAPH_PROFESSIONAL_PREFIX", "(Empty string)"),
            "is_external": True,
        },
    }

    # Build return data
    prompts = {}
    for name, meta in prompts_metadata.items():
        prompts[name] = {
            "name": name,
            "category": meta["category"],
            "category_en": meta["category_en"],
            "used_in": meta["used_in"],
            "description": meta["description"],
            "content": meta["template"].template,
        }

    # Add external prompt
    for name, meta in external_prompts.items():
        prompts[name] = {
            "name": name,
            "category": meta["category"],
            "category_en": meta["category_en"],
            "used_in": meta["used_in"],
            "description": meta["description"],
            "content": meta["content"],
            "is_external": True,
        }

    return {
        "version": PROMPT_VERSION,
        "changelog": PROMPT_CHANGELOG,
        "total_count": len(prompts),
        "prompts": prompts,
    }
