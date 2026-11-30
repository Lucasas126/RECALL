"""Inventory of the model settings that apply to the whole installation.

Only variable NAMES appear here, never their values. The inventory describes what the code does today, with the
administrator's overrides (see platform_overrides) applied to the editable models.
"""

from __future__ import annotations

from typing import Any

from src.config.model_profiles import SUPPORTED_ROLES
from src.config.model_refs import is_subscription
from src.config.platform_overrides import EDITABLE
from src.config.models import ModelsConfig

# Billing codes: who pays for a call made with the model shown.
PLATFORM_SECRET = "platform_secret"      # an environment secret of the installation (settings.yaml names the variable)
USER_KEY = "user_key"                    # the requesting user's own provider key
USER_SUBSCRIPTION = "user_subscription"  # the requesting user's own Claude or ChatGPT login


def _platform_entry(setting: str, role: str, config: Any, model: str | None, *, settings_path: str) -> dict:
    """An auxiliary model chosen in settings.yaml; a model profile of the user may replace it for that user."""
    if model is None:  # associative query without a small model: the chat's own model runs it, on the user's own access
        return {
            "id": setting, "setting": settings_path, "model": None, "owner": "user", "profile_role": role,
            "personal_profiles_can_change": True, "billing": USER_KEY, "key_variable": None,
            "profile_billing": USER_KEY, "zdr": config.zdr,
        }
    subscription = is_subscription(model)
    changeable = role in SUPPORTED_ROLES
    return {
        "id": setting,
        "setting": settings_path,
        "model": model,
        "owner": "platform",
        "profile_role": role if changeable else None,
        "personal_profiles_can_change": changeable,
        "billing": USER_SUBSCRIPTION if subscription else PLATFORM_SECRET,
        "key_variable": None if subscription else config.api_key,
        "profile_billing": USER_KEY if changeable else None,
        "zdr": config.zdr,
    }


def build_inventory(
    *, speech_to_text: Any, chat_naming: Any, approval_review: Any, approval_explain: Any, associative: Any,
    orchestrator: Any, overrides: dict[str, str] | None = None,
) -> dict:
    """The platform model inventory, built from the loaded settings objects passed in."""
    defaults = ModelsConfig()
    overrides = overrides or {}

    def effective(setting: str, default: str | None) -> str | None:
        return overrides.get(setting) or default

    entries = [
        {
            "id": "speech_to_text",
            "setting": "models.stt (user.yaml, or the user's saved preference)",
            "model": defaults.stt,
            "owner": "user",
            "profile_role": None,
            "personal_profiles_can_change": False,
            "billing": USER_KEY,
            "key_variable": None,  # the variable is named in each user's own provider configuration
            "profile_billing": None,
            "zdr": speech_to_text.zdr,
            "note": "stt_default",
        },
        _platform_entry("chat_naming", "title", chat_naming, effective("chat_naming", chat_naming.model), settings_path="chat_naming.model"),
        _platform_entry("approval_review", "approval_review", approval_review, effective("approval_review", approval_review.model),
                        settings_path="approval_review.model"),
        _platform_entry("approval_explain", "approval_explain", approval_explain, effective("approval_explain", approval_explain.model),
                        settings_path="approval_explain.model"),
        _platform_entry("associative_query", "associative_query", associative, effective("associative_query", associative.query_model),
                        settings_path="associative_memory.query_model"),
        {
            **_platform_entry("orchestrator", "telegram_router", orchestrator, effective("orchestrator", orchestrator.model), settings_path="orchestrator.model"),
            "enabled": orchestrator.enabled,
            "note": "orchestrator_opt_in",
        },
        {
            "id": "embeddings",
            "setting": "models.embeddings (user.yaml)",
            "model": defaults.embeddings,
            "owner": "user",
            "profile_role": "embeddings",
            "personal_profiles_can_change": True,  # OpenRouter or Ollama only; each model keeps its own index
            "billing": USER_KEY,
            "key_variable": None,  # the embeddings provider of the user, else the user's chat provider
            "profile_billing": USER_KEY,
            "zdr": None,
        },
    ]
    defaults_by_id = {
        "chat_naming": chat_naming.model, "approval_review": approval_review.model,
        "approval_explain": approval_explain.model, "associative_query": associative.query_model,
        "orchestrator": orchestrator.model,
    }
    for entry in entries:
        editable = entry["id"] in EDITABLE
        entry["editable"] = editable
        entry["override"] = overrides.get(entry["id"]) if editable else None
        entry["default_model"] = defaults_by_id[entry["id"]] if editable else entry["model"]
    return {
        "models": entries,
        "speech_to_text": {"language": speech_to_text.language, "zdr": speech_to_text.zdr, "editable": False},
    }
