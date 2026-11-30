"""Validated, account-owned model profiles and their opt-in routing rules."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.config.model_refs import CAPABILITIES, model_name, prefix_of
from src.utils.files import atomic_write_text, exclusive_file_lock
from src.utils.i18n import InputError, UserMessageError

Role = Literal[
    "chat", "worker", "title", "approval_review", "approval_explain", "associative_query",
    "compaction", "dream", "dream_worker", "telegram_router", "embeddings", "transcription",
]
SUPPORTED_ROLES: tuple[Role, ...] = (
    "chat", "worker", "title", "approval_review", "approval_explain", "associative_query", "compaction",
    "dream", "dream_worker", "telegram_router", "embeddings", "transcription",
)
ProfileId = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")]


def _model_ref(value: str) -> str:
    if prefix_of(value) is None or not model_name(value) or any(c.isspace() or not c.isprintable() for c in value):
        raise ValueError("use a known provider and model name in provider:model form")
    return value


ModelRef = Annotated[str, Field(strict=True, max_length=256), AfterValidator(_model_ref)]


class ModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: ProfileId
    name: Annotated[str, Field(strict=True, min_length=1, max_length=100, pattern=r"\S")]
    models: dict[Role, ModelRef] = Field(default_factory=dict)
    agents: dict[ProfileId, ModelRef] = Field(default_factory=dict, max_length=1000)

    @model_validator(mode="after")
    def _embeddings_capable(self) -> ModelProfile:
        value = self.models.get("embeddings")
        if value is not None and "embeddings" not in CAPABILITIES[prefix_of(value)]:
            raise ValueError("embeddings need a provider that serves them: use OpenRouter or Ollama")
        return self

    @model_validator(mode="after")
    def _transcription_capable(self) -> ModelProfile:
        value = self.models.get("transcription")
        if value is not None and "stt" not in CAPABILITIES[prefix_of(value)]:
            raise ValueError("transcription needs a provider that serves speech to text: use OpenRouter")
        return self


class ActiveModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: ProfileId | None


class ModelProfiles(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: ProfileId | None = None
    profiles: list[ModelProfile] = Field(default_factory=list, max_length=64)
    follow: list[Role] = Field(default_factory=list, max_length=len(get_args(Role)))
    follow_agents: list[ProfileId] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def _check_references(self) -> ModelProfiles:
        ids = {profile.id for profile in self.profiles}
        if len(ids) != len(self.profiles):
            raise ValueError("profile IDs must be unique")
        if self.active is not None and self.active not in ids:
            raise ValueError("active must reference an existing profile")
        if len(set(self.follow)) != len(self.follow) or len(set(self.follow_agents)) != len(self.follow_agents):
            raise ValueError("follow and follow_agents must not contain duplicates")
        return self

    def _selected(self) -> ModelProfile | None:
        return next((profile for profile in self.profiles if profile.id == self.active), None)

    def model_for(self, role: Role) -> str | None:
        if role in SUPPORTED_ROLES and role in self.follow and (profile := self._selected()) is not None:
            return profile.models.get(role)
        return None

    def chat_for(self, agent_id: str, agent_default: str | None) -> str | None:
        profile = self._selected()
        if profile is not None and agent_id in self.follow_agents and (model := profile.agents.get(agent_id)):
            return model
        return self.model_for("chat") if not agent_default else None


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
            return ModelProfiles.model_validate_json(self._path(user_id).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValidationError) as exc:
            raise ModelProfilesError("Could not read model profiles; check the user's model-profiles.json.") from exc

    def save(self, user_id: str, config: ModelProfiles) -> ModelProfiles:
        return self._update(user_id, config=config)

    def activate(self, user_id: str, active: str | None, initial: ModelProfiles | None) -> ModelProfiles:
        return self._update(user_id, active=active, initial=initial)

    def _update(
        self, user_id: str, *, config: ModelProfiles | None = None, active: str | None = None,
        initial: ModelProfiles | None = None,
    ) -> ModelProfiles:
        try:
            with exclusive_file_lock(self._path(user_id, "model-profiles.lock")):
                if config is None:
                    current = self.get(user_id) or initial or ModelProfiles()
                    if active is not None and not any(profile.id == active for profile in current.profiles):
                        raise InputError("No model profile with ID {profile_id} exists.", profile_id=active)
                    config = current.model_copy(update={"active": active})
                atomic_write_text(self._path(user_id), config.model_dump_json(indent=2) + "\n")
        except OSError as exc:
            raise ModelProfilesError("Could not save model profiles; check configuration directory permissions.") from exc
        return config
