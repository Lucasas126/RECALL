"""Saved Git project shortcuts over HTTP: access contract, idempotence, no persisted Git state, offline removal."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("RECALL_SESSION_SECRET", "x")

from fastapi.testclient import TestClient

from src.config.git_pins import MAX_PINS
from tests.files.test_file_panel_api import AGENT, PanelFixture
from tests.files.test_git_projects import GIT, Session, git
from tests.support.auth_helpers import login

URL = "/api/files/git/pins"


@unittest.skipUnless(GIT, "git is not installed")
class PinsApiTests(PanelFixture):
    def setUp(self) -> None:
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.audit = self.tmp / "audit.jsonl"
        self.sessions["user-a"] = {"atlas": Session(self.work, self.audit)}
        for name in ("proj", "other"):
            repo = self.work / name
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
        (self.work / "plain").mkdir()
        self.grant()

    def grant(self, backend: str = "atlas") -> None:
        self.client.post("/api/files/grant", params={"agent": AGENT}, json={"backend": backend})

    def add(self, path: str = "proj", root: str = "backend:atlas", client=None):
        return (client or self.client).post(URL, params={"agent": AGENT}, json={"root": root, "path": path})

    def listed(self, client=None):
        return (client or self.client).get(URL, params={"agent": AGENT})

    def remove(self, path: str = "proj", root: str = "backend:atlas", client=None):
        return (client or self.client).delete(URL, params={"agent": AGENT, "root": root, "path": path})

    def stored(self, user: str = "user-a") -> str:
        file = self.service.git_pins.root / user / "git-project-pins.json"
        return file.read_text(encoding="utf-8") if file.exists() else ""

    # ------------------------------------------------------------------ add
    def test_add_saves_after_discovery_and_is_idempotent(self) -> None:
        first = self.add()
        self.assertEqual((first.status_code, first.json()), (200, {"root": "backend:atlas", "path": "proj", "created": True}))
        second = self.add("./proj/")
        self.assertEqual((second.status_code, second.json()["created"], second.json()["path"]), (200, False, "proj"))
        self.assertEqual(self.listed().json()["pins"], [{"root": "backend:atlas", "path": "proj", "granted": True}])
        self.assertIn("file_panel_git_root", self.audit.read_text(encoding="utf-8"))

    def test_add_needs_the_grant_and_saves_nothing(self) -> None:
        self.grants._grants.clear()
        denied = self.add()
        self.assertEqual((denied.status_code, denied.json()), (403, {"error": "approval_required", "backend": "atlas"}))
        self.assertEqual(self.stored(), "")

    def test_add_refuses_what_discovery_refuses(self) -> None:
        for path, code in (("plain", "not_git_repository"), ("missing", "not_found")):
            with self.subTest(path=path):
                response = self.add(path)
                self.assertEqual(response.json().get("code"), code)
        self.assertEqual(self.add("../up").status_code, 400)
        self.assertEqual(self.add("/abs").status_code, 400)
        self.assertEqual(self.add(root="notes").status_code, 400)
        self.assertEqual(self.add(root="backend:ghost").status_code, 404)
        self.assertEqual(self.stored(), "")

    def test_add_a_subfolder_of_a_project_is_refused(self) -> None:
        (self.work / "proj" / "sub").mkdir()
        self.assertEqual(self.add("proj/sub").json().get("code"), "not_project_root")
        self.assertEqual(self.stored(), "")

    def test_add_never_grants_other_backends(self) -> None:
        self.sessions["user-a"]["second"] = Session(self.work, self.audit)
        self.assertEqual(self.add(root="backend:second").status_code, 403)
        self.assertEqual(self.stored(), "")

    def test_stored_file_has_only_the_identity(self) -> None:
        self.add()
        text = self.stored()
        for secret in ("main", "refs", "head", "branch", "granted", "sid", "commit"):
            self.assertNotIn(secret, text.lower())
        self.assertEqual(text.replace(" ", "").replace("\n", ""),
                         '{"pins":[{"agent":"example_agent","backend":"atlas","path":"proj"}]}')

    def test_the_limit_is_a_conflict_not_a_crash(self) -> None:
        for number in range(MAX_PINS):
            self.service.git_pins.add("user-a", AGENT, "atlas", f"p{number}")
        full = self.add()
        self.assertEqual((full.status_code, full.json()["code"]), (409, "git_pins_full"))
        self.assertEqual(self.add("proj").status_code, 409)

    # ------------------------------------------------------------------ list
    def test_list_is_empty_by_default_and_needs_no_backend(self) -> None:
        with patch("src.service.files.FilePanel._run", side_effect=AssertionError("backend contacted")):
            self.assertEqual(self.listed().json(), {"pins": [], "hidden": 0})

    def test_list_does_not_contact_backends_and_shows_the_grant_state(self) -> None:
        self.add()
        self.add("other")
        self.grants._grants.clear()
        audit_before = self.audit.read_text(encoding="utf-8")
        with patch("src.service.files.FilePanel._run", side_effect=AssertionError("backend contacted")):
            body = self.listed().json()
        self.assertEqual(body["pins"], [{"root": "backend:atlas", "path": "proj", "granted": False},
                                        {"root": "backend:atlas", "path": "other", "granted": False}])
        self.assertEqual(self.audit.read_text(encoding="utf-8"), audit_before)

    def test_list_hides_pins_of_backends_the_agent_no_longer_has(self) -> None:
        self.add()
        self.service.git_pins.add("user-a", AGENT, "gone", "x")
        self.sessions["user-a"] = {}
        self.assertEqual(self.listed().json(), {"pins": [], "hidden": 2})

    def test_list_is_per_user_and_per_agent(self) -> None:
        self.add()
        self.service.git_pins.add("user-a", "second_agent", "atlas", "elsewhere")
        self.assertEqual([p["path"] for p in self.listed().json()["pins"]], ["proj"])
        other = TestClient(self.app)
        other.__enter__()
        self.addCleanup(other.__exit__, None, None, None)
        login(other, "user-b")
        self.assertEqual(self.listed(other).json(), {"pins": [], "hidden": 0})
        self.assertEqual(self.add(client=other).status_code, 404)  # no such backend for them
        self.assertEqual(self.stored("user-b"), "")

    def test_login_is_required(self) -> None:
        anonymous = TestClient(self.app)
        self.assertEqual(anonymous.get(URL, params={"agent": AGENT}).status_code, 401)
        self.assertEqual(anonymous.post(URL, params={"agent": AGENT}, json={"root": "backend:atlas", "path": "proj"}).status_code, 401)
        self.assertEqual(anonymous.delete(URL, params={"agent": AGENT, "root": "backend:atlas", "path": "proj"}).status_code, 401)

    # ------------------------------------------------------------------ remove
    def test_remove_is_idempotent_and_works_offline_and_ungranted(self) -> None:
        self.add()
        self.grants._grants.clear()
        self.sessions["user-a"] = {}
        with patch("src.service.files.FilePanel._run", side_effect=AssertionError("backend contacted")):
            first = self.remove("./proj")
            second = self.remove()
        self.assertEqual((first.status_code, first.json()["removed"]), (200, True))
        self.assertEqual((second.status_code, second.json()["removed"]), (200, False))
        self.assertEqual(self.service.git_pins.list("user-a", AGENT), [])

    def test_remove_only_touches_the_callers_own_list(self) -> None:
        self.add()
        other = TestClient(self.app)
        other.__enter__()
        self.addCleanup(other.__exit__, None, None, None)
        login(other, "user-b")
        self.assertFalse(self.remove(client=other).json()["removed"])
        self.assertEqual(self.service.git_pins.list("user-a", AGENT), [("atlas", "proj")])

    def test_remove_validates_the_identity(self) -> None:
        self.assertEqual(self.remove("../x").status_code, 400)
        self.assertEqual(self.remove(root="notes").status_code, 400)
        self.assertEqual(self.remove(root="backend:Bad Name").status_code, 400)

    def test_body_is_strict(self) -> None:
        response = self.client.post(URL, params={"agent": AGENT}, json={"root": "backend:atlas", "path": "proj", "x": 1})
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
