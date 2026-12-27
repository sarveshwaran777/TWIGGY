from __future__ import annotations

from pathlib import Path
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class TwiggyAgentSettings(BaseSettings):
    """Runtime settings for Twiggy Ollama (qwen3:4b) and optional fallback configuration."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Primary prompt-mandated environment variables
    AI_PROVIDER: str = "ollama"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3:4b"
    OLLAMA_CHAT_MODEL: str = "gemma3:4b"
    OLLAMA_TOOL_MODEL: str = "qwen3:4b-instruct-2507-q4_K_M"
    OLLAMA_THINK: bool = False
    OLLAMA_KEEP_ALIVE: str = "10m"
    OLLAMA_NUM_CTX: int = 4096
    OLLAMA_NUM_PREDICT: int = 320
    OLLAMA_CHAT_NUM_PREDICT: int = 256
    OLLAMA_TOOL_NUM_PREDICT: int = 256
    OLLAMA_TOOL_SYNTHESIS_NUM_PREDICT: int = 160
    OLLAMA_TAMIL_SYNTHESIS_NUM_PREDICT: int = 128
    OLLAMA_TAMIL_NUM_CTX: int = 2048
    OLLAMA_CHAT_HISTORY_LIMIT: int = 6
    OLLAMA_SEQUENTIAL_RESIDENCY: bool = True
    OLLAMA_MAX_CONCURRENT_REQUESTS: int = 1
    OLLAMA_QUEUE_TIMEOUT_SECONDS: float = 45.0
    OLLAMA_TOOL_TIMEOUT_SECONDS: float = 90.0
    OLLAMA_SYNTHESIS_TIMEOUT_SECONDS: float = 90.0
    PHASE_C_TOOLS_ENABLED: bool = False
    PHASE_D_READ_ONLY_TOOLS_ENABLED: bool = True
    PHASE_D1_FAST_PATH_ENABLED: bool = True
    PHASE_D1_SKIP_TRIAGE_ON_EXPLICIT_INTENT: bool = True
    PHASE_D1_STICKY_MODEL_ENABLED: bool = True
    PHASE_D2_HARDENING_ENABLED: bool = True
    PHASE_D2_FAST_GREETING_ENABLED: bool = True
    PHASE_D2_AUTO_MENU_CHAIN_ENABLED: bool = True
    PHASE_E_CONTROLLED_CART_ENABLED: bool = True
    MCP_SERVER_URL: str = "http://127.0.0.1:8080/mcp"
    MCP_TOOL_TIMEOUT_SECONDS: float = 10.0
    MCP_MAX_RESPONSE_BYTES: int = 131072
    AI_FALLBACK_ENABLED: bool = False
    AI_REQUEST_TIMEOUT: float = 180.0

    # Compatibility aliases (synchronized when omitted/defaulted)
    TWIGGY_PROVIDER: str = ""
    TWIGGY_FALLBACK_PROVIDER: str = ""
    TWIGGY_MODEL: str = ""
    TWIGGY_OLLAMA_URL: str = ""
    TWIGGY_OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_API_KEY: str = ""
    OLLAMA_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.1-flash-lite-preview"
    GEMINI_TOOL_MODEL: str = ""
    TWIGGY_MAX_TOOL_CALLS: int = 5
    TWIGGY_TIMEOUT: float = 0.0
    TWIGGY_HISTORY_LIMIT: int = 20
    TWIGGY_MEMORY_ENABLED: bool = True
    TWIGGY_VOICE_ENABLED: bool = True
    TWIGGY_DEFAULT_LANGUAGE: str = "en-IN"
    TWIGGY_OPENAI_MAX_COST_USD: float = 0.25
    TWIGGY_PROPOSAL_TTL_SECONDS: int = 300

    @model_validator(mode="after")
    def _sync_aliases(self) -> "TwiggyAgentSettings":
        if not self.TWIGGY_PROVIDER:
            self.TWIGGY_PROVIDER = self.AI_PROVIDER
        elif self.AI_PROVIDER == "ollama" and self.TWIGGY_PROVIDER != "ollama":
            self.AI_PROVIDER = self.TWIGGY_PROVIDER

        if not self.TWIGGY_MODEL:
            self.TWIGGY_MODEL = self.OLLAMA_MODEL
        if not self.TWIGGY_OLLAMA_URL:
            self.TWIGGY_OLLAMA_URL = self.OLLAMA_BASE_URL
        if self.TWIGGY_TIMEOUT <= 0:
            self.TWIGGY_TIMEOUT = self.AI_REQUEST_TIMEOUT

        if not self.TWIGGY_FALLBACK_PROVIDER:
            self.TWIGGY_FALLBACK_PROVIDER = "openai" if self.AI_FALLBACK_ENABLED else "none"
        return self

    def effective_ai_provider(self) -> str:
        """Resolve runtime AI provider cleanly without disturbing explicit ollama test defaults."""
        pref = (self.AI_PROVIDER or self.TWIGGY_PROVIDER or "ollama").lower().strip()
        if pref == "auto":
            if self.GEMINI_API_KEY.strip():
                return "gemini"
            if self.OPENAI_API_KEY.strip():
                return "openai"
            return "ollama"
        return pref

    def is_ollama_loopback(self) -> bool:
        from urllib.parse import urlparse

        raw = (self.OLLAMA_BASE_URL or self.TWIGGY_OLLAMA_URL or "").strip()
        if not raw:
            return False
        parsed = urlparse(raw if "://" in raw else f"http://{raw}")
        host = (parsed.hostname or "").lower().strip("[]")
        return host in {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}

    def is_production_ollama_loopback(self, app_env: str) -> bool:
        return (
            (app_env or "").lower().strip() == "production"
            and self.effective_ai_provider() == "ollama"
            and self.is_ollama_loopback()
        )


agent_settings = TwiggyAgentSettings()
