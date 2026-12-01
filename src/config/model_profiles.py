"""Validated, account-owned model profiles and their opt-in routing rules."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.config.model_refs import CAPABILITIES, model_name, prefix_of
from src.utils.files import atomic_write_text, exclusive_file_lock
from src.utils.i18n import InputError, UserMessageError

Role = Literal[
    "chat", "worker_low", "worker_medium", "worker_high", "title", "approval_review", "approval_explain",
    "associative_query", "compaction", "dream", "dream_worker", "telegram_router", "embeddings", "transcription",
]
SUPPORTED_ROLES: tuple[Role, ...] = (
    "chat", "worker_low", "worker_medium", "worker_high", "title", "approval_review", "approval_explain",
    "associative_query", "compaction", "dream", "dream_worker", "telegram_router", "embeddings", "transcription",
)
DEFAULT_PROFILE_ID = "default"
ProfileId = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")]


def _model_ref(value: str) -> str:
    if prefix_of(value) is None or not model_name(value) or any(c.isspace() or not c.isprintable() for c in value):
        raise ValueError("use a known provider and model name in provider:model form")
    return value


ModelRef = Annotated[str, Field(strict=True, max_length=256), AfterValidator(_model_ref)]


def _check_capabilities(models: dict[str, str]) -> None:
    if (value := models.get("embeddings")) is not None and "embeddings" not in CAPABILITIES[prefix_of(value)]:
        raise ValueError("embeddings need a provider that serves them: use OpenRouter or Ollama")
    if (value := models.get("transcription")) is not None and "stt" not in CAPABILITIES[prefix_of(value)]:
        raise ValueError("transcription needs a provider that serves speech to text: use OpenRouter")


class ModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: ProfileId
    name: Annotated[str, Field(strict=True, min_length=1, max_length=100, pattern=r"\S")]
    models: dict[Role, ModelRef] = Field(default_factory=dict)
    agents: dict[ProfileId, ModelRef] = Field(default_factory=dict, max_length=1000)

    @model_validator(mode="after")
    def _capable(self) -> ModelProfile:
        _check_capabilities(self.models)
        return self


class ActiveModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: ProfileId


def default_profile(models: dict[Role, str] | None = None) -> ModelProfile:
    return ModelProfile(id=DEFAULT_PROFILE_ID, name="Default", models=models or {})


class ModelProfiles(BaseModel):
    """A user's profiles: exactly one is always active. Without a stored file this is the neutral default."""

    model_config = ConfigDict(extra="forbid")

    active: ProfileId = DEFAULT_PROFILE_ID
    profiles: list[ModelProfile] = Field(default_factory=lambda: [default_profile()], min_length=1, max_length=64)
    follow: list[Role] = Field(default_factory=list, max_length=len(get_args(Role)))
    follow_agents: list[ProfileId] = Field(default_factory=list, max_length=1000)
    fixed: dict[Role, ModelRef] = Field(default_factory=dict)
    fixed_agents: dict[ProfileId, ModelRef] = Field(default_factory=dict, max_length=1000)

    @model_validator(mode="after")
    def _check_references(self) -> ModelProfiles:
        ids = {profile.id for profile in self.profiles}
        if len(ids) != len(self.profiles):
            raise ValueError("profile IDs must be unique")
        if self.active not in ids:
            raise ValueError("active must reference an existing profile; activate another profile before deleting the active one")
        if len(set(self.follow)) != len(self.follow) or len(set(self.follow_agents)) != len(self.follow_agents):
            raise ValueError("follow and follow_agents must not contain duplicates")
        _check_capabilities(self.fixed)
        return self

    @property
    def affects_runtime(self) -> bool:
        """Whether any role or agent is bound to a profile or a fixed model."""
        return bool(self.follow or self.follow_agents or self.fixed or self.fixed_agents)

    def _selected(self) -> ModelProfile | None:
        return next((profile for profile in self.profiles if profile.id == self.active), None)

    def model_for(self, role: Role) -> str | None:
        """Followed profile value, else the fixed model, else None (the caller's own fallback)."""
        if role not in SUPPORTED_ROLES:
            return None
        if role in self.follow and (profile := self._selected()) is not None and (model := profile.models.get(role)):
            return model
        return self.fixed.get(role)

    def chat_for(self, agent_id: str, agent_default: str | None) -> str | None:
        profile = self._selected()
        if profile is not None and agent_id in self.follow_agents and (model := profile.agents.get(agent_id)):
            return model
        if model := self.fixed_agents.get(agent_id):
            return model
        return self.model_for("chat") if not agent_default else None


def _rename_worker(data: object) -> object:
    """The role `worker` of older files is `worker_medium` (in `follow`, `fixed` and each profile's `models`)."""
    if not isinstance(data, dict):
        return data
    roles = lambda value: [("worker_medium" if r == "worker" else r) for r in value] if isinstance(value, list) else value
    keys = lambda value: {("worker_medium" if k == "worker" else k): v for k, v in value.items()} if isinstance(value, dict) else value
    profiles = [p | {"models": keys(p.get("models"))} if isinstance(p, dict) else p for p in data.get("profiles") or []]
    data = data | {"follow": roles(data.get("follow", [])), "fixed": keys(data.get("fixed", {}))}
    return data | {"profiles": profiles} if "profiles" in data and data["profiles"] is not None else data


class ModelProfilesError(UserMessageError, RuntimeError):
    """Model profiles could not be read or saved."""


class ModelProfilesStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, user_id: str, name: str = "model-profiles.json") -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user_id):
            raise ValueError("invalid user id for model profiles")
        folder = self.root / user_id
        path = folder / name
        if folder.is_symlink() or path.is_symlink():
            raise ModelProfilesError("Model profiles and their configuration directory must not be symbolic links.")
        return path

    def get(self, user_id: str) -> ModelProfiles | None:
        """Read the saved configuration, or None if no configuration was saved yet."""
        try:
            data = json.loads(self._path(user_id).read_text(encoding="utf-8"))
            return ModelProfiles.model_validate(self._migrate(data))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValueError, ValidationError) as exc:
            raise ModelProfilesError("Could not read model profiles; check the user's model-profiles.json.") from exc

    @staticmethod
    def _migrate(data: object) -> object:
        """A file saved while no profile was active gets one, binding nothing so the models in use stay the same."""
        if isinstance(data, dict) and data.get("active") is None:
            profiles = data.get("profiles") or [default_profile().model_dump()]
            data = data | {"profiles": profiles, "active": profiles[0].get("id") if isinstance(profiles[0], dict) else None,
                           "follow": [], "follow_agents": []}
        return _rename_worker(data)

    def save(self, user_id: str, config: ModelProfiles) -> ModelProfiles:
        return self._update(user_id, config=config)

    def activate(self, user_id: str, active: str, initial: ModelProfiles | None) -> ModelProfiles:
        return self._update(user_id, active=active, initial=initial)

    def _update(
        self, user_id: str, *, config: ModelProfiles | None = None, active: str | None = None,
        initial: ModelProfiles | None = None,
    ) -> ModelProfiles:
        try:
            with exclusive_file_lock(self._path(user_id, "model-profiles.lock")):
                if config is None:
                    current = self.get(user_id) or initial or ModelProfiles()
                    if not any(profile.id == active for profile in current.profiles):
                        raise InputError("No model profile with ID {profile_id} exists.", profile_id=active)
                    config = current.model_copy(update={"active": active})
                atomic_write_text(self._path(user_id), config.model_dump_json(indent=2) + "\n")
        except OSError as exc:
            raise ModelProfilesError("Could not save model profiles; check configuration directory permissions.") from exc
        return config
