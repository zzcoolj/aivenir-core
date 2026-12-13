"""Linear initialization: form → mandatory search → evidence-backed draft → save."""
import logging
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, ValidationError, model_validator
from sqlalchemy.orm import Session
from app.db.base import get_db
from app.db import crud
from app.models.project import Project, ProjectCreate
from app.models.linear_initialization import (
    StrictModel, Brief, Evidence, KnowledgeGraph, Initialization, render_context,
)
from app.services.llm_service import get_llm_service, LLMService
from app.services.runtime_settings import get_runtime_model_settings
from app.services.linear_initialization_pipeline import InitializationPipeline
from app.services.linear_source_reader import LinearSourceReader
from app.services.search_service import get_search_service
from app.services.linear_input_sources import select_initialization_sources

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/inputs/linear", tags=["Linear initialization"])


class InitializeRequest(StrictModel):
    brief: Brief
    background: str = ""

    @model_validator(mode="after")
    def validate_task(self):
        # Validate the actual supported runtime before spending search/model calls.
        from datetime import date
        from app.services.linear_kg_contract import prepare_brief
        try:
            date.fromisoformat(self.brief.horizon)
            prepare_brief(self.brief.model_dump(mode="json"))
        except ValueError as exc:
            raise ValueError("Choose a horizon after the starting date and a daily or weekly check interval.") from exc
        return self


class Draft(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    initialization: Initialization


def get_initialization_judge():
    runtime = get_runtime_model_settings()
    return LLMService(provider="openrouter", model=runtime.judgment_model or runtime.generation_model)


async def generate_json(prompt: str, service=None, max_tokens=None, temperature=None, parameters=None, response_schema=None):
    parameters = parameters or get_runtime_model_settings().linear
    max_tokens = max_tokens or parameters.pipeline_max_tokens
    temperature = parameters.extraction_temperature if temperature is None else temperature
    try:
        response = await (service or get_llm_service()).generate(
            prompt, expect_json=True, temperature=temperature, max_tokens=max_tokens,
            timeout=parameters.pipeline_timeout, reasoning={"enabled": False},
            **({"response_schema": response_schema} if response_schema is not None else {}),
        )
        if not response.success or not response.parsed_json:
            logger.warning("Initialization model response failed: model=%s finish=%s error=%s",
                           response.model, response.finish_reason, response.error)
            raise ValueError("No valid model response")
        return response.parsed_json
    except Exception:
        logger.exception("Linear initialization model failure")
        raise HTTPException(502, "The initialization model failed. Try again.")


@router.post("/initialize", response_model=Draft)
async def initialize(request: InitializeRequest):
    # One deterministic query from the confirmed brief; no extra planning or Jev call.
    parameters = get_runtime_model_settings().linear
    b = request.brief
    query = f"{b.question} {b.scope.include} {b.as_of.isoformat()}"
    try:
        search_service = get_search_service()
        search = await search_service.search_and_analyze_time_bounded(
            query=query, context=f"Starting date: {b.as_of}. Horizon: {b.horizon}. Check interval: {b.step_scale}.",
            language="zh", max_results=parameters.search_results, time_window_end=(b.as_of + timedelta(days=1)).isoformat(),
        )
        if not search.success:
            raise ValueError("Search unavailable")
    except Exception:
        logger.exception("Mandatory initialization search failed")
        raise HTTPException(503, "Web search failed and initialization stopped. Check the search settings or try again.")
    searched_at = datetime.now(timezone.utc).isoformat()
    evidence = ([Evidence(id="U1", kind="user", label="User-provided background", content=request.background)]
                if request.background else [])
    selected = select_initialization_sources(search.search_results, b.as_of, parameters.selected_sources)
    evidence += [Evidence(id=f"E{i+1}", kind="search", label=r.title, content=r.snippet,
        url=r.url, published_date=getattr(r, "published_date", None), retrieved_at=searched_at)
        for i,r in enumerate(selected)]
    try:
        judge_service = get_initialization_judge()
        generation_service = get_llm_service()
        async def generate(stage, prompt, response_schema=None):
            return await generate_json(prompt,
                service=judge_service if stage == 'judge' else generation_service,
                max_tokens=parameters.pipeline_max_tokens, parameters=parameters,
                response_schema=response_schema,
                temperature=parameters.source_judge_temperature if stage == 'judge' else parameters.extraction_temperature)
        pipeline = InitializationPipeline(generate, LinearSourceReader(search_service).read)
        pipeline.parameters = parameters
        content = await pipeline.run(b, evidence)
        result = Initialization(brief=b,
            knowledge_graph=KnowledgeGraph(nodes=[*content.nodes, *content.evidence], edges=content.edges),
            uncertainties=content.uncertainties)
        return Draft(name=content.name, initialization=result)
    except (ValidationError, ValueError):
        logger.exception("Invalid initialization pipeline result")
        raise HTTPException(502, "Initialization stopped during source reading, extraction, review, or merge.")


@router.post("/projects", response_model=Project, status_code=201)
async def save(request: Draft, db: Session = Depends(get_db)):
    # No score-bearing Stakeholder rows are created for new linear inputs.
    project = ProjectCreate(name=request.name, context=render_context(request.initialization),
        reasoning_mode="linear", linear_input=request.initialization)
    return crud.create_project(db, project)
