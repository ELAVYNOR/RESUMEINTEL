# backend/ai/analyzer.py
import contextlib
import contextvars
import inspect
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

from fastapi import HTTPException

from backend.ai import budget, diagnostics, progress
from backend.ai.openrouter_client import openrouter_generate
from backend.ai.meta_client import meta_available, meta_generate, meta_settings
from backend.qito import capabilities, reasoning, scheduler
from backend.qito.adapters.hooks import resolve_limits
from backend.qito.errors import Failure, ProviderError, TruncationError, classify, record_attempt
from backend.qito.timing import measure
from backend.security.request_keys import key_for
from backend.security.config import is_production

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")

log = logging.getLogger("resumeai.llm")
_client = None
_client_lock = threading.Lock()


def _timeout_seconds() -> float:
    try:
        return max(5.0, float(os.getenv("LLM_TIMEOUT_SECONDS", "120")))
    except ValueError:
        return 120.0


def _new_client(api_key: str):
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=int(_timeout_seconds() * 1000)),
    )


def _get_client():
    global _client
    if is_production():
        api_key, _ = key_for("gemini")
        if not api_key:
            raise RuntimeError("No Gemini API key saved for this account.")
        return _new_client(api_key)
    with _client_lock:
        if _client is None:
            api_key = os.getenv("GOOGLE_API_KEY")
            if not api_key:
                raise RuntimeError("GOOGLE_API_KEY not found in .env")
            _client = _new_client(api_key)
        return _client


def _model() -> str:
    if is_production():
        _, saved_model = key_for("gemini")
        if not saved_model:
            raise RuntimeError("No Gemini model saved for this account.")
        return saved_model
    model = os.getenv("GOOGLE_MODEL")
    if not model:
        raise RuntimeError("GOOGLE_MODEL not found in .env")
    return model


def _config(json_mode: bool, max_output_tokens: int, level: int, timeout: float = 0,
            thinking: str = "off"):
    kwargs = {
        "temperature": 0.2,
        "max_output_tokens": max_output_tokens,
    }
    if json_mode and level <= 1:
        kwargs["response_mime_type"] = "application/json"
    if level == 0 and thinking == "low":
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="low")
    elif level == 0:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
    if timeout:
        kwargs["http_options"] = types.HttpOptions(timeout=int(timeout * 1000))
    return types.GenerateContentConfig(**kwargs)


def _is_temporary(message: str) -> bool:
    upper = message.upper()
    return bool(re.search(r"\b(500|502|503|504)\b|UNAVAILABLE|DEADLINE", upper))
_GEMINI_GROWTHS = 5


def _finish_reason(response) -> str:
    try:
        reason = response.candidates[0].finish_reason
    except (AttributeError, IndexError, TypeError):
        return ""
    return str(getattr(reason, "name", reason) or "").upper()


def _gemini_output_limit(model: str) -> int | None:
    """Return a known documented output ceiling, otherwise leave it unclamped."""
    limits = resolve_limits(model) or {}
    value = limits.get("output_limit") if limits.get("known") else None
    return value if type(value) is int and value > 0 else None


def _status_of(error) -> int | None:
    code = getattr(error, "code", None)
    return code if type(code) is int else None


def _gemini_analyze(
    prompt: str,
    json_mode: bool = False,
    max_output_tokens: int = 1200,
    image: bytes | None = None,
) -> str:
    """Send one prompt to Gemini with compatible settings and retries."""
    client = _get_client()
    model = _model()
    started = time.perf_counter()
    temporary_retries = 0
    # Compatibility level is per-call, never process-global: one user's bad
    # key must not downgrade every other user's requests.
    capability_key = ("gemini", "", model)
    thinking = reasoning.gemini_thinking(diagnostics.current_task(), model)
    light = bool(thinking) and not capabilities.learned(capability_key).get("thinking_required")
    level = 0 if light else 1
    if level == 1 and capabilities.learned(capability_key).get("mime_refused"):
        level = 2
    account = key_for("gemini")[0] if is_production() else os.getenv("GOOGLE_API_KEY", "")
    gate = scheduler.gate(*capability_key, api_key=account)
    attempts = 0
    growths = 0
    contents = prompt
    if image:
        contents = [types.Part.from_bytes(data=image, mime_type="image/png"), prompt]

    while True:
        progress.check()
        try:
            attempts += 1
            extra = {"thinking": thinking} if thinking == "low" and level == 0 else {}
            with gate.slot():
                from backend.qito.live_trace import dispatch
                dispatch()
                with measure("provider_dispatch"):
                    response = client.models.generate_content(
                        model=model,
                        contents=contents,
                        config=_config(json_mode, max_output_tokens, level,
                                       budget.call_timeout(_timeout_seconds()), **extra),
                    )
            gate.succeeded()
        except Exception as error:
            message = str(error)
            status = _status_of(error)
            if status is None and "INVALID_ARGUMENT" in message.upper():
                status = 400
            sent = []
            if level == 0:
                sent.append("thinking_config")
            if json_mode and level <= 1:
                sent.append("response_mime_type")
            failure = classify(status, message, max_wait=_timeout_seconds(), sent=sent)
            if status is None and _is_temporary(message):
                failure = Failure("transient", True)
            record_attempt("gemini", model, attempts, failure, status)
            if growths and failure.kind in ("invalid_request", "unsupported_parameter"):
                raise TruncationError(
                    "Gemini output was truncated and a larger allowance was refused"
                ) from error
            if failure.parameter:
                level = 1 if failure.parameter == "thinking_config" else 2
                if level == 2:
                    capabilities.remember(capability_key, mime_refused=True)
                budget.reserve(diagnostics.current_task())
                log.warning("model refused %s, retrying without it", failure.parameter)
                continue
            if failure.kind.startswith("rate_limit"):
                gate.throttled(failure.retry_after if failure.retryable else None)
            temporary = failure.retryable
            wait = (failure.retry_after if failure.retry_after is not None
                    else temporary_retries + 1)
            if (temporary and temporary_retries < 2
                    and budget.remaining_seconds() > temporary_retries + 1):
                temporary_retries += 1
                budget.reserve(diagnostics.current_task())
                log.warning("gemini temporary error, retry in %ss", temporary_retries)
                budget.retry_sleep(wait)
                continue
            raise ProviderError(f"Gemini API Error: {message}",
                                "transient" if temporary else failure.kind, status) from error

        log.info("gemini ok %.1fs level=%d json=%s prompt_chars=%d",
                 time.perf_counter() - started, level, json_mode, len(prompt))
        if light and level > 0:
            capabilities.remember(capability_key, thinking_required=True)
        usage = getattr(response, "usage_metadata", None)
        if usage is not None:
            actual_model = getattr(response, "model_version", None)
            diagnostics.usage(
                "gemini",
                getattr(usage, "prompt_token_count", None),
                getattr(usage, "candidates_token_count", None),
                total=getattr(usage, "total_token_count", None),
                reasoning=getattr(usage, "thoughts_token_count", None),
                model=actual_model if isinstance(actual_model, str) else model,
            )
        with measure("response_parsing"):
            text = str(response.text or "").strip()
        if _finish_reason(response) != "MAX_TOKENS":
            return text
        larger = capabilities.clamp(max_output_tokens * 3, _gemini_output_limit(model))
        if growths >= _GEMINI_GROWTHS or larger <= max_output_tokens:
            raise TruncationError("Gemini returned truncated output")
        growths += 1
        max_output_tokens = larger
        budget.reserve(diagnostics.current_task())
        log.warning("gemini answer cut off, retrying with max tokens=%d", max_output_tokens)


PROVIDERS = ("openrouter", "meta", "gemini")
_request_provider = contextvars.ContextVar("request_provider", default=None)
_GEMINI_ACCEPTS = set(inspect.signature(_gemini_analyze).parameters)


def set_request_provider(name):
    """Choose the provider for the current request (None = use .env)."""
    if name is not None and name not in PROVIDERS:
        raise ValueError(f"Unknown provider: {name}. Use openrouter, meta or gemini.")
    return _request_provider.set(name)


def _provider_info() -> dict:
    result = {}
    for name, prefix in (("gemini", "GOOGLE"), ("meta", "META"), ("openrouter", "OPENROUTER")):
        if is_production():
            key, model = key_for(name)
        else:
            key = os.getenv(prefix + "_API_KEY", "").strip()
            model = os.getenv(prefix + "_MODEL", "").strip()
        result[name] = {"available": bool(key and model), "model": model}
    return result


def default_provider() -> str:
    value = "auto" if is_production() else os.getenv("LLM_PROVIDER", "auto").strip().lower()
    if value not in (*PROVIDERS, "auto", ""):
        raise ValueError("Unknown LLM_PROVIDER")
    if value in PROVIDERS:
        return value
    info = _provider_info()
    return next((name for name in PROVIDERS if info[name]["available"]), "gemini")


def active_provider() -> str:
    return _request_provider.get() or default_provider()


def provider_status() -> dict:
    return {"default": default_provider(), **_provider_info()}


@contextlib.contextmanager
def use_provider(name):
    """Select a configured provider for the duration of one request."""
    if name is None:
        name = default_provider()

    if name not in PROVIDERS:
        raise ValueError(f"Unknown AI provider: {name}. Use openrouter, meta or gemini.")

    if not provider_status()[name]["available"]:
        label = {"meta": "Meta", "gemini": "Gemini", "openrouter": "OpenRouter"}[name]
        if is_production():
            raise HTTPException(status_code=412, detail={"code": "api_key_required", "provider": name, "message": f"Add your {label} API key to continue."})
        prefix = {"meta": "META", "gemini": "GOOGLE", "openrouter": "OPENROUTER"}[name]
        keys = f"{prefix}_API_KEY and {prefix}_MODEL"
        raise ValueError(f"{label} is not set up. Add {keys} to the .env file.")

    token = _request_provider.set(name)
    try:
        yield
    finally:
        _request_provider.reset(token)


def with_context(function):
    """Carry the current request context into a worker thread."""
    context = contextvars.copy_context()

    def run(*args, **kwargs):
        return context.run(function, *args, **kwargs)

    return run


def supports_vision(name: str | None = None) -> bool:
    """Whether the configured model accepts images. LLM_VISION: auto | on | off."""
    name = name or active_provider()
    setting = os.getenv("LLM_VISION", "auto").strip().lower()
    if setting in ("on", "off"):
        return setting == "on"
    model = str(provider_status()[name]["model"] or "").lower()
    pattern = os.getenv("LLM_VISION_MODELS", "").strip() or (r"gemini-(1\.5|[2-9])" if name == "gemini" else r"(?!)")
    try:
        return bool(model and re.search(pattern, model))
    except re.error:
        return False


def _run_provider(name, prompt, json_mode, max_output_tokens, image=None):
    more = {"image": image} if image else {}
    if name == "openrouter":
        return openrouter_generate(prompt, max_output_tokens=max_output_tokens, json_mode=json_mode, **more)
    if name == "meta":
        return meta_generate(
            prompt,
            max_output_tokens=max_output_tokens,
            json_mode=json_mode,
            **more,
        )

    extras = {
        key: value
        for key, value in (
            ("json_mode", json_mode),
            ("max_output_tokens", max_output_tokens),
        )
        if key in _GEMINI_ACCEPTS
    }
    return _gemini_analyze(prompt, **extras, **more)


def analyze(
    prompt: str,
    json_mode: bool = False,
    max_output_tokens: int = 1200,
    image: bytes | None = None,
) -> str:
    """Send a prompt to the selected provider and return plain text."""
    from backend.qito.gateway import execute
    return execute(prompt, json_mode=json_mode, max_output_tokens=max_output_tokens,
                   image=image, active_provider=active_provider, run_provider=_run_provider,
                   supports_vision=supports_vision, is_production=is_production,
                   providers=PROVIDERS, budget=budget, diagnostics=diagnostics, progress=progress)


JOB_DESCRIPTION_PROMPT = """
You are an expert technical recruiter and resume analyst.

Analyze the complete job description and identify the most relevant
technical requirements for tailoring a candidate's resume.

Return valid JSON only, without Markdown or additional commentary.

CONDITIONAL SKILL ANALYSIS RULES:

1. FIRST, CHECK FOR EXPLICIT TECHNICAL KEYWORDS.
   - If the job description contains a technical skills list or clearly
     mentions programming languages, frameworks, tools, or technologies,
     extract them into "skills".
   - Analyze the responsibilities and context to determine relevance.
   - Do not automatically add inferred skills when the explicit
     requirements are already sufficient.

   - An explicit list is sufficient only when it adequately covers
     the technical requirements supported by the job description.
   - If responsibilities reveal important technical requirements
     missing from the explicit list, infer only those relevant gaps.
   - Do not infer a technology merely because it is common for the role.


2. IF EXPLICIT KEYWORDS ARE MISSING OR INCOMPLETE:
   - Analyze the job title, responsibilities, engineering practices,
     and technical context.
   - Infer likely relevant technical skills and ATS keywords.
   - Put inferred skills in "inferred_skills", not "skills".
   - Rank inferred skills by relevance.
   - Return no more than 12 inferred skills.
   - Do not assume that every common industry skill is relevant.

2A. HANDLE VAGUE OR AMBIGUOUS REQUIREMENTS:
   - Phrases such as "strong programming skills", "coding ability",
     "software development experience" do not name a language.
   - Do NOT put a language in "skills" or "inferred_skills" for these
     phrases. Instead add "languages" to "needed_categories".
   - The candidate's own languages will be chosen later from the
     candidate's real data.
   - Infer a specific language only when a named framework or tool
     clearly indicates it (for example Django -> Python).


3. IF EXPLICIT KEYWORDS ARE PRESENT BUT INCOMPLETE:
   - Preserve explicitly mentioned skills in "skills".
   - Infer only important missing requirements in "inferred_skills".
   - Do not duplicate explicit skills in the inferred list.

4. EXTRACT ATS KEYWORDS:
   - Include relevant technical concepts, engineering practices,
     tools, systems, and responsibilities supported by the description.
   - Remove duplicates and generic marketing language.
   - Do not invent specific technologies as explicit requirements.

5. EXTRACT RESPONSIBILITIES:
   - Summarize up to 8 important responsibilities.
   - Preserve the technical meaning of the job description.

6. CANDIDATE EVIDENCE AND RESUME ACCURACY:
   - The extracted and inferred skills describe the job, not the
     candidate's proficiency.
   - Never assume the candidate possesses a skill just because
     the role commonly uses it.
   - Candidate skill selection must be handled separately by checking
     the candidate's saved profile, skills, education, and projects.
   - Only relevant, evidence-supported skills should be selected
     for the final resume.
   - Never include the candidate's entire skill list automatically.

6A. NEEDED CATEGORIES (for a fresher resume):
   - Return "needed_categories": choose ONLY from
     [languages, ai_ml, security, databases, tools, cloud, cs_fundamentals, soft_skills].
   - Include a category when the job names a skill in it OR clearly
     needs it (for example "good programming skills" needs languages;
     "backend role" needs languages, databases, tools; "ML engineer"
     needs ai_ml).
   - Do NOT include a category the job gives no reason for.
     No cloud unless cloud/AWS/Azure/deployment is mentioned.
     No ai_ml unless AI/ML/data science/LLM work is mentioned.
   - Maximum 4 categories.

7. NORMALIZATION:
   - Normalize skill names.
   - Remove duplicates within each list.
   - Keep inferred skills focused, relevant, and ranked by importance.

Return exactly this JSON structure:

{
  "role": "",
  "experience": "",
  "skills": [],
  "inferred_skills": [],
  "needed_categories": [],
  "keywords": [],
  "responsibilities": []
}
"""

# --------------------------------------------------
# Job Description Analyzer
# --------------------------------------------------

def analyze_job_description(job_description: str) -> dict:
    """
    Analyze a Job Description and return structured JSON.
    """

    prompt = (
        f"{JOB_DESCRIPTION_PROMPT}\n\n"
        f"JOB DESCRIPTION TO ANALYZE:\n{job_description}"
    )

    # Imported here because llm.py itself imports this module.
    from backend.ai.llm import generate_json

    return generate_json("job_analysis", prompt, max_output_tokens=1500)


# --------------------------------------------------
# Stage 2: structured hiring brief with requirement IDs
# --------------------------------------------------

def _unique_requirement_ids(answer: dict) -> None:
    from backend.ai.json_contract import ContractError

    ids = [requirement["id"] for requirement in answer["requirements"]]
    if len(ids) != len(set(ids)):
        raise ContractError("Requirement IDs repeat.", ["requirements: duplicate_id"])


def analyze_job(job_description: str, profile_type: str = "fresher"):
    """Return the JobAnalysis contract for one job description."""
    from backend.ai.contracts import JobAnalysis, Requirement
    from backend.ai.llm import generate_json

    data = {"job_description": job_description, "profile_type": profile_type}
    answer = generate_json(
        "job_intelligence",
        data=data,
        max_output_tokens=3000,
        check=_unique_requirement_ids,
    )
    requirements = [
        {key: value for key, value in item.items() if key in Requirement.model_fields}
        for item in answer["requirements"]
    ]
    job = JobAnalysis(
        run_id=diagnostics.run_id(),
        provenance=f"model:{active_provider()}",
        status="optimized",
        role=answer["role"],
        level=answer["level"],
        domain=answer["domain"],
        requirements=requirements,
        responsibilities=answer["responsibilities"],
        preferences=answer.get("preferences", []),
        ambiguities=answer.get("ambiguities", []),
    )
    extra = {
        "needed_categories": answer["needed_categories"],
        "keywords": answer["keywords"],
    }
    return job, extra


def to_legacy_analysis(job, extra: dict) -> dict:
    """Adapt the structured analysis for legacy consumers."""
    def terms(*priorities):
        return list(dict.fromkeys(
            requirement.term
            for requirement in job.requirements
            if requirement.priority in priorities
            and requirement.type in ("skill", "soft_skill")
            and requirement.term
        ))

    return {
        "role": job.role,
        "experience": job.level,
        "skills": terms("mandatory", "preferred"),
        "inferred_skills": terms("inferred"),
        "needed_categories": extra.get("needed_categories", []),
        "keywords": extra.get("keywords", []),
        "responsibilities": job.responsibilities,
    }
