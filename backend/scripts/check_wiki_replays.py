"""Check that the published replay records match the saved implementation and one another."""

from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.validate_linear_reasoning import source_version


ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "wiki/content/linear"
RECORDINGS = CONTENT / "examples"


def read(name):
    file = RECORDINGS / f"{name}-example.json"
    payload = file.read_bytes()
    return json.loads(payload), sha256(payload).hexdigest()


def flow_nodes(name):
    document = (CONTENT / f"{name}.md").read_text()
    diagram = re.search(r"```mermaid\s*\n(.*?)```", document, re.S)
    assert diagram is not None, f"Missing flowchart in {name}"
    return set(re.findall(r"\b([A-Z][A-Z0-9]*)[\[{]\x22", diagram[1]))


def main():
    init, init_hash = read("initialization")
    reasoning, reasoning_hash = read("reasoning")
    watcher, _ = read("watcher")

    assert init["result"] == "completed"
    assert init["execution"] == "mock-saved-responses"
    assert reasoning["status"] == "completed" and reasoning["mode"] == "mock"
    assert watcher["mode"] == "mock"
    assert reasoning["baseline"]["file_sha256"] == init_hash
    assert watcher["source_sha256"] == reasoning_hash
    assert reasoning["initialization_unchanged"]
    assert init["steps"][-1]["output"]["linear_input"] == reasoning["initialization"]

    assert {event["node_id"] for event in reasoning["events"]} <= flow_nodes("first-step")
    watcher_nodes = flow_nodes("watcher")
    for case in watcher["cases"]:
        assert case["status"] == "completed"
        assert case["initialization_unchanged"]
        assert {event["node_id"] for event in case["events"]} <= watcher_nodes
    assert {"B", "V", "C", "D", "R", "E", "J", "P", "M", "F", "G", "X"} <= flow_nodes("inputs")

    revisions = {reasoning["code_revision"], watcher["source_revision"], watcher["code_revision"]}
    assert len(revisions) == 1, "The replay revisions differ."
    if reasoning["code_revision"].startswith("source-sha256:"):
        assert revisions == {source_version()}, "Regenerate the Wiki recordings from the current source."

    print("Initialization, reasoning, and five Watcher cases match their source and diagram nodes.")


if __name__ == "__main__":
    main()
