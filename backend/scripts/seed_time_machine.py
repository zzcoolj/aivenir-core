#!/usr/bin/env python3
"""
Time Machine test scenarios

Run predefined Time Machine scenarios against a local backend.

Usage:
    # Run the backend on port 8000 first.
    cd backend

    # List available test scenarios
    uv run python scripts/seed_time_machine.py --list

    # Start a scenario.
    uv run python scripts/seed_time_machine.py catl
    uv run python scripts/seed_time_machine.py tsmc

    # Start all scenarios.
    uv run python scripts/seed_time_machine.py --all

    # Print scenario settings without starting a run.
    uv run python scripts/seed_time_machine.py catl --create-only

    # View run progress.
    uv run python scripts/seed_time_machine.py --status <run_id>

    # Specify backend address (default http://localhost:8000)
    uv run python scripts/seed_time_machine.py catl --base-url http://localhost:9000

Starting a scenario can incur search and model costs.
"""

import argparse
import sys
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

try:
    import httpx
except ImportError:
    print("httpx is required. Run uv sync --locked from backend/.")
    sys.exit(1)


# ============================================================================
# Scenario definition
# ============================================================================

@dataclass
class TimeMachineScenario:
    """Settings for one Time Machine test scenario."""

    # MetaInfo
    key: str                          # Identifier passed on the command line
    display_name: str                 # Display name
    description: str                  # Short description

    # Time machine parameters → Directly transmitted to POST /api/time-machine/start.
    topic: str                        # Search topic
    start_date: date                  # First date to check
    end_date: Optional[date] = None   # End date, None = today
    step_interval_days: int = 7       # Days per step
    max_branches_per_step: int = 3    # Maximum branches per step
    confidence_threshold: float = 0.5 # Minimum confidence for a match
    search_language: str = "zh"       # Search language

    # Compute Properties
    @property
    def estimated_steps(self) -> int:
        end = self.end_date or date.today()
        total_days = (end - self.start_date).days
        steps = max(1, total_days // self.step_interval_days)
        if total_days % self.step_interval_days > 0:
            steps += 1
        return steps

    def to_api_payload(self) -> dict:
        """Return the request body for the start endpoint."""
        payload = {
            "topic": self.topic,
            "start_date": self.start_date.isoformat(),
            "step_interval_days": self.step_interval_days,
            "max_branches_per_step": self.max_branches_per_step,
            "confidence_threshold": self.confidence_threshold,
            "search_language": self.search_language,
        }
        if self.end_date:
            payload["end_date"] = self.end_date.isoformat()
        return payload


# ---------------------------------------------------------------------------
# Scenario registry
# ---------------------------------------------------------------------------

SCENARIOS: dict[str, TimeMachineScenario] = {}


def register(scenario: TimeMachineScenario):
    SCENARIOS[scenario.key] = scenario


register(TimeMachineScenario(
    key="catl",
    display_name="CATL (300750)",
    description="Battery maker expansion, competing battery technologies, and energy storage",
    topic="CATL EV batteries, energy storage, and solid-state batteries",
    start_date=date(2025, 6, 1),
    end_date=date.today() - timedelta(days=1),
    step_interval_days=14,        # Battery industry slows down. Biweekly.
    max_branches_per_step=3,
    confidence_threshold=0.4,     # Allow matches with lower confidence in this scenario.
    search_language="zh",
))

register(TimeMachineScenario(
    key="tsmc",
    display_name="TSMC (TSMC / TSM)",
    description="Global chip manufacturing leader — AI chip capacity, geopolitics, advanced process competition.",
    topic="TSMC TSMC advanced process AI chip CoWoS.",
    start_date=date(2025, 6, 1),
    end_date=date.today() - timedelta(days=1),
    step_interval_days=10,        # Semiconductor event density, 10 days.
    max_branches_per_step=3,
    confidence_threshold=0.4,
    search_language="en",         # English coverage is much better.
))


# ============================================================================
# Implementation Logic
# ============================================================================

def print_scenario_table():
    """Print the available scenarios."""
    print("\nAvailable test scenarios:")
    print("-" * 72)
    print(f"  {'Key':<8} {'Name':<28} {'Steps':<6} {'Lang':<6} Description")
    print("-" * 72)
    for s in SCENARIOS.values():
        print(f"  {s.key:<8} {s.display_name:<24} ~{s.estimated_steps:<5} {s.search_language:<6} {s.description}")
    print("-" * 72)
    print(f"\nUsage: uv run python scripts/seed_time_machine.py <key>")
    print(f"Example: uv run python scripts/seed_time_machine.py catl")


def start_scenario(scenario: TimeMachineScenario, base_url: str, create_only: bool = False) -> Optional[dict]:
    """Start a Time Machine run or print its settings."""
    print(f"\n{'='*60}")
    print(f"  {scenario.display_name}")
    print(f"  {scenario.description}")
    print(f"{'='*60}")
    print(f"  Topic: {scenario.topic}")
    print(f"  Time range: {scenario.start_date} → {scenario.end_date or 'today'}.")
    print(f"  Days per step: {scenario.step_interval_days}")
    print(f"  Estimated steps: ~{scenario.estimated_steps}")
    print(f"  Search language: {scenario.search_language}")
    print(f"  Confidence threshold: {scenario.confidence_threshold}")

    if create_only:
        print(f"\n[--create-only] Displayed the settings. No run started.")
        return None

    print(f"\nStarting Time Machine...")

    try:
        resp = httpx.post(
            f"{base_url}/api/time-machine/start",
            json=scenario.to_api_payload(),
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
    except httpx.ConnectError:
        print(f"  [Error] Unable to connect to {base_url}. Is the backend running?")
        return None
    except httpx.HTTPStatusError as e:
        print(f"  [Error] HTTP {e.response.status_code}: {e.response.text[:200]}")
        return None

    print(f"\nTime Machine started.")
    print(f"  project_id: {data['project_id']}")
    print(f"  run_id:     {data['run_id']}")
    print(f"  Total steps: {data['total_steps']}")
    print(f"\n View progress:")
    print(f"    uv run python scripts/seed_time_machine.py --status {data['run_id']}")
    print(f"  Or open the workbench:")
    print(f"    http://localhost:3000")

    return data


def check_status(run_id: str, base_url: str):
    """Fetch and display the run status."""
    try:
        resp = httpx.get(f"{base_url}/api/time-machine/runs/{run_id}", timeout=10)
        resp.raise_for_status()
        d = resp.json()
    except httpx.ConnectError:
        print(f"[Error] Unable to connect to {base_url}.")
        return
    except httpx.HTTPStatusError as e:
        print(f"[Error] HTTP {e.response.status_code}: {e.response.text[:200]}")
        return

    status_emoji = {
        "pending": "⏳", "running": "🔄", "completed": "✅", "failed": "❌", "cancelled": "🚫",
    }
    emoji = status_emoji.get(d["status"], "❓")

    print(f"\n{emoji} Time Machine Run: {run_id[:16]}...")
    print(f"  Status: {d['status']}")
    print(f"  Progress: {d['completed_steps']} / {d['total_steps']} steps")
    print(f"  Nodes: {d['total_nodes']}")
    print(f"  Edges: {d['total_edges']}")
    print(f"  Matches: {d['total_marks']}. No match: {d['total_no_match']}.")
    print(f"  Tokens: {d['total_tokens']:,}")
    print(f"  Cost: ${d['total_cost_usd']:.4f}")

    if d.get("error_message"):
        print(f"  Error: {d['error_message'][:200]}")
    if d.get("started_at"):
        print(f"  Started at: {d['started_at']}")
    if d.get("completed_at"):
        print(f"  Completed at: {d['completed_at']}")


def poll_status(run_id: str, base_url: str, interval: int = 15):
    """Poll the status until the run ends."""
    print(f"\nChecking every {interval} seconds. Press Ctrl+C to stop monitoring.\n")
    try:
        while True:
            resp = httpx.get(f"{base_url}/api/time-machine/runs/{run_id}", timeout=10)
            resp.raise_for_status()
            d = resp.json()

            status = d["status"]
            progress = f"{d['completed_steps']}/{d['total_steps']}"
            nodes = d["total_nodes"]
            cost = d["total_cost_usd"]

            print(f"  [{status:>10}] {progress} steps | {nodes} nodes | ${cost:.4f}", end="\r")

            if status in ("completed", "failed", "cancelled"):
                print()  # Line Break
                check_status(run_id, base_url)
                break

            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n\nStopped monitoring. Time Machine is still running in the background.")


# ============================================================================
# CLI
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Run predefined Time Machine test scenarios.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Example:
  uv run python scripts/seed_time_machine.py --list # View all scenarios
  uv run python scripts/seed_time_machine.py catl # Run the CATL scenario
  uv run python scripts/seed_time_machine.py tsmc # Run the TSMC scenario
  uv run python scripts/seed_time_machine.py --all # Run all scenarios
  uv run python scripts/seed_time_machine.py --status <id> # View progress
  uv run python scripts/seed_time_machine.py --status <id> --poll # Continuous monitoring
        """,
    )

    parser.add_argument(
        "scenario", nargs="?",
        help=f"Scenario key ({', '.join(SCENARIOS.keys())})",
    )
    parser.add_argument("--list", action="store_true", help="List the available scenarios")
    parser.add_argument("--all", action="store_true", help="Run all scenarios")
    parser.add_argument("--create-only", action="store_true", help="Print the settings without starting a run")
    parser.add_argument("--status", metavar="RUN_ID", help="Show progress for this run")
    parser.add_argument("--poll", action="store_true", help="Poll the run specified by --status")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Backend address (default http://localhost:8000)")

    args = parser.parse_args()

    # --list
    if args.list:
        print_scenario_table()
        return

    # --status
    if args.status:
        if args.poll:
            poll_status(args.status, args.base_url)
        else:
            check_status(args.status, args.base_url)
        return

    # --all
    if args.all:
        results = []
        for scenario in SCENARIOS.values():
            result = start_scenario(scenario, args.base_url, args.create_only)
            if result:
                results.append(result)
        if results:
            print(f"\n\n{'='*60}")
            print(f"  Started {len(results)} Time Machine runs")
            print(f"{'='*60}")
            for r in results:
                print(f"  {r['run_id'][:16]}... ({r['total_steps']} steps)")
        return

    # Run one scenario
    if not args.scenario:
        parser.print_help()
        print()
        print_scenario_table()
        return

    if args.scenario not in SCENARIOS:
        print(f"[Error] Unknown scenario: '{args.scenario}'")
        print_scenario_table()
        sys.exit(1)

    start_scenario(SCENARIOS[args.scenario], args.base_url, args.create_only)


if __name__ == "__main__":
    main()
