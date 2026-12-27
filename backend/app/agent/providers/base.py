from __future__ import annotations

from typing import Any, AsyncIterator, Dict, List, Protocol


class ProviderUnavailableError(RuntimeError):
    """Raised when the configured LLM provider is unreachable, timed out, or returning 5xx."""


class ProviderTimeoutError(ProviderUnavailableError):
    """Raised when an LLM request or streaming stage exceeds its configured timeout."""


class ProviderBusyError(ProviderUnavailableError):
    """Raised when concurrent inference capacity is saturated past queue timeout."""


class ModelNotFoundError(ProviderUnavailableError):
    """Raised when Ollama does not have the requested model pulled/loaded."""


class ProviderResponseError(ProviderUnavailableError):
    """Raised when the provider returns malformed JSON or an invalid message structure."""


class ModelProvider(Protocol):
    provider_name: str

    async def generate(self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> Dict[str, Any]:
        ...

    def stream_generate(
        self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]
    ) -> AsyncIterator[Dict[str, Any]]:
        ...
