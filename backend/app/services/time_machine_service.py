"""
Time Machine Service - Core Time Machine Service

A time-back system for linear reasoning mode. From the historical date onwards, progressing step by step to the present day,
Execute at each time step: Search → Match → Mark/Inject → Advance.

Design principles:
- Reuse the branch generation logic of LinearReasoningService.
- All image operations are completed in memory and are ultimately saved as GraphVersion.
- Time-limited search to prevent future information leakage.
- Step-by-step checkpoint supports progress tracking and cancellation.
"""

import json
import logging
import re
from datetime import datetime, date, timedelta
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.db import models
from app.db.models import generate_uuid
from app.services.search_service import SearchService, SearchResult, GroundedSearchResponse, get_search_service
from app.services.llm_service import (
    LLMService,
    get_judgment_llm_service,
    get_llm_service,
)
from app.services.linear_reasoning_service import (
    LinearReasoningService,
    get_linear_reasoning_service,
    generate_node_id,
)
from app.services.rate_limiter import wait_for_rate_limit
from app.prompts import (
    PROMPT_ANALYZE_FRONTIER_MATCH,
    PROMPT_TIME_MACHINE_GENERATE_REALITY_NODE,
    render_prompt,
)
from app.prompts.utils import has_complete_match_checks, infer_output_language
from app.config_llm import TimeMachineDefaults

logger = logging.getLogger(__name__)


# ============================================================================
# Data Classes
# ============================================================================

@dataclass
class TimeMachineConfig:
    """Time Machine running configuration"""
    start_date: date
    end_date: date
    step_interval_days: int = 7
    max_branches_per_step: int = 3
    topic: str = ""
    context: str = ""
    confidence_threshold: float = 0.5
    search_language: str = "zh"
    merge_frequency: int = 0  # Default disable merging to improve speed

    @property
    def reasoning_context(self) -> str:
        """Background for generating and judging; search always uses a short topic."""
        return self.context.strip() or self.topic


@dataclass
class TimeMachineStepResult:
    """Single-step execution result"""
    success: bool
    step_number: int
    time_window_start: datetime
    time_window_end: datetime
    action: str  # marked_and_advanced | reality_injected | skipped | error
    matched_node_id: Optional[str] = None
    match_confidence: float = 0.0
    search_summary: str = ""
    reasoning: str = ""
    new_nodes_count: int = 0
    frontier_count: int = 0
    tokens_used: int = 0
    cost_usd: float = 0.0
    new_reasoning_step: int = 0  # The reasoning step after advancement, used to track the steps
    error: Optional[str] = None


@dataclass
class TimeMachineResult:
    """Complete running results"""
    success: bool
    run_id: str
    project_id: str
    total_steps: int = 0
    completed_steps: int = 0
    total_nodes: int = 0
    total_edges: int = 0
    total_marks: int = 0
    total_no_match: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    result_version_id: Optional[str] = None
    error: Optional[str] = None


# ============================================================================
# Main Service
# ============================================================================

class TimeMachineService:
    """
    Time Machine core services

    Execution process:
    1. Initialize linear reasoning (create initial nodes + first advance)
    2. Calculation time step list
    3. For each time step:
       a. Time-limited search
       b. Analyze frontier matching
       c. Mark/Inject/Skip
       d. Advance generation of new branches
       e. Record step log
    4. After all windows are saved successfully, the final image is saved as GraphVersion.
    """

    def __init__(
        self,
        search_service: Optional[SearchService] = None,
        llm_service: Optional[LLMService] = None,
        generation_llm_service: Optional[LLMService] = None,
        linear_service: Optional[LinearReasoningService] = None,
    ):
        # Search is only required after entering a certain time window. Delayed initialization allows for initialization, cancellation, and
        # All window failures caused by no search configuration follow the clear rollback state machine.
        self.search_service = search_service
        # llm_service is retained as an injection point for the judgment service to avoid affecting existing tests and callers.
        # Uses a judgment model for matching historical evidence; only uses the generative model when injecting real events that have not been covered.
        self.llm_service = llm_service or get_judgment_llm_service()
        self.generation_llm_service = generation_llm_service or get_llm_service()
        self.linear_service = linear_service or get_linear_reasoning_service()

    async def execute(
        self,
        project_id: str,
        config: TimeMachineConfig,
        run_id: str,
        db: Session,
    ) -> TimeMachineResult:
        """
        Execute the complete Time Machine cycle

        This is a method for long-term operation, called in background tasks.
        """
        logger.info(f"[TimeMachine] Starting run {run_id} for project {project_id}")
        logger.info(f"[TimeMachine] Topic: {config.topic}")
        logger.info(f"[TimeMachine] Date range: {config.start_date} to {config.end_date}")

        # Load run records
        run = db.query(models.TimeMachineRun).filter(
            models.TimeMachineRun.id == run_id
        ).first()
        if not run:
            return TimeMachineResult(
                success=False, run_id=run_id, project_id=project_id,
                error="Run record not found",
            )

        if run.status == "cancelled":
            return TimeMachineResult(
                success=True,
                run_id=run_id,
                project_id=project_id,
                total_steps=run.total_steps or 0,
                completed_steps=run.completed_steps or 0,
                total_tokens=run.total_tokens or 0,
                total_cost_usd=run.total_cost_usd or 0.0,
            )

        # Update status is running.
        run.status = "running"
        run.started_at = datetime.utcnow()
        db.commit()

        total_tokens = 0
        total_cost = 0.0
        total_marks = 0
        total_no_match = 0

        try:
            # 1. Initialize linear reasoning
            logger.info("[TimeMachine] Initializing linear reasoning...")
            init_result = await self.linear_service.initialize(
                project_id=project_id,
                context=config.reasoning_context,
                config={
                    "max_total_steps": 100,  # The time machine does not restrict step count
                    "max_branches_per_step": config.max_branches_per_step,
                    "merge_frequency": config.merge_frequency,
                },
            )

            nodes = init_result.nodes
            edges = init_result.edges
            frontier = init_result.current_frontier
            current_step = init_result.current_step
            total_tokens += init_result.total_tokens

            # First advance: Generate the first layer of predictions from the initial node.
            logger.info("[TimeMachine] Initial advance...")
            advance_result = await self.linear_service.advance_one_step(
                project_id=project_id,
                context=config.reasoning_context,
                nodes=nodes,
                edges=edges,
                current_frontier=frontier,
                current_step=current_step,
                config={
                    "max_branches_per_step": config.max_branches_per_step,
                    "merge_frequency": config.merge_frequency,
                },
            )

            total_tokens += advance_result.total_tokens
            if not advance_result.success:
                raise RuntimeError("Initial candidate generation failed")

            # Set predicted_time (the end time of the first time window) for the new node that is being initially advanced.
            first_window_end = min(
                config.start_date + timedelta(days=config.step_interval_days),
                config.end_date,
            )
            for node in advance_result.new_nodes:
                if not node.get("actual_time") and not node.get("predicted_time"):
                    node["predicted_time"] = first_window_end.isoformat()
            nodes.extend(advance_result.new_nodes)
            edges.extend(advance_result.new_edges)
            frontier = advance_result.new_frontier
            current_step = advance_result.step_number

            # 2. Calculation time steps
            time_steps = self._calculate_time_steps(
                config.start_date, config.end_date, config.step_interval_days
            )
            run.total_steps = len(time_steps)
            db.commit()

            logger.info(f"[TimeMachine] {len(time_steps)} time steps to execute")

            # 3. Execute each time step
            for i, (window_start, window_end) in enumerate(time_steps):
                step_number = i + 1

                # Check cancellation
                db.refresh(run)
                if run.status == "cancelled":
                    logger.info(f"[TimeMachine] Run cancelled at step {step_number}")
                    return TimeMachineResult(
                        success=True,
                        run_id=run_id,
                        project_id=project_id,
                        total_steps=len(time_steps),
                        completed_steps=run.completed_steps or 0,
                        total_tokens=total_tokens,
                        total_cost_usd=total_cost,
                    )

                logger.info(
                    f"[TimeMachine] Step {step_number}/{len(time_steps)}: "
                    f"{window_start.strftime('%Y-%m-%d')} to {window_end.strftime('%Y-%m-%d')}"
                )

                # Execute one-step
                step_result = await self._execute_single_step(
                    step_number=step_number,
                    time_window_start=window_start,
                    time_window_end=window_end,
                    nodes=nodes,
                    edges=edges,
                    frontier=frontier,
                    current_step=current_step,
                    config=config,
                    project_id=project_id,
                )

                total_tokens += step_result.tokens_used
                total_cost += step_result.cost_usd

                # Record step log
                step_log = models.TimeMachineStepLog(
                    run_id=run_id,
                    step_number=step_number,
                    time_window_start=window_start,
                    time_window_end=window_end,
                    action=step_result.action,
                    matched_node_id=step_result.matched_node_id,
                    match_confidence=step_result.match_confidence,
                    search_summary=step_result.search_summary[:2000] if step_result.search_summary else None,
                    reasoning=step_result.reasoning[:2000] if step_result.reasoning else None,
                    new_nodes_count=step_result.new_nodes_count,
                    frontier_count=step_result.frontier_count,
                    tokens_used=step_result.tokens_used,
                    cost_usd=step_result.cost_usd,
                )
                db.add(step_log)

                if not step_result.success:
                    run.status = "failed"
                    run.completed_at = datetime.utcnow()
                    run.error_message = (step_result.error or "Time Machine step failed")[:2000]
                    run.total_tokens = total_tokens
                    run.total_cost_usd = total_cost
                    db.commit()

                    return TimeMachineResult(
                        success=False,
                        run_id=run_id,
                        project_id=project_id,
                        total_steps=len(time_steps),
                        completed_steps=run.completed_steps or 0,
                        total_tokens=total_tokens,
                        total_cost_usd=total_cost,
                        error=run.error_message,
                    )

                # Update the picture in memory
                # int is an immutable type, and it must be synchronized with current_step here.
                if step_result.new_reasoning_step > current_step:
                    current_step = step_result.new_reasoning_step

                if step_result.action in ("marked_and_advanced", "reality_injected"):
                    total_marks += 1
                elif step_result.action == "skipped":
                    total_no_match += 1

                # Update run-time checkpoint
                run.completed_steps = step_number
                run.current_time_cursor = window_end
                run.total_tokens = total_tokens
                run.total_cost_usd = total_cost
                run.total_marks = total_marks
                run.total_no_match = total_no_match
                db.commit()

            # A request for cancellation may still be received after the end of the last window.
            db.refresh(run)
            if run.status == "cancelled":
                return TimeMachineResult(
                    success=True,
                    run_id=run_id,
                    project_id=project_id,
                    total_steps=len(time_steps),
                    completed_steps=run.completed_steps or 0,
                    total_tokens=total_tokens,
                    total_cost_usd=total_cost,
                )

            # 4. Save the final picture as GraphVersion.
            version_id = self._save_graph_version(
                project_id=project_id,
                nodes=nodes,
                edges=edges,
                frontier=frontier,
                config=config,
                db=db,
            )

            # 5. Synchronize LinearSimulationConfig (the front end reads current_step and current_frontier from this table)
            linear_config = db.query(models.LinearSimulationConfig).filter(
                models.LinearSimulationConfig.project_id == project_id
            ).first()
            if linear_config:
                linear_config.current_step = current_step
                linear_config.current_frontier = json.dumps(frontier)

            # 6. Update run-end state
            run.status = "completed" if run.status != "cancelled" else "cancelled"
            run.completed_at = datetime.utcnow()
            run.result_version_id = version_id
            run.total_nodes = len(nodes)
            run.total_edges = len(edges)
            run.total_tokens = total_tokens
            run.total_cost_usd = total_cost
            run.total_marks = total_marks
            run.total_no_match = total_no_match
            db.commit()

            logger.info(
                f"[TimeMachine] Run completed: {len(nodes)} nodes, {len(edges)} edges, "
                f"{total_marks} marks, {total_no_match} no-match"
            )

            return TimeMachineResult(
                success=True,
                run_id=run_id,
                project_id=project_id,
                total_steps=len(time_steps),
                completed_steps=run.completed_steps,
                total_nodes=len(nodes),
                total_edges=len(edges),
                total_marks=total_marks,
                total_no_match=total_no_match,
                total_tokens=total_tokens,
                total_cost_usd=total_cost,
                result_version_id=version_id,
            )

        except Exception as e:
            logger.error(f"[TimeMachine] Run failed: {e}", exc_info=True)
            db.rollback()
            run.status = "failed"
            run.completed_at = datetime.utcnow()
            run.error_message = str(e)[:2000]
            run.total_tokens = total_tokens
            run.total_cost_usd = total_cost
            db.commit()

            return TimeMachineResult(
                success=False,
                run_id=run_id,
                project_id=project_id,
                total_tokens=total_tokens,
                total_cost_usd=total_cost,
                error=str(e),
            )

    def _calculate_time_steps(
        self,
        start_date: date,
        end_date: date,
        interval_days: int,
    ) -> List[Tuple[datetime, datetime]]:
        """Calculating the Time Window List"""
        steps = []
        current = datetime.combine(start_date, datetime.min.time())
        end = datetime.combine(end_date, datetime.min.time())

        while current < end:
            window_end = min(current + timedelta(days=interval_days), end)
            steps.append((current, window_end))
            current = window_end

        return steps

    def _extract_source_name(self, url: str) -> Optional[str]:
        """Extract the source name from URL."""
        if not url:
            return None

        # Common media mapping
        media_map = {
            "reuters.com": "Reuters",
            "bloomberg.com": "Bloomberg",
            "wsj.com": "Wall Street Journal",
            "nytimes.com": "New York Times",
            "bbc.com": "BBC",
            "bbc.co.uk": "BBC",
            "cnn.com": "CNN",
            "ft.com": "Financial Times",
            "sina.com.cn": "Xinanlang",
            "163.com": "NetEase",
            "qq.com": "Tencent",
            "sohu.com": "Sohu",
            "caixin.com": "Caixin",
            "yicai.com": "First Finance",
            "cls.cn": "China Economic News Agency",
            "thepaper.cn": "Pangpai News",
            "xinhuanet.com": "Xinhua News Agency",
            "chinadaily.com.cn": "China Daily",
        }

        url_lower = url.lower()
        for domain, name in media_map.items():
            if domain in url_lower:
                return name

        # Extract domain name from URL.
        try:
            from urllib.parse import urlparse
            parsed = urlparse(url)
            host = parsed.netloc
            # Remove www prefix
            if host.startswith("www."):
                host = host[4:]
            # Take the first part as the name.
            parts = host.split(".")
            if len(parts) >= 2:
                return parts[-2].capitalize()
            return host
        except Exception:
            return None

    def _attach_sources_to_node_data(
        self,
        node_data: Dict,
        search_results: List[SearchResult],
        provider: str = "tavily",
    ) -> None:
        """Attach search results as source to node data"""
        if not search_results:
            return

        sources = []
        for i, result in enumerate(search_results[:5]):  # Maximum 5 sources
            sources.append({
                "id": generate_uuid(),
                "source_type": "search_engine",
                "provider": provider,
                "url": result.url,
                "title": result.title,
                "source_name": self._extract_source_name(result.url),
                "published_at": result.published_date,
                "snippet": result.snippet,
                "relevance_score": max(0.0, 1.0 - (i * 0.15)),
            })

        node_data["sources"] = sources

    async def _execute_single_step(
        self,
        step_number: int,
        time_window_start: datetime,
        time_window_end: datetime,
        nodes: List[Dict],
        edges: List[Dict],
        frontier: List[str],
        current_step: int,
        config: TimeMachineConfig,
        project_id: str,
    ) -> TimeMachineStepResult:
        """
        Execute single time steps

        Process:
        Time-limited searches
        2. Analysis of frontier matching
        Marking/injection/jumping
        4. Advance the generation of new branches
        """
        step_tokens = 0

        try:
            # Get current frontier nodes
            frontier_nodes = [n for n in nodes if n.get("id") in frontier]
            if not frontier_nodes:
                return TimeMachineStepResult(
                    success=False,
                    step_number=step_number,
                    time_window_start=time_window_start,
                    time_window_end=time_window_end,
                    action="error",
                    error="No frontier nodes available",
                )

            # Time-limited searches
            await wait_for_rate_limit()
            window_start_str = time_window_start.strftime("%Y-%m-%d")
            window_end_str = time_window_end.strftime("%Y-%m-%d")

            if self.search_service is None:
                try:
                    self.search_service = get_search_service()
                except Exception as exc:
                    return TimeMachineStepResult(
                        success=False,
                        step_number=step_number,
                        time_window_start=time_window_start,
                        time_window_end=time_window_end,
                        action="error",
                        search_summary=f"Search failed: {exc}",
                        frontier_count=len(frontier),
                        tokens_used=step_tokens,
                        cost_usd=0.0,
                        error=f"Search failed: {exc}",
                    )

            search_result = await self.search_service.search_and_analyze_time_bounded(
                query=config.topic,
                context=config.reasoning_context,
                time_window_start=time_window_start.date().isoformat(),
                time_window_end=time_window_end.date().isoformat(),
                language=config.search_language,
            )

            step_tokens += search_result.input_tokens + search_result.output_tokens

            if not search_result.success:
                # The "missing information" cannot be continued as an "incident" when a historical search fails.
                logger.warning(f"[TimeMachine] Search failed at step {step_number}: {search_result.error}")
                return TimeMachineStepResult(
                    success=False,
                    step_number=step_number,
                    time_window_start=time_window_start,
                    time_window_end=time_window_end,
                    action="error",
                    search_summary=f"Search failed: {search_result.error}",
                    frontier_count=len(frontier),
                    tokens_used=step_tokens,
                    cost_usd=self.search_service.estimate_cost(step_tokens, 0),
                    error=f"Search failed: {search_result.error}",
                )

            # 2. Analysis of frontier matching
            await wait_for_rate_limit()
            analysis = await self._analyze_frontier_match_with_time(
                frontier_nodes=frontier_nodes,
                search_result=search_result,
                project_context=config.reasoning_context,
                window_start_str=window_start_str,
                window_end_str=window_end_str,
            )
            step_tokens += analysis.get("tokens", 0)
            step_cost = analysis.get("cost_usd", 0.0)

            if analysis.get("error"):
                return TimeMachineStepResult(
                    success=False,
                    step_number=step_number,
                    time_window_start=time_window_start,
                    time_window_end=time_window_end,
                    action="error",
                    search_summary=(search_result.content or "")[:500],
                    reasoning=analysis.get("no_action_reason", "Reality matching failed"),
                    frontier_count=len(frontier),
                    tokens_used=step_tokens,
                    cost_usd=step_cost,
                    error=f"Reality matching failed: {analysis['error']}",
                )

            best_match = analysis.get("best_match")
            has_significant_news = analysis.get("has_significant_news", False)
            suggested_branch = analysis.get("suggested_branch")

            # 3. Decision-making
            if best_match and best_match.get("confidence", 0) >= config.confidence_threshold:
                # Situation A: Match successful → Mark + Advance
                matched_id = best_match["node_id"]
                logger.info(
                    f"[TimeMachine] Step {step_number}: Matched node {matched_id[:8]} "
                    f"(confidence: {best_match['confidence']:.2f})"
                )

                new_nodes, new_edges, new_frontier, new_step, adv_tokens, adv_cost = await self._mark_and_advance(
                    nodes=nodes,
                    edges=edges,
                    frontier=frontier,
                    matched_node_id=matched_id,
                    current_step=current_step,
                    config=config,
                    project_id=project_id,
                    time_window_end=time_window_end,  # End time of the transmission time window
                    search_results=search_result.search_results,  # Transmit search results for additional sources
                )
                step_tokens += adv_tokens
                step_cost += adv_cost
                # Set predicted_time for the newly generated prediction node.
                for node in new_nodes:
                    if not node.get("actual_time"):  # Only set the nodes that have not been set up actual_time.
                        node["predicted_time"] = time_window_end.isoformat()
                nodes.extend(new_nodes)
                edges.extend(new_edges)
                frontier.clear()
                frontier.extend(new_frontier)

                return TimeMachineStepResult(
                    success=True,
                    step_number=step_number,
                    time_window_start=time_window_start,
                    time_window_end=time_window_end,
                    action="marked_and_advanced",
                    matched_node_id=matched_id,
                    match_confidence=best_match["confidence"],
                    search_summary=(search_result.content or "")[:500],
                    reasoning=best_match.get("reasoning", ""),
                    new_nodes_count=len(new_nodes),
                    frontier_count=len(new_frontier),
                    tokens_used=step_tokens,
                    cost_usd=step_cost,
                    new_reasoning_step=new_step,
                )

            elif has_significant_news and suggested_branch:
                # Situation B: There is an event but it does not match → Inject real nodes + advance
                logger.info(
                    f"[TimeMachine] Step {step_number}: Reality injection - "
                    f"'{suggested_branch.get('label', 'unknown')}'"
                )

                inject_tokens = 0
                reality_node = await self._generate_reality_node(
                    project_context=config.reasoning_context,
                    search_content=search_result.content,
                    window_start_str=window_start_str,
                    window_end_str=window_end_str,
                    frontier_nodes=frontier_nodes,
                    fallback_label=suggested_branch.get("label", "Verified development"),
                    fallback_description=suggested_branch.get("description", ""),
                )
                inject_tokens += reality_node.get("tokens", 0)
                step_tokens += inject_tokens
                step_cost += reality_node.get("cost_usd", 0.0)

                reality_label = reality_node.get("label", suggested_branch.get("label", "Actual development"))
                reality_desc = reality_node.get("description", suggested_branch.get("description", ""))

                new_nodes, new_edges, new_frontier, new_step, adv_tokens, adv_cost = await self._inject_reality_and_advance(
                    nodes=nodes,
                    edges=edges,
                    frontier=frontier,
                    reality_label=reality_label,
                    reality_description=reality_desc,
                    current_step=current_step,
                    config=config,
                    project_id=project_id,
                    time_window_end=time_window_end,  # End time of the transmission time window
                    search_results=search_result.search_results,  # Transmit search results for additional sources
                )
                step_tokens += adv_tokens
                step_cost += adv_cost
                # Set predicted_time for the newly generated prediction node.
                for node in new_nodes:
                    if not node.get("actual_time"):  # Only set the nodes that have not been set up actual_time.
                        node["predicted_time"] = time_window_end.isoformat()
                nodes.extend(new_nodes)
                edges.extend(new_edges)
                frontier.clear()
                frontier.extend(new_frontier)

                return TimeMachineStepResult(
                    success=True,
                    step_number=step_number,
                    time_window_start=time_window_start,
                    time_window_end=time_window_end,
                    action="reality_injected",
                    search_summary=(search_result.content or "")[:500],
                    reasoning=(
                        analysis.get("reasoning")
                        or f"Injected a verified development: {reality_label}"
                    ),
                    new_nodes_count=len(new_nodes) + 1,  # +1 for injected reality node
                    frontier_count=len(new_frontier),
                    tokens_used=step_tokens,
                    cost_usd=step_cost,
                    new_reasoning_step=new_step,
                )

            else:
                # Situation C: No major events → On standby (do nothing, keep the frontier unchanged)
                logger.info(
                    f"[TimeMachine] Step {step_number}: No significant events, skipping "
                    f"(frontier unchanged: {len(frontier)} nodes)"
                )

                # Airspace: No advance, no modification of any node status, frontier remains unchanged.
                # The next time window will continue to verify the same batch of frontier nodes.
                return TimeMachineStepResult(
                    success=True,
                    step_number=step_number,
                    time_window_start=time_window_start,
                    time_window_end=time_window_end,
                    action="skipped",  # New action type indicates idle
                    search_summary=(search_result.content or "")[:500],
                    reasoning=analysis.get("no_action_reason", "No major incidents, on standby for the next time window."),
                    new_nodes_count=0,
                    frontier_count=len(frontier),
                    tokens_used=step_tokens,
                    cost_usd=step_cost,
                    new_reasoning_step=current_step,  # Keep current steps, do not advance
                )

        except Exception as e:
            logger.error(f"[TimeMachine] Step {step_number} failed: {e}", exc_info=True)
            return TimeMachineStepResult(
                success=False,
                step_number=step_number,
                time_window_start=time_window_start,
                time_window_end=time_window_end,
                action="error",
                tokens_used=step_tokens,
                cost_usd=self.search_service.estimate_cost(step_tokens, 0),
                error=str(e),
            )

    async def _analyze_frontier_match_with_time(
        self,
        frontier_nodes: List[Dict],
        search_result: GroundedSearchResponse,
        project_context: str,
        window_start_str: str,
        window_end_str: str,
    ) -> Dict[str, Any]:
        """
        Analyze the matching between search results and frontier nodes
        Reuse RealityWatcherService's prompt but add time context
        """
        # Building node description
        nodes_desc = "\n".join([
            f"- Node {i+1} [{n['id'][:8]}]: {n.get('label', '')}\n  Description: {n.get('description', '')[:200]}"
            for i, n in enumerate(frontier_nodes)
        ])

        # Add time context before searching content
        time_header = f"[Time window: {window_start_str} to {window_end_str}]\n\n"
        search_content = time_header + (search_result.content[:3000] if search_result.content else "No search results")

        prompt = render_prompt(
            PROMPT_ANALYZE_FRONTIER_MATCH,
            project_context=project_context[:1000],
            nodes_description=nodes_desc,
            search_content=search_content,
            output_language=infer_output_language(project_context),
        )

        response = await self.llm_service.generate(
            prompt=prompt,
            expect_json=True,
            temperature=0.2,
            max_tokens=4096,
            reasoning={"enabled": False},
        )

        tokens = response.input_tokens + response.output_tokens

        if not response.success or not response.parsed_json:
            return {
                "best_match": None,
                "has_significant_news": False,
                "suggested_branch": None,
                "no_action_reason": f"Analysis failed: {response.error}",
                "tokens": tokens,
                "cost_usd": getattr(response, "reported_cost_usd", None) or 0.0,
                "error": response.error or "Invalid structured response",
            }

        data = response.parsed_json

        # Type safety: LLM may return a string instead of a number.
        matched_index = data.get("matched_node_index")
        if matched_index is not None:
            try:
                matched_index = int(matched_index)
            except (ValueError, TypeError):
                matched_index = None
        try:
            confidence = float(data.get("confidence", 0))
        except (ValueError, TypeError):
            confidence = 0.0
        if data.get("outcome_type", "confirmed") not in {"confirmed", "modified"}:
            matched_index = None
        if matched_index is not None and not has_complete_match_checks(data):
            matched_index = None

        best_match = None
        if matched_index is not None and 1 <= matched_index <= len(frontier_nodes):
            node = frontier_nodes[matched_index - 1]
            best_match = {
                "node_id": node["id"],
                "node_label": node.get("label", ""),
                "confidence": confidence,
                "outcome_type": data.get("outcome_type", "confirmed"),
                "actual_outcome": data.get("actual_outcome", ""),
                "new_facts": data.get("new_facts", []),
                "reasoning": data.get("reasoning", ""),
            }

        suggested_branch = None
        if data.get("has_significant_unmatched_news") and data.get("suggested_branch_if_unmatched"):
            branch_data = data["suggested_branch_if_unmatched"]
            label = str(branch_data.get("label") or "Verified development")
            label = re.sub(
                r"^Node\s+\d+(?:\s*\[[^\]]+\])?\s*:\s*",
                "",
                label,
                flags=re.IGNORECASE,
            )
            suggested_branch = {
                "label": label,
                "description": branch_data.get("description", ""),
            }

        return {
            "best_match": best_match,
            "has_significant_news": data.get("has_significant_unmatched_news", False),
            "suggested_branch": suggested_branch,
            "no_action_reason": None if best_match or suggested_branch else "No matching or significant news found",
            "tokens": tokens,
            "cost_usd": getattr(response, "reported_cost_usd", None) or 0.0,
            "error": None,
        }

    async def _generate_reality_node(
        self,
        project_context: str,
        search_content: str,
        window_start_str: str,
        window_end_str: str,
        frontier_nodes: List[Dict],
        fallback_label: str = "Verified development",
        fallback_description: str = "",
    ) -> Dict[str, Any]:
        """
        Generate a node that describes the actual event based on the search results.
        """
        frontier_desc = "\n".join([
            f"- {n.get('label', '')}: {n.get('description', '')[:100]}"
            for n in frontier_nodes
        ])

        prompt = render_prompt(
            PROMPT_TIME_MACHINE_GENERATE_REALITY_NODE,
            project_context=project_context[:1000],
            search_content=search_content[:3000],
            window_start=window_start_str,
            window_end=window_end_str,
            frontier_nodes_desc=frontier_desc,
            output_language=infer_output_language(project_context),
        )

        await wait_for_rate_limit()
        response = await self.generation_llm_service.generate(
            prompt=prompt,
            expect_json=True,
            temperature=0.3,
            max_tokens=1024,
        )

        tokens = response.input_tokens + response.output_tokens

        if response.success and response.parsed_json:
            data = response.parsed_json
            return {
                "label": data.get("label") or fallback_label,
                "description": data.get("description") or fallback_description,
                "key_facts": data.get("key_facts", []),
                "tokens": tokens,
                "cost_usd": getattr(response, "reported_cost_usd", None) or 0.0,
            }

        return {
            "label": fallback_label,
            "description": fallback_description or search_content[:200],
            "key_facts": [],
            "tokens": tokens,
            "cost_usd": getattr(response, "reported_cost_usd", None) or 0.0,
        }

    async def _mark_and_advance(
        self,
        nodes: List[Dict],
        edges: List[Dict],
        frontier: List[str],
        matched_node_id: str,
        current_step: int,
        config: TimeMachineConfig,
        project_id: str,
        time_window_end: datetime = None,  # Used for setting up actual_time.
        search_results: List[SearchResult] = None,  # Search results for additional sources
    ) -> Tuple[List[Dict], List[Dict], List[str], int, int, float]:
        """
        Mark the matching node as happened, exclude sibling nodes, and proceed further.

        Return: (new_nodes, new_edges, new_frontier, new_step, advance_tokens)
        """
        # Mark the matching node as happened.
        for node in nodes:
            if node.get("id") == matched_node_id:
                node["reality_status"] = "happened"
                node["marked_at"] = datetime.utcnow().isoformat()
                # Set the actual occurrence time
                if time_window_end:
                    node["actual_time"] = time_window_end.isoformat()
                # Additional search source
                if search_results:
                    self._attach_sources_to_node_data(
                        node,
                        search_results,
                        provider=getattr(self.search_service, "provider", "tavily"),
                    )
            elif node.get("id") in frontier and node.get("id") != matched_node_id:
                # Exclude sibling nodes on the same level
                node["reality_status"] = "excluded"
                node["is_frontier"] = False

        # New frontier only has matching nodes
        new_frontier_for_advance = [matched_node_id]

        # Advance
        advance_result = await self.linear_service.advance_one_step(
            project_id=project_id,
            context=config.reasoning_context,
            nodes=nodes,
            edges=edges,
            current_frontier=new_frontier_for_advance,
            current_step=current_step,
            config={
                "max_branches_per_step": config.max_branches_per_step,
                "merge_frequency": config.merge_frequency,
            },
        )

        if advance_result.success:
            return (
                advance_result.new_nodes,
                advance_result.new_edges,
                advance_result.new_frontier,
                advance_result.step_number,
                advance_result.total_tokens,
                getattr(advance_result, "total_cost_usd", 0.0),
            )

        raise RuntimeError("Failed to generate candidates after matched reality")

    async def _inject_reality_and_advance(
        self,
        nodes: List[Dict],
        edges: List[Dict],
        frontier: List[str],
        reality_label: str,
        reality_description: str,
        current_step: int,
        config: TimeMachineConfig,
        project_id: str,
        time_window_end: datetime = None,  # Used for setting up actual_time.
        search_results: List[SearchResult] = None,  # Search results for additional sources
    ) -> Tuple[List[Dict], List[Dict], List[str], int, int, float]:
        """
        Inject real nodes (when there is no frontier match), then advance

        Return: (new_nodes, new_edges, new_frontier, new_step, advance_tokens)
        """
        # Find the parent node of the current frontier node (used to connect to a new real node)
        # Get the parent node of the first frontier node.
        parent_id = None
        for frontier_id in frontier:
            for edge in edges:
                if edge.get("target_id") == frontier_id:
                    parent_id = edge.get("source_id")
                    break
            if parent_id:
                break

        # If the parent node cannot be found, use the first node in frontier as the parent node.
        if not parent_id and frontier:
            parent_id = frontier[0]

        # Create a real node
        reality_node_id = generate_node_id()
        reality_node = {
            "id": reality_node_id,
            "label": reality_label,
            "description": reality_description,
            "node_type": "step",
            "probability": 1.0,
            "reasoning_step": current_step + 1,
            "is_frontier": True,
            "reality_status": "happened",
            "marked_at": datetime.utcnow().isoformat(),
            "actual_time": time_window_end.isoformat() if time_window_end else None,  # Set the actual occurrence time
            "extra_data": json.dumps({"source": "time_machine_reality_injection"}, ensure_ascii=False),
        }

        # Add search source to real nodes
        if search_results:
            self._attach_sources_to_node_data(
                reality_node,
                search_results,
                provider=getattr(self.search_service, "provider", "tavily"),
            )

        # Create edges from parent nodes to real nodes
        new_edges_list = []
        if parent_id:
            reality_edge = {
                "id": generate_node_id(),
                "source_id": parent_id,
                "target_id": reality_node_id,
                "probability": 1.0,
            }
            new_edges_list.append(reality_edge)

        # Exclude all current frontier nodes
        for node in nodes:
            if node.get("id") in frontier:
                node["reality_status"] = "excluded"
                node["is_frontier"] = False

        # Add real nodes to the diagram.
        nodes.append(reality_node)
        edges.extend(new_edges_list)

        # Advance from real nodes
        advance_result = await self.linear_service.advance_one_step(
            project_id=project_id,
            context=config.reasoning_context,
            nodes=nodes,
            edges=edges,
            current_frontier=[reality_node_id],
            current_step=current_step + 1,
            config={
                "max_branches_per_step": config.max_branches_per_step,
                "merge_frequency": config.merge_frequency,
            },
        )

        if advance_result.success:
            # Return to a new node (excluding real nodes that have already been added to nodes)
            return (
                advance_result.new_nodes,
                advance_result.new_edges,
                advance_result.new_frontier,
                advance_result.step_number,
                advance_result.total_tokens,
                getattr(advance_result, "total_cost_usd", 0.0),
            )

        raise RuntimeError("Failed to generate candidates after reality injection")

    async def _advance_only(
        self,
        nodes: List[Dict],
        edges: List[Dict],
        frontier: List[str],
        current_step: int,
        config: TimeMachineConfig,
        project_id: str,
    ) -> Tuple[List[Dict], List[Dict], List[str], int, int]:
        """
        Only advance (when no match)

        Select the most probabilities frontier node as a continuing direction and advance.
        """
        if not frontier:
            return ([], [], [], current_step, 0)

        # Select the most probable frontier node
        frontier_nodes = [n for n in nodes if n.get("id") in frontier]
        if frontier_nodes:
            best_node = max(frontier_nodes, key=lambda n: n.get("probability", 0))
            advance_frontier = [best_node["id"]]

            # Mark the selected node (not marked as happy, because there is no realistic validation)
            # Remove the other nodes from the frontier to limit branching.
            for node in nodes:
                if node.get("id") in frontier and node.get("id") != best_node["id"]:
                    node["is_frontier"] = False
        else:
            advance_frontier = frontier[:1]

        advance_result = await self.linear_service.advance_one_step(
            project_id=project_id,
            context=config.reasoning_context,
            nodes=nodes,
            edges=edges,
            current_frontier=advance_frontier,
            current_step=current_step,
            config={
                "max_branches_per_step": config.max_branches_per_step,
                "merge_frequency": config.merge_frequency,
            },
        )

        if advance_result.success:
            return (
                advance_result.new_nodes,
                advance_result.new_edges,
                advance_result.new_frontier,
                advance_result.step_number,
                advance_result.total_tokens,
            )

        return ([], [], advance_frontier, current_step, 0)

    def _save_graph_version(
        self,
        project_id: str,
        nodes: List[Dict],
        edges: List[Dict],
        frontier: List[str],
        config: TimeMachineConfig,
        db: Session,
    ) -> str:
        """The final saved image is GraphVersion."""
        version_id = generate_uuid()
        tree_id = generate_uuid()

        snapshot = {
            "nodes": nodes,
            "edges": edges,
            "end_states": [],  # Linear mode no end
            "frontier_node_ids": frontier,
            "reasoning_mode": "linear",
            "context": (
                f"{config.reasoning_context}\n\n"
                f"Time range: {config.start_date} to {config.end_date}"
            ),
            "time_machine": {
                "start_date": config.start_date.isoformat(),
                "end_date": config.end_date.isoformat(),
                "step_interval_days": config.step_interval_days,
            },
        }

        version = models.GraphVersion(
            id=version_id,
            project_id=project_id,
            tree_id=tree_id,
            tree_number=1,
            version_number=1,
            label=f"Time Machine: {config.topic}",
            source="time_machine",
            snapshot_data=json.dumps(snapshot, ensure_ascii=False, default=str),
        )

        db.add(version)

        # Update the project current_version_id.
        project = db.query(models.Project).filter(
            models.Project.id == project_id
        ).first()
        if project:
            project.current_version_id = version_id

        db.commit()

        logger.info(f"[TimeMachine] Saved graph version {version_id}")
        return version_id


# ============================================================================
# Global Instance
# ============================================================================

_time_machine_service: Optional[TimeMachineService] = None


def get_time_machine_service() -> TimeMachineService:
    """Single case for accessing Time Machine services"""
    global _time_machine_service
    if _time_machine_service is None:
        _time_machine_service = TimeMachineService()
    return _time_machine_service
