"""The administrator's read-only platform model inventory: content, secret-freeness and authorization."""

from __future__ import annotations

import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from src.config.models import ApprovalExplainConfig, ApprovalReviewConfig, AssociativeMemoryConfig, ChatNamingConfig, OrchestratorConfig, SpeechToTextConfig
from src.config import platform_overrides
from src.config.platform_models import build_inventory
from tests.permissions.test_permission_ui_api import UiApiFixture


def _inventory(**changes) -> dict:
    parts = dict(
        speech_to_text=SpeechToTextConfig(), chat_naming=ChatNamingConfig(), approval_review=ApprovalReviewConfig(),
        approval_explain=ApprovalExplainConfig(), associative=AssociativeMemoryConfig(), orchestrator=OrchestratorConfig(),
    )
    parts.update(changes)
    return build_inventory(**parts)


class InventoryTests(unittest.TestCase):
    def rows(self, **changes) -> dict:
        return {row["id"]: row for row in _inventory(**changes)["models"]}

    def test_stt_and_embeddings_are_user_owned_and_billed_to_the_user(self) -> None:
        rows = self.rows()
        for name in ("speech_to_text", "embeddings"):
            self.assertEqual(rows[name]["owner"], "user")
            self.assertEqual(rows[name]["billing"], "user_key")
            self.assertIsNone(rows[name]["key_variable"])
        self.assertFalse(rows["speech_to_text"]["personal_profiles_can_change"])  # transcription is never profile-driven
        self.assertTrue(rows["embeddings"]["personal_profiles_can_change"])

    def test_auxiliary_models_are_platform_set_and_name_their_variable(self) -> None:
        rows = self.rows(chat_naming=ChatNamingConfig(model="openai/gpt-4o-mini", api_key="PLATFORM_KEY"))
        naming = rows["chat_naming"]
        self.assertEqual((naming["owner"], naming["billing"], naming["key_variable"]), ("platform", "platform_secret", "PLATFORM_KEY"))
        self.assertTrue(naming["personal_profiles_can_change"])
        self.assertEqual(naming["profile_billing"], "user_key")

    def test_a_subscription_model_is_billed_to_the_user_login_with_no_variable(self) -> None:
        review = self.rows()["approval_review"]
        self.assertEqual((review["billing"], review["key_variable"]), ("user_subscription", None))

    def test_the_orchestrator_can_be_replaced_by_a_personal_profile(self) -> None:
        row = self.rows(orchestrator=OrchestratorConfig(enabled=True))["orchestrator"]
        self.assertTrue(row["enabled"])
        self.assertTrue(row["personal_profiles_can_change"])
        self.assertEqual(row["key_variable"], "OPENROUTER_API_KEY")

    def test_associative_without_a_small_model_is_the_users_own(self) -> None:
        row = self.rows(associative=AssociativeMemoryConfig(query_model=None))["associative_query"]
        self.assertEqual((row["owner"], row["billing"]), ("user", "user_key"))

    def test_stt_mode_is_reported_read_only(self) -> None:
        self.assertFalse(_inventory()["speech_to_text"]["editable"])

    def test_the_value_of_a_key_variable_never_appears(self) -> None:
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-secret-value"}):
            self.assertNotIn("sk-secret-value", json.dumps(_inventory()))


class PlatformModelsRouteTests(UiApiFixture):
    def test_an_administrator_gets_the_inventory_without_secrets(self) -> None:
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-secret-value"}):
            response = self.admin.get("/api/admin/platform-models")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("sk-secret-value", response.text)
        self.assertIn("chat_naming", {row["id"] for row in response.json()["models"]})

    def test_a_non_administrator_is_refused_and_an_anonymous_visitor_is_not_logged_in(self) -> None:
        self.assertEqual(self.operator.get("/api/admin/platform-models").status_code, 403)
        self.assertEqual(self.anonymous.get("/api/admin/platform-models").status_code, 401)

    def test_only_get_and_put_exist(self) -> None:
        for method in ("post", "delete", "patch"):
            self.assertEqual(getattr(self.admin, method)("/api/admin/platform-models").status_code, 405, method)


class PlatformOverrideTests(UiApiFixture):
    URL = "/api/admin/platform-models"

    def row(self, response, setting: str) -> dict:
        return {row["id"]: row for row in response.json()["models"]}[setting]

    def put(self, overrides: dict, client=None):
        return (client or self.admin).put(self.URL, json={"overrides": overrides})

    def test_get_marks_the_five_models_editable_with_their_default(self) -> None:
        rows = {row["id"]: row for row in self.admin.get(self.URL).json()["models"]}
        for name in ("chat_naming", "approval_review", "approval_explain", "associative_query", "orchestrator"):
            self.assertTrue(rows[name]["editable"], name)
            self.assertIsNone(rows[name]["override"])
            self.assertEqual(rows[name]["default_model"], rows[name]["model"])
        for name in ("speech_to_text", "embeddings"):
            self.assertFalse(rows[name]["editable"])

    def test_only_administrators_may_change_anything(self) -> None:
        body = {"overrides": {"chat_naming": "vendor/model"}}
        self.assertEqual(self.operator.put(self.URL, json=body).status_code, 403)
        self.assertEqual(self.anonymous.put(self.URL, json=body).status_code, 401)
        self.assertFalse((self.config_dir / "platform-models.json").exists())

    def test_an_override_persists_changes_billing_and_clears(self) -> None:
        response = self.put({"chat_naming": "claude_subscription:atlas"})
        self.assertEqual(response.status_code, 200, response.text)
        naming = self.row(response, "chat_naming")
        self.assertEqual((naming["model"], naming["override"]), ("claude_subscription:atlas", "claude_subscription:atlas"))
        self.assertEqual((naming["billing"], naming["key_variable"]), ("user_subscription", None))
        self.assertNotEqual(naming["default_model"], "claude_subscription:atlas")
        stored = json.loads((self.config_dir / "platform-models.json").read_text(encoding="utf-8"))
        self.assertEqual(stored, {"overrides": {"chat_naming": "claude_subscription:atlas"}})
        self.assertEqual(self.row(self.admin.get(self.URL), "chat_naming")["override"], "claude_subscription:atlas")
        cleared = self.put({"chat_naming": None})
        self.assertIsNone(self.row(cleared, "chat_naming")["override"])
        self.assertEqual(self.row(cleared, "chat_naming")["model"], naming["default_model"])

    def test_a_bare_model_is_accepted_and_an_empty_body_changes_nothing(self) -> None:
        self.assertEqual(self.row(self.put({"orchestrator": "vendor/model"}), "orchestrator")["model"], "vendor/model")
        self.assertEqual(self.row(self.put({}), "orchestrator")["override"], "vendor/model")

    def test_unknown_ids_and_invalid_references_are_refused_without_changes(self) -> None:
        for overrides in ({"embeddings": "vendor/model"}, {"chat_naming": ""}, {"chat_naming": "has space"},
                          {"chat_naming": "claude_subscription:"}, {"chat_naming": "ok/model", "nope": "x"}):
            with self.subTest(overrides=overrides):
                self.assertIn(self.put(overrides).status_code, (400, 422))
        self.assertFalse((self.config_dir / "platform-models.json").exists())


class EffectiveModelTests(UiApiFixture):
    def test_the_accessor_sees_a_change_between_two_reads(self) -> None:
        self.assertEqual(platform_overrides.effective_model("chat_naming", "default/m"), "default/m")
        self.service.set_platform_models("user-a", {"chat_naming": "vendor/one"})
        self.assertEqual(platform_overrides.effective_model("chat_naming", "default/m"), "vendor/one")
        (self.config_dir / "platform-models.json").write_text(
            json.dumps({"overrides": {"chat_naming": "vendor/two"}}), encoding="utf-8")  # another process
        self.assertEqual(platform_overrides.effective_model("chat_naming", "default/m"), "vendor/two")
        self.service.set_platform_models("user-a", {"chat_naming": None})
        self.assertEqual(platform_overrides.effective_model("chat_naming", "default/m"), "default/m")

    def test_the_explanation_uses_the_effective_model(self) -> None:
        self.service.set_platform_models("user-a", {"approval_explain": "vendor/override"})
        seen = {}

        def fake_invoke(self_, messages, model, api_key, zdr, **kw):
            seen["model"] = model
            return {"response": "ok"}

        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}), \
                patch("src.service.chat.OpenRouterProvider.invoke_sync", fake_invoke):
            self.service.explain_approval("user-a", {"agent_id": "bot", "chat_id": "c", "tool": "t"})
        self.assertEqual(seen["model"], "vendor/override")

    def test_the_associative_query_model_comes_from_the_override(self) -> None:
        from src.agent import associative
        self.service.set_platform_models("user-a", {"associative_query": "vendor/small"})
        agent = SimpleNamespace(config=SimpleNamespace(profile_associative_model=None, require_zdr=False))
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            _, model, _ = associative._query_model(agent)
        self.assertEqual(model, "vendor/small")


if __name__ == "__main__":
    unittest.main()
