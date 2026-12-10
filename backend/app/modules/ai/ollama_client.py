"""Ollama client (feature #69): local LLM chat + embeddings, fully offline.

Fallback-first design (ADR-008): every AI feature has a non-LLM fallback, so
the platform stays fully functional when Ollama is not installed/running.
Availability is probed with a short timeout and cached.
"""

from __future__ import annotations

import logging
import time

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_PROBE_TTL = 30.0


class OllamaClient:
    def __init__(self) -> None:
        self.base_url = settings.ollama_base_url
        self.chat_model = settings.ollama_chat_model
        self.embed_model = settings.ollama_embed_model
        self._available_until = 0.0
        self._available = False

    async def is_available(self) -> bool:
        now = time.monotonic()
        if now < self._available_until:
            return self._available
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                self._available = response.status_code == 200
        except Exception:  # noqa: BLE001
            self._available = False
        self._available_until = now + _PROBE_TTL
        if not self._available:
            logger.info("Ollama not reachable at %s (fallback engine active)", self.base_url)
        return self._available

    async def chat(self, messages: list[dict], system: str | None = None) -> str:
        """Non-streaming chat completion. Raises on failure."""
        payload: list[dict] = []
        if system:
            payload.append({"role": "system", "content": system})
        payload.extend(messages)
        async with httpx.AsyncClient(timeout=180.0) as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.chat_model,
                    "messages": payload,
                    "stream": False,
                    "options": {"temperature": 0.4, "num_ctx": 8192},
                },
            )
            response.raise_for_status()
            data = response.json()
            return (data.get("message") or {}).get("content", "").strip()

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        """Embed texts with the embed model. Returns None on failure."""
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"{self.base_url}/api/embed",
                    json={"model": self.embed_model, "input": texts},
                )
                if response.status_code == 200:
                    return response.json().get("embeddings")
                # Older Ollama versions only expose the single-prompt endpoint.
                vectors: list[list[float]] = []
                for text in texts:
                    legacy = await client.post(
                        f"{self.base_url}/api/embeddings",
                        json={"model": self.embed_model, "prompt": text},
                    )
                    if legacy.status_code != 200:
                        return None
                    vectors.append(legacy.json().get("embedding", []))
                return vectors
        except Exception:  # noqa: BLE001
            return None


ollama = OllamaClient()
