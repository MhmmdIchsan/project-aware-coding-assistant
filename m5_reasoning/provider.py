"""
m5_reasoning/provider.py

Abstract LLMProvider interface and concrete implementations.

Implementations:
  OllamaProvider  — Llama (or any Ollama model) via local Ollama server [PRIMARY]
  ClaudeProvider  — Anthropic Claude via API [ABLATION]
  StubProvider    — Deterministic offline stub for unit testing [TESTING]

Swap via config.yaml:
  llm:
    provider: ollama          # ollama | claude | stub
    model: llama3.2           # any model pulled in Ollama
    base_url: http://localhost:11434

Design decisions:
  - AD4: LLMProvider abstract interface — no vendor lock-in
  - temperature=0 for reproducibility (RESEARCH_CONTEXT.md)
  - All providers log full prompt + response per call
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


# ---------------------------------------------------------------------------
# LLM call log (for reproducibility requirement)
# ---------------------------------------------------------------------------

@dataclass
class LLMCallLog:
    """Full prompt + response log per LLM call — required by RESEARCH_CONTEXT.md."""
    provider:   str
    model:      str
    prompt:     str
    response:   str
    duration_s: float = 0.0
    error:      Optional[str] = None


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class LLMProvider(ABC):
    """
    Abstract LLM provider — AD4 from RESEARCH_CONTEXT.md.
    All implementations must be swappable without changing M5 code.
    """

    @abstractmethod
    def complete(
        self,
        system_prompt: str,
        user_message: str,
        temperature: float = 0.0,
    ) -> tuple[str, LLMCallLog]:
        """
        Send a prompt to the LLM and return (response_text, log).
        temperature=0 for reproducibility.
        """
        ...

    @abstractmethod
    def model_name(self) -> str:
        """Return the model identifier string."""
        ...

    def is_available(self) -> bool:
        """Check if the provider/model is reachable. Override for health checks."""
        return True


# ---------------------------------------------------------------------------
# Ollama Provider (Llama — PRIMARY)
# ---------------------------------------------------------------------------

class OllamaProvider(LLMProvider):
    """
    Llama via local Ollama server.

    Install Ollama: https://ollama.com/download
    Pull model: ollama pull llama3.2

    Default model: llama3.2 (good balance of speed and quality for this task)
    Alternatives: llama3.1, llama3.2:1b (faster), mistral, gemma2

    Base URL: http://localhost:11434 (Ollama default)
    """

    DEFAULT_MODEL   = "llama3.2"
    DEFAULT_BASE_URL = "http://localhost:11434"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
    ) -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")

    def model_name(self) -> str:
        return f"ollama/{self._model}"

    def is_available(self) -> bool:
        """Check if Ollama server is running and model is pulled."""
        try:
            import requests
            resp = requests.get(f"{self._base_url}/api/tags", timeout=3)
            if resp.status_code != 200:
                return False
            models = [m["name"] for m in resp.json().get("models", [])]
            # Check if our model is available (partial match)
            return any(self._model in m for m in models)
        except Exception:
            return False

    def complete(
        self,
        system_prompt: str,
        user_message: str,
        temperature: float = 0.0,
    ) -> tuple[str, LLMCallLog]:
        import time
        import requests

        full_prompt = f"{system_prompt}\n\n{user_message}"
        t0 = time.time()
        
        # Log prompt size for debugging
        prompt_chars = len(system_prompt) + len(user_message)
        prompt_tokens_est = prompt_chars // 4  # rough estimation
        print(f"📤 Sending to Ollama: {prompt_tokens_est} tokens (~{prompt_chars} chars)")

        try:
            payload = {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_message},
                ],
                "stream": False,
                "options": {
                    "temperature": temperature,
                    "seed": 42,         # reproducibility
                },
            }
            # Increased timeout to handle large context for big projects
            resp = requests.post(
                f"{self._base_url}/api/chat",
                json=payload,
                timeout=180,
            )
            print("MODEL:", self._model)
            print("Status:", resp.status_code)
            if resp.status_code != 200:
                print("ERROR Response:", resp.text[:1000])
            else:
                print("Response length:", len(resp.text), "chars")

            resp.raise_for_status()
            data = resp.json()
            response_text = data["message"]["content"]
            duration = time.time() - t0

            log = LLMCallLog(
                provider="ollama",
                model=self._model,
                prompt=full_prompt,
                response=response_text,
                duration_s=round(duration, 2),
            )
            return response_text, log

        except Exception as e:
            duration = time.time() - t0
            error_msg = str(e)
            log = LLMCallLog(
                provider="ollama",
                model=self._model,
                prompt=full_prompt,
                response="",
                duration_s=round(duration, 2),
                error=error_msg,
            )
            raise RuntimeError(
                f"OllamaProvider error: {error_msg}\n"
                f"Is Ollama running? Try: ollama serve\n"
                f"Is model pulled? Try: ollama pull {self._model}"
            ) from e


# ---------------------------------------------------------------------------
# Claude Provider (ablation)
# ---------------------------------------------------------------------------

class ClaudeProvider(LLMProvider):
    """
    Anthropic Claude via API.
    Used for ablation study comparison.
    Requires ANTHROPIC_API_KEY environment variable.
    """

    DEFAULT_MODEL = "claude-sonnet-4-20250514"

    def __init__(self, model: str = DEFAULT_MODEL) -> None:
        self._model = model

    def model_name(self) -> str:
        return f"claude/{self._model}"

    def is_available(self) -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY", ""))

    def complete(
        self,
        system_prompt: str,
        user_message: str,
        temperature: float = 0.0,
    ) -> tuple[str, LLMCallLog]:
        import time
        import anthropic

        full_prompt = f"{system_prompt}\n\n{user_message}"
        t0 = time.time()

        try:
            client = anthropic.Anthropic(
                api_key=os.environ.get("ANTHROPIC_API_KEY", "")
            )
            message = client.messages.create(
                model=self._model,
                max_tokens=2048,
                temperature=temperature,
                system=system_prompt,
                messages=[{"role": "user", "content": user_message}],
            )
            response_text = message.content[0].text
            duration = time.time() - t0

            log = LLMCallLog(
                provider="claude",
                model=self._model,
                prompt=full_prompt,
                response=response_text,
                duration_s=round(duration, 2),
            )
            return response_text, log

        except Exception as e:
            duration = time.time() - t0
            log = LLMCallLog(
                provider="claude",
                model=self._model,
                prompt=full_prompt,
                response="",
                duration_s=round(duration, 2),
                error=str(e),
            )
            raise RuntimeError(f"ClaudeProvider error: {e}") from e


# ---------------------------------------------------------------------------
# Stub Provider (offline testing)
# ---------------------------------------------------------------------------

class StubProvider(LLMProvider):
    """
    Deterministic stub for unit testing.
    Returns a valid ImpactReport JSON without calling any API.
    Response is built from the user_message content to be semi-realistic.
    """

    def __init__(self, model: str = "stub") -> None:
        self._model = model

    def model_name(self) -> str:
        return f"stub/{self._model}"

    def is_available(self) -> bool:
        return True

    def complete(
        self,
        system_prompt: str,
        user_message: str,
        temperature: float = 0.0,
    ) -> tuple[str, LLMCallLog]:
        # Extract node_ids from context (crude but consistent for testing)
        import re
        node_ids = re.findall(r"App\\[\w\\]+", user_message)
        direct = list(dict.fromkeys(node_ids[:2]))   # first 2 unique
        indirect = list(dict.fromkeys(node_ids[2:4]))

        response = json.dumps({
            "direct": [
                {
                    "node_id": nid,
                    "node_type": "Controller" if "Controller" in nid else "Model",
                    "reason": f"Stub: directly depends on changed component",
                    "dependency_chain": ["source", nid],
                    "confidence": "HIGH",
                    "source": "structural",
                }
                for nid in direct
            ],
            "indirect": [
                {
                    "node_id": nid,
                    "node_type": "Route" if "Route" in nid else "Model",
                    "reason": f"Stub: indirectly affected via dependency chain",
                    "dependency_chain": ["source", "intermediate", nid],
                    "confidence": "MEDIUM",
                    "source": "semantic",
                }
                for nid in indirect
            ],
            "potential": [],
            "reasoning_text": (
                "Stub analysis: The changed component affects the above components "
                "based on static dependency extraction and semantic retrieval."
            ),
            "summary": "Stub impact analysis — replace with real LLM for production.",
        })

        log = LLMCallLog(
            provider="stub",
            model=self._model,
            prompt=f"{system_prompt}\n\n{user_message}",
            response=response,
            duration_s=0.0,
        )
        return response, log


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def make_provider(
    provider_name: str = "ollama",
    model: Optional[str] = None,
    **kwargs: Any,
) -> LLMProvider:
    """
    Factory function — creates the right provider from config.

    Args:
        provider_name: "ollama" | "claude" | "stub"
        model        : model name override (uses provider default if None)
        **kwargs     : extra args passed to provider constructor
    """
    if provider_name == "ollama":
        m = model or OllamaProvider.DEFAULT_MODEL
        return OllamaProvider(model=m, **kwargs)
    elif provider_name == "claude":
        m = model or ClaudeProvider.DEFAULT_MODEL
        return ClaudeProvider(model=m)
    elif provider_name == "stub":
        return StubProvider(model=model or "stub")
    else:
        raise ValueError(
            f"Unknown provider: {provider_name!r}. "
            f"Choose from: ollama, claude, stub"
        )