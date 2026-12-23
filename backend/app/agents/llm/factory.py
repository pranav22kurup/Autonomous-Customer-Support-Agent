from app.agents.llm.base import LLMConfigurationError, LLMProvider
from app.agents.llm.fake import FakeLLMProvider
from app.agents.llm.gemini import GeminiProvider
from app.agents.llm.groq import GroqProvider
from app.agents.llm.ollama import OllamaProvider
from app.core.config import Settings, get_settings


def create_llm_provider(
    *,
    provider: str | None = None,
    settings: Settings | None = None,
) -> LLMProvider:
    cfg = settings or get_settings()
    chosen = (provider or cfg.llm_provider).strip().lower()

    if chosen == "fake":
        return FakeLLMProvider(model_name=cfg.llm_model)
    if chosen == "gemini":
        return GeminiProvider(
            api_key=cfg.gemini_api_key,
            model_name=cfg.gemini_model,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if chosen == "groq":
        return GroqProvider(
            api_key=cfg.groq_api_key,
            model_name=cfg.groq_model,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if chosen == "ollama":
        return OllamaProvider(
            host=cfg.ollama_host,
            model_name=cfg.ollama_model,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    raise LLMConfigurationError(
        f"Unsupported LLM_PROVIDER '{chosen}'. Supported values: fake, gemini, groq, ollama."
    )
