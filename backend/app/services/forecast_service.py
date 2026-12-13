"""
Forecast Service - Independent final prediction service

Predict possible long-term end state scenarios based on complete information from the current tree.
It is not bound to specific nodes, but an analysis of the overall situation.
"""

import json
import logging
import uuid
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime

from app.prompts.templates import render_prompt
from app.services.llm_service import get_llm_service
from app.services.rate_limiter import wait_for_rate_limit
from app.config_llm import get_llm_config_for_task

logger = logging.getLogger(__name__)


# Prompt template
PROMPT_FORECAST_SCENARIOS = """You are a strategic forecasting expert. Based on the complete information and evolutionary tree of the current project, predict possible future end state scenarios.

# Project background
{context}

# Stakeholders
{stakeholders_summary}

# Current evolutionary tree overview
- Total number of nodes: {total_nodes}
- Total number of edges: {total_edges}.
- Current steps: {current_step}
- Active branch count (frontier): {frontier_count}

# Key Event Path
{event_paths}

# Real-time checkpoints marked by users
{reality_checkpoints}

# Tasks
Analyze the current situation and predict possible long-term final scenarios for {num_scenarios}. These scenarios should be:
1. **Different in essence** final outcome (not the intermediate process)
2. Covers a variety of possibilities from the most optimistic to the most pessimistic.
3. Based on the trends and dynamics displayed in the current tree.

# Output format (strictly JSON, no other text)
{{
  "scenarios": [
    {{
      "id": "scenario_1",
      "title": "Scene title (10 characters or less)",
      "description": "Detailed description of this final scene: what is the final state? How are the interests of all parties distributed? Why did it evolve to this ending?",
      "probability": 0.35,
      "time_horizon": "3-6 months",
      "key_drivers": ["Driving Factors 1", "Driving Factors 2", "Driving Factors 3"],
      "early_signals": ["Observable early signal 1", "Signal 2"],
      "impact_assessment": "What is the impact on all parties if this scenario occurs?"
    }}
  ],
  "analysis_summary": "Comprehensive analysis: Explores the relationship between various scenarios, which direction the current situation tends to favor, and where the key turning points are located."
  "key_uncertainties": ["The biggest uncertainty factor 1", "Uncertainty factor 2"]
}}

# Notes
- the total probability must be equal to 1.0.
- time_horizon should be reasonable, not overly precise (use range notation)
- key_drivers focuses on the 2-4 key factors.
- early_signals should be specific and observable, not too abstract.
- Ensure the output is in an effective JSON format.

Start analyzing now:
"""


@dataclass
class ForecastResult:
    """Prediction results"""
    success: bool
    forecast_id: str
    scenarios: List[Dict[str, Any]]
    analysis_summary: str
    methodology_note: str
    tokens_used: int = 0
    cost_usd: float = 0.0
    error: Optional[str] = None


class ForecastService:
    """Final outcome prediction service"""

    def __init__(self):
        self.llm_service = get_llm_service()

    async def generate_forecast(
        self,
        project_id: str,
        context: str,
        stakeholders: List[Dict],
        nodes: List[Dict],
        edges: List[Dict],
        frontier: List[str],
        reality_checkpoints: List[Dict],
        current_step: int,
        num_scenarios: int = 5,
    ) -> ForecastResult:
        """
        Generate final prediction

        Args:
            project_id: Project ID
            context: Project background
            stakeholders: list of stakeholders
            nodes: All nodes
            edges: All edges
            frontier: Current frontier node ID.
            reality_checkpoints: Real-time checkpoints marked by users
            current_step: Current steps
            num_scenarios: Number of scenes generated

        Returns:
            ForecastResult
        """
        logger.info(f"Generating forecast for project {project_id}, {num_scenarios} scenarios")

        forecast_id = str(uuid.uuid4())

        try:
            # Formatted stakeholders
            stakeholders_summary = self._format_stakeholders(stakeholders)

            # Format event path (simplified version, avoid prompt being too long)
            event_paths = self._format_event_paths(nodes, edges, frontier)

            # Format reality checkpoints
            reality_info = self._format_reality_checkpoints(reality_checkpoints)

            # Build a prompt
            prompt = PROMPT_FORECAST_SCENARIOS.format(
                context=context,
                stakeholders_summary=stakeholders_summary,
                total_nodes=len(nodes),
                total_edges=len(edges),
                current_step=current_step,
                frontier_count=len(frontier),
                event_paths=event_paths,
                reality_checkpoints=reality_info,
                num_scenarios=num_scenarios,
            )

            # Waiting rate limit
            await wait_for_rate_limit()

            # Call LLM
            llm_config = get_llm_config_for_task("linear_step_generation")
            response = await self.llm_service.generate(
                prompt,
                expect_json=True,
                temperature=llm_config.get("temperature", 0.7),
                max_tokens=llm_config.get("max_tokens", 4000),
                timeout=llm_config.get("timeout", 60),
            )

            if not response.success:
                return ForecastResult(
                    success=False,
                    forecast_id=forecast_id,
                    scenarios=[],
                    analysis_summary="",
                    methodology_note="",
                    error=response.error,
                )

            # Analysis results
            data = response.parsed_json
            if not data or "scenarios" not in data:
                return ForecastResult(
                    success=False,
                    forecast_id=forecast_id,
                    scenarios=[],
                    analysis_summary="",
                    methodology_note="",
                    error="Failed to parse forecast JSON",
                )

            scenarios = data.get("scenarios", [])

            # Add ID (if LLM has not been generated)
            for i, scenario in enumerate(scenarios):
                if "id" not in scenario:
                    scenario["id"] = f"scenario_{i + 1}"

            methodology_note = f"Based on the current tree, an analysis of the {len(nodes)} nodes and {len(edges)} paths shows that we are currently at step {current_step}, with {len(frontier)} active branches."

            return ForecastResult(
                success=True,
                forecast_id=forecast_id,
                scenarios=scenarios,
                analysis_summary=data.get("analysis_summary", ""),
                methodology_note=methodology_note,
                tokens_used=response.input_tokens + response.output_tokens,
            )

        except Exception as e:
            logger.error(f"Forecast generation failed: {e}")
            return ForecastResult(
                success=False,
                forecast_id=forecast_id,
                scenarios=[],
                analysis_summary="",
                methodology_note="",
                error=str(e),
            )

    def _format_stakeholders(self, stakeholders: List[Dict]) -> str:
        """Formatted stakeholders"""
        if not stakeholders:
            return "No stakeholder information"

        lines = []
        for s in stakeholders:
            line = f"- {s.get('name', 'Unknown')}"
            if s.get('leverage'):
                line += f"(Influence: {s['leverage']})"
            if s.get('relationship'):
                line += f" - {s['relationship']}"
            lines.append(line)

        return "\n".join(lines)

    def _format_event_paths(
        self,
        nodes: List[Dict],
        edges: List[Dict],
        frontier: List[str]
    ) -> str:
        """Formatting Key Event Path (Simplified Version)"""
        if not nodes:
            return "No event data"

        # Node mapping construction
        node_map = {n.get("id"): n for n in nodes}

        # Build the adjacency table of the edges
        children = {}
        for e in edges:
            src = e.get("source_id") or e.get("source")
            tgt = e.get("target_id") or e.get("target")
            if src not in children:
                children[src] = []
            children[src].append(tgt)

        # Find the initial node
        initial_nodes = [n for n in nodes if n.get("node_type") == "initial"]
        if not initial_nodes:
            initial_nodes = [nodes[0]] if nodes else []

        # Generate path summary (limited length)
        lines = []
        for initial in initial_nodes[:2]:  # Maximum 2 initial nodes
            path_lines = self._trace_path(initial.get("id"), node_map, children, depth=5)
            lines.extend(path_lines)

        # Add frontier node information
        lines.append("\n## Current active branch (frontier)")
        for fid in frontier[:5]:  # Maximum 5 pieces.
            if fid in node_map:
                node = node_map[fid]
                lines.append(f"- {node.get('label', 'Unknown')}: {node.get('description', '')[:100]}")

        return "\n".join(lines) if lines else "No path data"

    def _trace_path(
        self,
        node_id: str,
        node_map: Dict,
        children: Dict,
        depth: int,
        prefix: str = ""
    ) -> List[str]:
        """Tracking path (depth-first, depth limit)"""
        if depth <= 0 or node_id not in node_map:
            return []

        node = node_map[node_id]
        label = node.get("label", "Unknown")
        lines = [f"{prefix}→ {label}"]

        child_ids = children.get(node_id, [])
        for i, child_id in enumerate(child_ids[:2]):  # Maximum 2 branches per layer.
            new_prefix = prefix + ("  " if i == 0 else "  ")
            lines.extend(self._trace_path(child_id, node_map, children, depth - 1, new_prefix))

        return lines

    def _format_reality_checkpoints(self, checkpoints: List[Dict]) -> str:
        """Format reality checkpoints"""
        if not checkpoints:
            return "Real data without user markers"

        lines = []
        for cp in checkpoints[:5]:  # Maximum 5 pieces.
            outcome = cp.get("outcome_type", "unknown")
            notes = cp.get("user_notes", "")
            new_facts = cp.get("new_facts", [])

            line = f"- Result type: {outcome}"
            if notes:
                line += f" | Notes: {notes[:100]}"
            if new_facts:
                line += f" | New facts: {', '.join(new_facts[:3])}"
            lines.append(line)

        return "\n".join(lines)


# Single instance
_forecast_service = None


def get_forecast_service() -> ForecastService:
    """Get service ticket"""
    global _forecast_service
    if _forecast_service is None:
        _forecast_service = ForecastService()
    return _forecast_service
