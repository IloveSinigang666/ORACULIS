# ADR-006 — MapLibre GL JS (2D + globe) over CesiumJS

Date: 2026-12-10 · Status: Accepted

## Context

The platform needs both an interactive 2D world map (#1) and a 3D globe (#2). The original stack listed MapLibre GL JS for 2D and CesiumJS for the globe — two heavy map stacks with two integration surfaces.

## Decision

- **MapLibre GL JS v5** is the single map library: it ships a native globe projection, so 2D and globe share one integration, one style pipeline, and one bundle.
- **deck.gl** layers (heatmap, clustering, arcs) sit on top of MapLibre for high-volume visualization in Phase 4.
- **CesiumJS** is deferred and only adopted if terrain/3D-tiles capabilities beyond MapLibre's globe are genuinely required (see Deferred upgrades in the roadmap).

## Consequences

- (+) One map library to learn/integrate; dramatically smaller bundle than MapLibre + Cesium combined.
- (+) Same style/layer code renders in both 2D and globe modes.
- (−) If terrain meshes/3D tiles become a hard requirement, CesiumJS integration is still open as an additive layer.
