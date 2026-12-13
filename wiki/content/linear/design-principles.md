# Linear reasoning data and design

A saved project contains a task brief, a knowledge graph, and questions that
still need evidence. Starting the project creates a second graph for events.
The two graphs have different responsibilities.

| Data | Responsibility |
|---|---|
| `brief` | Question, scope, starting date, horizon, and check interval |
| `knowledge_graph` | Actors, capabilities, constraints, facts, and source evidence |
| `uncertainties` | Open questions with stable IDs and saved resolutions |
| Reasoning graph | Starting state, predicted events, validation results, and history |
| `reasoning_basis` | Versioned knowledge projection used by the reasoning service |

A source claim can support a knowledge node. The exact quotation and source
identifier let the reader inspect it. Approval by a model and a passing
reference check leave open the question whether the source itself is reliable.

Forecasts stay in the reasoning graph. Predicted effects remain hypotheses
even when an event is confirmed. Pending candidates can coexist. Each new
round reads the version saved by the previous round or by the Watcher.

Read [Initialization](./inputs.md), [Linear reasoning](./first-step.md), and
[Watcher](./watcher.md) for the application flow. [Forecast Lab](./forecast-lab.md)
uses a separate state contract for a question and its forecast revisions.
