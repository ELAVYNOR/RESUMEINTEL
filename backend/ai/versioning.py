# backend/ai/versioning.py
"""Everything besides the input text that can change what the AI generates."""
import os

from backend.ai.analyzer import active_provider, provider_status
from backend.ai.ats_score import RUBRIC_VERSION
from backend.ai.contracts import SCHEMA_VERSION
from backend.ai.skill_registry import registry

SETTINGS = ("QITO_SEMANTIC_FILTER", "QITO_RESUME_OPTIMIZE", "QITO_RESPONSE_CACHE",
            "LLM_FALLBACK", "LLM_REPAIR_ATTEMPTS", "META_REASONING_EFFORT",
            "META_JSON_MODE", "META_API_BASE", "RESUME_MAX_IMPROVEMENTS",
            "RESUME_TARGET_SCORE", "RESUME_TIME_BUDGET_SECONDS",
            "RESUME_MAX_MODEL_CALLS", "RESUME_MAX_TOKENS", "OPENROUTER_REASONING_EFFORT",
            "OPENROUTER_JSON_MODE", "LLM_VISION", "LLM_VISION_MODELS")


def generation_stamp() -> tuple:
    """(provider, model, settings, skill/prompt/schema files, contract version)."""
    provider = active_provider()
    return (
        provider,
        provider_status()[provider]["model"],
        tuple(os.getenv(name) for name in SETTINGS),
        registry.fingerprint(),
        SCHEMA_VERSION,
        RUBRIC_VERSION,
    )
