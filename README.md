# Aivenir

Aivenir is a decision simulation and forecasting workbench. Its two project modes
explore paths from possible outcomes and reason forward from evidence. Forecast
Lab is a separate, question-led research experiment.

## Download Aivenir Desktop

Check [GitHub Releases](https://github.com/zzcoolj/aivenir-core/releases) for
desktop downloads. The macOS build requires a Mac with Apple silicon and
macOS 14 or later. When a release is available, choose
`Aivenir-macOS-arm64.zip` under **Assets**.

## Start with the Wiki

The [Wiki](wiki/README.md) includes the initialization, linear reasoning, and
Watcher flowcharts and replays. The replays show recorded application calls with
fictional search and model responses. Browsing them needs no API keys.

## Run the workbench

Use Python 3.11, uv, and Node.js 22. Start the backend and frontend in separate
terminals from the repository root.

```sh
cd backend
uv sync --locked
cp -n .env.example .env
uv run python main.py
```

Set your own `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` in `backend/.env`
before running model features. Linear initialization and Watcher also need a
key for the configured search service. Keep the environment file local.

```sh
cd frontend
npm ci
npm run dev -- --hostname 127.0.0.1
```

Open [the workbench](http://localhost:3000/en-US). The default backend API is
on port 8000. See the [API documentation](http://localhost:8000/docs).

## Source layout

| Directory | Role |
|---|---|
| `backend/` | FastAPI routes, model prompts, reasoning services, persistence, and tests |
| `frontend/` | Workbench UI for both project modes and Forecast Lab |
| `wiki/` | Static documentation, workflow diagrams, and offline replays |
| `packages/knowledge-graph/` | Read-only graph parsing and visualization shared by the Wiki and workbench |

## License

Aivenir is licensed under the GNU Affero General Public License, version 3 only.
See [LICENSE](LICENSE).
