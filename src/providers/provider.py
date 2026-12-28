from __future__ import annotations

import logging
import re
import time
from typing import ClassVar

from pydantic import BaseModel

from src.providers.cancellation import CancellationToken
from src.utils.i18n import CodedError
from src.utils.logjson import log_event


class ProviderUnavailable(CodedError, RuntimeError):
    """The provider chosen for a model cannot be used right now (missing key, no login, server down).

    The text is the technical detail (it goes to the log); `code` and `user_template` are what users see.
    """

    def __init__(self, message: str = "", *, code: str | None = None, user_template: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        if user_template is not None:
            self.user_template = user_template


class UnsupportedModalityError(RuntimeError):
    """The selected model cannot accept one of the requested input modalities."""


def unsupported_modality_message(language: str, modality: str) -> str:
    """Return a localized explanation for an unsupported attachment modality."""
    messages = {
        "en": "This model does not support {modality} input.",
        "es": "Este modelo no admite entradas de {modality}.",
    }
    labels = {
        "en": {"image": "image", "video": "video", "audio": "audio"},
        "es": {"image": "imagen", "video": "vídeo", "audio": "audio"},
    }
    language = language.split("-", 1)[0].lower()
    language_messages = messages.get(language, messages["en"])
    language_labels = labels.get(language, labels["en"])
    return language_messages.format(modality=language_labels.get(modality, modality))


_SAFE_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@+-]*(/[A-Za-z0-9][A-Za-z0-9_.:@+-]*)?$")


def safe_model(model: object) -> str | None:
    """A model id fit for a log line: a short plain id such as `vendor/name:tag`, never a path or free text."""
    return model if isinstance(model, str) and len(model) <= 80 and _SAFE_MODEL.match(model) and ".." not in model else None


def elapsed_ms(started: float) -> int:
    """Milliseconds since a `time.monotonic()` reading."""
    return round((time.monotonic() - started) * 1000)


def log_llm(logger: logging.Logger, level: int, event: str, provider: str, model: object, **fields) -> None:
    """Log a fixed provider event with only technical fields (provider, vetted model id, status, duration, counts).

    Never pass a response, reasoning, payload, URL or exception text here: the fields are allowlisted by the log
    formatter and the template must stay a constant.
    """
    log_event(logger, level, event, provider=provider, model=safe_model(model), **fields)


class LLMProvider(BaseModel):

    # name that config providers must match to select this class
    name: ClassVar[str] = ""

    def own_model(self, model: str) -> str:
        """The provider's model id for a bare id or a `<this provider>:<model>` reference."""
        return model.removeprefix(f"{self.name}:") if self.name else model

    def invoke(self, messages: list[dict], model: str, stream=True, reasoning=False, reasoning_tokens=None, reasoning_effort=None, tools=None, cancellation: CancellationToken | None = None, *, zdr: bool = False):
        """
        Invokes the LLM provider API with the given messages and model.
        If stream is True, it will print the response in real-time.
        If reasoning is True, the provider requests and separates thinking tokens;
        reasoning_tokens optionally caps the reasoning budget.
        If tools is given (OpenAI-style specs), the model may return tool_calls.
        Cancellation raises GenerationCancelled rather than returning a partial success.
        zdr requires zero-retention routing where supported; local providers ignore it.
        """
        raise NotImplementedError("This method should be implemented by subclasses.")

    def invoke_embeddings(self, input: list[str], model: str, cancellation: CancellationToken | None = None):
        """
        Invokes the LLM provider API to get embeddings for a batch of texts.
        With a `cancellation` token the in-flight request is aborted (GenerationCancelled) when it is cancelled.
        """
        raise NotImplementedError("This method should be implemented by subclasses.")

    def context_window(self, model: str):
        """Return the model's maximum context length in tokens, or None if unknown."""
        return None

    def supported_modalities(self, model: str) -> set[str]:
        """Return the input modalities explicitly supported by a model."""
        return set()


def get_provider(name: str, **kwargs) -> LLMProvider:
    """Return an instance of the LLMProvider subclass whose `name` matches."""
    for cls in LLMProvider.__subclasses__():
        if cls.name == name:
            return cls(**kwargs)
    raise ValueError(f"unknown provider: {name!r}")