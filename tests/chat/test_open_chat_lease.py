from __future__ import annotations

from unittest.mock import patch

from tests.tasks import test_service_steering as steering


class OpenChatLeaseTests(steering.SteeringFixture):
    """Several pages (split-view panes, tabs) list with their own `keep`: one must not prune the other's empty chat."""

    def setUp(self) -> None:
        super().setUp()
        self.key = ("user-one", "agent-one")
        self.source = self.sources[self.key]
        self.now = 1000.0
        patcher = patch("src.service.chat.monotonic", side_effect=lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        # the fixture's own chat was just created and is held for the page that asked for it; these tests start without one
        self.service._slot(*self.key).open_leases.pop("created", None)

    def _list(self, keep: str | None, page: str | None = None) -> list[str]:
        return [chat["id"] for chat in self.service.list_chats("user-one", "agent-one", keep, page=page)]

    def test_other_page_does_not_prune_a_leased_empty_chat(self) -> None:
        pane_a = self.source.create()
        self._list(pane_a)  # pane A polls with its own chat
        pane_b = self.source.create()
        self._list(pane_b)  # pane B polls: A is not its keep but A's lease is fresh
        self.assertIn(pane_a, self._list(pane_b))
        self.assertIn(pane_b, self._list(pane_a))

    def test_abandoned_empty_chat_is_pruned_after_the_lease(self) -> None:
        gone = self.source.create()
        self._list(gone)
        other = self.source.create()
        self.now += 119
        self.assertIn(gone, self._list(other))
        self.now += 121  # nobody renewed it
        self.assertNotIn(gone, self._list(other))
        self.assertEqual(self.source.chats(), [other])

    def test_each_poll_renews_the_lease(self) -> None:
        chat = self.source.create()
        self._list(chat)
        other = self.source.create()
        for _ in range(4):
            self._list(chat)
            self.now += 100
            self.assertIn(chat, self._list(other))

    def test_unleased_empty_chat_is_still_pruned_at_once(self) -> None:
        stray, other = self.source.create(), self.source.create()
        self.assertNotIn(stray, self._list(other))

    def test_explicit_delete_works_on_a_leased_chat(self) -> None:
        chat = self.source.create()
        self._list(chat)
        self.service.delete_chat("user-one", "agent-one", chat)
        self.assertEqual(self.source.chats(), [])
        self._list(None)
        self.assertEqual(self.source.chats(), [])

    def test_creating_a_chat_spares_another_pages_leased_empty_chat(self) -> None:
        chat = self.source.create()
        self._list(chat)
        self.service.create_chat("user-one", "agent-one")
        self.assertIn(chat, self.source.chats())

    def test_a_page_that_moves_to_another_chat_releases_the_previous_one(self) -> None:
        first = self.source.create()
        self._list(first, page="p1")
        second = self.source.create()
        self._list(second, page="p1")  # same pane opened another chat: the first is abandoned
        other = self.source.create()
        self.assertNotIn(first, self._list(other, page="p2"))
        self.assertIn(second, self._list(other, page="p2"))

    def test_a_just_created_chat_is_held_until_the_lease_ends_and_the_next_one_replaces_it(self) -> None:
        first = self.service.create_chat("user-one", "agent-one")["id"]
        self.assertIn(first, self._list(None))  # no page has named it yet
        self.now += 121
        self.assertNotIn(first, self._list(None))
        second = self.service.create_chat("user-one", "agent-one")["id"]
        third = self.service.create_chat("user-one", "agent-one")["id"]
        self.assertNotIn(second, self._list(None))
        self.assertIn(third, self._list(None))

    def test_deleting_a_just_created_chat_works(self) -> None:
        chat = self.service.create_chat("user-one", "agent-one")["id"]
        self.service.delete_chat("user-one", "agent-one", chat)
        self.assertNotIn(chat, self.source.chats())

    # a create request can name the page that will open the chat: the lease starts with the chat, no list needed

    def test_create_with_page_holds_the_chat_against_a_newer_create_and_lists(self) -> None:
        mine = self.service.create_chat("user-one", "agent-one", page="pane-new")["id"]
        other = self.service.create_chat("user-one", "agent-one")["id"]  # replaces the "created" holder, not the page's
        self.assertIn(mine, self._list(other))
        self.assertIn(mine, self._list(None))

    def test_create_without_page_is_unchanged(self) -> None:
        first = self.service.create_chat("user-one", "agent-one")["id"]
        second = self.service.create_chat("user-one", "agent-one")["id"]
        self.assertNotIn(first, self._list(second))

    def test_page_lease_lapses_and_is_replaced_by_the_next_create_of_that_page(self) -> None:
        first = self.service.create_chat("user-one", "agent-one", page="pane-new")["id"]
        second = self.service.create_chat("user-one", "agent-one", page="pane-new")["id"]
        self.assertNotIn(first, self._list(second))  # one chat per page, as with `keep`
        self.now += 121
        self.assertNotIn(second, self._list(None))

    def test_lease_is_taken_atomically_with_the_creation(self) -> None:
        slot = self.service._slot(*self.key)
        created = self.service.create_chat("user-one", "agent-one", page="pane-new")["id"]
        self.assertEqual(slot.open_leases["pane-new"][0], created)
        self.assertEqual(slot.open_leases["created"][0], created)
