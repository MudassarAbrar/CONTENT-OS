"""The single place where CONTENT OS creates chat models.

OmniRoute is the default OpenAI-compatible gateway; direct OpenRouter remains
available when explicitly selected. The rest of the codebase asks for a *role*
(strong, cheap, judge, fallback, vision) and never hard-codes a provider/model.

Safety rule enforced here: the judge model must differ from the strong model.
An evaluator that shares the generator's blind spots is not an evaluator.
"""

from __future__ import annotations

import argparse
import os
import sys
from functools import lru_cache
from typing import Literal, get_args

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.caches import BaseCache
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter

from contentos.dev_cache import SQLiteCache
from contentos.settings import (
    PROJECT_ROOT,
    env_bool,
    env_float,
    env_int,
    env_str,
    resolve_project_path,
)
from contentos.telemetry import JsonlUsageLogger, usage_logging_enabled

# Loaded once, from the project root even when the process starts elsewhere.
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)


def _configure_tracing() -> None:
    """Do not attempt LangSmith uploads when no API key is configured.

    ``.env`` enables tracing by default, but without a key every run would print
    authentication errors from a background uploader. Turning tracing off keeps
    offline dev and tests clean; adding a key re-enables it.
    """
    if env_bool("LANGSMITH_TRACING", False) and not env_str("LANGSMITH_API_KEY"):
        os.environ["LANGSMITH_TRACING"] = "false"


_configure_tracing()

ModelRole = Literal["strong", "cheap", "judge", "fallback", "vision"]
MODEL_ROLES: tuple[ModelRole, ...] = get_args(ModelRole)
DEFAULT_PROVIDER = "omniroute"
SUPPORTED_PROVIDERS = ("omniroute", "openrouter")
DEFAULT_OMNIROUTE_BASE_URL = "http://localhost:20128/v1"

ROLE_ENV_VARS: dict[ModelRole, str] = {
    "strong": "MODEL_STRONG",
    "cheap": "MODEL_CHEAP",
    "judge": "MODEL_JUDGE",
    "fallback": "MODEL_FALLBACK",
    "vision": "MODEL_VISION",
}

# Roles whose output should be reproducible.  Creative writing roles keep the
# provider default unless the caller passes an explicit temperature.
DEFAULT_TEMPERATURES: dict[ModelRole, float] = {
    "cheap": 0.0,
    "judge": 0.0,
    "vision": 0.0,
}

DEFAULT_CACHE_PATH = "data/cache/llm.sqlite3"


class ConfigurationError(RuntimeError):
    """Raised when the model configuration cannot be used safely."""


def configured_models() -> dict[ModelRole, str | None]:
    """Return the configured model ID for every role (``None`` when unset)."""
    return {role: env_str(env_name) for role, env_name in ROLE_ENV_VARS.items()}


def model_provider() -> str:
    """Return the configured model gateway, rejecting unsupported values."""
    provider = (env_str("LLM_PROVIDER", DEFAULT_PROVIDER) or DEFAULT_PROVIDER).casefold()
    if provider not in SUPPORTED_PROVIDERS:
        raise ConfigurationError(
            f"LLM_PROVIDER must be one of {', '.join(SUPPORTED_PROVIDERS)}, got {provider!r}"
        )
    return provider


def provider_api_key_env(provider: str | None = None) -> str:
    """Return the credential variable for the selected gateway."""
    return "OPENROUTER_API_KEY" if (provider or model_provider()) == "openrouter" else "OMNIROUTE_API_KEY"


def provider_credentials_available() -> bool:
    """Whether the configured gateway has a non-empty API key."""
    return bool(env_str(provider_api_key_env()))


def model_id_for(role: ModelRole) -> str:
    """Return the model ID for ``role`` or raise a clear configuration error."""
    if role not in ROLE_ENV_VARS:
        msg = f"Unknown model role {role!r}. Choose one of: {', '.join(MODEL_ROLES)}"
        raise ValueError(msg)
    env_name = ROLE_ENV_VARS[role]
    model_id = env_str(env_name)
    if not model_id:
        msg = (
            f"{env_name} is not set. Copy .env.example to .env and run "
            "`python scripts/list_models.py` to choose an available OmniRoute model."
        )
        raise ConfigurationError(msg)
    return model_id


def validate_model_config(*, require_all: bool = False) -> dict[ModelRole, str | None]:
    """Validate the model configuration before any agent starts.

    Args:
        require_all: also require every one of the five roles to be set.

    Raises:
        ConfigurationError: if a required value is missing or if the judge model
            is the same as the strong model.
    """
    models = configured_models()

    if require_all:
        missing = [
            ROLE_ENV_VARS[role] for role, value in models.items() if not value
        ]
        if missing:
            msg = "Missing required model settings: " + ", ".join(missing)
            raise ConfigurationError(msg)

    strong = models["strong"]
    judge = models["judge"]
    if strong and judge and strong.casefold() == judge.casefold():
        msg = (
            "MODEL_JUDGE must differ from MODEL_STRONG. The evaluator shares the "
            "generator's model, so its scores would not be independent. "
            f"Both are set to {strong!r}."
        )
        raise ConfigurationError(msg)
    return models


@lru_cache(maxsize=1)
def get_rate_limiter() -> InMemoryRateLimiter:
    """Return one process-wide token-bucket rate limiter.

    The default is a conservative shared limit (0.3 requests/second, burst 1).
    Raise ``LLM_REQUESTS_PER_SECOND`` only when the gateway and upstream quotas
    permit it. A single limiter covers all models and agents in this process.
    """
    requests_per_second = env_float("LLM_REQUESTS_PER_SECOND", 0.3)
    if requests_per_second <= 0:
        msg = "LLM_REQUESTS_PER_SECOND must be greater than zero"
        raise ConfigurationError(msg)
    return InMemoryRateLimiter(
        requests_per_second=requests_per_second,
        check_every_n_seconds=0.1,
        max_bucket_size=1,
    )


@lru_cache(maxsize=4)
def _cache_for_path(path: str) -> SQLiteCache:
    return SQLiteCache(resolve_project_path(path))


def get_dev_cache() -> BaseCache | None:
    """Return the dev cache when enabled, otherwise ``None``.

    Caching is deliberately opt-in (``LLM_CACHE_ENABLED=false`` by default) so a
    production run does not silently reuse old creative output.
    """
    if not env_bool("LLM_CACHE_ENABLED", False):
        return None
    path = env_str("LLM_CACHE_PATH", DEFAULT_CACHE_PATH) or DEFAULT_CACHE_PATH
    return _cache_for_path(path)


def get_model(
    role: ModelRole,
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    reasoning: dict[str, object] | None = None,
) -> BaseChatModel:
    """Create the chat model for ``role``.

    Args:
        role: strong, cheap, judge, fallback or vision.
        temperature: override the default for this role.
        max_tokens: optional output cap.
        reasoning: optional provider reasoning settings, such as
            ``{"effort": "high"}``.  Only sent when a role opts in.

    Raises:
        ConfigurationError: when the role's model ID is missing, or when the
            judge/strong pair is invalid.
    """
    validate_model_config()
    model_id = model_id_for(role)

    kwargs: dict[str, object] = {
        "rate_limiter": get_rate_limiter(),
        "timeout": env_float("LLM_TIMEOUT_SECONDS", 60.0),
        "max_retries": env_int("LLM_MAX_RETRIES", 2),
        # B18: add agent-id and environment tags so LangSmith traces are filterable
        # by project and by deployment environment without encoding secrets.
        "tags": [
            f"contentos:{role}",
            f"env:{env_str('LANGSMITH_AGENT_ENVIRONMENT', 'local') or 'local'}",
            f"project:{env_str('LANGSMITH_AGENT_ID', 'content-os') or 'content-os'}",
        ],
        "metadata": {
            "contentos_role": role,
            "contentos_environment": env_str("LANGSMITH_AGENT_ENVIRONMENT", "local") or "local",
            "contentos_project": env_str("LANGSMITH_AGENT_ID", "content-os") or "content-os",
        },
    }

    selected_temperature = (
        DEFAULT_TEMPERATURES.get(role) if temperature is None else temperature
    )
    if selected_temperature is not None:
        kwargs["temperature"] = selected_temperature
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens

    cache = get_dev_cache()
    if cache is not None:
        kwargs["cache"] = cache

    if usage_logging_enabled():
        kwargs["callbacks"] = [
            JsonlUsageLogger(role=role, model_id=model_id)
        ]

    provider = model_provider()
    api_key_env = provider_api_key_env(provider)
    api_key = env_str(api_key_env)
    if not api_key:
        raise ConfigurationError(f"{api_key_env} is empty; configure the selected model gateway.")

    if provider == "omniroute":
        base_url = env_str("OMNIROUTE_BASE_URL", DEFAULT_OMNIROUTE_BASE_URL)
        if not base_url:
            raise ConfigurationError("OMNIROUTE_BASE_URL must not be empty.")
        if reasoning is not None:
            kwargs["extra_body"] = {"reasoning": reasoning}
        return init_chat_model(
            f"openai:{model_id}",
            base_url=base_url.rstrip("/"),
            api_key=api_key,
            **kwargs,
        )

    if reasoning is not None:
        kwargs["reasoning"] = reasoning
    return init_chat_model(f"openrouter:{model_id}", **kwargs)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m contentos.llm",
        description="Inspect the CONTENT OS model configuration without calling a model.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the configuration and print every role",
    )
    parser.add_argument(
        "--require-all",
        action="store_true",
        help="with --check, fail unless all five roles are configured",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point used by the app startup check."""
    args = _build_parser().parse_args(argv)
    try:
        models = validate_model_config(require_all=args.require_all)
    except ConfigurationError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        print("CONTENT OS model configuration")
        for role in MODEL_ROLES:
            value = models[role] or "<unset>"
            print(f"  {role:8} {ROLE_ENV_VARS[role]:15} {value}")
        print(f"  rate limit: {env_float('LLM_REQUESTS_PER_SECOND', 0.3)} req/s")
        print(f"  cache: {'on' if env_bool('LLM_CACHE_ENABLED', False) else 'off'}")
        print(f"  usage log: {'on' if usage_logging_enabled() else 'off'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
