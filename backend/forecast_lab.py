"""Local experiment server: no main app, database or scheduled jobs.

Run from backend/: uv run uvicorn forecast_lab:app --host 127.0.0.1 --port 8012
"""

import asyncio
import json
import logging
import hashlib
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.services.forecast_lab import ForecastExperiment, TaskCard, now
from app.models.linear_forecast import ResearchState
from app.services.forecast_article_reader import ForecastArticleReader
from app.services.forecast_scenarios import generate_scenarios
from app.services.llm_service import get_llm_service, get_judgment_llm_service
from app.services.runtime_settings import get_runtime_model_settings
from app.services.search_service import get_search_service
from app.config import settings

app = FastAPI(title="Aivenir question-led experiment")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
ROOT = Path(__file__).resolve().parent / ".forecast-lab"
TASKS: dict[str, asyncio.Task] = {}
log = logging.getLogger("uvicorn.error")
STAGES = dict(
    materials="Read original questions and solve the text",
    plan="Set up this search",
    search="Search Web",
    select="Filter and URL to Heavy",
    read="Read and parse the web page",
    extract="Drawing up of candidate knowledge paragraph by paragraph",
    collect="A compilation of the candidates and originals of this article",
    review="Uniformly audited by articles",
    candidate_check="Process check candidate time",
    source="Skip unreadable sources",
    knowledge="Temporary verification KG",
    assess="Assessing target issues",
    publish="Save two charts for this cycle",
    snapshot="Read saved problems with KG",
    scenarios="Generate conditional scenario routes",
    save_scenarios="Program verify format and references and save them",
)


def path_for(identifier):
    try:
        identifier = str(UUID(identifier))
    except ValueError:
        raise HTTPException(404, "The experiment doesn't exist.")
    return ROOT / f"{identifier}.json"


def save(run):
    ROOT.mkdir(exist_ok=True)
    path = path_for(run["id"])
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(run, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    temp.replace(path)


def load(identifier):
    path = path_for(identifier)
    if not path.exists():
        raise HTTPException(404, "The experiment doesn't exist.")
    run = json.loads(path.read_text(encoding="utf-8"))
    if run["status"] == "running" and identifier not in TASKS:
        run.update(
            status="failed", error="Backend restart leads to an interruption; the result is preserved, please recheck manually"
        )
        save(run)
    return run


async def execute(run):
    def record(stage, status, input, output, event_id=None):
        if event_id is None:
            event_id = f"event-{len(run['events'])+1}"
            event = dict(
                id=event_id,
                stage=stage,
                title=STAGES[stage],
                round=run["round"],
                started_at=now().isoformat(),
            )
            run["events"].append(event)
        else:
            event = next(e for e in run["events"] if e["id"] == event_id)
        event.update(status=status, input=input, output=output)
        if status != "running":
            event["finished_at"] = now().isoformat()
        run["current_stage"] = stage
        save(run)
        log.info(
            "run=%s round=%s stage=%s status=%s", run["id"], run["round"], stage, status
        )
        return event_id

    try:
        if run.get("mode") == "scenarios":
            record("snapshot", "succeeded", run["source_snapshot"],
                   dict(card=run["card"], state=run["state"]))
            service = ForecastExperiment(
                None, None, get_llm_service(), None,
                get_runtime_model_settings().linear, record,
            )
            graph = await generate_scenarios(service, ResearchState.model_validate(run["state"]))
            run.update(scenario_graph=graph.model_dump(mode="json"), status="succeeded", error=None)
            record("save_scenarios", "succeeded", graph.model_dump(mode="json"),
                   dict(scenario_graph=run["scenario_graph"], kg_changed=False,
                        checks="A maximum of two routes, one to two steps each; citation number exists. No test is made as to whether the situation is reasonable or will occur."))
            return
        frozen = run.get("mode") == "rebuild"
        search = None if frozen else get_search_service()
        service = ForecastExperiment(
            search,
            None if frozen else ForecastArticleReader(),
            get_llm_service(),
            get_judgment_llm_service(),
            get_runtime_model_settings().linear,
            record,
        )
        output = await service.run(
            ResearchState.model_validate(run["state"]), run["round"],
            materials=run.get("materials"),
        )
        if frozen:
            graph = await generate_scenarios(service, output)
            run["scenario_graph"] = graph.model_dump(mode="json")
        run.update(state=output.model_dump(mode="json"), status="succeeded", error=None)
        run["versions"].append(dict(round=run["round"], state=run["state"]))
    except asyncio.CancelledError:
        run.update(status="failed", error="The experiment was interrupted and two charts of the current cycle were not saved; results retained")
        raise
    except Exception as exc:
        run.update(status="failed", error=str(exc))
        log.exception("Experiment failed: run=%s", run["id"])
    finally:
        if run["status"] == "failed":
            for event in run["events"]:
                if event["status"] == "running":
                    event.update(
                        status="failed",
                        finished_at=now().isoformat(),
                        error=run["error"],
                    )
        run["finished_at"] = now().isoformat()
        save(run)
        TASKS.pop(run["id"], None)


def dispatch(run):
    if TASKS:
        raise HTTPException(409, "The experiment is already running. Please wait for completion.")
    save(run)
    TASKS[run["id"]] = asyncio.create_task(execute(run))
    return run


@app.get("/api/forecast-lab/status")
def status():
    runtime = get_runtime_model_settings()
    return dict(
        stages=STAGES,
        generation_model=runtime.generation_model,
        judgment_model=runtime.judgment_model or runtime.generation_model,
        provider=runtime.provider,
        search_provider=settings.WEB_SEARCH_PROVIDER,
        model_configured=bool(settings.OPENROUTER_API_KEY),
        search_configured=bool(
            settings.TAVILY_API_KEY
            if settings.WEB_SEARCH_PROVIDER == "tavily"
            else settings.EXA_API_KEY
        ),
        parameters=runtime.linear.model_dump(),
        active_runs=list(TASKS),
    )


@app.post("/api/forecast-lab/runs", status_code=202)
async def create(card: TaskCard):
    initial = card.initial_state().model_dump(mode="json")
    return dispatch(
        dict(
            id=str(uuid4()),
            status="running",
            round=1,
            created_at=now().isoformat(),
            card=card.model_dump(mode="json"),
            state=initial,
            versions=[],
            events=[],
            annotations=[],
            error=None,
        )
    )


@app.get("/api/forecast-lab/runs")
def list_runs():
    return [
        dict(
            id=(r := load(p.stem))["id"],
            status=r["status"],
            question=r["card"]["question"],
            created_at=r["created_at"],
            round=r["round"],
        )
        for p in sorted(ROOT.glob("*.json"), reverse=True)
    ]


@app.get("/api/forecast-lab/runs/{identifier}")
def get_run(identifier: str):
    return load(identifier)


@app.post("/api/forecast-lab/runs/{identifier}/checks", status_code=202)
async def check(identifier: str):
    run = load(identifier)
    if run.get("mode") in {"scenarios", "rebuild"}:
        raise HTTPException(422, "Scenario experiment only for re-use material; regeneration using scenario generation portal")
    if run["status"] == "running":
        raise HTTPException(409, "This experiment is running.")
    if ResearchState.model_validate(run["state"]).brief.target.window_end <= now():
        raise HTTPException(422, "Target time frame closed; results verified are not being implemented for the pilot")
    run.update(status="running", round=run["round"] + 1, error=None)
    return dispatch(run)


def execution_metadata():
    """Report Git provenance when available, including from archive installs."""
    root = Path(__file__).resolve().parent
    try:
        revision = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=root,
                                  capture_output=True, text=True)
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                                cwd=root, capture_output=True, text=True)
    except OSError:
        return dict(execution_revision=None, execution_dirty=None)
    return dict(execution_revision=revision.stdout.strip() if revision.returncode == 0 else None,
                execution_dirty=bool(status.stdout.strip()) if status.returncode == 0 else None)


@app.post("/api/forecast-lab/runs/{identifier}/rebuild-knowledge", status_code=202)
async def rebuild_knowledge(identifier: str):
    source = load(identifier)
    if source["status"] != "succeeded":
        raise HTTPException(409, "Please complete and save the source experiment.")
    if source.get("materials"):
        materials = source["materials"]
    else:
        events = [e for e in source["events"] if e["round"] == source["round"]]
        selections = [e for e in events if e["stage"] == "select" and e["status"] == "succeeded"]
        reads = [e for e in events if e["stage"] == "read" and e["status"] == "succeeded"]
        if not selections or not reads:
            raise HTTPException(422, "This record does not search for filtering and deciphering text. Please open the raw materials experiment.")
        materials = dict(selected=selections[-1]["output"]["selected"],
                         bodies=reads[-1]["output"]["bodies"], material_as_of=source["state"]["as_of"])
    material_as_of = materials["material_as_of"]
    card = TaskCard.model_validate(source["card"])
    initial = card.initial_state().model_dump(mode="json")
    initial["as_of"] = material_as_of
    digest = hashlib.sha256(json.dumps(materials, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return dispatch(dict(
        id=str(uuid4()), mode="rebuild", status="running", round=1,
        created_at=now().isoformat(), card=source["card"], state=initial,
        materials=materials,
        source_snapshot=dict(run_id=identifier, knowledge_as_of=material_as_of,
                             materials_sha256=digest,
                             note="Inputs from the same user, source list and reconciliation of body; retrieving, article-level review, evaluation and generation of scenarios without search or web page reading.", **execution_metadata()),
        versions=[], events=[], annotations=[], error=None,
    ))


@app.post("/api/forecast-lab/runs/{identifier}/scenarios", status_code=202)
async def scenarios(identifier: str):
    source = load(identifier)
    if source["status"] != "succeeded":
        raise HTTPException(409, "Please complete and save the source experiment.")
    state = ResearchState.model_validate(source["state"])
    if not state.knowledge_graph.evidence:
        raise HTTPException(422, "No stored source material available")
    digest = hashlib.sha256(json.dumps(source["state"], sort_keys=True,
                                     ensure_ascii=False).encode()).hexdigest()
    return dispatch(dict(
        id=str(uuid4()), mode="scenarios", status="running", round=1,
        created_at=now().isoformat(), card=source["card"], state=source["state"],
        materials=source.get("materials"),
        source_snapshot=dict(run_id=identifier, round=source["round"],
                             state_sha256=digest, knowledge_as_of=max(
                                 (e.retrieved_at for e in state.knowledge_graph.evidence),
                                 default=state.as_of).isoformat(),
                             source_revision=source.get("code_revision"),
                             note="Reused saved issue with KG; no estimate is made when the source code version is not recorded; this time only re-called scenario generation.", **execution_metadata()),
        versions=[], events=[], annotations=[], error=None,
    ))
