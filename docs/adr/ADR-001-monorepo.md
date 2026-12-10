# ADR-001 — Monorepo structure

Date: 2026-12-10 · Status: Accepted

## Context

ORACULIS is built by a solo developer across a backend (Python/FastAPI), a frontend (React/TS), shared documentation, and infrastructure configs. Code could live in one repo or several.

## Decision

Single monorepo:

```
backend/  frontend/  docs/  infra/  docker-compose.yml
```

## Consequences

- One clone, one place to look; atomic cross-cutting changes (API + client in one commit).
- Frontend `features/<module>/` folders mirror backend `modules/<name>/` packages, keeping mental overhead low.
- CI is slightly more complex (job per component) — acceptable at this scale.
- Extraction into separate repos is straightforward later if a component (e.g., the future Go service) outgrows the monorepo.
