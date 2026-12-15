from __future__ import annotations

import unittest

from pydantic import ValidationError

from src.config import models as m
from src.config.preferences import UserPreferences

HUGE = 10_000_000

# (model, field, a valid huge value, values that must stay rejected[, other required fields])
LARGE_OK = [
    (m.McpSettings, "connect_timeout_seconds", HUGE, (0, -1, float("inf"), float("nan"))),
    (m.McpSettings, "call_timeout_seconds", HUGE, (0,)),
    (m.McpSettings, "refresh_hours", 100_000, (-1,)),
    (m.McpAuthConfig, "timeout_seconds", HUGE, (0,), {"args": ["x"], "credential_file": "a.json"}),
    (m.TavilyConfig, "timeout_seconds", 600, (0,)),
    (m.TavilyConfig, "max_content_chars", HUGE, (0,)),
    (m.ChatNamingConfig, "min_messages", HUGE, (0,)),
    (m.ApprovalExplainConfig, "max_context_chars", HUGE, (0,)),
    (m.ApprovalReviewConfig, "timeout_seconds", HUGE, (0,)),
    (m.ApprovalReviewConfig, "max_attempts", 50, (0,)),
    (m.ApprovalReviewConfig, "max_input_chars", HUGE, (0,)),
    (m.AssociativeMemoryConfig, "context_messages", HUGE, (-1,)),
    (m.AssociativeMemoryConfig, "top_n", 500, (0,)),
    (m.AssociativeMemoryConfig, "palace_slots", 500, (-1,)),
    (m.OrchestratorConfig, "timeout_seconds", 600, (0,)),
    (m.OrchestratorConfig, "grace_seconds", HUGE, (-1,)),
    (m.OrchestratorConfig, "uncertain_grace_seconds", HUGE, (-1,)),
    (m.IndexConfig, "embed_batch", HUGE, (0,)),
    (m.IndexConfig, "folders_reconcile_minutes", HUGE, (-1,)),
    (m.VideoDecompositionConfig, "frame_interval_seconds", 3600, (0,)),
    (m.VideoDecompositionConfig, "max_frames", 500, (0,)),
    (m.VideoDecompositionConfig, "max_width", 8000, (0,)),
    (m.PdfConfig, "max_pages", 5000, (0,)),
    (m.PdfConfig, "ocr_min_chars", HUGE, (-1,)),
    (m.PdfConfig, "ocr_dpi", 1200, (0,)),
    (m.UploadsConfig, "retention_days", 100_000, (0,)),
    (m.UploadsConfig, "max_data_file_mib", 10_000, (0,)),
    (m.ClaudeSubscriptionConfig, "timeout_seconds", 86_400, (0,)),
    (m.ChatGPTSubscriptionConfig, "timeout_seconds", 86_400, (0,)),
    (m.AgentTerminalConfig, "timeout_seconds", 86_400, (0,), {"backends": {"dev": {}}}),
    (m.AgentTerminalBackend, "timeout_seconds", 86_400, (0,)),
    (m.AgentTerminalConfig, "max_output_chars", HUGE, (0,), {"backends": {"dev": {}}}),
    (m.FilePanelSettings, "max_file_mib", 100_000, (0,)),
    (m.FilePanelSettings, "max_entries", HUGE, (0,)),
    (m.TerminalSettings, "approval_timeout_seconds", 10_000_000, (0,)),
    (m.TerminalSettings, "default_timeout_seconds", 86_400, (0,), {"max_timeout_seconds": 86_400}),
    (m.TerminalSettings, "max_timeout_seconds", 86_400, (0,)),
    (m.TerminalSettings, "max_output_chars", HUGE, (0,)),
    (m.CompactionConfig, "trigger", HUGE, (0,), {"mode": "tokens"}),
    (m.DreamConfig, "every_hours", 100_000, (0,)),
    (m.ChatConfig, "max_tool_hops", 100_000, (0, -1)),
    (m.MemoryLimits, "soul_chars", 5_000_000, (0,)),
    (m.MemoryLimits, "memory_chars", 5_000_000, (0,)),
    (m.MemoryLimits, "user_chars", 5_000_000, (0,)),
    (m.AgentMemoryLimits, "soul_chars", 5_000_000, (0,)),
]


class UnboundedLimitsTests(unittest.TestCase):
    def test_large_values_are_accepted_and_nonsense_is_rejected(self) -> None:
        for model, name, large, bad, *rest in LARGE_OK:
            base = rest[0] if rest else {}
            with self.subTest(field=f"{model.__name__}.{name}"):
                self.assertEqual(getattr(model.model_validate({**base, name: large}), name), large)
                for value in bad:
                    with self.subTest(value=value), self.assertRaises(ValidationError):
                        model.model_validate({**base, name: value})

    def test_no_maximum_is_left_on_the_numeric_fields_except_the_listed_ones(self) -> None:
        kept = {  # field -> why a maximum stays
            ("AssociativeMemoryConfig", "score_threshold"): "similarity 0..1",
            ("AssociativeMemoryConfig", "palace_threshold"): "similarity 0..1",
            ("AssociativeSourceRule", "min_score"): "similarity 0..1",
            ("OrchestratorConfig", "min_confidence"): "confidence 0..1",
            ("SshBackendConfig", "port"): "TCP port",
        }
        for model in vars(m).values():
            if not (isinstance(model, type) and issubclass(model, m.BaseModel) and model.__module__ == m.__name__):
                continue
            for name, info in model.model_fields.items():
                for item in info.metadata:
                    for attribute in ("le", "lt"):
                        if hasattr(item, attribute):
                            self.assertIn((model.__name__, name), kept, f"{model.__name__}.{name} has a maximum")

    def test_compaction_percent_mode_is_capped_at_100(self) -> None:
        m.CompactionConfig.model_validate({"mode": "percent", "trigger": 100, "keep_recent": 99})
        for bad in ({"mode": "percent", "trigger": 101}, {"mode": "percent", "trigger": 50, "keep_recent": 101}):
            with self.assertRaises(ValidationError):
                m.CompactionConfig.model_validate(bad)
        m.CompactionConfig.model_validate({"mode": "tokens", "trigger": 10, "keep_recent": 5})

    def test_preferences_accept_large_values(self) -> None:
        large = UserPreferences(
            associative_max_matches=500, associative_palace_slots=500, disposable_retention_days=100_000,
            approval_timeout_minutes=10_000_000, paste_as_file_chars=HUGE, paste_as_file_lines=HUGE,
        )
        self.assertEqual(large.disposable_retention_days, 100_000)
