# ADR-005 — ONNX Runtime-only inference (no shipped PyTorch)

Date: 2026-12-10 · Status: Accepted

## Context

The stack listed "PyTorch + ONNX Runtime" for AI inference. PyTorch is a ~2GB dependency used only for executing pre-trained models (YOLO11, segmentation, OCR). ORACULIS trains no models itself.

## Decision

- Ship **ONNX Runtime only** as the inference engine: DirectML execution provider on AMD/Intel GPUs, CUDA on NVIDIA, CPU fallback.
- Models (YOLO11 detect/segment, OCR, FastSAM) are exported to ONNX once during development; the repo ships/downloaded artifacts are ONNX files managed by the model registry (#165).
- PyTorch is permitted in a dev-only environment for model export/finetuning experiments, never as a runtime dependency.

## Consequences

- (+) Multi-GB smaller installs, faster cold start, lower memory — important on a solo workstation that also runs Ollama + browser + OS.
- (+) Same accuracy for inference-only workloads; hardware acceleration retained via execution providers.
- (−) Model exports must be regenerated when upgrading model families — handled by the model management process (#165).
