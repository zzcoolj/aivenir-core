# Knowledge graph viewer

The workbench and Wiki share the same graph parser and read-only viewer.
The host supplies translations and graph data. The viewer can inspect nodes,
relationships, and source evidence without calling an API.

After changing the package, run `npm ci` in both `frontend/` and `wiki/`.
Each host installs the local package with `install-links=true`.
