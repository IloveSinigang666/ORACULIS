# ADR-002 — SQLite-first data layer

Date: 2026-12-10 · Status: Accepted

## Context

ORACULIS needs a local, zero-operations database with full-text search and (later) geo queries and vector search. The target stack also lists PostgreSQL + PostGIS for spatial work.

## Decision

- **SQLite (WAL mode) is the day-1 database**, with FTS5 for full-text search and sqlite-vec planned for embeddings (Phase 3).
- Geometry is stored as lat/lon columns (+ GeoJSON in `raw`) with bbox queries in SQL — sufficient for Phase 1–3 scale.
- **PostgreSQL + PostGIS is deferred** (optional docker-compose profile) and adopted when event history reaches millions of geo-queried rows.
- All access via SQLAlchemy 2.0 + Alembic migrations so the migration path is a config change, not a rewrite.

## Consequences

- (+) Zero-ops local deployment, single-file backups (Litestream later), fully offline.
- (+) FTS5 covers full-text search; sqlite-vec covers semantic search with no extra service.
- (−) SpatiaLite is awkward on Windows — avoided by deferring it; PostGIS arrives via Docker when needed.
- (−) Concurrent writers are limited (single writer) — acceptable at expected event rates (orders of magnitude below the limit).
