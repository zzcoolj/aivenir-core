"""The terminal priority input interface, independently maintains dialogue, extraction and input conversion."""
import json
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any, Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from app.services.llm_service import get_llm_service
from app.prompts.templates import render_prompt
from app.prompts.inputs.end_state import GUIDE, EXTRACTION

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/inputs/end-state", tags=["EndState Input"])

class EndStateConversationMessage(BaseModel):
    """Dialogue message"""
    role: str  # "user" | "assistant"
    content: str

class EndStateChatRequest(BaseModel):
    """Dialogue request"""
    message: str = Field(..., min_length=1, description="User messages")
    conversation_history: List[EndStateConversationMessage] = Field(
        default_factory=list,
        description="Dialogue history"
    )

class EndStateChatResponse(BaseModel):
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

class EndStateExtractionMessage(BaseModel):
    """The speaker who retains the message when extracting is not accepted as a system character."""
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)

class EndStateExtractRequest(BaseModel):
    """Extract project input from a complete and orderly conversation."""
    messages: List[EndStateExtractionMessage] = Field(..., min_length=1)
    force_extract: bool = Field(
        default=False,
        description="Mandatory extraction, even if the information is incomplete"
    )

    @model_validator(mode="after")
    def require_user_message(self):
        if not any(message.role == "user" and message.content.strip() for message in self.messages):
            raise ValueError("messages must contain at least one nonempty user message.")
        return self

class EndStateExtractedStakeholder(BaseModel):
    """Extracted stakeholders"""
    name: str
    leverage: int = Field(..., ge=0, le=10)
    leverage_explanation: str
    resistance: int = Field(..., ge=0, le=10)
    resistance_explanation: str
    relationship: int = Field(..., ge=0, le=10)
    relationship_explanation: str
    hidden_agenda: str

class EndStateExtractResponse(BaseModel):
    """Extract response"""
    success: bool
    name: str = ""
    name_english: Optional[str] = None
    context: str = ""
    stakeholders: List[EndStateExtractedStakeholder] = Field(default_factory=list)
    extraction_confidence: float = Field(default=0, ge=0, le=1)
    warnings: List[str] = Field(default_factory=list)
    raw_extraction: Optional[Dict[str, Any]] = None

@router.post("/chat", response_model=EndStateChatResponse)
async def chat_with_guide(request: EndStateChatRequest):
    """
    AI Guided dialogue

    Have multiple rounds of dialogue with AI to gradually collect project information.
    AI will analyze user input and ask targeted questions until the information is sufficiently complete.
    """
    # Format the conversation history
    history_text = _format_conversation_history(request.conversation_history)
    # Render Prompt
    current_date = datetime.now().strftime("%Y-%m-%d")
    try:
        prompt = render_prompt(
            GUIDE,
            current_date=current_date,
            conversation_history=history_text,
            user_message=request.message,
        )

        logger.info(f"AI Guide Chat - Prompt length: {len(prompt)} chars")
    except Exception as e:
        logger.error(f"Failed to render prompt: {e}")
        raise HTTPException(status_code=500, detail="The prompt could not be rendered.")

    # Call LLM
    llm_service = get_llm_service()
    try:
        response = await llm_service.generate(
            prompt,
            expect_json=True,
            temperature=0.7,
            max_tokens=4096,
            timeout=90.0,
            reasoning=None,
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
        return EndStateChatResponse(
            ai_message="The model could not analyze the input. Try again or describe the situation another way.",

            completeness_score=0,
            missing_info=["System error, please try again."],
            ready_for_extraction=False,
        )

    if not response.parsed_json:
        logger.error(f"Failed to parse JSON from LLM response (length: {len(response.content)})")
        logger.error(f"Response content: {response.content[:500]}")
        return EndStateChatResponse(
            ai_message="Who are the key people or groups involved, and what outcome do you want?",

            completeness_score=0.3,
            missing_info=["More details are needed"],
            ready_for_extraction=False,
        )

    data = response.parsed_json

    return EndStateChatResponse(
        ai_message=data.get("ai_message", "Please continue describing the situation."),

        completeness_score=data.get("completeness_score", 0),
        missing_info=data.get("missing_info", []),
        ready_for_extraction=data.get("ready_for_extraction", False),
    )

@router.post("/extract", response_model=EndStateExtractResponse)
async def extract_project_data(request: EndStateExtractRequest):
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
            EXTRACTION,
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
        return EndStateExtractResponse(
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

            stakeholders.append(EndStateExtractedStakeholder(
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

    return EndStateExtractResponse(
        success=True,
        name=name,
        name_english=name_english,
        context=context,
        stakeholders=stakeholders,
        extraction_confidence=raw_extraction.get("extraction_confidence", 0.5),
        warnings=raw_extraction.get("warnings", []),
        raw_extraction=raw_extraction,
    )

def _format_conversation_history(history: List[EndStateConversationMessage]) -> str:
    """Format the conversation history as text"""
    if not history:
        return "(New conversation, this is the user's first message)"

    lines = []
    for msg in history:
        role_label = "User" if msg.role == "user" else "AI"
        lines.append(f"**{role_label}**: {msg.content}")

    return "\n".join(lines)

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
