from __future__ import annotations

import unittest

import httpx

from src.providers.chatgpt_subscription import catalog


class FallbackTests(unittest.TestCase):
    def test_fallback_lists_the_models_of_the_chatgpt_account_route(self):
        slugs = [model.slug for model in catalog.FALLBACK_MODELS]
        self.assertEqual(slugs[:2], ["gpt-6.2-sol", "gpt-6.1-sol"])
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertTrue(all(model.context_window for model in catalog.FALLBACK_MODELS))

    def test_failed_fetch_uses_the_fallback(self):
        def failing(credentials, base_url):
            raise httpx.ConnectError("down")

        creds = type("C", (), {"account_id": "acc"})()
        found = catalog.ModelCatalog(fetch=failing).models(creds)
        self.assertEqual(found, list(catalog.FALLBACK_MODELS))

    def test_empty_live_list_uses_the_fallback(self):
        creds = type("C", (), {"account_id": "acc"})()
        found = catalog.ModelCatalog(fetch=lambda credentials, base_url: []).models(creds)
        self.assertEqual(found, list(catalog.FALLBACK_MODELS))
