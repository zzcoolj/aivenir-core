"""
Reality Watcher Service - Automated real-time monitoring and marking services

is exclusively used for linear simulation mode (reasoning_mode="linear") and does not affect the priority end state mode.

Functions:
1. Get the current frontier node of the project
2. Search for the latest information in the real world.
3. Analyze which frontier node matches reality
4. Automatically mark nodes and advance the simulation

Design principles:
- Completely reuse existing linear simulation API.
- Do not modify any code for the priority end state mode.
- What the Agent can do = What the user can do
"""

import json
import logging
import re
from typing import Optional, List, Dict, Any
from datetime import datetime
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.db import models
from app.services.search_service import SearchService, SearchResult, GroundedSearchResponse, get_search_service
from app.db.models import generate_uuid
from app.services.llm_service import LLMService, get_judgment_llm_service
from app.prompts import PROMPT_ANALYZE_FRONTIER_MATCH, render_prompt
from app.prompts.utils import has_complete_match_checks, infer_output_language

logger = logging.getLogger(__name__)


# ============================================================================
# Data Classes
# ============================================================================

@dataclass
class MarkData:
    """Marked data"""
    outcome_type: str  # 'confirmed' | 'modified' | 'rejected'
    actual_outcome: str
    new_facts: List[str] = field(default_factory=list)
    user_notes: str = ""


@dataclass
class NodeMatch:
    """Node matching results"""
    node_id: str
    node_label: str
    confidence: float  # 0-1
    mark_data: MarkData
    reasoning: str
    evidence: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class SuggestedBranch:
    """Recommended new branch"""
    label: str
    description: str
    reasoning: str


@dataclass
class FrontierAnalysis:
    """Frontier analysis results"""
    best_match: Optional[NodeMatch] = None
    has_significant_news: bool = False
    suggested_new_branch: Optional[SuggestedBranch] = None
    no_action_reason: Optional[str] = None
    search_content: str = ""
    tokens_used: int = 0


@dataclass
class WatchRunResult:
    """Watch Execution Results"""
    success: bool
    action: str  # 'marked' | 'marked_and_advanced' | 'suggestion_added' | 'no_action' | 'error'
    node_id: Optional[str] = None  # If the node is marked
    new_node_id: Optional[str] = None  # If a new branch has been added (compatible with old code)
    suggestion_id: Optional[str] = None  # If a suggestion was created
    reason: Optional[str] = None
    tokens_used: int = 0
    cost_usd: float = 0.0
    error: Optional[str] = None
    marked_count: Optional[int] = None
    # The marker has been saved, but when linear automatic generation of the next layer is not complete, it retains its result for UI to prompt for recovery.
    auto_advance_status: Optional[str] = None


# ============================================================================
# Main Service
# ============================================================================

class RealityWatcherService:
    """
    Reality Watcher core services

    Execution process:
    1. The verification project is linear mode.
    2. Get the current frontier node
    3. Search for information in the real world
    4. Analyze frontier matching accuracy
    5. Execute action (mark/add branch/no operation)
    """

    def __init__(
        self,
        search_service: Optional[SearchService] = None,
        llm_service: Optional[LLMService] = None,
    ):
        # Searching only needs to be done after confirming the existence of frontier. Delayed initialization can allow for "no frontier"
        # Normal records are recorded as no_action, and it can also accurately categorize the missing search configuration into the search failure branch.
        self.search_service = search_service
        # Watcher only performs structured matching between real evidence and frontier, and is not responsible for candidate generation.
        self.llm_service = llm_service or get_judgment_llm_service()

    async def execute_watch(
        self,
        project_id: str,
        db: Session,
        run_id: str,
    ) -> WatchRunResult:
        """
        Execute a complete Watch cycle once

        Args:
            project_id: Project ID
            db: Database session
            run_id: This time, the corresponding RealityWatcherRun ID is executed.

        Returns:
            WatchRunResult
        """
        logger.info(f"[RealityWatcher] Starting watch for project {project_id}")
        total_tokens = 0

        try:
            # 1. Get the project and configuration
            project = db.query(models.Project).filter(
                models.Project.id == project_id
            ).first()

            if not project:
                return WatchRunResult(
                    success=False,
                    action="error",
                    error=f"Project {project_id} not found",
                )

            # Verification is a linear mode.
            if project.reasoning_mode != "linear":
                return WatchRunResult(
                    success=False,
                    action="error",
                    error="Reality Watcher only works with linear reasoning mode",
                )

            # Get watcher configuration
            config = db.query(models.RealityWatcherConfig).filter(
                models.RealityWatcherConfig.project_id == project_id
            ).first()

            if not config:
                return WatchRunResult(
                    success=False,
                    action="error",
                    error="Watcher config not found",
                )

            # 2. Get frontier nodes
            frontier_nodes = self._get_frontier_nodes(project, db)

            # WatcherRun is the audit record executed in this round; even if the subsequent search fails, it should still be left.
            # The actual number of frontier readings cannot allow UI to display a running with candidates as 0 in one time.
            if run_id:
                run_record = db.query(models.RealityWatcherRun).filter(
                    models.RealityWatcherRun.id == run_id
                ).first()
                if run_record:
                    run_record.frontier_count = len(frontier_nodes)
                    db.flush()

            if not frontier_nodes:
                return WatchRunResult(
                    success=True,
                    action="no_action",
                    reason="No frontier nodes to analyze",
                )

            logger.info(f"[RealityWatcher] Found {len(frontier_nodes)} frontier nodes")

            # 3. Search for information in the real world
            search_query = self._build_search_query(project, frontier_nodes, config)
            if self.search_service is None:
                try:
                    self.search_service = get_search_service()
                except Exception as exc:
                    return WatchRunResult(
                        success=False,
                        action="error",
                        error=f"Search failed: {exc}",
                        tokens_used=total_tokens,
                    )

            search_result = await self.search_service.search_and_analyze(
                query=search_query,
                context=project.context,
                language=config.search_language or "zh",
            )

            total_tokens += search_result.input_tokens + search_result.output_tokens

            if not search_result.success:
                return WatchRunResult(
                    success=False,
                    action="error",
                    error=f"Search failed: {search_result.error}",
                    tokens_used=total_tokens,
                )

            logger.info(f"[RealityWatcher] Search completed, content length: {len(search_result.content)}")

            # 4. Analyze frontier matching accuracy
            analysis = await self._analyze_frontier_match(
                frontier_nodes=frontier_nodes,
                search_result=search_result,
                project_context=project.context,
            )

            total_tokens += analysis.tokens_used

            # 5. Make decisions based on the analysis results.
            confidence_threshold = config.confidence_threshold or 0.7

            if analysis.best_match and analysis.best_match.confidence >= confidence_threshold:
                # Situation A: Find matching node → Mark and proceed
                logger.info(
                    f"[RealityWatcher] Found match: node={analysis.best_match.node_id}, "
                    f"confidence={analysis.best_match.confidence}"
                )

                # Execution mark
                mark_result = await self._execute_mark(
                    project_id=project_id,
                    node_id=analysis.best_match.node_id,
                    mark_data=analysis.best_match.mark_data,
                    db=db,
                )

                if not mark_result["success"]:
                    db.rollback()
                    return WatchRunResult(
                        success=False,
                        action="error",
                        error=f"Mark failed: {mark_result.get('error')}",
                        tokens_used=total_tokens,
                    )

                # Add search source to the marked node
                if search_result.search_results:
                    self._attach_sources_to_node(
                        project_id=project_id,
                        node_id=analysis.best_match.node_id,
                        search_results=search_result.search_results,
                        provider=getattr(self.search_service, "provider", "tavily"),
                        db=db,
                    )

                cost = self.search_service.estimate_cost(total_tokens, 0)

                return WatchRunResult(
                    success=True,
                    action=(
                        "marked_and_advanced"
                        if mark_result.get("auto_advanced")
                        else "marked"
                    ),
                    node_id=analysis.best_match.node_id,
                    reason=analysis.best_match.reasoning,
                    tokens_used=total_tokens,
                    cost_usd=cost,
                    auto_advance_status=mark_result.get("auto_advance_status"),
                )

            elif analysis.has_significant_news and analysis.suggested_new_branch:
                # Situation B: There is important news but it does not match with any of the branches → Creation suggestion (not directly added)
                # Real-time driving mode: AI. It can only provide suggestions and cannot automatically add branches.
                logger.info(
                    f"[RealityWatcher] Creating suggestion: {analysis.suggested_new_branch.label}"
                )

                suggestion = await self._create_suggestion(
                    project_id=project_id,
                    run_id=run_id,
                    label=analysis.suggested_new_branch.label,
                    description=analysis.suggested_new_branch.description,
                    search_evidence=search_result.content[:2000],
                    frontier_node_ids=self._get_frontier_node_ids(project, db),
                    db=db,
                )

                cost = self.search_service.estimate_cost(total_tokens, 0)

                return WatchRunResult(
                    success=True,
                    action="suggestion_added",
                    suggestion_id=suggestion.id if suggestion else None,
                    reason=analysis.suggested_new_branch.reasoning,
                    tokens_used=total_tokens,
                    cost_usd=cost,
                )

            else:
                # Situation C: No related news or cannot be judged
                logger.info(f"[RealityWatcher] No action: {analysis.no_action_reason}")

                cost = self.search_service.estimate_cost(total_tokens, 0)

                return WatchRunResult(
                    success=True,
                    action="no_action",
                    reason=analysis.no_action_reason or "No matching news found",
                    tokens_used=total_tokens,
                    cost_usd=cost,
                )

        except Exception as e:
            logger.error(f"[RealityWatcher] Error: {e}", exc_info=True)
            db.rollback()
            return WatchRunResult(
                success=False,
                action="error",
                error=str(e),
                tokens_used=total_tokens,
            )

    def _get_frontier_nodes(
        self,
        project: models.Project,
        db: Session,
    ) -> List[Dict[str, Any]]:
        """Get frontier nodes from snapshot_data."""
        if not project.current_version_id:
            return []

        version = db.query(models.GraphVersion).filter(
            models.GraphVersion.id == project.current_version_id
        ).first()

        if not version or not version.snapshot_data:
            return []

        try:
            snapshot = json.loads(version.snapshot_data)
            nodes = snapshot.get("nodes", [])
            frontier_ids = snapshot.get("frontier_node_ids", [])

            from app.services.linear_kg_service import kg_node
            return [n for n in nodes if n.get("id") in frontier_ids
                    and (not kg_node(n) or n.get("reality_status") == "pending")]
        except json.JSONDecodeError:
            logger.error("Failed to parse snapshot_data")
            return []

    def _build_search_query(
        self,
        project: models.Project,
        frontier_nodes: List[Dict[str, Any]],
        config: models.RealityWatcherConfig,
    ) -> str:
        """Build search query"""
        # If there are custom keywords, use the custom ones.
        if config.search_keywords:
            try:
                keywords = json.loads(config.search_keywords)
                if keywords:
                    return " ".join(keywords)
            except json.JSONDecodeError:
                pass

        # Automatic query construction: based on the tags of frontier nodes
        node_labels = [n.get("label", "")[:50] for n in frontier_nodes[:3]]
        query = " OR ".join(node_labels)

        return query

    async def _analyze_frontier_match(
        self,
        frontier_nodes: List[Dict[str, Any]],
        search_result: GroundedSearchResponse,
        project_context: str,
    ) -> FrontierAnalysis:
        """
        Analyze the matching of search results with the matching of each frontier node.
        """
        # Build analysis prompt
        nodes_desc = "\n".join([
            f"- Node {i+1} [{n['id'][:8]}]: {n.get('label', '')}\n  Description: {n.get('description', '')[:200]}"
            for i, n in enumerate(frontier_nodes)
        ])

        prompt = render_prompt(
            PROMPT_ANALYZE_FRONTIER_MATCH,
            project_context=project_context[:1000],
            nodes_description=nodes_desc,
            search_content=search_result.content[:3000],
            output_language=infer_output_language(project_context),
        )

        response = await self.llm_service.generate(
            prompt=prompt,
            expect_json=True,
            temperature=0.2,
            # Real-world matching only requires a small JSON; keep consistent with Time Machine to avoid
            # The model determines that it is spending additional budget on inference rather than structured answers.
            max_tokens=4096,
            reasoning={"enabled": False},
        )

        tokens_used = response.input_tokens + response.output_tokens

        if not response.success or not response.parsed_json:
            return FrontierAnalysis(
                no_action_reason=f"Analysis failed: {response.error}",
                search_content=search_result.content,
                tokens_used=tokens_used,
            )

        data = response.parsed_json

        # Analysis results
        matched_index = data.get("matched_node_index")
        if matched_index is not None:
            try:
                matched_index = int(matched_index)
            except (TypeError, ValueError):
                matched_index = None
        try:
            confidence = float(data.get("confidence", 0))
        except (TypeError, ValueError):
            confidence = 0.0

        best_match = None
        if matched_index is not None and 1 <= matched_index <= len(frontier_nodes):
            outcome_type = data.get("outcome_type", "confirmed")
            if (
                outcome_type not in {"confirmed", "modified"}
                or not has_complete_match_checks(data)
            ):
                matched_index = None

        if matched_index is not None and 1 <= matched_index <= len(frontier_nodes):
            node = frontier_nodes[matched_index - 1]
            best_match = NodeMatch(
                node_id=node["id"],
                node_label=node.get("label", ""),
                confidence=confidence,
                mark_data=MarkData(
                    outcome_type=data.get("outcome_type", "confirmed"),
                    actual_outcome=data.get("actual_outcome", ""),
                    new_facts=data.get("new_facts", []),
                    user_notes="[Auto-marked by Reality Watcher]",
                ),
                reasoning=data.get("reasoning", ""),
            )

        # Check for any important news that is not matched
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
            suggested_branch = SuggestedBranch(
                label=label,
                description=branch_data.get("description", ""),
                reasoning=data.get("reasoning", ""),
            )

        return FrontierAnalysis(
            best_match=best_match,
            has_significant_news=data.get("has_significant_unmatched_news", False),
            suggested_new_branch=suggested_branch,
            no_action_reason=None if best_match or suggested_branch else "No matching or significant news found",
            search_content=search_result.content,
            tokens_used=tokens_used,
        )

    async def _execute_mark(
        self,
        project_id: str,
        node_id: str,
        mark_data: MarkData,
        db: Session,
    ) -> Dict[str, Any]:
        """
        Execution node marking

        Reuses existing mark-reality logic instead of directly operating the database.
        """
        # Import and call existing marking logic
        from app.routers.simulation import mark_node_as_reality, MarkRealityRequest

        try:
            request = MarkRealityRequest(
                outcome_type=mark_data.outcome_type,
                actual_outcome=mark_data.actual_outcome,
                new_facts=mark_data.new_facts,
                user_notes=mark_data.user_notes,
            )

            result = await mark_node_as_reality(
                project_id=project_id,
                node_id=node_id,
                request=request,
                db=db,
            )

            return {
                "success": result.success,
                "new_version_id": result.new_version_id,
                # mark_node_as_reality owns the linear auto-advance. Preserve
                # that fact so the WatcherRun action describes what happened.
                "auto_advanced": result.auto_advanced,
                "auto_advance_status": result.auto_advance_status,
            }

        except Exception as e:
            logger.error(f"Mark failed: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }

    async def _add_new_branch(
        self,
        project_id: str,
        label: str,
        description: str,
        source: str,
        evidence: Dict[str, Any],
        db: Session,
    ) -> Optional[Dict[str, Any]]:
        """
        Add new branch (deprecated, replaced with _create_suggestion)

        In the reality-driven mode, AI Watcher does not directly add branches, but instead creates suggestions.
        """
        logger.warning("[RealityWatcher] _add_new_branch is deprecated, use _create_suggestion")
        return None

    async def _create_suggestion(
        self,
        project_id: str,
        run_id: str,
        label: str,
        description: str,
        search_evidence: str,
        frontier_node_ids: List[str],
        db: Session,
    ) -> models.WatcherSuggestion:
        """
        Create Watcher Recommendation

        When reality does not match all predictions, the creation suggestions allow users to decide whether to add new nodes.
        """
        suggestion = models.WatcherSuggestion(
            project_id=project_id,
            run_id=run_id,
            suggestion_type="add_node",
            suggested_label=label,
            suggested_description=description,
            search_evidence=json.dumps({
                "content": search_evidence,
                "fetched_at": datetime.utcnow().isoformat(),
            }, ensure_ascii=False),
            related_node_ids=json.dumps(frontier_node_ids),
            status="pending",
        )
        db.add(suggestion)
        db.flush()

        logger.info(f"[RealityWatcher] Created suggestion {suggestion.id}: {label}")
        return suggestion

    def _get_frontier_node_ids(
        self,
        project: models.Project,
        db: Session,
    ) -> List[str]:
        """Get the current list of frontier nodes ID."""
        config = db.query(models.LinearSimulationConfig).filter(
            models.LinearSimulationConfig.project_id == project.id
        ).first()

        if not config or not config.current_frontier:
            return []

        try:
            return json.loads(config.current_frontier)
        except json.JSONDecodeError:
            return []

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

    def _attach_sources_to_node(
        self,
        project_id: str,
        node_id: str,
        search_results: List[SearchResult],
        provider: str,
        db: Session,
    ) -> None:
        """Add a source for the specified node in snapshot_data."""
        if not search_results:
            return

        # Get the current version
        project = db.query(models.Project).filter(
            models.Project.id == project_id
        ).first()

        if not project or not project.current_version_id:
            return

        version = db.query(models.GraphVersion).filter(
            models.GraphVersion.id == project.current_version_id
        ).first()

        if not version or not version.snapshot_data:
            return

        try:
            snapshot = json.loads(version.snapshot_data)
            nodes = snapshot.get("nodes", [])

            # Find the target node and add the source
            for node in nodes:
                if node.get("id") == node_id:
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
                    node["sources"] = sources
                    break

            # Update snapshot
            version.snapshot_data = json.dumps(snapshot, ensure_ascii=False)
            db.commit()

            logger.info(f"[RealityWatcher] Attached {len(search_results[:5])} sources to node {node_id[:8]}")

        except (json.JSONDecodeError, Exception) as e:
            logger.error(f"[RealityWatcher] Failed to attach sources: {e}")


# Global instance
_watcher_service: Optional[RealityWatcherService] = None


def get_reality_watcher_service() -> RealityWatcherService:
    """Get a single-use service order for Reality Watcher"""
    global _watcher_service
    if _watcher_service is None:
        _watcher_service = RealityWatcherService()
    return _watcher_service


# ============================================================================
# Entry function for scheduling dispatcher/API
# ============================================================================

async def execute_reality_watch(
    project_id: str,
    db: Session,
    run_id: str,
) -> WatchRunResult:
    """
    Entry function for executing Reality Watch

    Used for scheduling in APScheduler or manual triggering in API. The caller must first create it.
    RealityWatcherRun, and then pass it to its ID, so that the suggestion can be traced back to this execution.
    """
    project=db.get(models.Project,project_id)
    from app.services.linear_watcher_service import LinearWatcherService, uses_kg_watcher
    if uses_kg_watcher(project,db):
        worker=LinearWatcherService()
        run=db.get(models.RealityWatcherRun,run_id)
        try:
            data=await worker.run(project,db,run_id)
            data={**json.loads(run.run_data or '{}'),**data}
            run.run_data=json.dumps(data,ensure_ascii=False)
            db.commit()
            return WatchRunResult(success=data['advance']['status'] in ('advanced','horizon_reached','max_steps_reached'),
                action=data['action'],reason=data['reason'],auto_advance_status=data['advance']['status'],marked_count=data['marked_count'],
                tokens_used=sum(c['input_tokens']+c['output_tokens'] for c in worker.calls),
                cost_usd=sum(c['cost_usd'] or 0 for c in worker.calls),
                error=None if data['advance']['status'] in ('advanced','horizon_reached','max_steps_reached') else 'Next-step generation failed; verified updates were saved')
        except Exception as exc:
            db.rollback()
            worker.record('X','Error stopping',dict(last_completed_event=worker.events[-1]['id'] if worker.events else None),dict(error=str(exc)),status='failed')
            run=db.get(models.RealityWatcherRun,run_id)
            run.run_data=json.dumps({**json.loads(run.run_data or '{}'),**dict(events=worker.events,model_calls=worker.calls)},ensure_ascii=False)
            db.commit()
            return WatchRunResult(success=False,action='error',error=str(exc),
                tokens_used=sum(c['input_tokens']+c['output_tokens'] for c in worker.calls),
                cost_usd=sum(c['cost_usd'] or 0 for c in worker.calls))
    service = get_reality_watcher_service()
    return await service.execute_watch(project_id, db, run_id)
