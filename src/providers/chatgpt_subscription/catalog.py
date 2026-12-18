"""Model catalog of the ChatGPT Codex backend: live `/models` with a TTL cache and a small static fallback."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from time import monotonic
from typing import Callable

import httpx

from src.config.model_refs import CHATGPT_SUBSCRIPTION, CHATGPT_SUBSCRIPTION_PREFIX, chatgpt_model
from src.providers.chatgpt_subscription.headers import BASE_URL, request_headers
from src.utils.logger import get_logger

logger = get_logger("provider-chatgpt-subscription")

CATALOG_TTL_SECONDS = 600.0
# the backend gates the catalog by client version: the newest sentinel first, the ungated one as fallback
_CLIENT_VERSIONS = ("99.0.0", "0.0.0")
FALLBACK_CONTEXT_WINDOW = 272_000


@dataclass(frozen=True)
class ChatGPTModel:
    slug: str
    name: str
    context_window: int | None = None
    image_input: bool = True


# shown when the live catalog cannot be read; the backend decides what the plan may really use. Slugs and context
# windows come from the Codex CLI's own model list (the ChatGPT-account route rejects the older gpt-5.x names).
FALLBACK_MODELS = (
    ChatGPTModel("gpt-6.2-sol", "GPT-6.2-Sol", 500_000),
    ChatGPTModel("gpt-6.1-sol", "GPT-6.1-Sol", 500_000),
    ChatGPTModel("gpt-6.2-astra", "GPT-6.2-Astra", FALLBACK_CONTEXT_WINDOW),
)


def parse_models(entries: object) -> list[ChatGPTModel]:
    """Visible models of a `/models` payload's `models` list, ordered by (priority, slug) and deduplicated."""
    ranked: list[tuple[int, str, ChatGPTModel]] = []
    for item in entries if isinstance(entries, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("slug"), str) or not item["slug"].strip():
            continue
        if str(item.get("visibility") or "").strip().lower() in {"hide", "hidden"}:
            continue
        slug = item["slug"].strip()
        window = item.get("context_window")
        priority = item.get("priority")
        modalities = item.get("input_modalities")
        ranked.append((
            int(priority) if isinstance(priority, (int, float)) else 10_000, slug,
            ChatGPTModel(
                slug, str(item.get("display_name") or slug),
                window if isinstance(window, int) and window > 0 else None,
                "image" in modalities if isinstance(modalities, list) else True,
            ),
        ))
    seen: set[str] = set()
    models = []
    for _, slug, model in sorted(ranked, key=lambda row: row[:2]):
        if slug not in seen:
            seen.add(slug)
            models.append(model)
    return models


def fetch_models(credentials, base_url: str = BASE_URL, *, timeout: float = 10.0) -> list[ChatGPTModel]:
    """The account's live models; [] when the backend answers none. Raises httpx errors on transport failures.

    Without the account header the backend answers an empty list with HTTP 200, which reads as "no models".
    """
    headers = request_headers(credentials)
    for version in _CLIENT_VERSIONS:
        response = httpx.get(f"{base_url.rstrip('/')}/models", params={"client_version": version},
                             headers=headers, timeout=timeout)
        if response.status_code != 200:
            continue
        models = parse_models((response.json() or {}).get("models"))
        if models:
            return models
    return []


class ModelCatalog:
    """Live models per account, cached for `ttl` seconds; falls back to `FALLBACK_MODELS` when the fetch fails."""

    def __init__(
        self, ttl: float = CATALOG_TTL_SECONDS, clock: Callable[[], float] = monotonic,
        fetch: Callable[..., list[ChatGPTModel]] = fetch_models,
    ) -> None:
        self._ttl = ttl
        self._clock = clock
        self._fetch = fetch
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str], tuple[float, list[ChatGPTModel]]] = {}

    def models(self, credentials, base_url: str = BASE_URL) -> list[ChatGPTModel]:
        key = (base_url, getattr(credentials, "account_id", "") or "")
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None and self._clock() - hit[0] < self._ttl:
                return hit[1]
        try:
            found = self._fetch(credentials, base_url) or list(FALLBACK_MODELS)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("ChatGPT model catalog unavailable (%s); using the built-in list", type(exc).__name__)
            found = list(FALLBACK_MODELS)
        with self._lock:
            self._cache[key] = (self._clock(), found)
        return found

    def cached(self, credentials, base_url: str = BASE_URL) -> list[ChatGPTModel] | None:
        """The cached models of the account (even if stale), without any network access."""
        with self._lock:
            hit = self._cache.get((base_url, getattr(credentials, "account_id", "") or ""))
        return hit[1] if hit else None

    def forget(self) -> None:
        with self._lock:
            self._cache.clear()


DEFAULT_CATALOG = ModelCatalog()


def catalog_entries(
    query: str = "", credentials=None, base_url: str = BASE_URL, catalog: ModelCatalog | None = None,
) -> list[dict]:
    """Picker rows (shaped like OpenRouter catalog rows) for the account's models; the fallback list without credentials."""
    models = (catalog or DEFAULT_CATALOG).models(credentials, base_url) if credentials is not None else list(FALLBACK_MODELS)
    needle = chatgpt_model(query).strip().lower()
    rows = []
    for model in models:
        if needle and needle not in model.slug.lower() and needle not in model.name.lower():
            continue
        rows.append({
            "id": CHATGPT_SUBSCRIPTION_PREFIX + model.slug,
            "name": f"{model.name} (ChatGPT subscription, experimental)",
            "description": "Runs through your own ChatGPT Plus/Pro sign-in. Experimental.",
            "zdr_providers": [],
            "pricing": {"prompt": None, "completion": None},
            "input_modalities": ["text", "image"] if model.image_input else ["text"],
            "parameter_routes": [["tools", "reasoning", "reasoning_effort"]],
            "provider": CHATGPT_SUBSCRIPTION,
            "experimental": True,
        })
    return rows
