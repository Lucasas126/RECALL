from __future__ import annotations

import json
import unittest

from src.agent import dream_compaction
from src.agent.dream import DreamRunner
from tests.agent.dream.test_dream import DreamFixture, ScriptedProvider, _call, _config, _finish


class WindowProvider(ScriptedProvider):
    """A scripted model with a small context window; summary calls (no tools) answer with fixed notes."""

    def __init__(self, steps, window: int):
        super().__init__(steps)
        self.window = window
        self.summaries: list[str] = []

    def context_window(self, model):
        return self.window

    def invoke(self, messages, model, **kwargs):
        if kwargs.get("tools") is None:
            self.summaries.append(messages[1]["content"])
            return {"response": "- Read chat X up to turn 2; saved nothing yet; it says the user moved to Valencia."}
        return super().invoke(messages, model, **kwargs)


class DreamCompactionTests(DreamFixture):
    def events(self) -> list[dict]:
        path = self.root / "u" / "a" / "dream" / "sessions" / "20261103-040000-abcd.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def runner(self, provider, **dream) -> DreamRunner:
        return DreamRunner(_config(**dream), provider, self.sources, session_id="20261103-040000-abcd", trigger="manual")

    def test_warning_then_compaction_keeps_progress_and_saves_tokens(self) -> None:
        chat_id = self.chat(*["word " * 800 for _ in range(6)])
        big = {"prompt_tokens": 7_000, "completion_tokens": 10}
        provider = WindowProvider([
            {"tool_calls": [_call("c1", "dream_pending")], "usage": {"prompt_tokens": 3_000, "completion_tokens": 5}},
            {"tool_calls": [_call("c2", "dream_read_chat", chat_id=chat_id, max_turns=3)], "usage": big},
            {"tool_calls": [_call("c3", "append", memory_path="mind_palace:journal/2026-11.md", content="- Valencia")],
             "usage": big},
            {"tool_calls": [_call("c4", "dream_read_chat", chat_id=chat_id)], "usage": {"prompt_tokens": 3_000, "completion_tokens": 5}},
            {"tool_calls": [_call("c5", "dream_mark_reviewed", chat_id=chat_id)]},
            _finish("done"),
        ], window=16_000)
        summary = self.runner(provider).run()
        self.assertEqual(summary["status"], "completed")
        kinds = [event["type"] for event in self.events()]
        self.assertIn("compaction_warning", kinds)
        self.assertIn("compacted", kinds)
        self.assertLess(kinds.index("compaction_warning"), kinds.index("compacted"))
        # the model got the save-now warning before compaction, and the call after it carries the notes
        warned = next(i for i, call in enumerate(provider.calls)
                      if any("compacted into short notes" in str(m.get("content")) for m in call["messages"]))
        after = provider.calls[warned + 1]["messages"]
        self.assertIn("[CONTEXT COMPACTED]", after[1]["content"])
        self.assertIn("moved to Valencia", after[1]["content"])
        self.assertIn(f"{chat_id}: 3", after[1]["content"])  # exact progress: read up to turn 3
        self.assertEqual(after[0]["role"], "system")
        self.assertGreaterEqual(len(provider.summaries), 1)
        # reading continued where it stopped and the chat ended reviewed
        self.assertEqual(summary["chats_reviewed"], [chat_id])
        self.assertEqual(self.queue.pending(), [])

    def test_compaction_keeps_the_position_inside_a_split_turn(self) -> None:
        big = "".join(f"{n:06d}|" for n in range(30_000))
        chat_id = self.chat("one", big)
        big_usage = {"prompt_tokens": 14_000, "completion_tokens": 5}
        provider = WindowProvider([
            {"tool_calls": [_call("c1", "dream_read_chat", chat_id=chat_id)], "usage": big_usage},
            {"tool_calls": [_call("c2", "dream_mark_reviewed", chat_id=chat_id)], "usage": big_usage},  # prefix mark
            {"tool_calls": [_call("c3", "dream_pending")], "usage": big_usage},
            {"tool_calls": [_call("c4", "dream_read_chat", chat_id=chat_id)], "usage": {"prompt_tokens": 3_000, "completion_tokens": 5}},
            _finish("done"),
        ], window=16_000)
        self.runner(provider).run()
        self.assertTrue(any(event["type"] == "compacted" for event in self.events()))
        first = next(m for m in provider.calls[1]["messages"] if m.get("name") == "dream_read_chat")
        second = next(m for m in provider.calls[4]["messages"][::-1] if m.get("name") == "dream_read_chat")
        reads = [json.loads(first["content"]), json.loads(second["content"])]
        # after the compaction the read continues exactly where the first piece ended
        self.assertEqual(reads[1]["turns"][0]["fragment"]["from"], reads[0]["next_offset"])
        notes = [m["content"] for call in provider.calls for m in call["messages"] if "[CONTEXT COMPACTED]" in str(m.get("content"))]
        self.assertTrue(any(f"character {reads[0]['next_offset']}" in text for text in notes))

    def test_a_real_cancel_mid_read_marks_only_whole_turns(self) -> None:
        big = "".join(f"{n:06d}|" for n in range(30_000))
        chat_id = self.chat("one", big)

        def cancel_after_first_read(messages):
            self.state.request_cancel("20261103-040000-abcd")
            return {"tool_calls": [_call("m1", "dream_mark_reviewed", chat_id=chat_id)]}

        provider = WindowProvider([
            {"tool_calls": [_call("c1", "dream_read_chat", chat_id=chat_id)]},
            cancel_after_first_read,
            _finish("never"),
        ], window=200_000)
        runner = self.runner(provider)
        summary = runner.run()
        self.assertEqual(summary["status"], "cancelled")
        self.assertLessEqual(self.queue.watermarks().get(chat_id, 0), 1)  # never past the last whole turn
        part = self.queue.read(chat_id)  # a new session replays the unfinished turn from its start
        self.assertEqual(part["turns"][0]["n"], self.queue.watermarks().get(chat_id, 0) + 1)
        self.assertEqual(part["turns"][0].get("fragment", {"from": 0})["from"], 0)

    def test_no_compaction_when_the_context_stays_small(self) -> None:
        chat_id = self.chat("hi", "hello")
        provider = WindowProvider([
            {"tool_calls": [_call("c1", "dream_read_chat", chat_id=chat_id)], "usage": {"prompt_tokens": 500, "completion_tokens": 5}},
            {"tool_calls": [_call("c2", "dream_mark_reviewed", chat_id=chat_id)]},
            _finish("done"),
        ], window=200_000)
        self.runner(provider).run()
        kinds = [event["type"] for event in self.events()]
        self.assertNotIn("compaction_warning", kinds)
        self.assertNotIn("compacted", kinds)
        self.assertEqual(provider.summaries, [])

    def test_a_failed_summary_still_frees_the_context_with_the_progress_note(self) -> None:
        chat_id = self.chat("a", "b")

        class Failing(WindowProvider):
            def invoke(self, messages, model, **kwargs):
                if kwargs.get("tools") is None:
                    raise RuntimeError("summary down")
                return ScriptedProvider.invoke(self, messages, model, **kwargs)

        provider = Failing([
            {"tool_calls": [_call("c1", "dream_read_chat", chat_id=chat_id)], "usage": {"prompt_tokens": 9_000, "completion_tokens": 5}},
            {"tool_calls": [_call("c2", "dream_pending")], "usage": {"prompt_tokens": 9_000, "completion_tokens": 5}},
            {"tool_calls": [_call("c3", "dream_mark_reviewed", chat_id=chat_id)]},
            _finish("done"),
        ], window=10_000)
        summary = self.runner(provider).run()
        self.assertEqual(summary["status"], "completed")
        compacted = [event for event in self.events() if event["type"] == "compacted"]
        self.assertTrue(compacted)
        self.assertIn("summary down", compacted[0]["error"])

    def test_zero_max_tokens_means_no_cap(self) -> None:
        provider = WindowProvider([
            {"tool_calls": [_call("c1", "dream_pending")], "usage": {"prompt_tokens": 2_000_000, "completion_tokens": 1}},
            _finish("done"),
        ], window=10_000_000)
        summary = self.runner(provider, max_tokens=0).run()
        self.assertEqual(summary["status"], "completed")
        self.assertNotIn("wrap_up_warning", [event["type"] for event in self.events()])
        opening = provider.calls[0]["messages"][1]["content"]
        for word in ("tokens", "minutes", "Budget", "Time:"):  # the model is never told a limit, only warned
            self.assertNotIn(word, opening)
        self.assertNotRegex(opening, r"\d+ ?(min|s)\b")

    def test_plan_keeps_system_opening_and_latest_step(self) -> None:
        messages = [
            {"role": "system", "content": "s"}, {"role": "user", "content": "o"},
            {"role": "assistant", "content": "", "tool_calls": []}, {"role": "tool", "content": "r1"},
            {"role": "assistant", "content": "", "tool_calls": []}, {"role": "tool", "content": "r2"},
        ]
        self.assertEqual(dream_compaction.plan(messages).tail_start, 4)
        self.assertIsNone(dream_compaction.plan(messages[:4]))


if __name__ == "__main__":
    unittest.main()
