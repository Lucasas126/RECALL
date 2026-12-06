"""The speech-to-text vocabulary/context (`prompt`) reaches OpenRouter only when set, and is never logged."""
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydantic import ValidationError

from src.config.models import STT_PROMPT_MAX, ModelsConfig
from src.config.preferences import UserPreferences
from src.providers import openrouter
from src.providers.openrouter import OpenRouterProvider, stt_keyterms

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


class _Rejected:
    ok = False
    status_code = 400
    text = '{"error":{"message":"The selected model does not support keyterms.","code":400}}'


class KeytermsTests(unittest.TestCase):
    def setUp(self) -> None:
        openrouter._STT_KEYTERMS_REJECTED.clear()
        self.addCleanup(openrouter._STT_KEYTERMS_REJECTED.clear)

    def _send(self, model: str, responses: list, prompt: str = VOCABULARY) -> tuple[list[dict], str]:
        provider = OpenRouterProvider(api_key="test-key")
        sent, queue = [], list(responses)

        def fake_post(*_args, **kwargs):
            sent.append(dict(kwargs["json"]))
            return queue.pop(0)

        with patch("src.providers.openrouter.list_openrouter_transcription_models", return_value=[SimpleNamespace(id=model)]), \
                patch("src.providers.openrouter.requests.post", side_effect=fake_post):
            text = provider.transcribe("YQ==", "wav", model=model, prompt=prompt)
        return sent, text

    def test_openai_models_get_only_the_prompt(self) -> None:
        payloads, _ = self._send(MODEL, [_Response()])
        self.assertEqual(len(payloads), 1)
        self.assertIn("prompt", payloads[0])
        self.assertNotIn("keyterms", payloads[0])

    def test_other_models_get_prompt_and_keyterms(self) -> None:
        for model in ("mistralai/voxtral-mini-transcribe-3-0", "elevenlabs/scribe-v2"):
            with self.subTest(model=model):
                payloads, _ = self._send(model, [_Response()])
                self.assertEqual(payloads[0]["keyterms"], ["merge", "push", "commit", "branch"])
                self.assertEqual(payloads[0]["prompt"], VOCABULARY)

    def test_no_keyterms_without_vocabulary(self) -> None:
        provider = OpenRouterProvider(api_key="test-key")
        with patch("src.providers.openrouter.list_openrouter_transcription_models", return_value=[SimpleNamespace(id="elevenlabs/scribe-v2")]), \
                patch("src.providers.openrouter.requests.post", return_value=_Response()) as post:
            provider.transcribe("YQ==", "wav", model="elevenlabs/scribe-v2", prompt="  ")
        self.assertNotIn("keyterms", post.call_args.kwargs["json"])

    def test_rejection_retries_once_without_keyterms_and_is_remembered(self) -> None:
        model = "qwen/qwen3-asr-0.6b"
        payloads, text = self._send(model, [_Rejected(), _Response()])
        self.assertEqual(text, "hello")
        self.assertIn("keyterms", payloads[0])
        self.assertNotIn("keyterms", payloads[1])
        self.assertEqual(payloads[1]["prompt"], VOCABULARY)
        payloads, _ = self._send(model, [_Response()])
        self.assertEqual(len(payloads), 1)
        self.assertNotIn("keyterms", payloads[0])

    def test_other_errors_are_not_retried(self) -> None:
        failure = SimpleNamespace(ok=False, status_code=400, text='{"error":{"message":"bad audio","code":400}}')
        with self.assertRaises(RuntimeError):
            self._send("elevenlabs/scribe-v2", [failure])


class DeriveKeytermsTests(unittest.TestCase):
    def test_uses_the_part_after_the_terms_label(self) -> None:
        self.assertEqual(stt_keyterms(VOCABULARY), ["merge", "push", "commit", "branch"])
        self.assertEqual(stt_keyterms("Conversación. Términos: Alice; Springfield"), ["Alice", "Springfield"])

    def test_plain_list_and_separators(self) -> None:
        self.assertEqual(stt_keyterms("merge, push;commit\nbranch."), ["merge", "push", "commit", "branch"])

    def test_empty_and_blank(self) -> None:
        for value in (None, "", "  \n", ",;,", "Terms:"):
            with self.subTest(value=value):
                self.assertEqual(stt_keyterms(value), [])

    def test_dedupes_and_drops_long_items(self) -> None:
        self.assertEqual(stt_keyterms("Push, push, a" + "b" * 100 + ", ok"), ["Push", "ok"])
        self.assertEqual(stt_keyterms("x" * 100), ["x" * 100])

    def test_caps_the_number_of_terms(self) -> None:
        self.assertEqual(len(stt_keyterms(",".join(f"t{i}" for i in range(300)))), openrouter.STT_KEYTERM_MAX_COUNT)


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
