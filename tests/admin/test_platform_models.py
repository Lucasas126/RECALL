"""The administrator's read-only platform model inventory: content, secret-freeness and authorization."""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from src.config.models import ApprovalExplainConfig, ApprovalReviewConfig, AssociativeMemoryConfig, ChatNamingConfig, OrchestratorConfig, SpeechToTextConfig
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

    def test_the_endpoint_is_read_only(self) -> None:
        for method in ("post", "put", "delete", "patch"):
            self.assertEqual(getattr(self.admin, method)("/api/admin/platform-models").status_code, 405, method)


if __name__ == "__main__":
    unittest.main()
