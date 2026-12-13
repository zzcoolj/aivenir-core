"""
Aivenir Backend - FastAPI Application
Final priority future forecast simulator
"""

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from contextlib import asynccontextmanager
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

from app.config import settings, validate_settings
from app.routers import end_state_inputs, linear_inputs
from app.routers import health, projects, simulation, versions, restructure, ai_guide, linear, demo, reality_watcher, forecast, time_machine, settings as runtime_settings
from app.db.base import init_db
from app.exceptions import AivenirException, ErrorCode


# ============================================================================
# Config Auto-Sync
# ============================================================================

def auto_sync_config():
    """
    During startup, check whether config.yaml is updated compared to config_llm.py; if so, automatically apply the configuration.
    """
    backend_dir = Path(__file__).parent
    root_dir = backend_dir.parent
    config_yaml = root_dir / "config.yaml"
    config_llm_py = backend_dir / "app" / "config_llm.py"
    apply_script = root_dir / "scripts" / "apply_config.py"

    # Check if the file exists
    if not config_yaml.exists():
        return  # No config.yaml, skip

    if not apply_script.exists():
        return  # No apply_config.py script, skip.

    # Compare change time
    yaml_mtime = config_yaml.stat().st_mtime
    llm_mtime = config_llm_py.stat().st_mtime if config_llm_py.exists() else 0

    if yaml_mtime > llm_mtime:
        print("config.yaml changed. Updating generated configuration...")
        try:
            result = subprocess.run(
                [sys.executable, str(apply_script)],
                capture_output=True,
                text=True,
                cwd=str(root_dir)
            )
            if result.returncode == 0:
                print("Generated configuration updated.")
            else:
                print(f"⚠️ Configuration synchronization failed: {result.stderr}")
        except Exception as e:
            print(f"⚠️ Configuration synchronization error: {e}")

# ============================================================================
# Logging Configuration
# ============================================================================

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============================================================================
# Lifespan Events
# ============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application of life-cycle management
    """
    # Startup
    logger.info("🚀 Starting Aivenir Backend...")

    # Automatically synchronize config.yaml to code file
    auto_sync_config()

    logger.info(f"📊 Port: {settings.PORT}")
    logger.info(f"🤖 LLM Provider: {settings.LLM_PROVIDER}")
    logger.info(f"💾 Database: {settings.DATABASE_URL}")

    # Authentication Configuration
    config_issues = validate_settings()
    if config_issues:
        logger.warning("⚠️  Configuration Issues:")
        for issue in config_issues:
            logger.warning(f"   {issue}")
    else:
        logger.info("✅ Configuration validated successfully")

    # Database Initialization
    try:
        init_db()
        logger.info("✅ Database initialized successfully")
    except Exception as e:
        logger.error(f"❌ Database initialization failed: {e}")

    import asyncio
    from app.services.linear_watcher_scheduler import scheduler_loop
    watcher_task = asyncio.create_task(scheduler_loop())
    try:
        yield  # Apply Run
    finally:
        watcher_task.cancel()
        try: await watcher_task
        except asyncio.CancelledError: pass

    # Shutdown
    logger.info("👋 Shutting down Aivenir Backend...")

# ============================================================================
# FastAPI Application
# ============================================================================

app = FastAPI(
    title="Aivenir API",
    description="""
    **Future Forecast Simulator - v2 Version**

    A terminal priority decision tree generation system based on LLM, supporting:
    - Dynamic terminal generation (rather than predefined branches)
    - Multi-routine planning to every end.
    - Realistic markers and evolution correction
    - Project sustainability

    # Core innovation

    Workflow
    ```
    Context → LLM Generate final result → LLM Generate path → User marks reality → Automatic correction
    ```

    Two-tier structure
    1. ** Projection evolution**: user-visible decision tree and evolution
    2. ** Dynamic layer**: Advanced Prompt Engineering (Phase 2 will be extended to visible modelling)

    # The technology vault
    - FastAPI + LangGraph
    - SQLite + SQLAlchemy
    - Google Gemini 2.5 Flash
    - React Flow (frontend)
    """,
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ============================================================================
# CORS Middleware
# ============================================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# Exception Handlers
# ============================================================================

@app.exception_handler(AivenirException)
async def aivenir_exception_handler(request: Request, exc: AivenirException) -> JSONResponse:
    """
    Deal with custom Aivenir anomalies
    """
    logger.error(
        f"Aivenir Exception: {exc.error_code} - {exc.message}",
        extra={"details": exc.details, "path": request.url.path}
    )

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": exc.error_code,
            "message": exc.message,
            "details": exc.details,
            "path": request.url.path
        }
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """
    Error processing request authentication
    """
    errors = []
    for error in exc.errors():
        errors.append({
            "field": " -> ".join(str(loc) for loc in error["loc"]),
            "message": error["msg"],
            "type": error["type"]
        })

    logger.warning(
        f"Validation Error: {len(errors)} field(s) invalid",
        extra={"errors": errors, "path": request.url.path}
    )

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error_code": ErrorCode.VALIDATION_ERROR,
            "message": "Request for data validation failed",
            "details": {
                "errors": errors
            },
            "path": request.url.path
        }
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Deal with all uncaptured anomalies
    """
    logger.error(
        f"Unhandled Exception: {type(exc).__name__} - {str(exc)}",
        extra={"path": request.url.path},
        exc_info=True
    )

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error_code": ErrorCode.INTERNAL_ERROR,
            "message": "Internal server error, please try again later",
            "details": {
                "error_type": type(exc).__name__
            } if settings.DEBUG else {},
            "path": request.url.path
        }
    )


# ============================================================================
# Routers
# ============================================================================

app.include_router(health.router, prefix="/api", tags=["Health"])
app.include_router(projects.router, prefix="/api", tags=["Projects"])
app.include_router(simulation.router, prefix="/api", tags=["Simulation"])
app.include_router(versions.router, prefix="/api", tags=["Versions"])
app.include_router(restructure.router, prefix="/api", tags=["Restructure"])
app.include_router(end_state_inputs.router, prefix="/api")
app.include_router(linear_inputs.router, prefix="/api")
app.include_router(ai_guide.router, prefix="/api", tags=["AI Guide"])
app.include_router(linear.router, prefix="/api", tags=["Linear Reasoning"])
app.include_router(demo.router, prefix="/api", tags=["Demo"])
app.include_router(reality_watcher.router, prefix="/api", tags=["Reality Watcher"])
# Website publication is a separate, strictly read-only API surface.
from app.routers.public_linear import router as public_linear_router
app.include_router(public_linear_router, prefix="/api")

app.include_router(forecast.router, prefix="/api", tags=["Forecast"])
app.include_router(time_machine.router, prefix="/api", tags=["Time Machine"])
app.include_router(runtime_settings.router, prefix="/api", tags=["Runtime Settings"])

# ============================================================================
# Root Endpoint
# ============================================================================

@app.get("/")
async def root():
    """
    Root endpoint - API Information
    """
    return {
        "name": "Aivenir API",
        "version": "2.0.0",
        "description": "Future Forecast Simulator - Final Priority Version",
        "docs": "/docs",
        "health": "/api/health",
        "architecture": {
            "layer_1": "Forecast evolution (Context & Final & Path & Evolution)",
            "layer_2": "Power Layer (Advanced Prompt Engineering)"
        },
        "features": [
            "Dynamic terminal generation",
            "Multi-path planning",
            "Realism Marks and Crops",
            "Project durability",
            "Cost estimation"
        ],
        "ports": {
            "backend": 8000,
            "frontend": 3000
        },
        "status": "🚧 Under Active Development - Phase 1"
    }

# ============================================================================
# Run Configuration
# ============================================================================


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.RELOAD,
        log_level=settings.LOG_LEVEL.lower()
    )
