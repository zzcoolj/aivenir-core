# Linear reasoning

The reasoning service reads the saved `linear_input` and builds a reasoning
basis. The knowledge graph holds sources and supported statements. Candidates
are future events stored in the separate reasoning graph. Each can cite actual
assertions from `fact_kg` and open inquiries from `uncertainties`.

Start through `POST /api/projects/{id}/linear/start` and read the saved graph
through `GET /api/projects/{id}/linear/graph`. A generated candidate remains
`pending` until the Watcher can check it. Plausible candidates can coexist.
Only an explicitly accepted mutual exclusion can justify pruning.

[Open the first-round replay](#/linear/reasoning-example).

## Program flow

```mermaid
flowchart TD
    %% main-path: A C V I D E J Y L P F W O Z
    A["Prepare the saved linear_input once<br/>Build reasoning_basis from the saved KG<br/>Include brief, fact_kg, and evidence<br/>Include source_dates and uncertainties"] --> C["Generate the starting node<br/>Use the saved basis and starting step_window<br/>Output summary, observations, and gap_ids"]
    C --> V["Validate and create the starting node<br/>Check structure, references, and inquiries<br/>initial_node exists in memory before saving"]
    V -->|First round| I["Assemble the current round input<br/>Load reasoning_basis and initial_node<br/>Read confirmed_events, resolved_events, and unverified_events<br/>Set step_window and max_candidates"]
    I --> D["Generate candidates once<br/>Output candidates, coexistence, and limitation<br/>At most three events"]
    D --> E["Validate candidate structure, references, dates, and pairs"]
    E --> J["Review each event separately<br/>Keep accept<br/>Omit reject or review"]
    J --> Y{"Are there more events to review?"}
    Y -->|Yes| J
    Y -->|No| L{"Did any event pass?"}
    L -->|No| X["Stop and report the error<br/>Leave the last saved state available"]
    L -->|Yes| P["Review each pair of accepted events<br/>Skip when only one event passed<br/>An unsupported relation becomes unknown"]
    P --> F["Save and reload the reasoning graph<br/>Store reasoning_basis on the root<br/>Candidates are pending<br/>The KG stays unchanged"]
    F -->|Watcher enabled and due| W["Run the Watcher when due<br/>Search, review knowledge, and validate each candidate<br/>Save both graphs and uncertainties together"]
    W --> O{"Has the horizon or round limit been reached?"}
    O -->|No: continue with the updated basis| I
    O -->|Yes| Z["Stop advancing and keep the result"]
    W -->|Validation failed: wait for a manual retry| X
    A -->|Unsupported settings| X
    C -->|Model failed| X
    V -->|Validation failed| X
    D -->|Model failed| X
    E -->|Validation failed| X
    J -->|Judgment failed| X
    P -->|Judgment failed| X
```

## Implementation

[Linear project routes](../../../backend/app/routers/linear.py) · [KG reasoning service](../../../backend/app/services/linear_kg_service.py)
