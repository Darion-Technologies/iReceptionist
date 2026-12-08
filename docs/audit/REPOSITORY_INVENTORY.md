# Repository inventory

The baseline tree contains 198 tracked files. The full [tracked-file and blob inventory](evidence/baseline-tree.txt) includes assets, scripts, test modules, schemas, settings, CI and lockfiles. The candidate source identity is the [SHA-256 manifest](evidence/source-manifest.sha256).

The FastAPI service and voice worker share the `src/ireceptionist` package. The frontend under `sarvam-ui` builds into the API image. Migrations under `migrations/` are numbered SQL, with administrative tools under `scripts/`. RepoGraph reported 93 parsed source files, 306 internal edges, 113 routes and 40 models at baseline. It reported one unresolved import and 13 dynamic imports. Those are static graph counts.

Coverage concentrated on entry points, inbound telephony, authentication, storage boundaries, appointment and billing state changes, voice and workflow execution, build/restore scripts, and frontend journeys. The tree records every path. Full human review of every route, line, asset, dependency and historical commit remains unverified. A local environment file was present and excluded from snapshots. Credential values were excluded from the evidence.
