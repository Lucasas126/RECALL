from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.agent.associative import _query_model
from src.config.model_profiles import ModelProfiles, ModelProfilesError, ModelProfilesStore, SUPPORTED_ROLES
from src.config.models import AgentConfig, UserConfig
from src.config.preferences import UserPreferences
from src.service.chat import ChatService
from src.terminal.context import RunContext
from src.utils.i18n import InputError
from src.web.app import create_app
from tests.chat.test_chat_models import ModelFixture
from tests.support.auth_helpers import login


CHAT_MODEL = "openrouter:vendor/alpha"
OTHER_MODEL = "openrouter:vendor/beta"


def profile_config(**overrides) -> ModelProfiles:
    return ModelProfiles.model_validate({
        "active": "example", "profiles": [{"id": "example", "name": "Example", "models": {"chat": CHAT_MODEL}}],
        "follow": ["chat"], **overrides,
    })


class EmbeddingsRoleTests(unittest.TestCase):
    def test_a_subscription_provider_cannot_serve_embeddings(self) -> None:
        with self.assertRaises(ValidationError):
            profile_config(profiles=[{"id": "example", "name": "Example", "models": {"embeddings": "claude_subscription:sonnet"}}])
        config = profile_config(
            profiles=[{"id": "example", "name": "Example", "models": {"embeddings": "openrouter:vendor/embed"}}],
            follow=["embeddings"],
        )
        self.assertEqual(config.model_for("embeddings"), "openrouter:vendor/embed")
        self.assertIn("embeddings", SUPPORTED_ROLES)


class TranscriptionRoleTests(unittest.TestCase):
    def test_only_speech_to_text_providers_are_accepted(self) -> None:
        with self.assertRaisesRegex(ValidationError, "speech to text"):
            profile_config(profiles=[{"id": "example", "name": "Example", "models": {"transcription": "claude_subscription:sonnet"}}])
        config = profile_config(
            profiles=[{"id": "example", "name": "Example", "models": {"transcription": "openrouter:vendor/stt"}}],
            follow=["transcription"],
        )
        self.assertEqual(config.model_for("transcription"), "openrouter:vendor/stt")
        self.assertIn("transcription", SUPPORTED_ROLES)


class WorkerRoleMigrationTests(unittest.TestCase):
    def test_the_old_worker_role_is_read_as_worker_medium(self) -> None:
        old = {"active": "example", "profiles": [{"id": "example", "name": "Example", "models": {"worker": OTHER_MODEL}}],
               "follow": ["worker"], "fixed": {"worker": CHAT_MODEL}}
        with TemporaryDirectory() as root:
            (Path(root) / "user-a").mkdir()
            (Path(root) / "user-a" / "model-profiles.json").write_text(json.dumps(old), encoding="utf-8")
            config = ModelProfilesStore(Path(root)).get("user-a")
        self.assertEqual(config.follow, ["worker_medium"])
        self.assertEqual(config.model_for("worker_medium"), OTHER_MODEL)
        self.assertNotIn("worker", SUPPORTED_ROLES)
        for role in ("worker_low", "worker_medium", "worker_high"):
            self.assertIn(role, SUPPORTED_ROLES)
        with self.assertRaises(ValidationError):
            profile_config(profiles=[{"id": "example", "name": "Example", "models": {"worker": OTHER_MODEL}}])


class ModelProfileStoreTests(unittest.TestCase):
    def test_atomic_save_activation_and_invalid_file(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "user-a").mkdir()
            store = ModelProfilesStore(root)
            self.assertIsNone(store.get("user-a"))
            config = profile_config()
            store.save("user-a", config)
            self.assertEqual(ModelProfilesStore(root).get("user-a"), config)
            with self.assertRaises(InputError):
                store.activate("user-a", "missing", None)
            with patch("src.utils.files.Path.replace", side_effect=PermissionError), self.assertRaises(ModelProfilesError):
                store.activate("user-a", "example", None)
            self.assertEqual(store.get("user-a"), config)
            (root / "user-a" / "model-profiles.json").write_text("invalid", encoding="utf-8")
            with self.assertRaises(ModelProfilesError):
                store.get("user-a")

    def test_file_saved_without_an_active_profile_is_migrated_on_read(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "user-a").mkdir()
            path = root / "user-a" / "model-profiles.json"
            store = ModelProfilesStore(root)
            legacy = {"active": None, "profiles": [{"id": "one", "name": "One", "models": {"chat": CHAT_MODEL}}],
                      "follow": ["chat"], "follow_agents": ["agent-one"]}
            path.write_text(json.dumps(legacy), encoding="utf-8")
            migrated = store.get("user-a")
            self.assertEqual((migrated.active, migrated.follow, migrated.follow_agents), ("one", [], []))
            self.assertEqual(migrated.profiles[0].models, {"chat": CHAT_MODEL})
            self.assertIsNone(migrated.model_for("chat"))
            path.write_text(json.dumps({"active": None, "profiles": []}), encoding="utf-8")
            self.assertEqual(store.get("user-a").active, "default")
            path.write_text(json.dumps(legacy | {"active": "one"}), encoding="utf-8")
            self.assertEqual(store.get("user-a").follow, ["chat"])

    def test_invalid_reference_and_duplicates_are_rejected(self) -> None:
        for model in ("bare", "unknown:model", "openrouter:", "ollama:with space"):
            with self.subTest(model=model), self.assertRaises(ValidationError):
                profile_config(profiles=[{"id": "example", "name": "Example", "models": {"chat": model}}])
        with self.assertRaises(ValidationError):
            profile_config(follow=["chat", "chat"])
        with self.assertRaises(ValidationError):
            profile_config(active="missing")


class ModelProfileServiceTests(ModelFixture):
    def save(self, **overrides) -> dict:
        return self.service.save_model_profiles("user-one", profile_config(**overrides))

    def models(self, chat: str | None = None) -> dict:
        return self.service.get_chat_models("user-one", "agent-one", chat or self.chat)

    def send(self) -> str:
        list(self.service.send("user-one", "agent-one", self.chat, "A question"))
        return self.used_models[("user-one", "agent-one")][-1]

    def test_running_chat_follows_profile_until_unset_without_overwriting_default(self) -> None:
        self.service.update_preferences("user-one", UserPreferences(default_llm_model="vendor/beta"))
        self.assertEqual(self.send(), "vendor/beta")
        self.save()
        self.assertEqual(self.models()["model_source"], "profile")
        self.assertEqual(self.models()["user_default_model"], "vendor/beta")
        self.assertEqual(self.send(), CHAT_MODEL)
        self._finish_workers()
        self.service.set_chat_model("user-one", "agent-one", self.chat, "vendor/default")
        self.assertEqual(self.send(), "vendor/default")
        self._finish_workers()
        self.service.set_chat_model("user-one", "agent-one", self.chat, None)
        self.assertEqual(self.send(), CHAT_MODEL)
        self.save(follow=[])
        self.assertEqual(self.send(), "vendor/beta")

    def test_explicit_agent_model_needs_its_own_opt_in_row(self) -> None:
        agent = AgentConfig(id="agent-one", name="Test", chat_config={"model": "vendor/default"})
        profiles = [{"id": "example", "name": "Example", "models": {"chat": CHAT_MODEL}, "agents": {agent.id: OTHER_MODEL}}]
        with patch.object(self.service, "_agent_config", return_value=agent):
            self.save(profiles=profiles)
            self.assertEqual(self.send(), "vendor/default")
            self.save(profiles=profiles, follow=[], follow_agents=[agent.id])
            self.assertEqual(self.models()["agent_default_model"], "vendor/default")
            self.assertEqual(self.send(), OTHER_MODEL)

    def test_worker_role_and_existing_agent_use_distinct_snapshots(self) -> None:
        self.save(profiles=[{"id": "example", "name": "Example", "models": {"chat": CHAT_MODEL, "worker_medium": OTHER_MODEL}}],
                  follow=["chat", "worker_medium"])
        parent = RunContext("user-one", "agent-one", self.chat, Mock(), Mock())
        worker = self.service.tasks._create_child_chat(parent, "worker_medium", [], "", "")
        target = self.service.tasks._create_child_chat(
            parent, "target", [], "", "", target={"id": "agent-two", "remember": False},
        )
        explicit = self.service.tasks._create_child_chat(parent, "explicit", [], "", "vendor/default")
        self.save(profiles=[{"id": "other", "name": "Other"}], active="other", follow=["chat", "worker_medium"])
        self.assertEqual(self.models(worker)["model"]["id"], OTHER_MODEL)
        self.assertEqual(self.models(explicit)["model"]["id"], "vendor/default")
        self.assertEqual(self.service.get_chat_models("user-one", "agent-two", target)["model"]["id"], CHAT_MODEL)

    def test_worker_complexity_resolution_and_pinning(self) -> None:
        low = "openrouter:vendor/low"
        self.save(profiles=[{"id": "example", "name": "Example", "models": {
            "chat": CHAT_MODEL, "worker_low": low, "worker_medium": OTHER_MODEL}}],
            follow=["chat", "worker_low", "worker_medium", "worker_high"])
        parent = RunContext("user-one", "agent-one", self.chat, Mock(), Mock())
        create = self.service.tasks._create_child_chat
        chats = {
            "low": create(parent, "t1", [], "", "", complexity="low"),
            "empty": create(parent, "t2", [], "", ""),
            "high": create(parent, "t3", [], "", "", complexity="high"),  # no high role: worker_medium
            "model": create(parent, "t4", [], "", "vendor/default", complexity=""),
        }
        self.save(profiles=[{"id": "other", "name": "Other"}], active="other", follow=["chat", "worker_low"])
        got = {name: self.models(chat)["model"]["id"] for name, chat in chats.items()}
        self.assertEqual(got, {"low": low, "empty": OTHER_MODEL, "high": OTHER_MODEL, "model": "vendor/default"})

    def test_default_model_applies_only_without_a_profile_worker_role(self) -> None:
        self.save(profiles=[{"id": "example", "name": "Example", "models": {"chat": CHAT_MODEL}}], follow=["chat"])
        parent = RunContext("user-one", "agent-one", self.chat, Mock(), Mock())
        create = self.service.tasks._create_child_chat
        chat = create(parent, "t1", [], "", "", default_model="vendor/default")
        self.assertEqual(self.models(chat)["model"]["id"], "vendor/default")
        self.save(profiles=[{"id": "example", "name": "Example", "models": {"chat": CHAT_MODEL, "worker_medium": OTHER_MODEL}}],
                  follow=["chat", "worker_medium"])
        chat = create(parent, "t2", [], "", "", default_model="vendor/default")
        self.assertEqual(self.models(chat)["model"]["id"], OTHER_MODEL)

    def test_associative_and_compaction_use_profile_model_and_reset(self) -> None:
        self.save(profiles=[{"id": "example", "name": "Example", "models": {
            "associative_query": CHAT_MODEL, "compaction": OTHER_MODEL,
        }}], follow=["associative_query", "compaction"])
        self.send()
        agent = self.agents[("user-one", "agent-one")]
        provider = self.providers[("user-one", "agent-one")]
        self.assertEqual(_query_model(agent), (provider, CHAT_MODEL, True))
        self.assertEqual(agent._compaction_model(), (provider, OTHER_MODEL, True))
        self.save(follow=[])
        self.send()
        self.assertIsNone(agent.config.profile_associative_model)
        self.assertIsNone(agent.config.profile_compaction_model)

    def _save_stt(self, **preferences) -> None:
        with patch.object(self.service, "model_catalog", return_value={"models": [{"id": "vendor/saved-stt"}]}):
            self.service.update_preferences("user-one", UserPreferences(**preferences))

    def _transcribe(self) -> str:
        resolved = Mock(provider_name="openrouter", api_key="test")
        transcriber = Mock()
        transcriber.transcribe.return_value = "Transcript"
        attachment = {"modality": "audio", "name": "audio", "data_url": "data:audio/wav;base64,YQ==", "format": "wav"}
        with patch("src.service.chat.load_agent", return_value=resolved), \
                patch("src.service.chat.OpenRouterProvider", return_value=transcriber):
            self.service._transcribe_audio("user-one", "agent-one", self.chat, "", [attachment])
        return transcriber.transcribe.call_args.kwargs["model"]

    def test_transcription_role_applies_only_while_followed(self) -> None:
        self._save_stt(default_stt_model="vendor/saved-stt")
        self.assertEqual(self._transcribe(), "vendor/saved-stt")
        profiles = [{"id": "example", "name": "Example", "models": {"chat": CHAT_MODEL, "transcription": "openrouter:vendor/stt"}}]
        self.save(profiles=profiles, follow=["chat"])
        self.assertEqual(self._transcribe(), "vendor/saved-stt")
        self.save(profiles=profiles, follow=["chat", "transcription"])
        self.assertEqual(self._transcribe(), "openrouter:vendor/stt")
        self.save(profiles=profiles, follow=["chat"])
        self.assertEqual(self._transcribe(), "vendor/saved-stt")

    def test_seeded_default_profile_and_effective_for_every_role(self) -> None:
        self._save_stt(default_stt_model="vendor/saved-stt")
        initial = self.service.get_model_profiles("user-one")
        self.assertEqual(initial["active"], "default")
        self.assertEqual([(p["id"], p["name"]) for p in initial["profiles"]], [("default", "Default")])
        self.assertEqual((initial["follow"], initial["follow_agents"], initial["fixed"], initial["fixed_agents"]), ([], [], {}, {}))
        self.assertTrue(initial["profiles"][0]["models"]["chat"].endswith("vendor/default"))
        self.assertTrue(initial["profiles"][0]["models"]["transcription"].endswith("vendor/saved-stt"))
        self.assertEqual(set(initial["effective"]), set(SUPPORTED_ROLES))
        self.assertEqual(initial["effective"]["chat"], "vendor/default")
        self.assertEqual(initial["effective"]["transcription"], "vendor/saved-stt")
        self.assertIsNone(initial["effective"]["worker_medium"])
        self.assertIsNotNone(initial["effective"]["title"])
        self.assertFalse((self.service._model_profiles.root / "user-one" / "model-profiles.json").exists())

    def test_no_file_runtime_equals_the_old_inactive_behaviour(self) -> None:
        self.service.update_preferences("user-one", UserPreferences(default_llm_model="vendor/beta"))
        self.assertEqual(self.send(), "vendor/beta")
        self.assertEqual(self.models()["model_source"], "user")
        self._save_stt(default_stt_model="vendor/saved-stt")
        self.assertEqual(self._transcribe(), "vendor/saved-stt")

    def test_fixed_values_precedence_and_effective(self) -> None:
        self.service.update_preferences("user-one", UserPreferences(default_llm_model="vendor/beta"))
        self._save_stt(default_stt_model="vendor/saved-stt")
        body = self.save(follow=[], fixed={"chat": OTHER_MODEL, "transcription": "openrouter:vendor/fixed-stt",
                                           "title": "openrouter:vendor/title"})
        self.assertEqual(self.send(), OTHER_MODEL)  # fixed beats the saved preference
        self.assertEqual(self._transcribe(), "openrouter:vendor/fixed-stt")
        self.assertEqual(body["effective"]["chat"], OTHER_MODEL)
        self.assertEqual(body["effective"]["title"], "openrouter:vendor/title")
        self.assertEqual(self.service._profiles_for(self.service._user("user-one")).model_for("title"), "openrouter:vendor/title")
        self.save(follow=["chat"], fixed={"chat": OTHER_MODEL})  # followed profile beats fixed
        self.assertEqual(self.send(), CHAT_MODEL)
        self.save(fixed_agents={"agent-one": OTHER_MODEL}, follow=["chat"])
        self.assertEqual(self.send(), OTHER_MODEL)

    def test_fixed_values_are_validated_like_profile_models(self) -> None:
        with self.assertRaisesRegex(ValidationError, "embeddings"):
            profile_config(fixed={"embeddings": "claude_subscription:sonnet"})
        with self.assertRaisesRegex(ValidationError, "speech to text"):
            profile_config(fixed={"transcription": "claude_subscription:sonnet"})
        with self.assertRaises(ValidationError):
            profile_config(fixed={"chat": "bare"})
        with self.assertRaises(ValidationError):
            profile_config(fixed_agents={"agent-one": "bare"})

    def test_active_profile_cannot_be_dropped_and_there_is_always_one(self) -> None:
        with self.assertRaisesRegex(ValidationError, "activate another profile"):
            profile_config(profiles=[{"id": "other", "name": "Other"}])
        with self.assertRaises(ValidationError):
            profile_config(profiles=[])
        with self.assertRaises(ValidationError):
            ModelProfiles.model_validate({"active": None, "profiles": [{"id": "a", "name": "A"}]})


    def test_api_is_scoped_to_signed_in_person(self) -> None:
        with patch.dict("os.environ", {"RECALL_SESSION_SECRET": "test-only"}):
            client = TestClient(create_app(self.service))
        url = "/api/model-profiles"
        self.assertEqual(client.get(url).status_code, 401)
        login(client, "user-one")
        with patch("src.service.providers.is_signed_in", return_value=True), patch(
            "src.service.providers.provider_rows", return_value=[{"id": "chatgpt_subscription:account-model"}],
        ):
            initial = client.get(url).json()
        self.assertEqual(initial["active"], "default")
        self.assertEqual(initial["supported_roles"], list(SUPPORTED_ROLES))
        self.assertEqual(len(initial["profiles"]), 1)
        self.assertEqual(client.put(url, json=profile_config().model_dump()).status_code, 200)
        self.assertGreaterEqual(client.patch(f"{url}/active", json={"active": "missing"}).status_code, 400)
        self.assertEqual(client.patch(f"{url}/active", json={"active": None}).status_code, 422)
        self.assertEqual(client.patch(f"{url}/active", json={"active": "example"}).json()["active"], "example")
        bad = profile_config(follow_agents=["foreign-agent"])
        self.assertGreaterEqual(client.put(url, json=bad.model_dump()).status_code, 400)
        login(client, "user-two")
        self.assertEqual(client.get(url).json()["active"], "default")


class ModelProfileAuxiliaryTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "user-a").mkdir()
        self.user = UserConfig(id="user-a", name="Test", max_level="admin", provider={"name": "openrouter"}, agents=["test-agent"])
        with patch("src.service.chat.CONFIG_DIR", root):
            self.service = ChatService(agent_factory=Mock(), dream=Mock())
        self.addCleanup(self.service.close)
        for name, value in {"_user": self.user, "language": "en", "reviewer_guidance": ""}.items():
            mock = patch.object(self.service, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        self.conversations = Mock()
        self.conversations.generated_title.return_value = None
        self.conversations.load.return_value = [
            {"role": "user", "content": "Sort the notes"}, {"role": "assistant", "content": "I'll sort them."},
        ] * 8
        mock = patch.object(self.service, "_conversations", return_value=self.conversations)
        mock.start()
        self.addCleanup(mock.stop)
        self.model = "chatgpt_subscription:account-model"
        roles = ["title", "approval_review", "approval_explain"]
        self.service.save_model_profiles(self.user.id, profile_config(
            profiles=[{"id": "example", "name": "Example", "models": dict.fromkeys(roles, self.model)}], follow=roles,
        ))

    def test_selected_provider_handles_title_review_and_explanation(self) -> None:
        provider = Mock()
        provider.invoke.side_effect = [
            {"tool_calls": [{"name": "set_chat_title", "arguments": '{"title":"Sorting notes"}'}]},
            {"tool_calls": [{"name": "decide", "arguments": json.dumps({
                "verdict": "escalate", "enough_context": False, "explanation": "Ask first.",
            })}]},
            {"response": "  Lists the notes.  "},
        ]
        payload = {"agent_id": "test-agent", "chat_id": "chat", "tool": "terminal", "command": "ls"}
        with patch("src.service.chat.provider_for", return_value=provider) as route:
            self.service._name_chat(self.user.id, "test-agent", "chat")
            self.assertEqual(self.service.review_approval(self.user.id, payload).verdict, "escalate")
            self.assertEqual(self.service.explain_approval(self.user.id, payload), "Lists the notes.")
        self.conversations.set_generated_title.assert_called_once_with("chat", "Sorting notes")
        self.assertEqual(provider.invoke.call_count, 3)
        for call in route.call_args_list:
            self.assertEqual(call.args, ("chatgpt_subscription",))
            self.assertEqual(call.kwargs["user_id"], self.user.id)
        self.assertEqual(provider.invoke.call_args_list[1].kwargs["tools"][0]["function"]["name"], "decide")

    def test_review_provider_failure_escalates_without_fallback(self) -> None:
        payload = {"agent_id": "test-agent", "chat_id": "chat", "tool": "terminal", "command": "ls"}
        with patch("src.service.chat.provider_for", side_effect=RuntimeError("unavailable")), patch(
            "src.service.chat.claude_subscription_provider",
        ) as fallback:
            self.assertEqual(self.service.review_approval(self.user.id, payload).verdict, "escalate")
        fallback.assert_not_called()

    def test_personal_profile_does_not_route_shared_agent_calls(self) -> None:
        space = self.user.model_copy(update={"kind": "space", "id": "space-00000000", "billing_user": self.user.id})
        with patch.object(self.service._model_profiles, "get", side_effect=AssertionError("must not consult personal profiles")):
            self.assertIsNone(self.service._profiles_for(space).model_for("approval_explain"))
            self.assertIsNone(self.service._profiles_for(space).chat_for("test-agent", None))
