# Aivenir Wiki

The Wiki documents the workbench and replays saved application runs. It builds
as a static site and needs no running model, database, or API.

## Run locally

Use Node.js 22. Run these commands from the repository root:

```sh
npm ci --prefix wiki
npm run dev --prefix wiki
```

Open [the Wiki](http://127.0.0.1:3200/). Build for the website's `/wiki`
path with `npm run build --prefix wiki -- --base /wiki/`. Use the generated
`wiki/dist/` directory, with all its assets, as one build artifact.

## Source and replays

Content lives in `content/`. Each flowchart and its replay use the same
Mermaid diagram from the workflow page. Browser components live in `src/`.
The knowledge graph viewer is shared with the workbench.

To regenerate the three public replays, install the locked backend environment
and run the recorder from `backend/`:

```sh
uv run --locked python -m scripts.record_public_wiki
```

The recorder runs the actual API and services in isolated in-memory databases.
It supplies fictional material and mocked model responses. The raw inputs and
outputs of each run are recorded separately from explanations and review notes.

After building, run `npm test --prefix wiki` to check the static site in Chrome.

Run `uv run --locked python -m scripts.check_wiki_replays` from `backend/`
to check the recorded source fingerprint, replay chain, and diagram node IDs.
For the website deployment, set `VITE_AIVENIR_SOURCE_URL` to the public
repository's file browsing URL for the source revision. The Wiki uses it to
link documented steps to files in that revision.

## Release build

The [Wiki workflow](../.github/workflows/wiki.yml) checks the replays, builds the
Wiki, and runs its browser tests. A successful run on `main` uploads the static
website build as `wiki-<commit-sha>`. Use that artifact for the website's
`public/wiki/` directory. Its source links and `revision.txt` identify the
revision it documents.
