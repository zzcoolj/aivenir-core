# Forecast Lab

Forecast Lab is an independent workbench experiment for a single question.
The brief describes the time window, allowed answers, scope, and resolution
criteria. Evidence and supported facts are stored separately from inquiries,
forecast revisions, and the final outcome.

The service plans a search, processes source passages, reviews factual
candidates, and assesses the question against the current knowledge. An
assessment can abstain when the available support is insufficient. New
observations can answer inquiries, update the forecast, or support a separate
resolution. Each update returns a complete validated snapshot.

The scenario view starts from a frozen snapshot. It uses available excerpts
and existing facts to explore conditional future paths. It leaves the source
snapshot and knowledge graph unchanged.

## Run locally

Configuration for model and search providers is shared with the backend.
From `backend/`, run `uv run uvicorn forecast_lab:app --host 127.0.0.1 --port 8012`.
Start the workbench and open `/en-US/forecast-lab`. Starting a run or requesting
another check can call configured providers. Reading a saved run is read-only.
The backend stores experimental snapshots locally.

[App entry](../../../backend/forecast_lab.py) · [Research state](../../../backend/app/models/linear_forecast.py) · [Snapshot updates](../../../backend/app/services/linear_forecast_state.py)
