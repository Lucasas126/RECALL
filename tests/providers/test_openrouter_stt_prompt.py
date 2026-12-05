"""The speech-to-text vocabulary/context (`prompt`) reaches OpenRouter only when set, and is never logged."""
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydantic import ValidationError

from src.config.models import STT_PROMPT_MAX, ModelsConfig
from src.config.preferences import UserPreferences
from src.providers.openrouter import OpenRouterProvider

MODEL = "openai/whisper-large-v3-turbo"
VOCABULARY = "Technical conversation in Spanish about programming. Terms: merge, push, commit, branch."


class _Response:
    ok = True
    status_code = 200

    @staticmethod
    def json() -> dict:
        return {"text": " hello "}


class TranscribePayloadTests(unittest.TestCase):
    def _send(self, **kwargs) -> dict:
        provider = OpenRouterProvider(api_key="test-key")
        with patch("src.providers.openrouter.list_openrouter_transcription_models", return_value=[SimpleNamespace(id=MODEL)]), \
                patch("src.providers.openrouter.requests.post", return_value=_Response()) as post:
            self.assertEqual(provider.transcribe("YQ==", "wav", model=MODEL, **kwargs), "hello")
        return post.call_args.kwargs["json"]

    def test_prompt_is_sent_when_set(self) -> None:
        payload = self._send(language="es", prompt=f"  {VOCABULARY}  ")
        self.assertEqual(payload["prompt"], VOCABULARY)
        self.assertEqual(payload["language"], "es")

    def test_prompt_is_left_out_when_missing_or_blank(self) -> None:
        for value in (None, "", "   \n"):
            with self.subTest(value=value):
                self.assertNotIn("prompt", self._send(prompt=value))
        self.assertNotIn("prompt", self._send())

    def test_prompt_is_not_logged(self) -> None:
        with self.assertLogs(level=logging.DEBUG) as captured:
            logging.getLogger("src.providers.openrouter").debug("probe")
            self._send(prompt=VOCABULARY)
        self.assertNotIn("Terms: merge", "\n".join(captured.output))


class SttPromptValidationTests(unittest.TestCase):
    def test_preference_is_trimmed_and_blank_means_none(self) -> None:
        self.assertEqual(UserPreferences(stt_prompt="  merge, push  ").stt_prompt, "merge, push")
        self.assertIsNone(UserPreferences(stt_prompt="   ").stt_prompt)
        self.assertIsNone(UserPreferences(stt_prompt=None).stt_prompt)

    def test_length_limit_and_type(self) -> None:
        self.assertEqual(len(UserPreferences(stt_prompt="a" * STT_PROMPT_MAX).stt_prompt), STT_PROMPT_MAX)
        with self.assertRaises(ValidationError):
            UserPreferences(stt_prompt="a" * (STT_PROMPT_MAX + 1))
        with self.assertRaises(ValidationError):
            UserPreferences(stt_prompt=5)

    def test_user_yaml_models_key_has_the_same_rules(self) -> None:
        self.assertEqual(ModelsConfig(stt_prompt=VOCABULARY).stt_prompt, VOCABULARY)
        self.assertIsNone(ModelsConfig(stt_prompt=" ").stt_prompt)
        with self.assertRaises(ValidationError):
            ModelsConfig(stt_prompt="a" * (STT_PROMPT_MAX + 1))


if __name__ == "__main__":
    unittest.main()
