from __future__ import annotations

import time
from decimal import Decimal, InvalidOperation
from typing import Iterable

import httpx
from pydantic import BaseModel, Field
from src.utils.i18n import UserMessageError


class CatalogUnavailable(UserMessageError, RuntimeError):
    """OpenRouter's model catalog or ZDR policy could not be retrieved or validated."""


class ModelPricing(BaseModel):
    """Minimum known input/output prices in USD per million tokens."""

    prompt: str | None = None
    completion: str | None = None
    cache_read: str | None = None
    cache_write: str | None = None


class OpenRouterModel(BaseModel):
    """A public chat model with its active ZDR routes and indicative prices."""

    id: str
    name: str
    description: str
    zdr_providers: list[str]
    pricing: ModelPricing = Field(default_factory=ModelPricing)
    input_modalities: list[str] = Field(default_factory=list)
    parameter_routes: list[list[str]] = Field(default_factory=list)
    context_length: int | None = None
    output_modalities: list[str] = Field(default_factory=list)


class OpenRouterTranscriptionModel(BaseModel):
    """An OpenRouter model that can return speech transcriptions."""

    id: str
    name: str
    pricing_prompt: str | None = None
    zdr_providers: list[str] = Field(default_factory=list)


class _Architecture(BaseModel):
    output_modalities: list[str]
    input_modalities: list[str] = Field(default_factory=list)


class _TokenPricing(BaseModel):
    prompt: Decimal | None = Field(default=None, allow_inf_nan=False)
    completion: Decimal | None = Field(default=None, allow_inf_nan=False)
    input_cache_read: Decimal | None = Field(default=None, allow_inf_nan=False)
    input_cache_write: Decimal | None = Field(default=None, allow_inf_nan=False)


class _Model(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str
    architecture: _Architecture
    pricing: _TokenPricing | None = None
    supported_parameters: list[str] = Field(default_factory=list)
    context_length: int | None = None


class _ModelsResponse(BaseModel):
    data: list[_Model]


class _Endpoint(BaseModel):
    model_id: str = Field(min_length=1)
    provider_name: str = Field(min_length=1)
    status: int = Field(strict=True)
    pricing: _TokenPricing | None = None
    supported_parameters: list[str] = Field(default_factory=list)


class _EndpointsResponse(BaseModel):
    data: list[_Endpoint]


def _price_per_million(prices: Iterable[Decimal | None]) -> str | None:
    known = [price for price in prices if price is not None and price >= 0]
    return format((min(known) * 1_000_000).normalize(), "f") if known else None


def _catalog_price(prices: Iterable[Decimal | None]) -> str | None:
    """The lowest known catalog number as is (no unit conversion), for models whose billing unit is not stated."""
    known = [price for price in prices if price is not None and price >= 0]
    return format(min(known).normalize(), "f") if known else None


def list_openrouter_models(query: str = "", *, zdr: bool = False) -> list[OpenRouterModel]:
    """Search public chat models, requiring active ZDR routes only when `zdr` is set."""
    try:
        with httpx.Client(timeout=30) as client:
            models_response = client.get("https://openrouter.ai/api/v1/models")
            models_response.raise_for_status()
            models = _ModelsResponse.model_validate(models_response.json()).data
            endpoints_response = client.get("https://openrouter.ai/api/v1/endpoints/zdr")
            endpoints_response.raise_for_status()
            endpoints = _EndpointsResponse.model_validate(endpoints_response.json()).data
    except httpx.HTTPStatusError as exc:
        raise CatalogUnavailable(
            "OpenRouter catalog request failed (HTTP {status}); retry later.", status=exc.response.status_code,
        ) from exc
    except httpx.RequestError as exc:
        raise CatalogUnavailable("Could not reach the OpenRouter catalog; check connectivity and retry.") from exc
    except ValueError as exc:
        raise CatalogUnavailable("OpenRouter returned an invalid catalog or ZDR policy; retry later.") from exc

    routes: dict[str, list[_Endpoint]] = {}
    for endpoint in endpoints:
        if endpoint.status == 0:
            routes.setdefault(endpoint.model_id, []).append(endpoint)

    needle = query.strip().casefold()
    result = []
    for model in models:
        if (
            (zdr and model.id not in routes)
            or "text" not in model.architecture.output_modalities
            or (needle and needle not in model.id.casefold() and needle not in model.name.casefold())
        ):
            continue
        model_routes = routes.get(model.id, [])
        prices = [endpoint.pricing for endpoint in model_routes] if zdr else [model.pricing]
        result.append(OpenRouterModel(
            id=model.id,
            name=model.name,
            description=model.description,
            zdr_providers=sorted({endpoint.provider_name for endpoint in model_routes}),
            input_modalities=model.architecture.input_modalities,
            parameter_routes=(
                [endpoint.supported_parameters for endpoint in model_routes]
                if zdr else [model.supported_parameters]
            ),
            context_length=model.context_length,
            output_modalities=model.architecture.output_modalities,
            pricing=ModelPricing(
                prompt=_price_per_million(
                    price.prompt if price is not None else None for price in prices
                ),
                completion=_price_per_million(
                    price.completion if price is not None else None for price in prices
                ),
                cache_read=_price_per_million(
                    price.input_cache_read if price is not None else None for price in prices
                ),
                cache_write=_price_per_million(
                    price.input_cache_write if price is not None else None for price in prices
                ),
            ),
        ))
    return sorted(result, key=lambda model: (model.name.casefold(), model.id))


def list_openrouter_transcription_models(
    query: str = "", *, zdr: bool = False,
) -> list[OpenRouterTranscriptionModel]:
    """List OpenRouter speech-to-text models, requiring active ZDR routes only when `zdr` is set."""
    try:
        with httpx.Client(timeout=30) as client:
            response = client.get(
                "https://openrouter.ai/api/v1/models",
                params={"output_modalities": "transcription"},
            )
            response.raise_for_status()
            models = _ModelsResponse.model_validate(response.json()).data
            endpoints_response = client.get("https://openrouter.ai/api/v1/endpoints/zdr")
            endpoints_response.raise_for_status()
            endpoints = _EndpointsResponse.model_validate(endpoints_response.json()).data
    except httpx.HTTPStatusError as exc:
        raise CatalogUnavailable(
            "OpenRouter transcription catalog request failed (HTTP {status}); retry later.",
            status=exc.response.status_code,
        ) from exc
    except httpx.RequestError as exc:
        raise CatalogUnavailable("Could not reach the OpenRouter transcription catalog; retry later.") from exc
    except ValueError as exc:
        raise CatalogUnavailable("OpenRouter returned an invalid transcription catalog; retry later.") from exc

    routes: dict[str, list[_Endpoint]] = {}
    for endpoint in endpoints:
        if endpoint.status == 0:
            routes.setdefault(endpoint.model_id, []).append(endpoint)
    needle = query.strip().casefold()
    result = []
    for model in models:
        model_routes = routes.get(model.id, [])
        if (
            (zdr and not model_routes)
            or (needle and needle not in model.id.casefold() and needle not in model.name.casefold())
        ):
            continue
        prices = [endpoint.pricing for endpoint in model_routes] if zdr else [model.pricing]
        result.append(OpenRouterTranscriptionModel(
            id=model.id,
            name=model.name,
            pricing_prompt=_catalog_price(
                price.prompt if price is not None else None for price in prices
            ),
            zdr_providers=sorted({endpoint.provider_name for endpoint in model_routes}),
        ))
    return sorted(result, key=lambda model: (_price_key(model.pricing_prompt), model.name.casefold(), model.id))


class OpenRouterDecisionModel(BaseModel):
    """An OpenRouter decision model (Decisions API): it answers a typed question instead of writing text."""

    id: str
    name: str
    description: str
    pricing: ModelPricing = Field(default_factory=ModelPricing)
    input_modalities: list[str] = Field(default_factory=list)
    context_length: int | None = None
    kind: str = "decision"


_DECISION_TTL_SECONDS = 600
_decision_ids: tuple[float, frozenset[str]] | None = None


def list_openrouter_decision_models(query: str = "") -> list[OpenRouterDecisionModel]:
    """Decision models of OpenRouter, listed apart because the chat catalog never includes them."""
    try:
        with httpx.Client(timeout=30) as client:
            response = client.get(
                "https://openrouter.ai/api/v1/models", params={"output_modalities": "decisions"},
            )
            response.raise_for_status()
            models = _ModelsResponse.model_validate(response.json()).data
    except httpx.HTTPStatusError as exc:
        raise CatalogUnavailable(
            "OpenRouter catalog request failed (HTTP {status}); retry later.", status=exc.response.status_code,
        ) from exc
    except httpx.RequestError as exc:
        raise CatalogUnavailable("Could not reach the OpenRouter catalog; check connectivity and retry.") from exc
    except ValueError as exc:
        raise CatalogUnavailable("OpenRouter returned an invalid catalog or ZDR policy; retry later.") from exc
    needle = query.strip().casefold()
    result = [
        OpenRouterDecisionModel(
            id=model.id, name=model.name, description=model.description,
            input_modalities=model.architecture.input_modalities, context_length=model.context_length,
            pricing=ModelPricing(
                prompt=_price_per_million([model.pricing.prompt if model.pricing else None]),
                completion=None,
                cache_read=_price_per_million([model.pricing.input_cache_read if model.pricing else None]),
            ),
        )
        for model in models
        if not needle or needle in model.id.casefold() or needle in model.name.casefold()
    ]
    return sorted(result, key=lambda model: (model.name.casefold(), model.id))


def is_openrouter_decision_model(model_id: str) -> bool:
    """Whether `model_id` is a decision model; the list is cached for a few minutes and a failure means no."""
    global _decision_ids
    now = time.monotonic()
    if _decision_ids is None or now - _decision_ids[0] > _DECISION_TTL_SECONDS:
        try:
            _decision_ids = (now, frozenset(model.id for model in list_openrouter_decision_models()))
        except CatalogUnavailable:
            return False
    return model_id in _decision_ids[1]


def _price_key(value: str | None) -> tuple[int, Decimal]:
    if value is None:
        return (1, Decimal("Infinity"))
    try:
        return (0, Decimal(value))
    except (InvalidOperation, ValueError):
        return (1, Decimal("Infinity"))
