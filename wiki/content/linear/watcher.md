# Watcher

Enable the Watcher for a saved KG-backed linear project. It checks pending
candidates after their next check dates. Search is bounded by each candidate's
own unchecked reporting period and the per-round budget.

A candidate with no usable evidence remains unknown. A failed operation
stops the round and can be retried manually. The Watcher keeps evidence
from different candidates separate while validating them. After the round,
it saves the updated KG, candidate result and citations, question updates,
and graph version together.

[Open the Watcher replay](#/linear/watcher-example).

## Program flow

```mermaid
flowchart TD
    %% main-path: A S Q B E I J K L T M V C U F N
    A["Select due pending candidates<br/>Sort by check date and ID<br/>Default budget is five<br/>Leave deferred candidates for a later round"] -->|Candidates selected| S["Search for the current candidate only<br/>Use its title and unchecked reporting dates<br/>Filter dates and deduplicate results"]
    S --> Q{"Does this candidate have usable results?"}
    Q -->|Yes| B["Read the candidate's source texts<br/>Reuse article text during the round<br/>Reuse IDs when URL, date, and text match<br/>Stop if all reads fail"]
    B --> E["Extract knowledge for this candidate passage by passage<br/>Use the task scope and current passage"]
    E --> I{"Does this passage contain candidates?"}
    I -->|Yes| J["Review this passage once<br/>Check source support, classification, and time<br/>Reuse identical model inputs within the round"]
    I -->|No: skip review| K
    J --> K["Keep accepted knowledge and record rejection reasons"]
    K --> L{"Have all passages from this source been processed?"}
    L -->|No: next passage| E
    L -->|Yes| T{"Have all sources for this candidate been processed?"}
    T -->|No: next source| E
    T -->|Yes| M["Combine this candidate's reviewed knowledge<br/>Merge duplicates and keep conflicting items separate"]
    M --> V["Validate this candidate only<br/>Use the saved KG and its own reviewed evidence<br/>Check outcome, question updates, references, and timing"]
    Q -->|No: record as unknown| V
    V --> C{"Have all selected candidates been checked?"}
    C -->|No: next candidate| S
    C -->|Yes| U["Prepare the combined KG and reasoning basis<br/>Keep existing IDs and remap cited facts<br/>The combined state is still in memory"]
    A -->|No candidates due| U
    U --> F["Save both graphs and validation records together<br/>Reschedule checked unknown candidates<br/>Keep deferred dates unchanged"]
    F --> N["Advance using the updated basis or stop at the limit<br/>Keep unresolved candidates<br/>An empty check can still advance"]
    S -->|Search failed| X["Stop and record the failure<br/>A failure is different from an empty check"]
    B -->|All article reads failed| X
    E -->|Extraction failed| X
    J -->|Review failed| X
    M -->|Merge failed| X
    V -->|Invalid structure or reference| X
    U -->|Merge or reference remap failed| X
```

## Implementation

[Watcher routes](../../../backend/app/routers/reality_watcher.py) · [Watcher service](../../../backend/app/services/linear_watcher_service.py)
