# Linear initialization

Confirm a task with one question, an included scope, an optional excluded scope,
the starting date, the forecast horizon, and a daily or weekly check interval.
Optional background becomes user evidence when supplied. Initialization runs
one fixed search. It stops if search fails or no selected article can be read.

The form sends `brief` and `background` to
`POST /api/inputs/linear/initialize`. The API returns `name` and
`initialization`, containing `brief`, `knowledge_graph`, and `uncertainties`.
Save through `POST /api/inputs/linear/projects`.

[Open the step-by-step replay](#/linear/initialization-example).

## Program flow

```mermaid
flowchart TD
    %% main-path: B V C D R E I J P H T M F G
    B["Confirm the task form<br/>Output brief and optional background"] --> V["Validate required fields, date order, and supported intervals<br/>Program checks only"]
    V --> C["Run one fixed web search<br/>Input question + scope.include + as_of"]
    C --> D["Select sources<br/>Filter dates, deduplicate URLs, and keep up to five by default"]
    D --> R["Read the full text of selected sources<br/>Include background as U1 when supplied"]
    R --> E["Extract knowledge candidates for this passage<br/>Input brief and source passage<br/>Output nodes and edges with quote"]
    E --> I{"Does this passage contain candidates?"}
    I -->|Yes| J["Review this passage once<br/>Input brief, source passage, and candidates<br/>Output decisions with reason"]
    I -->|No: skip review| P
    J --> P["Keep approved entries<br/>Check quotations and edge endpoints<br/>Output accepted_ids and rejection reasons"]
    P --> H{"Have all passages from this source been processed?"}
    H -->|No: next passage| E
    H -->|Yes| T{"Have all sources been processed?"}
    T -->|No: next source| E
    T -->|Yes| M["Merge the accepted knowledge once<br/>Input brief, accepted, and evidence<br/>Output name, node_groups, and uncertainties"]
    M --> F["Validate and assemble the draft<br/>Return knowledge_graph and uncertainties with the confirmed brief"]
    F --> G["Review, edit, and save the draft<br/>Submit name and initialization"]
    V -->|Invalid input: skip search| X["Stop and report the error"]
    C -->|Search failed| X
    R -->|All article reads failed| X
    E -->|Model or format error| X
    J -->|Review failed or omitted an item| X
    M -->|Invalid groups| X
    F -->|Invalid structure or reference| X
```

## Implementation

[Form and save routes](../../../backend/app/routers/linear_inputs.py) · [Evidence pipeline](../../../backend/app/services/linear_initialization_pipeline.py)
