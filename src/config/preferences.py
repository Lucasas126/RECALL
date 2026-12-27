from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from src.config.models import APPROVAL_REVIEW_PROMPT_MAX, STT_PROMPT_MAX, ApprovalMode, CompactionConfig
from src.utils.files import atomic_write_text, exclusive_file_lock
from src.utils.i18n import UserMessageError


# bounds of the numeric preferences (minimum, maximum; None = no maximum); the interface reads them from the preferences `defaults` object
ASSOCIATIVE_MAX_MATCHES_BOUNDS = (1, None)
ASSOCIATIVE_PALACE_SLOTS_BOUNDS = (0, None)
DISPOSABLE_RETENTION_DAYS_BOUNDS = (1, None)
# trigger of automatic compaction in percent of the context window, for agents that keep the default compaction: above the
# default `keep_recent` (a trigger must be larger) and no later than the 90 % safety cutoff of the context guard
COMPACTION_TRIGGER_PERCENT_BOUNDS = (CompactionConfig.model_fields["keep_recent"].default + 1, 90)
# minutes an approval card waits before it is denied; 0 means it never expires
APPROVAL_TIMEOUT_MINUTES_BOUNDS = (0, None)


# a long pasted text becomes a file attachment once it passes either threshold (web composer); 0 turns that threshold off
PASTE_AS_FILE_CHARS_BOUNDS = (0, None)
PASTE_AS_FILE_LINES_BOUNDS = (0, None)
DEFAULT_PASTE_AS_FILE_CHARS = 5000
DEFAULT_PASTE_AS_FILE_LINES = 50


# colour thresholds of the OpenRouter credit bar: per mode, the (red below, orange below) defaults and the upper bound
OPENROUTER_LEVEL_DEFAULTS = {"dollars": (5.0, 20.0), "percent": (10.0, 30.0)}
OPENROUTER_LEVEL_MAX = {"dollars": 100000.0, "percent": 100.0}


class OpenRouterLevels(BaseModel):
    """When the OpenRouter credit bar turns orange and red: by remaining percent or by remaining dollars.

    A threshold left out (None) follows the default of the chosen mode.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Literal["percent", "dollars"] = "dollars"
    red_below: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)] | None = None
    orange_below: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def _thresholds_fit_the_mode(self) -> "OpenRouterLevels":
        red, orange = self.resolved()
        if orange > OPENROUTER_LEVEL_MAX[self.mode]:
            raise ValueError(f"the thresholds of the {self.mode} mode go up to {OPENROUTER_LEVEL_MAX[self.mode]:g}")
        if red > orange:
            raise ValueError("the red threshold cannot be above the orange one")
        return self

    def resolved(self) -> tuple[float, float]:
        """(red below, orange below) with the mode's defaults filled in."""
        red, orange = OPENROUTER_LEVEL_DEFAULTS[self.mode]
        return (red if self.red_below is None else self.red_below, orange if self.orange_below is None else self.orange_below)


class PreferencesError(UserMessageError, RuntimeError):
    """User preferences could not be read, validated or saved."""


class UserPreferences(BaseModel):
    """User-wide display, notification language and agent preferences (`agent_id` is the last used agent)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    show_thinking: bool = Field(default=True, strict=True)
    # whether the agent's picture is shown large at the start of its replies in the web chat
    show_agent_avatar: bool = Field(default=True, strict=True)
    # whether a finished reply folds its reasoning and tool steps into one line (web chat, live replies)
    auto_fold_steps: bool = Field(default=True, strict=True)
    # a text pasted in the web composer longer than this many characters (or lines) is attached as a text file instead;
    # None means the default (5000 characters, 50 lines), 0 turns that threshold off
    paste_as_file_chars: Annotated[int, Field(strict=True, ge=PASTE_AS_FILE_CHARS_BOUNDS[0], le=PASTE_AS_FILE_CHARS_BOUNDS[1])] | None = None
    paste_as_file_lines: Annotated[int, Field(strict=True, ge=PASTE_AS_FILE_LINES_BOUNDS[0], le=PASTE_AS_FILE_LINES_BOUNDS[1])] | None = None
    # web voice notes are sent to speech-to-text as soon as the recording stops, before the message is sent (spends
    # provider quota and sends the audio even if the message is never sent, hence off by default)
    early_voice_transcription: bool = Field(default=False, strict=True)
    language: Literal["en", "es"] = "en"
    agent_id: Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None
    default_llm_model: Annotated[str, Field(strict=True, min_length=1, max_length=256)] | None = None
    default_stt_model: Annotated[str, Field(strict=True, min_length=1, max_length=256)] | None = None
    # spoken language for voice transcription ("es", "es-ES"); None follows user.yaml `models.stt_language`, then settings.yaml
    stt_language: Annotated[str, Field(strict=True, pattern=r"^[a-z]{2}(?:-[A-Z]{2})?$")] | None = None
    # vocabulary or context sent as `prompt` with every transcription; None (or blank) follows user.yaml `models.stt_prompt`
    stt_prompt: Annotated[str, Field(strict=True, max_length=STT_PROMPT_MAX)] | None = None
    # most associative-memory fragments injected per turn; None follows settings.yaml `associative_memory.top_n`
    associative_max_matches: Annotated[int, Field(strict=True, ge=ASSOCIATIVE_MAX_MATCHES_BOUNDS[0], le=ASSOCIATIVE_MAX_MATCHES_BOUNDS[1])] | None = None
    # of those, how many are reserved for the agent's mind palace; None follows settings.yaml `associative_memory.palace_slots`
    associative_palace_slots: Annotated[int, Field(strict=True, ge=ASSOCIATIVE_PALACE_SLOTS_BOUNDS[0], le=ASSOCIATIVE_PALACE_SLOTS_BOUNDS[1])] | None = None
    # percent of the context window at which automatic compaction starts, for agents that keep the default compaction
    # settings; None follows the default (50). Agents with their own trigger, units or keep_recent are not affected
    compaction_trigger_percent: Annotated[int, Field(strict=True, ge=COMPACTION_TRIGGER_PERCENT_BOUNDS[0], le=COMPACTION_TRIGGER_PERCENT_BOUNDS[1])] | None = None
    # days of inactivity after which a disposable chat is deleted; None means the default (30)
    disposable_retention_days: Annotated[int, Field(strict=True, ge=DISPOSABLE_RETENTION_DAYS_BOUNDS[0], le=DISPOSABLE_RETENTION_DAYS_BOUNDS[1])] | None = None
    # Telegram orchestrator for this user; None follows settings.yaml `orchestrator.enabled`
    orchestrator: bool | None = Field(default=None, strict=True)
    # agent for new chats nobody picked an agent for (and the Telegram router's fallback); None means the first agent
    default_agent_id: Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None
    # agent used when the orchestrator is unsure (greetings, general talk); None means the default agent
    core_agent_id: Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None
    # how the user's own profile picture is shown: cropped into a circle, or as it is (for transparent PNGs)
    avatar_style: Literal["circle", "free"] = "circle"
    # approval mode of new chats; None follows user.yaml `approval_mode` (factory: normal)
    approval_mode: ApprovalMode | None = None
    # minutes an approval card waits for an answer before it is denied; 0 = never expires; None follows settings.yaml
    # `terminal.approval_timeout_seconds`
    approval_timeout_minutes: Annotated[int, Field(strict=True, ge=APPROVAL_TIMEOUT_MINUTES_BOUNDS[0], le=APPROVAL_TIMEOUT_MINUTES_BOUNDS[1])] | None = None
    # the user's own instructions for the smart-mode reviewer; None (or blank) follows user.yaml, then the built-in guidance
    approval_review_prompt: Annotated[str, Field(strict=True, max_length=APPROVAL_REVIEW_PROMPT_MAX)] | None = None
    # appearance, synced across the user's devices (each browser keeps a local copy to paint before the first load);
    # None means no choice yet: the theme follows the system and the accent is the default one
    theme: Literal["light", "dark"] | None = None
    accent: Literal["pink", "blue", "orange", "green", "violet", "cyan", "custom"] | None = None
    accent_color: Annotated[str, Field(strict=True, pattern=r"^#[0-9a-fA-F]{6}$")] | None = None
    # custom background colour (#rrggbb) for each theme: the dark theme and the light theme have one optional slot each, and the
    # active theme applies its own; None means that theme's own background
    background_dark: Annotated[str, Field(strict=True, pattern=r"^#[0-9a-fA-F]{6}$")] | None = None
    background_light: Annotated[str, Field(strict=True, pattern=r"^#[0-9a-fA-F]{6}$")] | None = None
    # how the web UI writes dates and times (chat list, message times); None follows the default (day/month/year, 24 h)
    date_order: Literal["dmy", "mdy", "ymd"] | None = None
    time_format: Literal["24h", "12h"] | None = None
    # colour thresholds of the OpenRouter credit bar in the usage meter; None follows the defaults (dollars: red below 5, orange below 20)
    openrouter_levels: OpenRouterLevels | None = None
    # providers whose usage the web usage meter always shows (otherwise only while the chat model uses them)
    usage_show_openrouter: bool = Field(default=False, strict=True)
    usage_show_claude: bool = Field(default=False, strict=True)
    usage_show_chatgpt: bool = Field(default=False, strict=True)
    # soft sound when a reply ends, an approval is needed or an automation finishes (web UI; off by default, independent of the browser notification)
    notify_sound: bool = Field(default=False, strict=True)
    # whether the dreams indicator under the composer also lists hidden agents (one with a running dream is always listed)
    dreams_show_hidden: bool = Field(default=False, strict=True)

    @model_validator(mode="before")
    @classmethod
    def _drop_legacy_background(cls, data: object) -> object:
        # the single background (`background_color` + `background_mode`) was replaced by one slot per theme: files and requests
        # that still carry the old keys keep loading, and the old values are ignored
        if isinstance(data, dict) and ("background_color" in data or "background_mode" in data):
            return {key: value for key, value in data.items() if key not in ("background_color", "background_mode")}
        return data

    @field_validator("accent", mode="before")
    @classmethod
    def _gold_is_orange(cls, value: object) -> object:
        # "gold" was a swatch before it became "orange"; saved choices keep loading
        return "orange" if value == "gold" else value

    @field_validator("approval_review_prompt", "stt_prompt")
    @classmethod
    def _blank_prompt_is_none(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None

    def language_for(self, configured: str) -> Literal["en", "es"]:
        """Resolve an explicit language override or the language configured in YAML."""
        if "language" in self.model_fields_set:
            return self.language
        return "es" if configured.split("-", 1)[0] == "es" else "en"


class UserPreferencesStore:
    """Persist explicit overrides without caching or rewriting user YAML."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, user_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user_id):
            raise ValueError("invalid user id for preferences")
        user_root = self.root / user_id
        path = (user_root / "preferences.json").resolve()
        if not path.is_relative_to(user_root) or not user_root.is_dir():
            raise ValueError("preferences require an existing user configuration directory")
        return path

    @staticmethod
    def _load(path: Path) -> UserPreferences:
        try:
            return UserPreferences.model_validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return UserPreferences()
        except (OSError, UnicodeError, ValidationError) as exc:
            raise PreferencesError(
                "Could not read preferences; check the user's preferences.json."
            ) from exc

    def get(self, user_id: str) -> UserPreferences:
        return self._load(self._path(user_id))

    def update(
        self, user_id: str, changes: UserPreferences,
        *, validate: Callable[[UserPreferences], UserPreferences] | None = None,
    ) -> UserPreferences:
        """Merge only explicitly supplied fields under an interprocess lock."""
        path = self._path(user_id)
        lock_path = path.with_suffix(".lock").resolve()
        if not lock_path.is_relative_to(path.parent):
            raise ValueError("preferences lock must stay inside the user's configuration directory")
        try:
            with exclusive_file_lock(lock_path):
                current = self._load(path)
                updated = UserPreferences.model_validate(
                    current.model_dump(exclude_unset=True) | changes.model_dump(exclude_unset=True)
                )
                if validate is not None:
                    validate(updated)
                atomic_write_text(path, updated.model_dump_json(exclude_unset=True, indent=2) + "\n")
                return updated
        except OSError as exc:
            raise PreferencesError(
                "Could not save preferences; check configuration directory permissions "
                "and whether another process is holding the preferences lock."
            ) from exc
