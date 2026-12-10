# ADR-008 — Fallback-first AI engine

Date: 2026-12-11 · Status: Accepted

## Context

Phase 3 adds Ollama-powered intelligence (NL search, summaries, reports, assistant). Ollama may not be installed, not running, or mid-download — and the platform must stay fully functional regardless (offline operation #166, demo environments, CI).

## Decision

- Every AI feature has **two engines**: an Ollama engine and a deterministic fallback (regex NL parser, template summaries/reports, stats-based chat answers).
- Endpoints report which engine produced output (`"engine": "ollama" | "parser" | "template" | "fallback"`); the UI badges it.
- Ollama availability is probed (30 s cached) per call site; LLM failures fall back mid-request, never error out.
- Semantic search (sqlite-vec + nomic-embed-text) is additive: embeddings are backfilled by a self-healing background job; KNN results merge into structured search results only when both the extension and Ollama are available.

## Consequences

- (+) The exit criterion ("ask → results + summary") works on every machine, Ollama or not.
- (+) Progressive enhancement: install Ollama + pull a model and the platform upgrades itself at runtime.
- (−) Template output is drier than LLM prose — acceptable; clearly labeled.
- (−) Dual code paths per feature — contained by keeping fallbacks in one module (`modules/ai/nlp.py`).
