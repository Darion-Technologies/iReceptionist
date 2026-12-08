# Infrastructure audit

The candidate Dockerfile installs from the Python and npm locks, drops root privileges, and probes readiness. The CI backend installs the declared dev group and runs the atomic migration entry point against PostgreSQL 16. CI uses the PostgreSQL 16 client for the restore step. [Dockerfile](../../Dockerfile), [CI](../../.github/workflows/ci.yml), [deployment settings](../DEPLOYMENT.md)

The older candidate completed a no-cache image build. Current artifact identity and smoke evidence are separate under [evidence](evidence/). Compose describes API and worker processes and expects environment-specific database endpoints and provider credentials.

The application exposes liveness and PostgreSQL-backed readiness, and logs with request context. It still lacks a demonstrated incident alert path for unavailable voice workers, failing providers, stuck workflow claims, or billing anomalies. Provider-level recovery and authoritative service health remain unverified. The public-package scans and frontend SBOM are limited to application dependencies. Base image advisory and complete secret scans are outstanding.

**Final local Docker build and smoke check passed.** After the interrupted no-cache run, the resumed build completed using Docker's available layer cache with the identical source manifest. Compose configuration passed. A one-shot network-disabled container imported FastAPI and iReceptionist, had a packaged SPA, and ran as `appuser` with nonzero UID. Image ID `sha256:90b21e7fd1a0552bf197468117582b68cf4019cbadf4aa5b2393a26ef5def5b9`. [Build output](evidence/docker-build.txt), [smoke check](evidence/docker-smoke.txt)
