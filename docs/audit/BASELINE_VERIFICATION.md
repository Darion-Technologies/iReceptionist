# Baseline verification

The clean starting checkout and GitHub main both resolved to `2ed03783d068866303d42b4cc2b074cc6e77e681`. The audit used a git archive for baseline tests and preserved the original paths and blob IDs in [the tree](evidence/baseline-tree.txt) and [assertion and lockfile index](evidence/anti-regression-index.txt). Changes were made on the local `codex/project-blackbox` branch.

| Check | Baseline result |
| --- | --- |
| Locked Python install | GitHub failed using `uv sync --frozen --extra dev`. A clean install of 112 packages succeeded with `uv sync --locked --group dev --no-cache` after package registry access was granted. |
| Ruff | `ruff check src tests` passed. |
| PostgreSQL | Migrations 001 through 010 applied on PostgreSQL 16. Pytest reported 65 passed and one OAuth fixture failure caused by the inherited test database URL. |
| Frontend | npm ci passed on Node 22. Strict TypeScript and Vite failed because several tracked components import the missing, untracked `sarvamData` module. |
| Docker | Compose parsed. The baseline build failed on the same missing import. GitHub skipped the container job. |

The backend and frontend failures were corroborated by the exact baseline [GitHub Actions run](https://github.com/Darion-Technologies/iReceptionist/actions/runs/48042091110).
