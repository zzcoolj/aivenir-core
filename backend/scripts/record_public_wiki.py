"""Generate the three Wiki replays with English fixtures and the application APIs."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest.mock import patch
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
BRIEF = {
    "question": "Will the Atlas project publish version 0.4 this month?",
    "scope": {"include": "The Atlas release process", "exclude": "Other versions"},
    "as_of": "2026-10-09",
    "horizon": "2026-11-03",
    "step_scale": "weekly",
}
GAP = "Has the release review passed?"
PUBLICATION = "The Atlas maintainers control release publication."
REVIEW = "Atlas version 0.4 needs a passing review before publication."
SUBMISSION = "The maintainers submitted Atlas version 0.4 for review."
SOURCE_URL = "https://example.test/atlas/release-plan"
SOURCE = " ".join((PUBLICATION, REVIEW, SUBMISSION))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def initialization_fixture():
    nodes = [
        dict(id="actor", type="Actor", label="Atlas maintainers", quote=PUBLICATION),
        dict(id="publish", type="Capability", label="Publish the release", quote=PUBLICATION),
        dict(id="review", type="Constraint", label="Pass release review first", quote=REVIEW),
        dict(id="submitted", type="Fact", label=SUBMISSION, quote=SUBMISSION),
    ]
    edges = [
        dict(source="actor", type="has_capability", target="publish", quote=PUBLICATION),
        dict(source="actor", type="constrained_by", target="review", quote=REVIEW),
        dict(source="submitted", type="about", target="actor", quote=SUBMISSION),
    ]
    for item in nodes + edges:
        item["evidence_ids"] = ["E1"]
    identifiers = [node["id"] for node in nodes] + [f"edge:{i}" for i in range(len(edges))]
    return {
        "search_calls": [{
            "results": [dict(title="Atlas release plan", snippet=SOURCE, url=SOURCE_URL,
                             published_date="2026-10-08")],
        }],
        "pipeline_events": [
            dict(stage="read", output={SOURCE_URL: SOURCE}),
            dict(stage="extract", source_id="E1", output=dict(nodes=nodes, edges=edges)),
            dict(stage="judge", source_id="E1", output=dict(decisions=[
                dict(id=identifier, decision="accept", reason="Supported by the fictional source")
                for identifier in identifiers
            ])),
            dict(stage="merge", output=dict(name="Atlas release",
                                            node_groups=[[f"E1:{node['id']}"] for node in nodes],
                                            uncertainties=[GAP])),
        ],
    }


def reasoning_fixture():
    candidates = []
    actions = [
        ("Atlas publishes version 0.4", "Version 0.4 becomes available", "Release notes"),
        ("Atlas announces a publication date", "A target date is public", "Project announcement"),
        ("Atlas requests an additional review", "An additional review is scheduled", "Review request"),
    ]
    for index, (event, effect, indicator) in enumerate(actions, 1):
        candidates.append(dict(
            id=f"c{index}", event=event, conditions=["A maintainer approves the action"],
            state_changes=[effect], fact_ids=["kg:r1"], assumptions=["Maintainers continue the release process"],
            gap_ids=["g1"], window_start="2026-10-09", window_end="2026-10-16",
            indicators=[indicator],
        ))
    coexistence = [
        dict(first=f"c{first}", second=f"c{second}", relation="can_cooccur",
             reason="These actions can occur during the same week.")
        for first, second in [(1, 2), (1, 3), (2, 3)]
    ]
    return dict(code_revision="fictional-provider-fixture", events=[
        dict(node_id="C", output=dict(id="initial", summary=SUBMISSION, gap_ids=["g1"],
                                      observations=[dict(text=SUBMISSION, fact_ids=["n4"])])),
        dict(node_id="D", output=dict(candidates=candidates, coexistence=coexistence,
                                      limitation="The review outcome is unknown.")),
        *[dict(node_id="J", judgment=dict(primary=dict(implementation="mock", model="offline",
                                          requested_model="offline", input_id="fixture", success=True,
                                          answer=dict(choice=choice)), shadow=None))
          for choice in ["accept", "reject", "reject"]],
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "wiki/content/linear/examples")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DATABASE_URL": "sqlite:///:memory:", "OPENROUTER_MODEL": "test/offline",
           "OPENROUTER_API_KEY": "offline-fixture", "DEMO_OPENROUTER_API_KEY": "", "TAVILY_API_KEY": "",
           "EXA_API_KEY": "", "PYTHONPATH": str(ROOT / "backend")}
    with tempfile.TemporaryDirectory() as name:
        work = Path(name)
        form = work / "form.json"
        initialization = work / "initialization-example.json"
        reasoning = work / "reasoning-example.json"
        fixture = work / "mock-providers.json"
        write_json(form, dict(brief=BRIEF, background=""))
        write_json(fixture, initialization_fixture())
        script_dir = ROOT / "backend/scripts"
        subprocess.run(
            [sys.executable, script_dir / "validate_linear_initialization.py", "--form", form,
             "--replay-recording", fixture, "--output", initialization],
            cwd=ROOT / "backend", env=env, check=True,
        )
        initial = json.loads(initialization.read_bytes())
        initial["recording_note"] = "Fictional search and model fixtures ran through the actual API and an isolated in-memory database."
        write_json(initialization, initial)
        write_json(fixture, reasoning_fixture())
        subprocess.run(
            [sys.executable, script_dir / "validate_linear_reasoning.py", "--seed", initialization,
             "--replay-models", fixture, "--output", reasoning],
            cwd=ROOT / "backend", env=env, check=True,
        )
        os.environ.update(env)
        from app.services.openrouter_transport import OpenRouterTransport
        from scripts.validate_linear_watcher import record_case

        seed = json.loads(reasoning.read_bytes())
        seed["recording_note"] = "Fictional model responses ran through the actual reasoning API and version save. The initialization is unchanged."
        write_json(args.output / initialization.name, initial)
        write_json(args.output / reasoning.name, seed)
        with patch.object(OpenRouterTransport, "post", side_effect=AssertionError("Unexpected provider call")):
            cases = [record_case(seed, kind) for kind in ("empty", "update", "recheck", "budget", "isolation")]
        watcher = dict(
            workflow="linear-watcher-v1", mode="mock", prompt_version=seed["prompt_version"],
            recorded_at=seed["recorded_at"], code_revision=seed["code_revision"],
            source="wiki/content/linear/examples/reasoning-example.json",
            source_revision=seed["code_revision"],
            source_sha256=sha256((args.output / reasoning.name).read_bytes()).hexdigest(),
            cases=cases,
        )
        write_json(args.output / "watcher-example.json", watcher)
        kg_seed = ROOT / "frontend/data/kg-example.json"
        kg_seed.parent.mkdir(exist_ok=True)
        write_json(kg_seed, seed["initialization"])


if __name__ == "__main__":
    main()
