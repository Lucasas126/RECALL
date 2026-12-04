from __future__ import annotations

import unittest
from typing import Annotated, Optional

from src.agent.tooling import coerce_arguments, tool


@tool
def sample(
    names: Annotated[Optional[list[str]], "names"] = None,
    options: Annotated[Optional[dict], "options"] = None,
    label: Annotated[str, "text"] = "",
) -> str:
    """Sample tool."""
    return "ok"


class CoerceArgumentsTests(unittest.TestCase):
    def coerce(self, **args):
        return coerce_arguments(sample.tool_spec, args)

    def test_a_json_text_list_becomes_a_list(self) -> None:
        self.assertEqual(self.coerce(names='["dev", "pc"]'), ({"names": ["dev", "pc"]}, None))

    def test_a_json_text_object_becomes_an_object(self) -> None:
        self.assertEqual(self.coerce(options='{"a": 1}'), ({"options": {"a": 1}}, None))

    def test_real_lists_and_none_are_untouched(self) -> None:
        self.assertEqual(self.coerce(names=["dev"], options=None), ({"names": ["dev"], "options": None}, None))

    def test_text_parameters_are_never_parsed(self) -> None:
        self.assertEqual(self.coerce(label='["dev"]'), ({"label": '["dev"]'}, None))

    def test_text_that_is_not_a_list_gives_a_clear_error(self) -> None:
        for bad in ("dev", "[dev", '{"a": 1}', 5):
            with self.subTest(value=bad):
                args, error = self.coerce(names=bad)
                self.assertEqual(args, {"names": bad})
                self.assertIn("`names` must be a list", error)

    def test_a_tool_without_a_spec_is_left_alone(self) -> None:
        self.assertEqual(coerce_arguments(None, {"x": "[1]"}), ({"x": "[1]"}, None))
