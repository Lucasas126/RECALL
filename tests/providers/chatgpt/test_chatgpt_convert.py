from __future__ import annotations

import unittest

from src.providers.chatgpt_subscription.convert import DEFAULT_INSTRUCTIONS, REASONING_KEY, convert_messages, convert_tools, reasoning_effort


class ConvertTests(unittest.TestCase):
    def test_round_trip(self):
        instructions, items = convert_messages([
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": [{"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
            {"role": "assistant", "content": "ok", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "result"},
        ])
        self.assertEqual(instructions, DEFAULT_INSTRUCTIONS)
        self.assertEqual(items[0], {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "be brief"}]})
        self.assertEqual(items[1]["content"][0], {"type": "input_text", "text": "look"})
        self.assertEqual(items[1]["content"][1]["type"], "input_image")
        self.assertEqual(items[1]["content"][1]["image_url"], "data:image/png;base64,AAAA")
        self.assertEqual(items[2]["content"][0]["type"], "output_text")
        self.assertEqual(items[3], {"type": "function_call", "call_id": "c1", "name": "f", "arguments": "{}"})
        self.assertEqual(items[4], {"type": "function_call_output", "call_id": "c1", "output": "result"})

    def test_default_instructions_and_bad_role(self):
        self.assertEqual(convert_messages([{"role": "user", "content": "x"}])[0], DEFAULT_INSTRUCTIONS)
        with self.assertRaises(ValueError):
            convert_messages([{"role": "weird", "content": "x"}])

    def test_reasoning_replayed_on_every_turn_so_the_prefix_is_stable(self):
        first = {"type": "reasoning", "id": "r1", "encrypted_content": "e1"}
        second = {"type": "reasoning", "id": "r2", "encrypted_content": "e2"}
        turn1 = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a", REASONING_KEY: [first]}]
        turn2 = [*turn1, {"role": "user", "content": "q2"}, {"role": "assistant", "content": "b", REASONING_KEY: [second]}]
        _, items1 = convert_messages(turn1)
        _, items2 = convert_messages(turn2)
        self.assertEqual([i.get("id") for i in items2 if i.get("type") == "reasoning"], ["r1", "r2"])
        self.assertEqual(items2[: len(items1)], items1)

    def test_system_text_goes_to_input_not_to_instructions(self):
        base = [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}]
        hinted = [*base, {"role": "system", "content": "hint"}]
        self.assertEqual(convert_messages(base)[0], convert_messages(hinted)[0])
        _, items = convert_messages(hinted)
        self.assertEqual(items[0]["content"][0]["text"], "sys")
        self.assertEqual(items[-1]["role"], "developer")
        self.assertEqual(items[-1]["content"][0]["text"], "hint")

    def test_tools_and_effort(self):
        tool = convert_tools([{"type": "function", "function": {"name": "f", "description": "d", "parameters": {"type": "object"}}}])[0]
        self.assertEqual((tool["type"], tool["name"], tool["description"]), ("function", "f", "d"))
        self.assertEqual(reasoning_effort("max"), "xhigh")
        self.assertEqual(reasoning_effort(None), "medium")


if __name__ == "__main__":
    unittest.main()
