"""Resolve the Research model, endpoint and API key together."""
from collections.abc import Mapping
from dataclasses import dataclass, field

from httpx import InvalidURL, URL


DEEPSEEK_FLASH_MODEL = "deepseek-flash"
DISABLED_MODEL_SETTINGS = frozenset({"none", "off", "disabled", "false"})
_DEEPSEEK_OFFICIAL_HOST = "api.deepseek.com"
_DEEPSEEK_PRO_NAMES = frozenset({"deepseek-v4-pro", "deepseek-pro"})
_DEEPSEEK_OFFICIAL_NAMES = _DEEPSEEK_PRO_NAMES | {
    DEEPSEEK_FLASH_MODEL,
    "deepseek-v4-flash",
    "deepseek-v4-flash-vision-exp",
    "deepseek-chat",
    "deepseek-reasoner",
}


@dataclass(frozen=True)
class ModelRoute:
    model_name: str
    use_deepseek: bool
    base_url: str | None
    explicit_endpoint: bool
    api_key: str | None = field(repr=False)


def environment_value(environ: Mapping[str, str], name: str) -> str | None:
    return environ.get(name, "").strip() or None


def is_deepseek_model(model_name: str) -> bool:
    return model_name.lower().startswith("deepseek-")


def resolve_model_route(model_name: str, environ: Mapping[str, str]) -> ModelRoute:
    use_deepseek = is_deepseek_model(model_name)
    explicit_base = environment_value(environ, "OPENAI_BASE_URL")
    api_key = environment_value(environ, "OPENAI_API_KEY")
    if use_deepseek:
        explicit_base = environment_value(environ, "DEEPSEEK_API_BASE") or explicit_base
        api_key = environment_value(environ, "DEEPSEEK_API_KEY") or api_key
        base_url = explicit_base or f"https://{_DEEPSEEK_OFFICIAL_HOST}/v1"
    else:
        # Preserve LangChain's legacy SDK alias when no DRA endpoint is set.
        base_url = explicit_base or environment_value(environ, "OPENAI_API_BASE")

    try:
        host = URL(base_url).host.rstrip(".") if base_url else None
    except InvalidURL:
        raise ValueError("research_model_endpoint_invalid") from None
    if host == _DEEPSEEK_OFFICIAL_HOST:
        if model_name.lower() not in _DEEPSEEK_OFFICIAL_NAMES:
            raise ValueError("official_deepseek_requires_flash")
        model_name = DEEPSEEK_FLASH_MODEL

    return ModelRoute(
        model_name=model_name,
        use_deepseek=use_deepseek,
        base_url=base_url,
        explicit_endpoint=explicit_base is not None,
        api_key=api_key,
    )


def resolve_fallback_route(
    primary: ModelRoute, environ: Mapping[str, str],
) -> ModelRoute | None:
    name = environment_value(environ, "LLM_FALLBACK_MODEL")
    if name is None or name.lower() in DISABLED_MODEL_SETTINGS | _DEEPSEEK_PRO_NAMES:
        return None
    route = resolve_model_route(name, environ)
    return None if route.model_name == primary.model_name else route
