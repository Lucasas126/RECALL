from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.utils.data_files import data_extension, summarise
from src.utils.i18n import InputError
from src.utils.uploads import UploadStore, UploadTooLarge


class SummaryTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def _file(self, name: str, content: bytes) -> Path:
        path = self.root / name
        path.write_bytes(content)
        return path

    def test_extensions_are_matched_by_name(self) -> None:
        for name in ("a.CSV", "b.yml", "c.ndjson", "d.log", "e.zip", "f.parquet"):
            self.assertIsNotNone(data_extension(name), name)
        for name in ("a.pdf", "csv", "a.png", ""):
            self.assertIsNone(data_extension(name), name)

    def test_csv_counts_rows_with_quoted_newlines_and_shows_the_header(self) -> None:
        path = self._file("t.csv", b'id,note\n1,"two\nlines"\n2,plain\n\n')
        line = summarise(path, "t.csv")
        self.assertIn("2 rows", line)
        self.assertIn("header: id, note", line)

    def test_empty_file_and_header_only(self) -> None:
        self.assertIn("empty file", summarise(self._file("e.csv", b""), "e.csv"))
        self.assertIn("0 rows", summarise(self._file("h.tsv", b"a\tb\n"), "h.tsv"))

    def test_long_header_is_truncated(self) -> None:
        header = ",".join(f"column{i}" for i in range(200))
        line = summarise(self._file("w.csv", header.encode() + b"\n1\n"), "w.csv")
        self.assertIn("...", line)
        self.assertLess(len(line), 400)

    def test_jsonl_rows_and_keys(self) -> None:
        line = summarise(self._file("a.jsonl", b'{"x": 1, "y": 2}\n\n{"x": 3}\n'), "a.jsonl")
        self.assertIn("2 rows", line)
        self.assertIn("x, y", line)

    def test_text_formats_report_lines_and_binary_only_size(self) -> None:
        self.assertIn("3 lines", summarise(self._file("a.yaml", b"a: 1\nb: 2\nc: 3"), "a.yaml"))
        zipped = summarise(self._file("a.zip", b"PK\x03\x04" + b"0" * 2000), "a.zip")
        self.assertIn("KiB", zipped)
        self.assertNotIn("lines", zipped)
        self.assertNotIn("rows", zipped)


class WriterTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = UploadStore(self.root)

    def test_cap_is_enforced_while_streaming_and_leaves_nothing(self) -> None:
        writer = self.store.writer("user-a", "chat1", "big.csv", max_bytes=10)
        writer.write(b"12345")
        with self.assertRaises(UploadTooLarge):
            writer.write(b"678901")
        writer.close()
        self.assertEqual(list((self.root / "user-a" / ".uploads" / "chat1").iterdir()), [])

    def test_commit_never_overwrites(self) -> None:
        paths = []
        for _ in range(2):
            writer = self.store.writer("user-a", "chat1", "d.csv")
            writer.write(b"x")
            paths.append(writer.commit())
        self.assertNotEqual(paths[0], paths[1])

    def test_reference_resolves_only_own_stored_files(self) -> None:
        path = self.store.save("user-a", "chat1", "d.csv", b"x")
        reference = f"chat1/{path.name}"
        self.assertEqual(self.store.resolve_reference("user-a", reference), path)
        (self.root / "user-b" / ".uploads" / "chat1").mkdir(parents=True)
        for bad in (
            "chat1/../../user-b/x", "../chat1/" + path.name, "/etc/passwd", "chat1/.hidden", "chat1", "",
            "chat1/missing.csv", "chat1/a/b", "chat1\\" + path.name, "..",
        ):
            with self.assertRaises(InputError, msg=bad):
                self.store.resolve_reference("user-a", bad)
        with self.assertRaises(InputError):  # another user's file
            self.store.resolve_reference("user-b", reference)

    def test_reference_refuses_a_symlink(self) -> None:
        folder = self.root / "user-a" / ".uploads" / "chat1"
        folder.mkdir(parents=True)
        target = self.root / "secret.txt"
        target.write_text("s")
        (folder / "link.csv").symlink_to(target)
        with self.assertRaises(InputError):
            self.store.resolve_reference("user-a", "chat1/link.csv")


if __name__ == "__main__":
    unittest.main()
