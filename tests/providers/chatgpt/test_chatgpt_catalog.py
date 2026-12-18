from __future__ import annotations

import unittest
from unittest import mock

import httpx

from src.providers.catalog import CatalogUnavailable
from src.providers.chatgpt_subscription import ChatGPTSubscriptionProvider, catalog
from src.providers.chatgpt_subscription.catalog import ChatGPTModel, ModelCatalog

CREDS = type("C", (), {"account_id": "acc"})()


def failing(credentials, base_url):
    raise httpx.ConnectError("down")


class NoBuiltInListTests(unittest.TestCase):
    def test_there_is_no_hardcoded_model_list(self):
        self.assertFalse(hasattr(catalog, "FALLBACK_MODELS"))

    def test_failed_fetch_returns_nothing_and_is_retried(self):
        calls = []

        def flaky(credentials, base_url):
            calls.append(1)
            if len(calls) == 1:
                raise httpx.ConnectError("down")
            return [ChatGPTModel("m1", "M1", 1000)]

        source = ModelCatalog(fetch=flaky)
        self.assertEqual(source.models(CREDS), [])
        self.assertIsNone(source.cached(CREDS))
        self.assertEqual([m.slug for m in source.models(CREDS)], ["m1"])

    def test_empty_live_list_returns_nothing(self):
        self.assertEqual(ModelCatalog(fetch=lambda credentials, base_url: []).models(CREDS), [])

    def test_picker_without_credentials_shows_nothing(self):
        self.assertEqual(catalog.catalog_entries("", None), [])

    def test_picker_reports_an_unreadable_list(self):
        with self.assertRaises(CatalogUnavailable):
            catalog.catalog_entries("", CREDS, catalog=ModelCatalog(fetch=failing))

    def test_picker_lists_the_live_models(self):
        source = ModelCatalog(fetch=lambda credentials, base_url: [ChatGPTModel("m1", "M1", 1000)])
        self.assertEqual([r["id"] for r in catalog.catalog_entries("", CREDS, catalog=source)], ["chatgpt_subscription:m1"])


class ContextWindowTests(unittest.TestCase):
    def provider(self):
        return ChatGPTSubscriptionProvider(credentials=mock.Mock(current=lambda: CREDS))

    def test_unknown_model_has_no_window(self):
        with mock.patch.object(catalog, "DEFAULT_CATALOG", ModelCatalog(fetch=failing)):
            self.assertIsNone(self.provider().context_window("chatgpt_subscription:anything"))

    def test_cached_model_has_its_window(self):
        source = ModelCatalog(fetch=lambda credentials, base_url: [ChatGPTModel("m1", "M1", 1000)])
        source.models(CREDS)
        with mock.patch.object(catalog, "DEFAULT_CATALOG", source):
            self.assertEqual(self.provider().context_window("m1"), 1000)
