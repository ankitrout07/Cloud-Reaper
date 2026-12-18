"""Centralized AI backend manager for Cloud-Reaper."""

from __future__ import annotations

import json
import os
from typing import Any

from reaper.engine.ai_backends.base import EmbeddingBackend, GenerationBackend


class GeminiEmbeddingBackend(EmbeddingBackend):
    """Google Gemini text embedding backend."""

    def __init__(self, api_key: str, model: str = "gemini-embedding-001"):
        from google import genai

        self.api_key = api_key
        self.model = model
        self.client = genai.Client(api_key=api_key)

    def embed_text(self, text: str) -> list[float]:
        resp = self.client.models.embed_content(model=self.model, contents=text)
        if resp.embeddings:
            return list(resp.embeddings[0].values or [])
        return []

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_text(t) for t in texts]

    def health_check(self) -> bool:
        return bool(self.api_key and self.api_key != "your_gemini_api_key_here")

    def get_model_info(self) -> dict[str, str]:
        return {"provider": "gemini", "model": self.model}


class GeminiGenerationBackend(GenerationBackend):
    """Google Gemini generation backend."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash"):
        from google import genai

        self.api_key = api_key
        self.model = model
        self.client = genai.Client(api_key=api_key)

    def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        response_format: dict[str, str] | None = None,
    ) -> str:
        from google.genai import types

        cfg_kwargs: dict[str, Any] = {"temperature": temperature}
        if system_instruction:
            cfg_kwargs["system_instruction"] = system_instruction
        if max_tokens is not None:
            cfg_kwargs["max_output_tokens"] = max_tokens
        if response_format and response_format.get("type") == "json_object":
            cfg_kwargs["response_mime_type"] = "application/json"

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        return str(response.text or "")

    def health_check(self) -> bool:
        return bool(self.api_key and self.api_key != "your_gemini_api_key_here")

    def get_model_info(self) -> dict[str, str]:
        return {"provider": "gemini", "model": self.model}


class OpenAIGenerationBackend(GenerationBackend):
    """OpenAI generation backend."""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini"):
        from openai import OpenAI

        self.api_key = api_key
        self.model = model
        self.client = OpenAI(api_key=api_key)

    def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        response_format: dict[str, str] | None = None,
    ) -> str:
        messages: list[dict[str, str]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if response_format:
            kwargs["response_format"] = response_format

        response = self.client.chat.completions.create(**kwargs)
        return str(response.choices[0].message.content or "")

    def health_check(self) -> bool:
        return bool(self.api_key and self.api_key != "your_openai_api_key_here")

    def get_model_info(self) -> dict[str, str]:
        return {"provider": "openai", "model": self.model}


class EnsembleGenerationBackend(GenerationBackend):
    """Tries configured generation backends in priority order until one succeeds."""

    def __init__(self, backends: list[GenerationBackend]):
        self.backends = backends

    def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        response_format: dict[str, str] | None = None,
    ) -> str:
        last_exc: Exception | None = None
        for backend in self.backends:
            try:
                return backend.generate_text(
                    prompt=prompt,
                    system_instruction=system_instruction,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format=response_format,
                )
            except Exception as exc:
                last_exc = exc
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("No healthy generation backends available in ensemble.")

    def health_check(self) -> bool:
        return any(b.health_check() for b in self.backends)

    def get_model_info(self) -> dict[str, str]:
        models = [f"{b.get_model_info().get('provider')}:{b.get_model_info().get('model')}" for b in self.backends]
        return {"provider": "ensemble", "model": ",".join(models) or "none"}


class AIBackendManager:
    """Centralized manager for AI backend selection and fallback logic."""

    def __init__(self):
        self._embedding_backend: EmbeddingBackend | None = None
        self._generation_backend: GenerationBackend | None = None
        self._backend_type = self._determine_backend()
        self._initialize_backends()

    def _determine_backend(self) -> str:
        """Determine which AI backend to use based on configuration."""
        ai_backend = os.getenv("AI_BACKEND", "gemini").lower()

        valid_backends = ["gemini", "openai", "ensemble"]
        if ai_backend not in valid_backends:
            print(f"WARN: Invalid AI_BACKEND '{ai_backend}'. Defaulting to 'gemini'.")
            return "gemini"

        return ai_backend

    def _initialize_backends(self) -> None:
        """Initialize the selected AI backends with fallback logic."""
        self._initialize_cloud_backends()

    def _initialize_cloud_backends(self) -> None:
        """Initialize cloud API backends (Gemini, OpenAI, or Ensemble) from env keys."""
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        openai_key = os.getenv("OPENAI_API_KEY", "").strip()

        has_gemini = bool(gemini_key and gemini_key != "your_gemini_api_key_here")
        has_openai = bool(openai_key and openai_key != "your_openai_api_key_here")

        if has_gemini:
            self._embedding_backend = GeminiEmbeddingBackend(gemini_key)

        if self._backend_type == "openai":
            if has_openai:
                self._generation_backend = OpenAIGenerationBackend(openai_key)
            elif has_gemini:
                self._generation_backend = GeminiGenerationBackend(gemini_key)
        elif self._backend_type == "ensemble":
            backends: list[GenerationBackend] = []
            if has_gemini:
                backends.append(GeminiGenerationBackend(gemini_key))
            if has_openai:
                backends.append(OpenAIGenerationBackend(openai_key))
            if len(backends) > 1:
                self._generation_backend = EnsembleGenerationBackend(backends)
            elif backends:
                self._generation_backend = backends[0]
        else:  # gemini (default)
            if has_gemini:
                self._generation_backend = GeminiGenerationBackend(gemini_key)
            elif has_openai:
                self._generation_backend = OpenAIGenerationBackend(openai_key)

    def get_embedding_backend(self) -> EmbeddingBackend | None:
        """Get the configured embedding backend."""
        return self._embedding_backend

    def get_generation_backend(self) -> GenerationBackend | None:
        """Get the configured generation backend."""
        return self._generation_backend

    def get_backend_type(self) -> str:
        """Get the current backend type."""
        return self._backend_type

    def is_ensemble_enabled(self) -> bool:
        """Check if ensemble mode is enabled."""
        return self._backend_type == "ensemble"

    def get_backend_info(self) -> dict[str, Any]:
        """Get information about current backend configuration."""
        info: dict[str, Any] = {
            "backend_type": self._backend_type,
            "embedding_backend": None,
            "generation_backend": None,
        }

        if self._embedding_backend and hasattr(self._embedding_backend, "get_model_info"):
            info["embedding_backend"] = self._embedding_backend.get_model_info()
        if self._generation_backend and hasattr(self._generation_backend, "get_model_info"):
            info["generation_backend"] = self._generation_backend.get_model_info()

        return info


# Global instance for easy access
_global_backend_manager: AIBackendManager | None = None


def get_backend_manager() -> AIBackendManager:
    """Get the global AI backend manager instance."""
    global _global_backend_manager
    if _global_backend_manager is None:
        _global_backend_manager = AIBackendManager()
    return _global_backend_manager


def reset_backend_manager() -> None:
    """Reset the global backend manager (useful for testing)."""
    global _global_backend_manager
    _global_backend_manager = None


__all__ = [
    "AIBackendManager",
    "EnsembleGenerationBackend",
    "GeminiEmbeddingBackend",
    "GeminiGenerationBackend",
    "OpenAIGenerationBackend",
    "get_backend_manager",
    "json",
    "reset_backend_manager",
]
