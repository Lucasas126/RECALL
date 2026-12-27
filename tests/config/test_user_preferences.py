from __future__ import annotations

import multiprocessing
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.config.models import AgentConfig, ProviderConfig, UserConfig
from src.config.preferences import PreferencesError, UserPreferences, UserPreferencesStore
from src.service.chat import ChatService
from src.web.app import create_app
from tests.support.auth_helpers import TEST_PASSWORD_HASH, login


def _update_in_process(root: Path, field: str, value: str | bool) -> None:
    store = UserPreferencesStore(root)
    for _ in range(10):
        store.update("user-one", UserPreferences.model_validate({field: value}))


class AppearancePreferencesTests(unittest.TestCase):
    def test_valid_values_round_trip_through_the_store(self) -> None:
        with TemporaryDirectory() as folder:
            (Path(folder) / "user-one").mkdir()
            store = UserPreferencesStore(Path(folder))
            changes = UserPreferences.model_validate({"theme": "dark", "accent": "custom", "accent_color": "#12aB56"})
            store.update("user-one", changes)
            saved = store.get("user-one")
            self.assertEqual((saved.theme, saved.accent, saved.accent_color), ("dark", "custom", "#12aB56"))
            store.update("user-one", UserPreferences.model_validate({"theme": None}))
            self.assertIsNone(store.get("user-one").theme)
            self.assertEqual(store.get("user-one").accent, "custom")

    def test_saved_gold_accent_loads_as_orange(self) -> None:
        self.assertEqual(UserPreferences.model_validate({"accent": "gold"}).accent, "orange")
        self.assertEqual(UserPreferences.model_validate({"accent": "orange"}).accent, "orange")

    def test_invalid_values_are_refused(self) -> None:
        for field, value in [
            ("theme", "system"), ("theme", 1), ("accent", "red"), ("accent", True),
            ("accent_color", "#fff"), ("accent_color", "ff6b9d"), ("accent_color", "#gggggg"), ("accent_color", 0xFF6B9D),
        ]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                UserPreferences.model_validate({field: value})

    def test_background_slots_round_trip_and_are_validated(self) -> None:
        with TemporaryDirectory() as folder:
            (Path(folder) / "user-one").mkdir()
            store = UserPreferencesStore(Path(folder))
            store.update("user-one", UserPreferences.model_validate({"background_dark": "#1A2b3C"}))
            saved = store.get("user-one")
            self.assertEqual((saved.background_dark, saved.background_light), ("#1A2b3C", None))
            store.update("user-one", UserPreferences.model_validate({"background_dark": None, "background_light": "#fafafa"}))
            saved = store.get("user-one")
            self.assertEqual((saved.background_dark, saved.background_light), (None, "#fafafa"))
        for field, value in [
            ("background_dark", "#fff"), ("background_light", "red"), ("background_dark", "#12345g"), ("background_light", 0x123456),
        ]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                UserPreferences.model_validate({field: value})

    def test_legacy_single_background_keys_are_ignored(self) -> None:
        with TemporaryDirectory() as folder:
            (Path(folder) / "user-one").mkdir()
            store = UserPreferencesStore(Path(folder))
            (Path(folder) / "user-one" / "preferences.json").write_text(
                '{"background_color": "#1a2b3c", "background_mode": "dark", "background_light": "#fafafa"}', encoding="utf-8")
            loaded = store.get("user-one")
            self.assertEqual((loaded.background_dark, loaded.background_light), (None, "#fafafa"))
            store.update("user-one", UserPreferences.model_validate({"background_color": "#000000", "background_mode": "light"}))
            self.assertNotIn("background_color", store._path("user-one").read_text(encoding="utf-8"))

    LEGACY_FILE = (
        '{"background_color": "#1a2b3c", "background_mode": "dark", "theme": "dark", "accent": "blue", '
        '"background_dark": "#101820", "notify_sound": true}\n'
    )

    def test_legacy_background_file_loads_without_being_rewritten(self) -> None:
        with TemporaryDirectory() as folder:
            (Path(folder) / "user-one").mkdir()
            store = UserPreferencesStore(Path(folder))
            path = Path(folder) / "user-one" / "preferences.json"
            path.write_text(self.LEGACY_FILE, encoding="utf-8")
            first = store.get("user-one")
            self.assertEqual((first.theme, first.accent, first.notify_sound), ("dark", "blue", True))
            self.assertEqual((first.background_dark, first.background_light), ("#101820", None))  # the per-theme slot stays
            self.assertEqual(store.get("user-one"), first)
            self.assertEqual(path.read_text(encoding="utf-8"), self.LEGACY_FILE)  # reading never migrates or rewrites

    def test_unrelated_update_keeps_the_other_fields_and_drops_only_the_obsolete_keys(self) -> None:
        import json

        with TemporaryDirectory() as folder:
            (Path(folder) / "user-one").mkdir()
            store = UserPreferencesStore(Path(folder))
            path = Path(folder) / "user-one" / "preferences.json"
            path.write_text(self.LEGACY_FILE, encoding="utf-8")
            store.update("user-one", UserPreferences.model_validate({"date_order": "ymd"}))
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved, {
                "theme": "dark", "accent": "blue", "background_dark": "#101820", "notify_sound": True, "date_order": "ymd",
            })
            reloaded = UserPreferencesStore(Path(folder)).get("user-one")  # a fresh store, as after a restart
            self.assertEqual((reloaded.theme, reloaded.accent, reloaded.background_dark, reloaded.date_order), ("dark", "blue", "#101820", "ymd"))
            self.assertTrue(reloaded.notify_sound)

    def test_no_file_gives_the_defaults_and_reading_creates_nothing(self) -> None:
        with TemporaryDirectory() as folder:
            (Path(folder) / "user-one").mkdir()
            store = UserPreferencesStore(Path(folder))
            loaded = store.get("user-one")
            self.assertEqual(loaded, UserPreferences())
            self.assertEqual((loaded.background_dark, loaded.background_light, loaded.theme), (None, None, None))
            self.assertFalse((Path(folder) / "user-one" / "preferences.json").exists())

    def test_invalid_obsolete_values_are_ignored_not_validated(self) -> None:
        with TemporaryDirectory() as folder:
            (Path(folder) / "user-one").mkdir()
            store = UserPreferencesStore(Path(folder))
            (Path(folder) / "user-one" / "preferences.json").write_text(
                '{"background_color": "not a colour", "background_mode": 7, "background_light": "#fafafa"}', encoding="utf-8")
            loaded = store.get("user-one")
            self.assertEqual((loaded.background_dark, loaded.background_light), (None, "#fafafa"))

    def test_defaults_are_unset(self) -> None:
        preferences = UserPreferences()
        self.assertEqual((preferences.theme, preferences.accent, preferences.accent_color), (None, None, None))


class UserPreferencesStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for user in ("user-one", "user-two"):
            (self.root / user).mkdir()
        self.store = UserPreferencesStore(self.root)
        self.path = self.root / "user-one" / "preferences.json"

    def test_missing_preferences_do_not_create_files(self) -> None:
        prefs = self.store.get("user-one")
        self.assertEqual(prefs.model_dump(), {
            "show_thinking": True, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "en", "agent_id": None,
            "default_llm_model": None, "default_stt_model": None, "stt_language": None, "stt_prompt": None, "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False,
        })
        self.assertEqual(prefs.model_fields_set, set())
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_early_voice_transcription_defaults_off_and_is_strict(self) -> None:
        self.assertIs(UserPreferences().early_voice_transcription, False)
        with self.assertRaises(ValidationError):
            UserPreferences(early_voice_transcription="yes")
        self.store.update("user-one", UserPreferences(early_voice_transcription=True))
        self.assertIs(self.store.get("user-one").early_voice_transcription, True)

    def test_paste_as_file_limits_default_to_none_allow_zero_and_are_strict(self) -> None:
        prefs = UserPreferences()
        self.assertIsNone(prefs.paste_as_file_chars)
        self.assertIsNone(prefs.paste_as_file_lines)
        self.assertEqual(UserPreferences(paste_as_file_chars=0, paste_as_file_lines=0).paste_as_file_chars, 0)
        large = UserPreferences(paste_as_file_chars=50_000_000, paste_as_file_lines=5_000_000)
        self.assertEqual((large.paste_as_file_chars, large.paste_as_file_lines), (50_000_000, 5_000_000))
        for key, bad in (("paste_as_file_chars", -1), ("paste_as_file_lines", -1),
                         ("paste_as_file_chars", "5000"), ("paste_as_file_lines", True), ("paste_as_file_chars", 1.5)):
            with self.assertRaises(ValidationError, msg=f"{key}={bad!r}"):
                UserPreferences(**{key: bad})
        self.store.update("user-one", UserPreferences(paste_as_file_chars=8000, paste_as_file_lines=0))
        saved = self.store.get("user-one")
        self.assertEqual((saved.paste_as_file_chars, saved.paste_as_file_lines), (8000, 0))

    def test_auto_fold_steps_defaults_on_and_is_strict(self) -> None:
        self.assertIs(UserPreferences().auto_fold_steps, True)
        for value in ("yes", 1, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                UserPreferences(auto_fold_steps=value)
        self.store.update("user-one", UserPreferences(auto_fold_steps=True))
        self.assertIs(self.store.get("user-one").auto_fold_steps, True)

    def test_show_agent_avatar_defaults_on_is_strict_and_partial_updates_keep_it(self) -> None:
        self.assertIs(UserPreferences().show_agent_avatar, True)
        for value in ("yes", 1, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                UserPreferences(show_agent_avatar=value)
        self.store.update("user-one", UserPreferences(show_agent_avatar=False))
        self.store.update("user-one", UserPreferences(language="es"))
        prefs = self.store.get("user-one")
        self.assertIs(prefs.show_agent_avatar, False)
        self.assertEqual(prefs.language, "es")
        self.store.update("user-one", UserPreferences(show_thinking=False))
        self.assertIs(self.store.get("user-one").show_agent_avatar, False)

    def test_associative_max_matches_validation_and_legacy_files(self) -> None:
        for good in (1, 20, 500, None):
            self.assertEqual(UserPreferences(associative_max_matches=good).associative_max_matches, good)
        for bad in (0, 3.5, "3", True):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                UserPreferences.model_validate({"associative_max_matches": bad})
        self.path.write_text('{"language": "es"}', encoding="utf-8")
        self.assertIsNone(self.store.get("user-one").associative_max_matches)
        self.store.update("user-one", UserPreferences(associative_max_matches=5))
        self.assertEqual(self.store.get("user-one").associative_max_matches, 5)

    def test_partial_updates_are_persistent_isolated_and_not_cached(self) -> None:
        other_process = UserPreferencesStore(self.root)
        self.store.update("user-one", UserPreferences(language="es"))
        other_process.update("user-one", UserPreferences(show_thinking=False))
        self.assertEqual(self.store.get("user-one").model_dump(exclude_unset=True), {
            "language": "es", "show_thinking": False,
        })
        self.assertEqual(other_process.get("user-one"), self.store.get("user-one"))
        self.assertEqual(self.store.get("user-two").model_fields_set, set())

    def test_invalid_user_paths_never_escape_configuration(self) -> None:
        for user in ("../user-one", "..\\user-one", "user-one/../user-two", "", "a" * 65, "missing"):
            with self.subTest(user=user), self.assertRaises(ValueError):
                self.store.update(user, UserPreferences(language="es"))
        self.assertFalse(self.path.exists())

    def test_resolved_paths_cannot_target_another_users_directory(self) -> None:
        other = self.root / "user-two" / "preferences.json"
        with patch("src.config.preferences.Path.resolve", return_value=other):
            with self.assertRaises(ValueError):
                self.store.get("user-one")

    def test_corrupt_storage_is_not_replaced_with_defaults(self) -> None:
        for content in (
            "invalid", "[]", '{"show_thinking": "false"}', '{"language": "fr"}',
            '{"language": null}', '{"show_thinking": null}', '{"agent_id": "../other"}',
            '{"agent_id": 123}', '{"unknown": true}',
        ):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertRaises(PreferencesError):
                    self.store.get("user-one")
                with self.assertRaises(PreferencesError):
                    self.store.update("user-one", UserPreferences(language="en"))
                self.assertEqual(self.path.read_text(encoding="utf-8"), content)

    def test_failed_replace_preserves_previous_file_and_cleans_temporary(self) -> None:
        self.store.update("user-one", UserPreferences(language="es"))
        with patch("src.utils.files.Path.replace", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(PreferencesError, "permissions"):
                self.store.update("user-one", UserPreferences(show_thinking=False))
        self.assertEqual(self.store.get("user-one").model_dump(exclude_unset=True), {"language": "es"})
        self.assertEqual(sorted(path.name for path in self.path.parent.iterdir()), [
            "preferences.json", "preferences.lock",
        ])

    def test_failed_lock_reports_actionable_error_without_mutating_preferences(self) -> None:
        with patch("src.config.preferences.exclusive_file_lock", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(PreferencesError, "lock"):
                self.store.update("user-one", UserPreferences(language="es"))
        self.assertFalse(self.path.exists())

    def test_independent_store_instances_serialize_thread_updates(self) -> None:
        def update(field: str) -> None:
            store = UserPreferencesStore(self.root)
            store.update("user-one", UserPreferences.model_validate({
                field: {"language": "es", "show_thinking": False, "agent_id": "agent-b"}[field],
            }))

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(update, ("language", "show_thinking", "agent_id")))
        self.assertEqual(self.store.get("user-one").model_dump(), {
            "show_thinking": False, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "es", "agent_id": "agent-b",
            "default_llm_model": None, "default_stt_model": None, "stt_language": None, "stt_prompt": None, "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False,
        })

    def test_concurrent_process_updates_preserve_other_fields(self) -> None:
        with ProcessPoolExecutor(max_workers=3, mp_context=multiprocessing.get_context("spawn")) as pool:
            tasks = [
                pool.submit(_update_in_process, self.root, field, value)
                for field, value in (("language", "es"), ("show_thinking", False), ("agent_id", "agent-b"))
            ]
            for task in tasks:
                task.result(timeout=60)
        self.assertEqual(self.store.get("user-one").model_dump(), {
            "show_thinking": False, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "es", "agent_id": "agent-b",
            "default_llm_model": None, "default_stt_model": None, "stt_language": None, "stt_prompt": None, "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False,
        })

    def test_user_yaml_and_favorites_are_not_rewritten(self) -> None:
        files = {
            "user.yaml": "# Preserve comments\nid: user-one\n",
            "openrouter-favorites.json": '{"model_ids":["vendor/model"]}\n',
        }
        for name, content in files.items():
            (self.path.parent / name).write_text(content, encoding="utf-8")
        self.store.update("user-one", UserPreferences(language="es"))
        for name, content in files.items():
            self.assertEqual((self.path.parent / name).read_text(encoding="utf-8"), content)


class UserPreferencesWebTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.users = {
            user: UserConfig(max_level="admin", 
                id=user, name=user, language=language, provider=ProviderConfig(name="openrouter"),
                password_hash=TEST_PASSWORD_HASH, agents=agents,
            )
            for user, language, agents in (
                ("user-one", "es-ES", ["agent-a", "agent-b"]),
                ("user-two", "en", ["agent-c"]),
                ("no-agents", "en", []),
            )
        }
        for user in self.users:
            (self.root / user).mkdir()
        root_patch = patch("src.service.chat.CONFIG_DIR", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)

        def load_user(user_id: str) -> UserConfig:
            if user_id not in self.users:
                raise FileNotFoundError(user_id)
            return self.users[user_id]

        user_patch = patch("src.service.chat.load_user", side_effect=load_user)
        user_patch.start()
        self.addCleanup(user_patch.stop)
        agent_patch = patch(
            "src.service.chat.load_agent_config",
            side_effect=lambda user, agent: AgentConfig(id=agent, name=agent),
        )
        self.load_agent_config = agent_patch.start()
        self.addCleanup(agent_patch.stop)
        self.factory = Mock()
        self.service = ChatService(agent_factory=self.factory)
        self.client = TestClient(create_app(self.service))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        login(self.client, "user-one")
        self.url = "/api/preferences"
        self.path = self.root / "user-one" / "preferences.json"

    @staticmethod
    def _plain(body: dict) -> dict:
        """The preferences without the read-only application `limits` object."""
        limits = body["limits"]
        assert set(limits) == {"soul_chars", "memory_chars", "user_chars"}
        return {key: value for key, value in body.items() if key not in ("limits", "defaults")}

    def test_orchestrator_preferences_round_trip_and_core_agent_must_exist(self) -> None:
        response = self.client.patch(self.url, json={"orchestrator": True, "core_agent_id": "agent-b"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()["orchestrator"], response.json()["core_agent_id"]), (True, "agent-b"))
        self.assertEqual(self.client.patch(self.url, json={"core_agent_id": "agent-c"}).status_code, 404)  # not owned
        self.assertEqual(self.client.patch(self.url, json={"core_agent_id": "ghost"}).status_code, 404)
        self.assertEqual(self.client.patch(self.url, json={"orchestrator": "yes"}).status_code, 422)
        self.assertEqual(self.client.get(self.url).json()["core_agent_id"], "agent-b")
        cleared = self.client.patch(self.url, json={"orchestrator": None, "core_agent_id": None}).json()
        self.assertEqual((cleared["orchestrator"], cleared["core_agent_id"]), (None, None))

    def test_openrouter_levels_round_trip_and_are_validated(self) -> None:
        self.assertIsNone(self.client.get(self.url).json()["openrouter_levels"])
        saved = self.client.patch(self.url, json={"openrouter_levels": {"mode": "percent", "red_below": 15, "orange_below": 40}})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["openrouter_levels"], {"mode": "percent", "red_below": 15.0, "orange_below": 40.0})
        self.assertEqual(self.client.get(self.url).json()["openrouter_levels"]["orange_below"], 40.0)
        for bad in ({"mode": "euros"}, {"red_below": -1}, {"red_below": "5"}, {"red_below": 30, "orange_below": 10},
                    {"mode": "percent", "orange_below": 101}, {"red_below": True}, {"extra": 1}):
            self.assertEqual(self.client.patch(self.url, json={"openrouter_levels": bad}).status_code, 422, bad)
        self.assertEqual(self.client.get(self.url).json()["openrouter_levels"]["mode"], "percent")
        self.assertEqual(self.client.patch(self.url, json={"openrouter_levels": None}).json()["openrouter_levels"], None)

    def test_dreams_show_hidden_defaults_off_round_trips_and_is_strict(self) -> None:
        self.assertIs(self.client.get(self.url).json()["dreams_show_hidden"], False)
        self.assertIs(self.client.patch(self.url, json={"dreams_show_hidden": True}).json()["dreams_show_hidden"], True)
        self.assertIs(self.client.get(self.url).json()["dreams_show_hidden"], True)
        for bad in ("yes", 1, None):
            self.assertEqual(self.client.patch(self.url, json={"dreams_show_hidden": bad}).status_code, 422, bad)
        self.assertIs(self.client.get(self.url).json()["dreams_show_hidden"], True)

    def test_notify_sound_defaults_off_round_trips_and_is_strict(self) -> None:
        self.assertIs(self.client.get(self.url).json()["notify_sound"], False)
        self.assertIs(self.client.patch(self.url, json={"notify_sound": True}).json()["notify_sound"], True)
        self.assertIs(self.client.get(self.url).json()["notify_sound"], True)
        for bad in ("yes", 1, None):
            self.assertEqual(self.client.patch(self.url, json={"notify_sound": bad}).status_code, 422, bad)
        self.assertIs(self.client.get(self.url).json()["notify_sound"], True)

    def test_usage_meter_toggles_default_off_round_trip_and_are_strict(self) -> None:
        body = self.client.get(self.url).json()
        self.assertEqual([body[k] for k in ("usage_show_openrouter", "usage_show_claude", "usage_show_chatgpt")], [False] * 3)
        saved = self.client.patch(self.url, json={"usage_show_openrouter": True, "usage_show_chatgpt": True}).json()
        self.assertEqual([saved[k] for k in ("usage_show_openrouter", "usage_show_claude", "usage_show_chatgpt")], [True, False, True])
        self.assertTrue(self.client.get(self.url).json()["usage_show_openrouter"])
        for bad in ("yes", 1, None):
            self.assertEqual(self.client.patch(self.url, json={"usage_show_claude": bad}).status_code, 422, bad)
        self.assertTrue(self.client.get(self.url).json()["usage_show_chatgpt"])  # a refused patch changes nothing

    def test_openrouter_usage_route_no_key_ok_unauthorized_and_cache(self) -> None:
        url = "/api/openrouter/usage"
        with patch("src.service.chat.get_secret", return_value=""):
            self.assertEqual(self.client.get(url).json(), {"available": False, "reason": "no_key"})
        ok = {"available": True, "provider": "openrouter", "label": "OpenRouter", "credits_remaining": 12.5}
        denied = {"available": False, "reason": "unauthorized"}
        with patch("src.service.chat.openrouter_fetch_usage", side_effect=[denied, ok, {"available": True, "credits_remaining": 1}]) as fetch, \
                patch("src.service.chat.get_secret", return_value="placeholder-key") as secret:
            self.assertEqual(self.client.get(url).json(), denied)        # a failure is not cached
            self.assertEqual(self.client.get(url).json(), ok)
            self.assertEqual(self.client.get(url).json(), ok)            # served from the 60 s cache
        self.assertEqual(fetch.call_count, 2)
        fetch.assert_called_with("placeholder-key")
        self.assertTrue(secret.call_args[0][0].startswith("OPENROUTER_API_KEY"))

    def test_openrouter_usage_route_needs_a_login(self) -> None:
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/openrouter/usage").status_code, 401)

    def test_defaults_use_yaml_language_and_first_owned_agent(self) -> None:
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._plain(response.json()), {
            "show_thinking": True, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "es", "agent_id": "agent-a",
            "default_llm_model": "openai/gpt-4o-mini", "default_stt_model": "openai/whisper-large-v3-turbo", "stt_language": None, "stt_prompt": None,
            "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False, "orchestrator_default": False,
        })
        self.assertFalse(self.path.exists())
        self.factory.assert_not_called()

    def test_updates_are_visible_to_another_service_and_survive_restart(self) -> None:
        telegram = ChatService(agent_factory=Mock())
        self.assertEqual(telegram.get_preferences("user-one")["language"], "es")
        response = self.client.patch(self.url, json={"language": "en", "agent_id": "agent-b"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(telegram.get_preferences("user-one"), response.json())
        telegram.update_preferences("user-one", UserPreferences(show_thinking=False))
        self.assertEqual(self._plain(self.client.get(self.url).json()), {
            "show_thinking": False, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "en", "agent_id": "agent-b",
            "default_llm_model": "openai/gpt-4o-mini", "default_stt_model": "openai/whisper-large-v3-turbo", "stt_language": None, "stt_prompt": None,
            "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False, "orchestrator_default": False,
        })
        self.assertEqual(ChatService().get_preferences("user-one"), self.client.get(self.url).json())

    def test_unset_fields_still_follow_yaml_and_null_resets_agent_selection(self) -> None:
        self.client.patch(self.url, json={"show_thinking": False})
        self.users["user-one"].language = "en-US"
        self.users["user-one"].agents.reverse()
        self.assertEqual(self._plain(self.client.get(self.url).json()), {
            "show_thinking": False, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "en", "agent_id": "agent-b",
            "default_llm_model": "openai/gpt-4o-mini", "default_stt_model": "openai/whisper-large-v3-turbo", "stt_language": None, "stt_prompt": None,
            "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False, "orchestrator_default": False,
        })
        self.client.patch(self.url, json={"agent_id": "agent-a"})
        response = self.client.patch(self.url, json={"agent_id": None})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["agent_id"], "agent-b")

    def test_approval_timeout_minutes_round_trip_zero_bounds_and_reset(self) -> None:
        body = self.client.get(self.url).json()
        self.assertIsNone(body.get("approval_timeout_minutes"))
        self.assertEqual(self.service.get_preferences("user-one")["defaults"]["approval_timeout_minutes"]["min"], 0)
        for good in (0, 1, 60, 7 * 24 * 60, 365 * 24 * 60):
            with self.subTest(value=good):
                response = self.client.patch(self.url, json={"approval_timeout_minutes": good})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["approval_timeout_minutes"], good)
        self.assertEqual(self.service._approval_timeout_seconds("user-one"), 365 * 24 * 3600.0)
        self.client.patch(self.url, json={"approval_timeout_minutes": 0})
        self.assertEqual(self.service._approval_timeout_seconds("user-one"), 0.0)
        self.assertIsNone(self.service._approval_timeout_seconds("user-two"), "another user keeps the default")
        for bad in (-1, 2.5, "3", True):
            with self.subTest(value=bad):
                self.assertEqual(self.client.patch(self.url, json={"approval_timeout_minutes": bad}).status_code, 422)
        self.assertEqual(self.client.patch(self.url, json={"approval_timeout_minutes": None}).status_code, 200)
        self.assertIsNone(self.service._approval_timeout_seconds("user-one"))

    def test_associative_max_matches_round_trip_bounds_and_reset(self) -> None:
        self.assertIsNone(self.client.get(self.url).json()["associative_max_matches"])
        response = self.client.patch(self.url, json={"associative_max_matches": 7})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["associative_max_matches"], 7)
        self.assertEqual(self.service.get_preferences("user-one")["associative_max_matches"], 7)
        login(self.client, "user-two")
        self.assertIsNone(self.client.get(self.url).json()["associative_max_matches"])
        login(self.client, "user-one")
        for bad in (0, -1, 2.5, "3", True):
            with self.subTest(value=bad):
                self.assertEqual(self.client.patch(self.url, json={"associative_max_matches": bad}).status_code, 422)
        self.assertEqual(self.client.patch(self.url, json={"associative_max_matches": 500}).status_code, 200)
        self.client.patch(self.url, json={"associative_max_matches": 7})
        self.assertEqual(self.client.get(self.url).json()["associative_max_matches"], 7)
        response = self.client.patch(self.url, json={"associative_max_matches": None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["associative_max_matches"])

    def test_preferences_are_scoped_to_cookie_user(self) -> None:
        self.client.patch(self.url, json={"language": "en", "show_thinking": False, "agent_id": "agent-b"})
        login(self.client, "user-two")
        self.assertEqual(self._plain(self.client.get(self.url).json()), {
            "show_thinking": True, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "en", "agent_id": "agent-c",
            "default_llm_model": "openai/gpt-4o-mini", "default_stt_model": "openai/whisper-large-v3-turbo", "stt_language": None, "stt_prompt": None,
            "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False, "orchestrator_default": False,
        })
        self.client.patch(self.url, json={"language": "es"})
        login(self.client, "user-one")
        self.assertEqual(self._plain(self.client.get(self.url).json()), {
            "show_thinking": False, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "en", "agent_id": "agent-b",
            "default_llm_model": "openai/gpt-4o-mini", "default_stt_model": "openai/whisper-large-v3-turbo", "stt_language": None, "stt_prompt": None,
            "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False, "orchestrator_default": False,
        })

    def test_foreign_or_missing_agent_is_rejected_before_preferences_are_changed(self) -> None:
        self.client.patch(self.url, json={"language": "en"})
        for agent in ("agent-c", "missing"):
            with self.subTest(agent=agent):
                response = self.client.patch(self.url, json={"agent_id": agent, "show_thinking": False})
                self.assertEqual(response.status_code, 404)
                self.assertEqual(self._plain(self.service.get_preferences("user-one")), {
                    "show_thinking": True, "show_agent_avatar": True, "auto_fold_steps": True, "early_voice_transcription": False, "paste_as_file_chars": None, "paste_as_file_lines": None, "language": "en", "agent_id": "agent-a",
                    "default_llm_model": "openai/gpt-4o-mini", "default_stt_model": "openai/whisper-large-v3-turbo", "stt_language": None, "stt_prompt": None,
            "associative_max_matches": None, "associative_palace_slots": None, "compaction_trigger_percent": None, "disposable_retention_days": None,
            "orchestrator": None, "default_agent_id": None, "core_agent_id": None, "avatar_style": "circle", "approval_mode": None, "approval_timeout_minutes": None, "approval_review_prompt": None, "theme": None, "accent": None, "accent_color": None, "background_dark": None, "background_light": None, "date_order": None, "time_format": None, "openrouter_levels": None, "usage_show_openrouter": False, "usage_show_claude": False, "usage_show_chatgpt": False, "notify_sound": False, "dreams_show_hidden": False, "orchestrator_default": False,
                })
        self.users["user-one"].agents = ["agent-a"]
        def load_agent(user: str, agent: str) -> AgentConfig:
            if agent == "agent-a":
                return AgentConfig(id=agent, name=agent)
            raise FileNotFoundError("missing config")

        self.load_agent_config.side_effect = load_agent
        response = self.client.patch(self.url, json={"agent_id": "agent-b", "show_thinking": False})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(UserPreferencesStore(self.root).get("user-one").model_dump(exclude_unset=True), {
            "language": "en",
        })

    def test_removed_saved_agent_is_an_explicit_error_and_can_be_reselected(self) -> None:
        self.client.patch(self.url, json={"agent_id": "agent-b"})
        self.users["user-one"].agents.remove("agent-b")
        self.assertEqual(self.client.get(self.url).status_code, 404)
        original = self.path.read_text(encoding="utf-8")
        self.assertEqual(self.client.patch(self.url, json={"language": "en"}).status_code, 404)
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)
        response = self.client.patch(self.url, json={"agent_id": "agent-a"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["agent_id"], "agent-a")

    def test_no_agents_is_represented_explicitly_without_building_an_agent(self) -> None:
        login(self.client, "no-agents")
        self.assertEqual(self.client.get(self.url).json()["agent_id"], None)
        self.assertEqual(self.client.patch(self.url, json={"language": "es"}).status_code, 200)
        self.factory.assert_not_called()

    def test_invalid_fields_and_coercions_are_rejected(self) -> None:
        for body in (
            {"show_thinking": "false"}, {"show_thinking": 0}, {"show_thinking": None},
            {"show_agent_avatar": "yes"}, {"show_agent_avatar": 1}, {"show_agent_avatar": None},
            {"auto_fold_steps": "yes"}, {"auto_fold_steps": 1}, {"auto_fold_steps": None},
            {"language": "fr"}, {"language": "es-ES"}, {"language": None},
            {"agent_id": "../agent-a"}, {"agent_id": "..\\agent-a"}, {"agent_id": ""},
            {"agent_id": 123}, {"user_id": "user-two"}, {"unexpected": True},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.client.patch(self.url, json=body).status_code, 422)
        self.assertFalse(self.path.exists())

    def test_unauthenticated_or_unknown_users_cannot_read_or_write_preferences(self) -> None:
        for user in (None, "missing", "..\\user-two"):
            with self.subTest(user=user):
                self.client.cookies.clear()
                if user is not None:
                    self.client.cookies.set("recall_user", user)
                self.assertEqual(self.client.get(self.url).status_code, 401)
                self.assertEqual(self.client.patch(self.url, json={"language": "es"}).status_code, 401)
                if user is not None:
                    response = self.client.post(
                        "/api/login", json={"user_id": user, "password": "test-password-123"},
                    )
                    self.assertEqual(response.status_code, 401)
        self.assertFalse(self.path.exists())

    def test_corrupt_preferences_produce_logged_http_errors_without_replacing_file(self) -> None:
        self.path.write_text("invalid", encoding="utf-8")
        with self.assertLogs("recall.web", level="ERROR"):
            self.assertEqual(self.client.get(self.url).status_code, 500)
            self.assertEqual(self.client.patch(self.url, json={"language": "es"}).status_code, 500)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "invalid")

    def test_write_failures_are_reported_without_claiming_success(self) -> None:
        with patch("src.utils.files.Path.replace", side_effect=PermissionError("denied")):
            with self.assertLogs("recall.web", level="ERROR"):
                response = self.client.patch(self.url, json={"language": "en"})
        self.assertEqual(response.status_code, 500)
        self.assertIn("permisos", response.json()["detail"])
        self.assertFalse(self.path.exists())

    def test_settings_do_not_touch_agent_execution_or_chat_state(self) -> None:
        slot = self.service._slot("user-one", "agent-a")
        slot.agent = Mock()
        slot.agent.chat_id = "existing-chat"
        response = self.client.patch(self.url, json={
            "agent_id": "agent-b", "show_thinking": False, "language": "en",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(slot.agent.chat_id, "existing-chat")
        slot.agent.assert_not_called()
        self.factory.assert_not_called()

    def test_api_reads_a_legacy_background_file_without_rewriting_it(self) -> None:
        legacy = '{"background_color": "#1a2b3c", "background_mode": "dark", "theme": "light", "background_light": "#fafafa"}\n'
        self.path.write_text(legacy, encoding="utf-8")
        body = self.client.get(self.url).json()
        self.assertEqual((body["theme"], body["background_light"], body["background_dark"]), ("light", "#fafafa", None))
        self.assertNotIn("background_color", body)
        self.assertNotIn("background_mode", body)
        self.assertEqual(self.path.read_text(encoding="utf-8"), legacy)

    def test_api_without_a_file_answers_the_defaults_and_writes_nothing(self) -> None:
        self.assertFalse(self.path.exists())
        body = self.client.get(self.url).json()
        self.assertEqual((body["theme"], body["background_dark"], body["background_light"]), (None, None, None))
        self.assertFalse(self.path.exists())

    def test_api_patch_with_old_client_keys_applies_only_the_supported_setting(self) -> None:
        import json

        self.path.write_text('{"theme": "dark", "accent": "green", "background_dark": "#101820", "notify_sound": true}\n', encoding="utf-8")
        response = self.client.patch(self.url, json={"background_color": "#000000", "background_mode": "light", "background_light": "#fafafa"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertNotIn("background_color", body)
        self.assertNotIn("background_mode", body)
        self.assertEqual((body["background_light"], body["background_dark"], body["theme"], body["accent"]), ("#fafafa", "#101820", "dark", "green"))
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"theme": "dark", "accent": "green", "background_dark": "#101820", "notify_sound": True, "background_light": "#fafafa"})
        again = self.client.get(self.url).json()  # a reload sees the same thing
        self.assertEqual((again["background_light"], again["background_dark"], again["notify_sound"]), ("#fafafa", "#101820", True))

    def test_api_patch_with_only_old_client_keys_changes_nothing_that_matters(self) -> None:
        self.path.write_text('{"background_dark": "#101820", "accent": "blue"}\n', encoding="utf-8")
        response = self.client.patch(self.url, json={"background_color": "#000000", "background_mode": "dark"})
        self.assertEqual(response.status_code, 200, response.text)
        body = self.client.get(self.url).json()
        self.assertEqual((body["background_dark"], body["background_light"], body["accent"]), ("#101820", None, "blue"))
        self.assertNotIn("background_color", self.path.read_text(encoding="utf-8"))

    def test_per_theme_backgrounds_survive_unrelated_patches_and_are_per_user(self) -> None:
        self.client.patch(self.url, json={"background_dark": "#101820", "background_light": "#fafafa"})
        self.client.patch(self.url, json={"time_format": "12h"})
        self.client.patch(self.url, json={"background_dark": None})  # reset one theme only
        body = self.client.get(self.url).json()
        self.assertEqual((body["background_dark"], body["background_light"], body["time_format"]), (None, "#fafafa", "12h"))
        other = TestClient(self.client.app)
        other.__enter__()
        self.addCleanup(other.__exit__, None, None, None)
        login(other, "user-two")
        self.assertEqual((other.get(self.url).json()["background_light"]), None)  # another user does not inherit it


if __name__ == "__main__":
    unittest.main()

    def test_usage_route_uses_the_users_key_and_caches_only_successes(self) -> None:
        answers = [{"available": False, "reason": "unreachable"}, {"available": True, "provider": "openrouter"}]
        with patch("src.service.chat.openrouter_fetch_usage", side_effect=answers + [{"available": True}]) as fetch, \
                patch("src.service.chat.get_secret", return_value="placeholder-key") as secret:
            self.assertEqual(self.client.get("/api/openrouter/usage").json()["reason"], "unreachable")
            self.assertTrue(self.client.get("/api/openrouter/usage").json()["available"])
            self.assertTrue(self.client.get("/api/openrouter/usage").json()["available"])  # cached
        self.assertEqual(fetch.call_count, 2)
        fetch.assert_called_with("placeholder-key")
        secret.assert_called_with("OPENROUTER_API_KEY")

    def test_usage_route_without_a_key_reports_no_key(self) -> None:
        with patch("src.service.chat.get_secret", return_value=""):
            self.assertEqual(self.client.get("/api/openrouter/usage").json(), {"available": False, "reason": "no_key"})

    def test_usage_route_needs_a_login(self) -> None:
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/openrouter/usage").status_code, 401)
