"""Source-only regression tests of the exact statement ranges (source_ranges.py) and of how the site and the notes quote them.

    python3 tests/test_statement_render.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "readback" / "scripts"))

import rb
import site_pages
from source_ranges import SourceFile, quotation_bounds, read_statement_index, statement_bounds


class StatementRender(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def declaration(self, text):
        path = self.root / "Demo.lean"
        path.write_bytes(text.encode())
        src = SourceFile(path.read_bytes())
        d, = rb.read_module(path, "Demo", src)["declarations"]
        return src, dict(d, file=path.name)

    def test_nested_let_unicode_crlf_and_all_receipts(self):
        src, d = self.declaration("  theorem quoted :\r\n    let α := 1; let β := α; β = 1 := by rfl\r\n")
        a = src.text.index("theorem")
        b = src.text.index(" := by")
        r, wanted = src.receipt(a, b), src.text[a:b]
        v = src.receipt(src.text.index("by rfl"), src.text.index("rfl") + 3)
        variants = [{"source_ranges": {"statement": r}}, {"source_ranges": {"statement": r, "value": v}},
                    {"statement_corrected": dict(r, lines=[1, 2], lean=wanted)}, {"statement_full": r},
                    {"statement_span": r, "statement_lean_full": wanted}]
        for member in [*variants, {k: val for m in variants for k, val in m.items()}]:
            with self.subTest(member=member):
                self.assertEqual(statement_bounds(src, d, member), (a, b))
                first, last, rows, whole = site_pages.Source(self.root).statement(d, member)
                self.assertFalse(whole)
                self.assertEqual((first, last), (1, 2))
                self.assertEqual(rows, wanted.replace("\r\n", "\n").split("\n"))
                self.assertIn("β = 1", rows[-1])
                self.assertNotIn("rfl", "".join(rows))
                self.assertEqual(rb.statement_text(src.text.splitlines(), d["kind"], wanted), wanted)
        self.assertNotIn("\r", rb.quote_tex(wanted))

    def test_multiline_equations_and_single_line_proof(self):
        src, d = self.declaration("theorem reflection : (n : Nat) → n = n\n  | n\n    => by rfl\n")
        b = src.text.index("\n")
        a = src.text.index("|")
        m = {"source_ranges": {"statement": src.receipt(0, b), "value": src.receipt(a, len(src.text) - 1)}}
        self.assertEqual(statement_bounds(src, d, m), (0, b))
        self.assertEqual(rb.statement_text(src.text.splitlines(), d["kind"], src.text[:b]), src.text[:b])
        src, d = self.declaration("theorem one : True := by trivial\n")
        end = src.text.index(" :=")
        first, last, rows, whole = site_pages.Source(self.root).statement(d, {"statement_full": src.receipt(0, end)})
        self.assertFalse(whole)
        self.assertNotIn("trivial", "".join(rows))

    def test_legacy_and_full_definition(self):
        src, d = self.declaration("def f : Nat := 5\n")
        b = src.text.index(" :=")
        self.assertIsNone(statement_bounds(src, d, {}))
        self.assertEqual(rb.statement_text(src.text.splitlines(), "def", src.text[:b]), "def f : Nat := 5")
        site = site_pages.Source(self.root)
        self.assertEqual(site.statement(d, {}), (1, 1, None, True))      # no receipt: the whole declaration, by its lines
        self.assertEqual(rb.statement_text(["theorem t : True := trivial"], "theorem"), "theorem t : True")

    def test_forgery_or_conflict(self):
        src, d = self.declaration("theorem t : let x := 1; x = 1 := by rfl\n")
        b = src.text.index(" := by")
        r = src.receipt(0, b)
        short = src.receipt(0, src.text.index(" :="))
        for member in ({"statement_span": dict(r, sha256="0" * 64)}, {"statement_full": dict(r, lean="forged")},
                       {"statement_full": r, "statement_lean_full": "forged"}, {"statement_lean_full": "orphan"},
                       {"statement_corrected": r, "statement_full": short}, {"statement_full": short},
                       {"statement_corrected": dict(r, lines=[1, 2])}, {"statement_span": src.receipt(8, b)},
                       {"statement_full": dict(r, value_delimiter={"text": "where", "span": [1, b+1, 1, b+3]})},
                       {"statement_span": src.receipt(0, src.text.index("rfl") - 1)},
                       {"source_ranges": {"statement": r, "value": src.receipt(src.text.index("rfl"), len(src.text) - 1)}},
                       {"source_ranges": None}, {"statement_full": r, "file_sha256": "0" * 64}):
            with self.subTest(member=member), self.assertRaises(ValueError):
                statement_bounds(src, d, member)
        src, d = self.declaration("theorem t : let x : Nat := 1; x = 1 := by have h : True := trivial; rfl\n")
        for pos in (src.text.index(" :="), src.text.rindex(" :=")):
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                statement_bounds(src, d, {"statement_span": src.receipt(0, pos)})

    def test_import_without_owner(self):
        src, d = self.declaration("theorem t : let q := 1;\n  q = 1 := by rfl\n")
        key = d["id"]
        end = src.text.index(" := by")
        row = {"file": d["file"], "file_sha256": src.sha256, "statement_span": src.receipt(0, end)}
        path = self.root / "reading/statement-ranges.json"
        self.assertEqual(read_statement_index(self.root, "pin"), {})
        path.parent.mkdir()
        path.write_text(json.dumps({"schema": "readback/statement-ranges/1", "commit": "pin", "by_id": {key: row}}))
        index = read_statement_index(self.root, "pin")
        self.assertEqual(quotation_bounds(src, d, {}, index[key]), (0, end))
        first, last, rows, _ = site_pages.Source(self.root, index).statement(d, {})
        self.assertEqual((first, last), (1, 2))
        self.assertNotIn("rfl", "".join(rows))
        with self.assertRaises(ValueError):
            read_statement_index(self.root, "other-pin")
        for changed in (dict(row, file="Other.lean"), dict(row, file_sha256="0" * 64),
                        dict(row, statement_span=src.receipt(0, src.text.index(" :=")))):
            with self.subTest(row=changed), self.assertRaises(ValueError):
                quotation_bounds(src, d, row, changed)


if __name__ == "__main__":
    unittest.main()
