from __future__ import annotations

import unittest

from src.providers.chatgpt_subscription.convert import REASONING_KEY, convert_messages, convert_tools, reasoning_effort


class ConvertTests(unittest.TestCase):
    def test_round_trip(self):
        instructions, items = convert_messages([
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": [{"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
            {"role": "assistant", "content": "ok", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "result"},
        ])
        self.assertEqual(instructions, "be brief")
        self.assertEqual(items[0]["content"][0], {"type": "input_text", "text": "look"})
        self.assertEqual(items[0]["content"][1]["type"], "input_image")
        self.assertEqual(items[0]["content"][1]["image_url"], "data:image/png;base64,AAAA")
        self.assertEqual(items[1]["content"][0]["type"], "output_text")
        self.assertEqual(items[2], {"type": "function_call", "call_id": "c1", "name": "f", "arguments": "{}"})
        self.assertEqual(items[3], {"type": "function_call_output", "call_id": "c1", "output": "result"})

    def test_default_instructions_and_bad_role(self):
        self.assertTrue(convert_messages([{"role": "user", "content": "x"}])[0])
        with self.assertRaises(ValueError):
            convert_messages([{"role": "weird", "content": "x"}])

    def test_reasoning_replayed_on_newest_only(self):
        item = {"type": "reasoning", "id": "r", "encrypted_content": "e"}
        msgs = [{"role": "assistant", "content": "a", REASONING_KEY: [item]}, {"role": "user", "content": "q"},
                {"role": "assistant", "content": "b", REASONING_KEY: [item]}]
        _, items = convert_messages(msgs)
        self.assertEqual(sum(1 for i in items if i.get("type") == "reasoning"), 1)

    def test_tools_and_effort(self):
        tool = convert_tools([{"type": "function", "function": {"name": "f", "description": "d", "parameters": {"type": "object"}}}])[0]
        self.assertEqual((tool["type"], tool["name"], tool["description"]), ("function", "f", "d"))
        self.assertEqual(reasoning_effort("max"), "xhigh")
        self.assertEqual(reasoning_effort(None), "medium")


if __name__ == "__main__":
    unittest.main()
