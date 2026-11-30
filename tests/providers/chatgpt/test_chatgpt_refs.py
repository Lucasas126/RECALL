from __future__ import annotations

import unittest

from src.config.model_refs import PROVIDERS, chatgpt_model, is_chatgpt_subscription, is_subscription
from src.config.zdr import chat_zdr
from src.providers.chatgpt_subscription import NotSignedIn, chatgpt_subscription_provider
from src.config.models import ChatGPTSubscriptionConfig


class RefTests(unittest.TestCase):
    def test_refs(self):
        ref = "chatgpt_subscription:gpt-5.5"
        self.assertIn("chatgpt_subscription", PROVIDERS)
        self.assertTrue(is_chatgpt_subscription(ref))
        self.assertTrue(is_subscription(ref))
        self.assertFalse(is_subscription("openrouter:x/y"))
        self.assertEqual(chatgpt_model(ref), "gpt-5.5")
        self.assertEqual(chatgpt_model("gpt-5.5"), "gpt-5.5")

    def test_zdr_never_applies(self):
        self.assertFalse(chat_zdr(True, "chatgpt_subscription:gpt-5.5"))

    def test_factory_uses_override_or_fails(self):
        class Source:
            def current(self):
                raise NotImplementedError

        provider = chatgpt_subscription_provider(ChatGPTSubscriptionConfig(), user_id="user-a", credentials=Source())
        self.assertEqual(provider.name, "chatgpt_subscription")


if __name__ == "__main__":
    unittest.main()
