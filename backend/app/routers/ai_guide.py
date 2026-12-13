"""
AI Guided project creation API
Collect project information through dialogue and automatically extract structured data
Supports two modes:
1. Private information mode - Collect information from user conversations
2. Public Information Mode - Use network search to obtain public information
"""

import json
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ValidationError, model_validator

from app.services.llm_service import get_demo_llm_service, get_llm_service
from app.services.search_service import get_search_service
from app.prompts.templates import (
    PROMPT_PROJECT_GUIDE_CONVERSATION,
    PROMPT_DEMO_GUIDE_CONVERSATION,
    PROMPT_PROJECT_EXTRACTION_FROM_MESSAGES,
    PROMPT_PUBLIC_INFO_GUIDE_CONVERSATION,
    PROMPT_PUBLIC_INFO_EXTRACTION,
    render_prompt,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai-guide", tags=["AI Guide"])


# ============================================================================
# Request/Response Models
# ============================================================================

class ConversationMessage(BaseModel):
    """Dialogue message"""
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    """Dialogue request"""
    message: str = Field(..., min_length=1, description="User messages")
    conversation_history: List[ConversationMessage] = Field(
        default_factory=list,
        description="Dialogue history"
    )


class DemoChatRequest(ChatRequest):
    """Only the Demo version retains the old summary and system prefix protocol."""
    collected_info: Optional[Dict[str, Any]] = None
    system_prefix: Optional[str] = None


class ChatResponse(BaseModel):
    """Dialogue response"""
    ai_message: str = Field(..., description="AI Reply")
    completeness_score: float = Field(
        ...,
        ge=0,
        le=1,
        description="Information completeness (0-1)"
    )
    missing_info: List[str] = Field(
        default_factory=list,
        description="Missing key information"
    )
    ready_for_extraction: bool = Field(
        default=False,
        description="Can extraction be performed?"
    )


class DemoChatResponse(ChatResponse):
    collected_info: Dict[str, Any] = Field(default_factory=dict)


class ExtractionMessage(BaseModel):
    """The speaker who retains the message when extracting is not accepted as a system character."""
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class ExtractRequest(BaseModel):
    """Extract project input from a complete and orderly conversation."""
    messages: List[ExtractionMessage] = Field(..., min_length=1)
    force_extract: bool = Field(
        default=False,
        description="Mandatory extraction, even if the information is incomplete"
    )

    @model_validator(mode="after")
    def require_user_message(self):
        if not any(message.role == "user" and message.content.strip() for message in self.messages):
            raise ValueError("messages must contain at least one nonempty user message.")
        return self


class ExtractedStakeholder(BaseModel):
    """Extracted stakeholders"""
    name: str
    leverage: int = Field(..., ge=0, le=10)
    leverage_explanation: str
    resistance: int = Field(..., ge=0, le=10)
    resistance_explanation: str
    relationship: int = Field(..., ge=0, le=10)
    relationship_explanation: str
    hidden_agenda: str


class ExtractResponse(BaseModel):
    """Extract response"""
    success: bool
    name: str = ""
    name_english: Optional[str] = None
    context: str = ""
    stakeholders: List[ExtractedStakeholder] = Field(default_factory=list)
    extraction_confidence: float = Field(default=0, ge=0, le=1)
    warnings: List[str] = Field(default_factory=list)
    raw_extraction: Optional[Dict[str, Any]] = None


# ============================================================================
# API Endpoints
# ============================================================================

@router.post("/chat", response_model=ChatResponse)
async def chat_with_guide(
    request: ChatRequest,
    http_request: Request,
    x_aivenir_demo: Optional[str] = Header(default=None, alias="X-Aivenir-Demo"),
):
    """
    AI Guided dialogue

    Have multiple rounds of dialogue with AI to gradually collect project information.
    AI will analyze user input and ask targeted questions until the information is sufficiently complete.
    """
    # Format the conversation history
    history_text = _format_conversation_history(request.conversation_history)
    is_demo = x_aivenir_demo == "1"
    # The demo gateway follows the original protocol; the main program schema, Prompt, and responses do not include summaries.
    demo_request = None
    if is_demo:
        demo_body = await http_request.json()
        try:
            demo_request = DemoChatRequest.model_validate(demo_body)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors(), body=demo_body) from exc
    response_type = DemoChatResponse if is_demo else ChatResponse
    summary = {}
    if demo_request is not None:
        summary = {"collected_info": demo_request.collected_info or {}}

    def chat_response(**fields):
        result = response_type(**fields)
        return JSONResponse(content=result.model_dump()) if is_demo else result

    # Render Prompt
    current_date = datetime.now().strftime("%Y-%m-%d")
    try:
        prompt = render_prompt(
            PROMPT_DEMO_GUIDE_CONVERSATION if is_demo else PROMPT_PROJECT_GUIDE_CONVERSATION,
            current_date=current_date,
            conversation_history=history_text,
            user_message=request.message,
            **({"collected_info": json.dumps(demo_request.collected_info or {}, ensure_ascii=False, indent=2)} if demo_request else {}),
        )

        # If there is a system prefix, insert it at the beginning of the prompt.
        if demo_request and demo_request.system_prefix:
            prompt = demo_request.system_prefix + prompt

        logger.info(f"AI Guide Chat - Prompt length: {len(prompt)} chars")
    except Exception as e:
        logger.error(f"Failed to render prompt: {e}")
        raise HTTPException(status_code=500, detail="The prompt could not be rendered.")

    # Call LLM
    llm_service = (
        get_demo_llm_service() if x_aivenir_demo == "1" else get_llm_service()
    )
    try:
        response = await llm_service.generate(
            prompt,
            expect_json=True,
            temperature=0.7,
            # The public Demo is a short, interactive intake flow. Keep its
            # response bounded so it can complete within the gateway timeout.
            max_tokens=1024 if x_aivenir_demo == "1" else 4096,
            timeout=50.0 if x_aivenir_demo == "1" else 90.0,
            reasoning={"enabled": False} if x_aivenir_demo == "1" else None,
        )
    except Exception as e:
        logger.error(f"LLM call failed: {e}")
        raise HTTPException(status_code=500, detail="AI service is temporarily unavailable.")

    # Log response details
    logger.info(f"AI Guide Chat - Response success: {response.success}, "
                f"input_tokens: {response.input_tokens}, output_tokens: {response.output_tokens}, "
                f"finish_reason: {response.finish_reason}")

    if not response.success:
        logger.error(f"LLM response failed: {response.error}")
        logger.error(f"LLM response content: {response.content[:500] if response.content else 'EMPTY'}")
        return chat_response(
            ai_message="The model could not analyze the input. Try again or describe the situation another way.",
            **summary,
            completeness_score=0,
            missing_info=["System error, please try again."],
            ready_for_extraction=False,
        )

    if not response.parsed_json:
        logger.error(f"Failed to parse JSON from LLM response (length: {len(response.content)})")
        logger.error(f"Response content: {response.content[:500]}")
        return chat_response(
            ai_message="Who are the key people or groups involved, and what outcome do you want?",
            **summary,
            completeness_score=0.3,
            missing_info=["More details are needed"],
            ready_for_extraction=False,
        )

    data = response.parsed_json

    if demo_request is not None:
        summary["collected_info"] = _merge_collected_info(
            demo_request.collected_info or {}, data.get("collected_info_update", {})
        )

    return chat_response(
        ai_message=data.get("ai_message", "Please continue describing the situation."),
        **summary,
        completeness_score=data.get("completeness_score", 0),
        missing_info=data.get("missing_info", []),
        ready_for_extraction=data.get("ready_for_extraction", False),
    )


@router.post("/extract", response_model=ExtractResponse)
async def extract_project_data(request: ExtractRequest):
    """
    Extract structured project data from the complete conversation

    Convert the dialogue content into structured data required for project creation,
    Includes project name, background, stakeholders, etc.
    Each numerical rating comes with an explanation for AI.
    """
    # Rendering extraction of Prompt
    current_date = datetime.now().strftime("%Y-%m-%d")
    try:
        prompt = render_prompt(
            PROMPT_PROJECT_EXTRACTION_FROM_MESSAGES,
            current_date=current_date,
            messages=json.dumps(
                [message.model_dump() for message in request.messages],
                ensure_ascii=False,
                indent=2,
            ),
        )
    except Exception as e:
        logger.error(f"Failed to render extraction prompt: {e}")
        raise HTTPException(status_code=500, detail="The prompt could not be rendered.")

    # Call LLM
    llm_service = get_llm_service()
    try:
        response = await llm_service.generate(
            prompt,
            expect_json=True,
            temperature=0.3,  # Low temperature, more reliable output
            # The schema is compact; reserving 8K tokens can exceed a provider's
            # admission limit before it sees the request.
            max_tokens=4096,
            timeout=90.0,  # 90 seconds for LLM call
            reasoning={"enabled": False},
        )
    except Exception as e:
        logger.error(f"LLM extraction call failed: {e}")
        raise HTTPException(status_code=500, detail="AI service is temporarily unavailable.")

    if not response.success or not response.parsed_json:
        error_msg = response.error or "JSON parsing failed"
        logger.error(f"Extraction failed: {error_msg}")
        return ExtractResponse(
            success=False,
            warnings=[f"Extraction failed: {error_msg}. Please try again after providing more information."],
        )

    raw_extraction = response.parsed_json

    # Convert stakeholder data
    stakeholders = []
    for s in raw_extraction.get("stakeholders", []):
        try:
            leverage_data = s.get("leverage", {})
            resistance_data = s.get("resistance", {})
            relationship_data = s.get("relationship", {})

            stakeholders.append(ExtractedStakeholder(
                name=s.get("name", "Unknown"),
                leverage=_safe_int(leverage_data.get("value", 5), 0, 10),
                leverage_explanation=leverage_data.get("explanation", ""),
                resistance=_safe_int(resistance_data.get("value", 5), 0, 10),
                resistance_explanation=resistance_data.get("explanation", ""),
                relationship=_safe_int(relationship_data.get("value", 5), 0, 10),
                relationship_explanation=relationship_data.get("explanation", ""),
                hidden_agenda=s.get("hidden_agenda", ""),
            ))
        except Exception as e:
            logger.warning(f"Failed to parse stakeholder: {s}, error: {e}")
            continue

    # Format background text
    context = _format_background(raw_extraction.get("project_background", {}))

    # Get project name
    raw_name = raw_extraction.get("project_name", {})
    name = raw_name.get("value", "") if isinstance(raw_name, dict) else str(raw_name)
    name_english = raw_name.get("english") if isinstance(raw_name, dict) else None

    return ExtractResponse(
        success=True,
        name=name,
        name_english=name_english,
        context=context,
        stakeholders=stakeholders,
        extraction_confidence=raw_extraction.get("extraction_confidence", 0.5),
        warnings=raw_extraction.get("warnings", []),
        raw_extraction=raw_extraction,
    )


# ============================================================================
# Helper Functions
# ============================================================================

def _format_conversation_history(history: List[ConversationMessage]) -> str:
    """Format the conversation history as text"""
    if not history:
        return "(New conversation, this is the user's first message)"

    lines = []
    for msg in history:
        role_label = "User" if msg.role == "user" else "AI"
        lines.append(f"**{role_label}**: {msg.content}")

    return "\n".join(lines)


def _merge_collected_info(
    existing: Dict[str, Any],
    update: Dict[str, Any]
) -> Dict[str, Any]:
    """Demo only: Merge old protocol summary (cumulative update)."""
    result = dict(existing)

    for key, value in update.items():
        if value is None:
            continue

        if key == "stakeholders_mentioned":
            # Merge list, deduplicate
            existing_list = result.get(key, [])
            result[key] = list(set(existing_list + (value or [])))
        elif key == "objectives":
            # Merger target list
            existing_list = result.get(key, [])
            result[key] = list(set(existing_list + (value or [])))
        elif key == "stakeholder_details":
            # Merge dictionary
            existing_dict = result.get(key, {})
            existing_dict.update(value or {})
            result[key] = existing_dict
        elif value:
            # Cover update non-empty values
            result[key] = value

    return result


def _format_background(bg: Dict[str, Any]) -> str:
    """Format background information as text"""
    parts = []

    if bg.get("current_status"):
        parts.append(f"**Current status**: {bg['current_status']}")

    if bg.get("core_conflict"):
        parts.append(f"**Core conflict**: {bg['core_conflict']}")

    if bg.get("technical_analysis"):
        parts.append(f"**Analysis**: {bg['technical_analysis']}")

    if bg.get("objectives"):
        objectives = bg["objectives"]
        if isinstance(objectives, list):
            objectives = ", ".join(objectives)
        parts.append(f"**Objectives**: {objectives}")

    return "\n\n".join(parts) if parts else ""


def _safe_int(value: Any, min_val: int, max_val: int) -> int:
    """Convert security to integers, limit the range"""
    try:
        result = int(float(value))
        return max(min_val, min(max_val, result))
    except (TypeError, ValueError):
        return (min_val + max_val) // 2


# ============================================================================
# Public Information Mode (Public Info Mode)
# ============================================================================

class SearchResultItem(BaseModel):
    """Search result items"""
    title: str = ""
    snippet: str = ""
    url: str = ""


class PublicInfoChatRequest(BaseModel):
    """Public information mode conversation request"""
    message: str = Field(..., min_length=1, description="User messages")
    conversation_history: List[ConversationMessage] = Field(
        default_factory=list,
        description="Dialogue history"
    )
    topic: Optional[str] = Field(
        default=None,
        description="The tracking topic specified by the user (can be extracted from messages in the first round)"
    )


class PublicInfoChatResponse(BaseModel):
    """Public information mode dialogue response"""
    ai_message: str = Field(..., description="AI Reply")
    topic: str = Field(..., description="Organized tracking themes")
    search_results: List[SearchResultItem] = Field(
        default_factory=list,
        description="Relevant information searched for"
    )
    search_summary: str = Field(
        default="",
        description="Search result summary"
    )
    completeness_score: float = Field(
        ...,
        ge=0,
        le=1,
        description="Information completeness (0-1)"
    )
    missing_info: List[str] = Field(
        default_factory=list,
        description="Missing key information"
    )
    ready_for_extraction: bool = Field(
        default=False,
        description="Can extraction be performed?"
    )
    suggested_turns_remaining: int = Field(
        default=1,
        description="Recommended remaining conversation rounds"
    )


class PublicInfoExtractRequest(BaseModel):
    """Public information mode extraction request"""
    topic: str = Field(..., min_length=1, description="Tracking theme")
    collected_info: Dict[str, Any] = Field(
        default_factory=dict,
        description="Information collected during the conversation"
    )
    search_results: List[SearchResultItem] = Field(
        default_factory=list,
        description="Search results"
    )


class PublicInfoExtractedStakeholder(BaseModel):
    """Stakeholders extracted from the public information mode"""
    name: str
    role: str = ""
    leverage: int = Field(..., ge=0, le=10)
    leverage_explanation: str = ""
    stance: str = ""
    potential_actions: List[str] = Field(default_factory=list)


class PublicInfoExtractResponse(BaseModel):
    """Extracting responses in public information mode"""
    success: bool
    name: str = ""
    name_english: Optional[str] = None
    context: str = ""
    stakeholders: List[PublicInfoExtractedStakeholder] = Field(default_factory=list)
    extraction_confidence: float = Field(default=0, ge=0, le=1)
    data_sources: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    raw_extraction: Optional[Dict[str, Any]] = None


@router.post("/public-chat", response_model=PublicInfoChatResponse)
async def chat_with_public_info_guide(request: PublicInfoChatRequest):
    """
    Public information mode AI guided dialogue

    Use network search to obtain the latest public information, helping users to quickly clarify and track their targets.
    Usually, only 1-2 rounds of conversation are needed to collect enough information.
    """
    # Determine search topic
    search_topic = request.topic or request.message

    # Call the search service to get the latest information. If you have not configured a search key, you should also follow the downgrade prompts below.
    # Instead of letting the public information mode directly return to 500.
    try:
        search_service = get_search_service()
        search_response = await search_service.search_and_analyze(
            query=search_topic,
            context=f"The topic the user wants to track: {search_topic}.",
            language="zh",  # TODO: You can change the language settings or detect it from user settings.
            focus_recent_days=30,  # Follow the latest news in the past 30 days.
        )

        # Extract search results
        search_results = [
            SearchResultItem(
                title=r.title,
                snippet=r.snippet,
                url=r.url,
            )
            for r in search_response.search_results[:5]  # Maximum 5 articles
        ]

        # Format the search results for use with prompts
        search_results_text = _format_search_results_for_prompt(search_results)

        logger.info(f"Public Info Chat - Search completed, {len(search_results)} results")

    except Exception as e:
        logger.error(f"Search failed: {e}")
        # Continue searching when the search fails, but provide a prompt to the user.
        search_results = []
        search_results_text = "(Search is temporarily unavailable, please provide more information)"

    # Format the conversation history
    history_text = _format_conversation_history(request.conversation_history)
    # Render Prompt
    current_date = datetime.now().strftime("%Y-%m-%d")
    try:
        prompt = render_prompt(
            PROMPT_PUBLIC_INFO_GUIDE_CONVERSATION,
            current_date=current_date,
            user_topic=search_topic,
            search_results=search_results_text,
            conversation_history=history_text,
            user_message=request.message,
        )
        logger.info(f"Public Info Chat - Prompt length: {len(prompt)} chars")
    except Exception as e:
        logger.error(f"Failed to render prompt: {e}")
        raise HTTPException(status_code=500, detail="The prompt could not be rendered.")

    # Call LLM
    llm_service = get_llm_service()
    try:
        response = await llm_service.generate(
            prompt,
            expect_json=True,
            temperature=0.5,  # Lower temperature, more focused on facts
            max_tokens=4096,
            timeout=90.0,
        )
    except Exception as e:
        logger.error(f"LLM call failed: {e}")
        raise HTTPException(status_code=500, detail="AI service is temporarily unavailable.")

    logger.info(f"Public Info Chat - Response success: {response.success}, "
                f"input_tokens: {response.input_tokens}, output_tokens: {response.output_tokens}")

    if not response.success or not response.parsed_json:
        logger.error(f"LLM response failed or JSON parse failed: {response.error}")
        return PublicInfoChatResponse(
            ai_message="The model could not analyze the search results. Try again or rephrase the topic.",
            topic=search_topic,
            search_results=search_results,
            search_summary="Search completed, but analysis failed.",
            completeness_score=0.3,
            missing_info=["Analysis failed, please try again."],
            ready_for_extraction=False,
            suggested_turns_remaining=1,
        )

    data = response.parsed_json

    model_topic = data.get("topic")
    topic = model_topic.strip() if isinstance(model_topic, str) and model_topic.strip() else search_topic

    return PublicInfoChatResponse(
        ai_message=data.get("ai_message", "What would you like to track?"),
        topic=topic,
        search_results=search_results,
        search_summary=data.get("search_summary", ""),
        completeness_score=data.get("completeness_score", 0.5),
        missing_info=data.get("missing_info", []),
        ready_for_extraction=data.get("ready_for_extraction", False),
        suggested_turns_remaining=data.get("suggested_turns_remaining", 1),
    )


@router.post("/public-extract", response_model=PublicInfoExtractResponse)
async def extract_public_info_project_data(request: PublicInfoExtractRequest):
    """
    Extract structured project data from conversations in the public information mode

    Convert search results and conversation content into structured data required for project creation.
    Stakeholders base their decisions on publicly available information without conducting a deep analysis of hidden agendas.
    """
    # Format search results
    search_results_text = _format_search_results_for_prompt(request.search_results)
    collected_text = json.dumps(
        request.collected_info or {},
        ensure_ascii=False,
        indent=2
    )

    # Rendering extraction of Prompt
    current_date = datetime.now().strftime("%Y-%m-%d")
    try:
        prompt = render_prompt(
            PROMPT_PUBLIC_INFO_EXTRACTION,
            current_date=current_date,
            user_topic=request.topic,
            search_results=search_results_text,
            collected_info=collected_text,
        )
    except Exception as e:
        logger.error(f"Failed to render extraction prompt: {e}")
        raise HTTPException(status_code=500, detail="The prompt could not be rendered.")

    # Call LLM
    llm_service = get_llm_service()
    try:
        response = await llm_service.generate(
            prompt,
            expect_json=True,
            temperature=0.3,
            max_tokens=4096,
            timeout=90.0,
            reasoning={"enabled": False},
        )
    except Exception as e:
        logger.error(f"LLM extraction call failed: {e}")
        raise HTTPException(status_code=500, detail="AI service is temporarily unavailable.")

    if not response.success or not response.parsed_json:
        error_msg = response.error or "JSON parsing failed"
        logger.error(f"Public info extraction failed: {error_msg}")
        return PublicInfoExtractResponse(
            success=False,
            warnings=[f"Extraction failed: {error_msg}. Please try again after providing more information."],
        )

    raw_extraction = response.parsed_json

    # Convert stakeholder data
    stakeholders = []
    for s in raw_extraction.get("stakeholders", []):
        try:
            leverage_data = s.get("leverage", {})
            stakeholders.append(PublicInfoExtractedStakeholder(
                name=s.get("name", "Unknown"),
                role=s.get("role", ""),
                leverage=_safe_int(leverage_data.get("value", 5), 0, 10),
                leverage_explanation=leverage_data.get("explanation", ""),
                stance=s.get("stance", ""),
                potential_actions=s.get("potential_actions", []),
            ))
        except Exception as e:
            logger.warning(f"Failed to parse stakeholder: {s}, error: {e}")
            continue

    # Format background text
    context = _format_public_info_background(raw_extraction.get("project_background", {}))

    # Get project name
    raw_name = raw_extraction.get("project_name", {})
    name = raw_name.get("value", "") if isinstance(raw_name, dict) else str(raw_name)
    name_english = raw_name.get("english") if isinstance(raw_name, dict) else None

    return PublicInfoExtractResponse(
        success=True,
        name=name,
        name_english=name_english,
        context=context,
        stakeholders=stakeholders,
        extraction_confidence=raw_extraction.get("extraction_confidence", 0.5),
        data_sources=raw_extraction.get("data_sources", []),
        warnings=raw_extraction.get("warnings", []),
        raw_extraction=raw_extraction,
    )


def _format_search_results_for_prompt(search_results: List[SearchResultItem]) -> str:
    """Format the search results for use with prompts"""
    if not search_results:
        return "(No relevant search results found)"

    lines = []
    for i, result in enumerate(search_results, 1):
        lines.append(f"{i}. **{result.title}**")
        if result.snippet:
            lines.append(f"   {result.snippet}")
        if result.url:
            lines.append(f"   Source: {result.url}")
        lines.append("")

    return "\n".join(lines)


def _format_public_info_background(bg: Dict[str, Any]) -> str:
    """Background information of the format public information mode"""
    parts = []

    if bg.get("current_status"):
        parts.append(f"**Current status**: {bg['current_status']}")

    if bg.get("core_dynamics"):
        parts.append(f"**Core dynamics**: {bg['core_dynamics']}")

    if bg.get("key_metrics"):
        metrics = bg["key_metrics"]
        if isinstance(metrics, list):
            metrics = ", ".join(metrics)
        parts.append(f"**Key metrics**: {metrics}")

    if bg.get("time_horizon"):
        parts.append(f"**Tracking period**: {bg['time_horizon']}")

    if bg.get("objectives"):
        objectives = bg["objectives"]
        if isinstance(objectives, list):
            objectives = ", ".join(objectives)
        parts.append(f"**Outcomes to track**: {objectives}")

    return "\n\n".join(parts) if parts else ""
