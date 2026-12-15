"""Hybrid search (vectors + BM25 keyword table) and the reserved mind-palace slots of the associative memory."""
from __future__ import annotations

import hashlib
import math
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.agent import associative
from src.config.models import AssociativeMemoryConfig
from src.core import index as index_module
from src.core.index import MANIFEST_FILE, fts_query
from tests.knowledge.test_index import IndexFixture


def _opaque_vector(text: str) -> list[float]:
    """A vector unrelated to the words of the text, so only the keyword table can find a word."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    vector = [byte / 255.0 + 0.01 for byte in digest]
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


class OpaqueEmbeddings:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def invoke_embeddings(self, texts: list[str], model: str) -> list[list[float]]:
        self.texts.extend(texts)
        return [_opaque_vector(text) for text in texts]


class HybridIndexTests(IndexFixture):
    def keyword_rows(self) -> dict[str, str]:
        with sqlite3.connect(self.agent_dir / ".index" / MANIFEST_FILE) as db:
            return dict(db.execute("SELECT chunk_id, address FROM chunks_fts").fetchall())

    def test_keyword_table_follows_the_collection(self) -> None:
        self.index.sync()
        self.assertEqual(set(self.keyword_rows()), set(self.all_chunks()))
        (self.agent_dir / "mind_palace" / "pets.md").write_text("# Pets\nMilo is a dog.\n", encoding="utf-8")
        self.index.sync()
        self.assertEqual(set(self.keyword_rows()), set(self.all_chunks()))
        self.chats.delete_chat(self.chat_b)
        self.index.forget_chat(self.chat_b)
        (self.notes / "Garden.md").unlink()
        self.index.sync()
        rows = self.keyword_rows()
        self.assertEqual(set(rows), set(self.all_chunks()))
        self.assertNotIn("notes:Garden.md", rows.values())
        self.assertNotIn(f"conversations:{self.chat_b}.jsonl", rows.values())

    def test_full_reindex_empties_and_refills_the_keyword_table(self) -> None:
        self.index.sync()
        self.index.reindex(full=True)
        self.assertTrue(self.index.wait(30))
        self.assertEqual(set(self.keyword_rows()), set(self.all_chunks()))

    def test_an_index_without_keyword_table_is_backfilled_without_embedding(self) -> None:
        self.index.sync()
        with sqlite3.connect(self.agent_dir / ".index" / MANIFEST_FILE) as db:
            db.execute("DELETE FROM chunks_fts")
            db.execute("DELETE FROM meta WHERE key = 'fts_version'")
        self.provider.reset()
        self.index.sync()
        self.assertEqual(self.provider.texts, [])
        self.assertEqual(set(self.keyword_rows()), set(self.all_chunks()))

    def test_a_rare_word_is_found_by_keyword_when_vectors_miss_it(self) -> None:
        self.provider = OpaqueEmbeddings()
        index = self.make_index(model="fake/opaque")
        for n in range(12):
            self.sources.mind_palace().write(f"filler{n}.md", f"# Filler {n}\nNothing to see in note {n}.\n")
        self.sources.mind_palace().write("gpu.md", "# GPU\nThe card is a model RX7900XTX.\n")
        index.sync()
        hits = index.query("RX7900XTX", 3)
        self.assertEqual(hits[0]["address"], "mind_palace:gpu.md")
        self.assertEqual(hits[0]["source"], "mind_palace")
        expected = sum(a * b for a, b in zip(_opaque_vector("RX7900XTX"), _opaque_vector(hits[0]["document"])))
        self.assertAlmostEqual(hits[0]["score"], expected, places=3)  # the score stays the cosine

    def test_keyword_only_hits_are_scored_by_cosine(self) -> None:
        self.provider = OpaqueEmbeddings()
        index = self.make_index(model="fake/opaque")
        for n in range(6):
            self.sources.mind_palace().write(f"filler{n}.md", f"# Filler {n}\nNothing to see in note {n}.\n")
        self.sources.mind_palace().write("gpu.md", "# GPU\nThe card is a model RX7900XTX.\n")
        index.sync()
        with patch.object(index_module, "_HYBRID_CANDIDATES", 1):
            hits = index.query("RX7900XTX", 1)
        self.assertEqual(len(hits), 1)
        self.assertIsInstance(hits[0]["score"], float)

    def test_filters_apply_to_keyword_matches(self) -> None:
        self.index.sync()
        hits = self.index.query("Luna grey cat", 10, exclude_chat=self.chat_b)
        self.assertNotIn(f"conversations:{self.chat_b}.jsonl", {hit["address"] for hit in hits})
        only = self.index.query("Luna grey cat", 10, only_source="mind_palace")
        self.assertEqual({hit["address"] for hit in only}, {"mind_palace:pets.md"})

    def test_queries_fts_cannot_parse_fall_back_to_vectors(self) -> None:
        self.index.sync()
        self.assertTrue(self.index.query('"" AND OR (*', 5))
        self.assertEqual(fts_query('a "b" NEAR(cd) x-y AND'), '"near" OR "cd" OR "and"')  # operators become plain words
        self.assertEqual(fts_query("Luna luna LUNA cat"), '"luna" OR "cat"')


def _hit(address: str, score: float) -> dict:
    return {"address": address, "source": address.split(":", 1)[0], "document": address, "score": score}


class PalaceSlotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = AssociativeMemoryConfig(
            top_n=5, score_threshold=0.45, palace_slots=2, palace_threshold=0.40, query_model=None,
            max_per_address=0, source_rules={},  # the legacy selection: these tests cover the palace slots only
        )
        self.enterContext(patch.object(associative, "ASSOC", self.config))
        self.found = [
            _hit("conversations:c1.jsonl", 0.70), _hit("conversations:c2.jsonl", 0.65),
            _hit("notes:a.md", 0.60), _hit("conversations:c3.jsonl", 0.55), _hit("conversations:c4.jsonl", 0.50),
            _hit("mind_palace:x.md", 0.43), _hit("mind_palace:reference/old.md", 0.42),
            _hit("mind_palace:y.md", 0.41), _hit("mind_palace:z.md", 0.39),
        ]

    def addresses(self, hits: list[dict]) -> list[str]:
        return [hit["address"] for hit in hits]

    def test_palace_slots_are_filled_even_below_the_general_threshold(self) -> None:
        hits = associative.select_hits(self.found, 5, 2)
        self.assertEqual(self.addresses(hits), [
            "conversations:c1.jsonl", "conversations:c2.jsonl", "notes:a.md",
            "mind_palace:x.md", "mind_palace:reference/old.md",
        ])

    def test_excluded_prefixes_do_not_take_a_slot(self) -> None:
        self.config.palace_exclude = ["reference/"]
        hits = associative.select_hits(self.found, 5, 2)
        self.assertIn("mind_palace:y.md", self.addresses(hits))
        self.assertNotIn("mind_palace:reference/old.md", self.addresses(hits))

    def test_nothing_below_its_threshold_is_injected(self) -> None:
        hits = associative.select_hits(self.found, 9, 9)
        self.assertNotIn("mind_palace:z.md", self.addresses(hits))
        weak = [_hit("conversations:c9.jsonl", 0.44), _hit("mind_palace:w.md", 0.30)]
        self.assertEqual(associative.select_hits(weak, 5, 2), [])

    def test_unused_slots_go_to_the_normal_fill(self) -> None:
        found = [_hit(f"conversations:c{n}.jsonl", 0.9 - n * 0.05) for n in range(6)] + [_hit("mind_palace:x.md", 0.41)]
        hits = associative.select_hits(found, 5, 2)
        self.assertEqual(len(hits), 5)
        self.assertEqual(self.addresses(hits)[-1], "mind_palace:x.md")
        self.assertEqual(self.addresses(hits)[:4], [f"conversations:c{n}.jsonl" for n in range(4)])

    def test_zero_slots_is_plain_hybrid(self) -> None:
        hits = associative.select_hits(self.found, 5, 0)
        self.assertEqual(self.addresses(hits), self.addresses(self.found[:5]))

    def test_slots_never_exceed_the_cap(self) -> None:
        agent = SimpleNamespace(associative_max_matches=1, associative_palace_slots=4)
        self.assertEqual(associative.palace_slots(agent), 1)
        self.assertEqual(len(associative.select_hits(self.found, 1, 4)), 1)
        self.assertEqual(associative.select_hits(self.found, 1, 4)[0]["address"], "mind_palace:x.md")

    def test_user_value_overrides_the_application_default(self) -> None:
        self.assertEqual(associative.palace_slots(SimpleNamespace()), 2)
        self.assertEqual(associative.palace_slots(SimpleNamespace(associative_palace_slots=0)), 0)
        self.assertEqual(associative.palace_slots(SimpleNamespace(associative_palace_slots=3)), 3)

    def test_recall_asks_for_enough_candidates_and_applies_the_slots(self) -> None:
        seen = {}

        def query_memory(query, top_k, *, exclude_chat=None):
            seen["top_k"] = top_k
            return self.found

        agent = SimpleNamespace(config=SimpleNamespace(associative_memory="question_only"), query_memory=query_memory)
        result = associative.recall(agent, "question")
        self.assertGreaterEqual(seen["top_k"], 5)
        self.assertEqual(result[1], 5)
        self.assertIn("mind_palace:x.md", [fragment["address"] for fragment in result.fragments])


if __name__ == "__main__":
    unittest.main()


def _legacy_select_hits(found: list[dict], limit: int, slots: int, config) -> list[dict]:
    """Reference copy of `select_hits` as it was before the selection rules existed."""
    def reserved(hit: dict) -> bool:
        address = hit.get("address", "")
        if hit.get("source", address.split(":", 1)[0]) != "mind_palace" or hit["score"] < config.palace_threshold:
            return False
        path = address.split(":", 1)[1] if ":" in address else address
        return not any(path.startswith(prefix) for prefix in config.palace_exclude)

    chosen = {id(hit) for hit in [h for h in found if reserved(h)][:max(0, min(slots, limit))]}
    for hit in found:
        if len(chosen) >= limit:
            break
        if id(hit) not in chosen and hit["score"] >= config.score_threshold:
            chosen.add(id(hit))
    return [hit for hit in found if id(hit) in chosen]


def _config(**kwargs) -> AssociativeMemoryConfig:
    return AssociativeMemoryConfig(query_model=None, **kwargs)


class SelectionRuleTests(unittest.TestCase):
    def use(self, **kwargs) -> AssociativeMemoryConfig:
        config = _config(**kwargs)
        self.enterContext(patch.object(associative, "ASSOC", config))
        return config

    def pick(self, found: list[dict], limit: int = 5, slots: int = 2) -> list[str]:
        return [h["address"] for h in associative.select_hits(found, limit, slots)]

    def test_defaults_are_the_evidence_based_rules(self) -> None:
        config = _config()
        self.assertEqual(config.max_per_address, 1)
        self.assertEqual(config.source_rules["conversations"].max_per_hint, 1)
        self.assertEqual(config.source_rules["conversations"].min_score, 0.50)
        self.assertEqual(config.source_rules["obsidian*"].min_score, 0.50)

    def test_dedupe_keeps_the_first_chunk_of_an_address(self) -> None:
        self.use(source_rules={})
        found = [_hit("notes:a.md", 0.9), _hit("notes:a.md", 0.8), _hit("notes:b.md", 0.7)]
        self.assertEqual(self.pick(found), ["notes:a.md", "notes:b.md"])
        self.assertEqual([h["score"] for h in associative.select_hits(found, 5, 0)], [0.9, 0.7])

    def test_dedupe_can_allow_two_per_address(self) -> None:
        self.use(source_rules={}, max_per_address=2)
        found = [_hit("notes:a.md", 0.9), _hit("notes:a.md", 0.8), _hit("notes:a.md", 0.7)]
        self.assertEqual(len(associative.select_hits(found, 5, 0)), 2)

    def test_dedupe_applies_to_reserved_palace_places(self) -> None:
        self.use(source_rules={})
        found = [_hit("mind_palace:x.md", 0.6), _hit("mind_palace:x.md", 0.5), _hit("mind_palace:y.md", 0.41)]
        self.assertEqual(self.pick(found), ["mind_palace:x.md", "mind_palace:y.md"])

    def test_source_limit_and_min_score(self) -> None:
        self.use(max_per_address=0)
        found = [
            _hit("conversations:c1.jsonl", 0.49), _hit("conversations:c2.jsonl", 0.60),
            _hit("conversations:c3.jsonl", 0.55), _hit("notes:a.md", 0.46),
        ]
        self.assertEqual(self.pick(found), ["conversations:c2.jsonl", "notes:a.md"])

    def test_min_score_can_be_lower_than_the_general_threshold(self) -> None:
        self.use(max_per_address=0, source_rules={"notes": {"min_score": 0.30}})
        self.assertEqual(self.pick([_hit("notes:a.md", 0.31), _hit("other:b.md", 0.31)]), ["notes:a.md"])

    def test_wildcard_and_case_insensitive_folder_names(self) -> None:
        self.use(max_per_address=0)
        found = [_hit("Obsidian-Vault:a.md", 0.9), _hit("Obsidian-Vault:b.md", 0.8), _hit("vault:c.md", 0.47)]
        self.assertEqual(self.pick(found), ["Obsidian-Vault:a.md", "vault:c.md"])
        self.assertEqual(self.pick([_hit("obsidian:a.md", 0.49)]), [])

    def test_max_per_hint_zero_blocks_a_source(self) -> None:
        self.use(max_per_address=0, source_rules={"conversations": {"max_per_hint": 0}})
        self.assertEqual(self.pick([_hit("conversations:c.jsonl", 0.9), _hit("notes:a.md", 0.9)]), ["notes:a.md"])

    def test_palace_is_not_limited_by_other_sources_and_keeps_its_threshold(self) -> None:
        self.use()
        found = [
            _hit("conversations:c1.jsonl", 0.70), _hit("conversations:c1.jsonl", 0.69), _hit("conversations:c2.jsonl", 0.65),
            _hit("notes:a.md", 0.60), _hit("mind_palace:x.md", 0.43), _hit("mind_palace:y.md", 0.41),
        ]
        self.assertEqual(self.pick(found), [
            "conversations:c1.jsonl", "notes:a.md", "mind_palace:x.md", "mind_palace:y.md",
        ])

    def test_a_source_rule_counts_reserved_chunks(self) -> None:
        self.use(max_per_address=0, source_rules={"mind_palace": {"max_per_hint": 1}})
        found = [_hit("mind_palace:x.md", 0.9), _hit("mind_palace:y.md", 0.8), _hit("notes:a.md", 0.5)]
        self.assertEqual(self.pick(found), ["mind_palace:x.md", "notes:a.md"])

    def test_limit_still_applies_after_rules(self) -> None:
        self.use()
        found = [_hit(f"notes:{i}.md", 0.9 - i / 100) for i in range(8)]
        self.assertEqual(len(self.pick(found, limit=3)), 3)

    def test_legacy_config_equals_the_old_algorithm(self) -> None:
        import random

        legacy = _config(max_per_address=0, source_rules={}, palace_exclude=["reference/"])
        self.enterContext(patch.object(associative, "ASSOC", legacy))
        rng = random.Random(7)
        addresses = [
            "conversations:c1.jsonl", "conversations:c2.jsonl", "notes:a.md", "notes:b.md", "obsidian:n.md",
            "mind_palace:x.md", "mind_palace:y.md", "mind_palace:reference/o.md", "recall_docs:r.md",
        ]
        for _ in range(500):
            found = [_hit(rng.choice(addresses), round(rng.uniform(0.2, 0.9), 2)) for _ in range(rng.randint(0, 14))]
            limit, slots = rng.randint(1, 8), rng.randint(0, 9)
            self.assertEqual(
                associative.select_hits(found, limit, slots), _legacy_select_hits(found, limit, slots, legacy),
            )

    def test_config_validation(self) -> None:
        with self.assertRaises(ValueError):
            _config(max_per_address=-1)
        with self.assertRaises(ValueError):
            _config(source_rules={"x": {"min_score": 1.5}})
        with self.assertRaises(ValueError):
            _config(source_rules={"x": {"max_per_hint": 1, "bogus": 1}})
        with self.assertRaises(ValueError):
            _config(source_rules={"": {"max_per_hint": 1}})


class UsageLogTests(unittest.TestCase):
    def test_read_and_cited_flags(self) -> None:
        fragments = [
            {"address": "notes:a.md"}, {"address": "conversations:chat-1.jsonl"}, {"address": "notes:c.md"},
        ]
        actions = [
            {"name": "read", "arguments": {"memory_path": "notes:a.md"}},
            {"name": "read_chat", "arguments": {"chat": "chat-1"}},
        ]
        log = associative.usage_log(fragments, actions, "As in notes:c.md, yes.")
        self.assertEqual(log, [
            {"address": "notes:a.md", "read": True, "cited": False},
            {"address": "conversations:chat-1.jsonl", "read": True, "cited": False},
            {"address": "notes:c.md", "read": False, "cited": True},
        ])

    def test_reply_blocks_and_no_actions(self) -> None:
        log = associative.usage_log([{"address": "notes:a.md"}], [], [{"type": "text", "text": "see notes:a.md"}])
        self.assertEqual(log, [{"address": "notes:a.md", "read": False, "cited": True}])
