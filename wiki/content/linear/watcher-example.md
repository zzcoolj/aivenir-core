# Watcher replay

This replay starts from the saved Atlas event graph. The test clock, new search
results, and model answers are controlled fixtures. The Watcher itself executes
its actual selection, validation, save, and advance code.

| Recorded case | What to inspect |
|---|---|
| Empty check | Pending events and the knowledge graph stay available. The next round still starts. |
| New evidence | Both graphs update and the next round reads the updated basis. |
| Later evidence | A previously unchecked outcome can be revisited in a later round. |
| Budget rotation | Deferred candidates keep their existing search boundaries. |
| Candidate isolation | Evidence for one candidate does not become evidence for the other candidate. |

Use the case selector and the flowchart to inspect the recorded steps. Review
notes explain the test conditions separately from the execution data.

[Recorder implementation](../../../backend/scripts/validate_linear_watcher.py)
