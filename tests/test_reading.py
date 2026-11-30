#!/usr/bin/env python3
"""Tests of the reading and light editions (skills/readback/scripts/reading_build.py and its modules).

    python3 tests/test_reading.py            # exit 0 when every test passes

A tiny fixture of two notes, the example of the skill (skills/readback/assets/reading/example/), is copied to a
temporary folder. The tests that need no LaTeX read and write TeX only; the last one compiles the two notes in the
reading and the light edition when latexmk, lualatex and pypdf are installed, and is skipped otherwise.
"""
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "readback" / "scripts"
EXAMPLE = ROOT / "skills" / "readback" / "assets" / "reading" / "example"
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True

import reading_build as rbd                    # noqa: E402
import reading_light as light                  # noqa: E402
import reading_light_text as light_text        # noqa: E402
from reading_tex import Layout                 # noqa: E402


def have_latex() -> bool:
    try:
        import pypdf  # noqa: F401
    except ImportError:
        return False
    return bool(shutil.which("latexmk") and shutil.which("lualatex") and shutil.which("pdfinfo"))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name) / "ws"
        shutil.copytree(EXAMPLE, self.ws)
        self.L = Layout(self.ws)

    def tearDown(self):
        self.tmp.cleanup()

    def edition(self, light_edition=False):
        return rbd.Edition(self.L, light_edition)

    def alpha(self):
        return (self.ws / "notes" / "alpha" / "alpha.tex")


class RemarkTests(Fixture):
    def test_segment_finds_the_remarks_by_their_run_in_title(self):
        tex = self.alpha().read_text()
        a, b = tex.index(rbd.SECT) + len(rbd.SECT), tex.index(rbd.APPENDIX)
        sec = tex[a:b]
        titles = [bl["title"] for bl in rbd.segment(sec)]
        self.assertIn("Names and arguments.", titles)
        self.assertIn("A kept remark.", titles)
        self.assertEqual(len(rbd.find_remark(sec, rbd.segment(sec), "Names and arguments.")), 1)

    def test_reading_copy_has_no_apparatus_and_the_listed_remark_is_gone(self):
        src, rep = self.edition().reading_source("alpha")
        self.assertEqual(rep["problems"], [], rep["problems"])
        self.assertNotIn("Concordance with the Lean artifact", src)       # Appendix A is cut
        self.assertNotIn("The concordance has one row", src)
        self.assertIn("\\head{Notation}", src)                              # the notation stays
        self.assertNotIn("as the census reads them", src)                  # the remark of rules.json
        self.assertIn("A kept remark.", src)
        self.assertIn("\\readingdropnote{0}", src)
        self.assertIn("\\ReadingBoxSentence{declarations}", src)           # the sentence that pointed to Appendix A
        self.assertIn("The opening box of this edition.", src)             # an edit of rules.json
        self.assertEqual(rep["dropped"], ["Names and arguments."])
        self.assertEqual(rep["edits"], 1)

    def test_a_remark_that_changed_since_it_was_classified_is_kept_and_reported(self):
        f = self.alpha()
        f.write_text(f.read_text().replace("as the census reads them", "as a program reads them, and one thing more"))
        src, rep = self.edition().reading_source("alpha")
        self.assertIn("one thing more", src)
        self.assertEqual(rep["kept_stale"], ["Names and arguments."])
        self.assertTrue(any("--rehash alpha" in p for p in rep["problems"]))

    def test_rehash_records_the_new_hash(self):
        f = self.alpha()
        f.write_text(f.read_text().replace("as the census reads them", "as a program reads them"))
        ed = self.edition()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ed.record_hashes(("alpha", "Names and arguments.")), 0)
        src, rep = self.edition().reading_source("alpha")
        self.assertEqual(rep["kept_stale"], [])
        self.assertEqual(rep["dropped"], ["Names and arguments."])

    def test_an_edit_that_matches_nowhere_is_reported_not_applied(self):
        rules = json.loads(self.L.rules.read_text())
        rules["notes"]["alpha"]["edit"].append({"old": "no such sentence anywhere", "new": "x"})
        self.L.rules.write_text(json.dumps(rules))
        src, rep = self.edition().reading_source("alpha")
        self.assertTrue(any("matches 0 places" in p for p in rep["problems"]))

    def test_the_lint_refuses_a_copy_that_still_names_the_apparatus(self):
        f = self.alpha()
        f.write_text(f.read_text().replace("The weight $w$", "The weight $w$ (see the concordance)"))
        src, rep = self.edition().reading_source("alpha")
        self.assertTrue(any("the concordance" in p for p in rep["problems"]))


class LightTests(Fixture):
    def test_terminology_of_the_owners_decisions(self):
        src, rep = self.edition(True).reading_source("alpha")
        self.assertEqual(rep["problems"], [], rep["problems"])
        body = src.partition("\\begin{document}")[2]
        self.assertIn("Fact 1", body)                                       # Input -> Fact
        self.assertNotIn("Input 1", body)
        self.assertIn("the note \\emph{Beta: what alpha leaves}", body)     # unit 2 -> the note that treats it
        self.assertNotIn("unit 2", body)
        self.assertNotIn("How this note was written", body)                 # process paragraphs are removed
        self.assertNotIn("second reader", body)
        self.assertIn("Remarks on the formal proof", body)
        self.assertIn("The statement also holds", body)                         # light-edits.json
        self.assertIn("Convention I.1.", body)                              # the block of conventions
        t = rep["light"]["terminology"]["replaced"]
        self.assertGreaterEqual(t.get("Input -> Fact", 0), 1)

    def test_the_full_book_keeps_its_wording(self):
        before = self.alpha().read_text()
        self.edition(True).reading_source("alpha")
        self.assertEqual(self.alpha().read_text(), before)                  # a copy is made, the note is not touched

    def test_a_unit_of_the_note_itself_is_this_note(self):
        lt = light_text.LightText(self.L)
        from collections import Counter
        out = lt.units("This holds in unit 1 and in units 1 and 2.", "1", "alpha", Counter())
        self.assertEqual(out, "This holds in this note and in this note and the note \\emph{Beta: what alpha leaves}.")

    def test_light_layer_overrides_the_macro_and_states_the_convention(self):
        T, scopes, ctext = light.load_table(self.L), light.load_scopes(self.L), light.load_conventions(self.L)
        info = light.build_for_note(self.L, "alpha", T, scopes, ctext, light.load_policy(self.L))
        self.assertEqual([f["macro"] for f in info["forms"]], ["wt"])
        self.assertEqual(info["forms"][0]["dropped_slots"], 1)
        # an override that prints the short form only when the dropped slot holds D, literally
        self.assertIn("\\ltIfEq{#1}{D}", info["layer"])
        self.assertIn("\\ltPrint{I.1}", info["layer"])
        # the convention gives the short form with its full form, with the dropped argument written
        self.assertIn("\\hypertarget{lc:I.1}", info["block"])
        self.assertIn("$w({\\tau})$ for $\\csname lt@o@wt\\endcsname{D}{\\tau}$", info["block"])
        self.assertIn("A second datum $D'$ keeps its full form.", info["block"])

    def test_policy_can_write_a_form_in_full_whatever_the_table_says(self):
        T, scopes, ctext = light.load_table(self.L), light.load_scopes(self.L), light.load_conventions(self.L)
        pol = {"written_in_full": {"why": "by a decision", "forms": ["w(#1,#2)"]}}
        info = light.build_for_note(self.L, "alpha", T, scopes, ctext, pol)
        self.assertEqual(info["forms"], [])
        self.assertTrue(any("by a decision" in x["why"] for x in info["inactive"]))

    def test_drop_slot_only_where_it_is_unambiguous(self):
        self.assertEqual(light.drop_slot("w_{#1,#2}", 1), "w_{#2}")
        self.assertEqual(light.drop_slot("E(#1)", 1), "E")
        self.assertEqual(light.drop_slot("w(#1,#2)", 2), "w(#1)")
        self.assertIsNone(light.drop_slot("f(#1+#2)", 1))                   # the slot inside a larger expression
        self.assertIsNone(light.drop_slot("f(#1,#1)", 1))                   # a slot that occurs twice

    def test_a_stale_scope_is_a_scope_not_a_guess(self):
        scopes = {"I.1": {"alpha": {"from": "2.3"}}}
        conv = json.loads((self.L.table).read_text())["conventions"][0]
        scan = light.scan_note(self.L, "alpha")
        ranges, how = light.ranges_for(conv, "alpha", scan, scopes)
        self.assertEqual(ranges, [(2003, 999999)])
        self.assertEqual(how, "from 2.3")


@unittest.skipUnless(have_latex(), "needs latexmk, lualatex, pdfinfo and pypdf")
class CompiledTests(Fixture):
    def test_both_editions_build_and_the_light_checks_pass(self):
        for light_edition in (False, True):
            ed = self.edition(light_edition)
            for slug in ("alpha", "beta"):
                rep = ed.build_note(slug, True)
                self.assertEqual(rep["problems"], [], (light_edition, slug, rep["problems"]))
                self.assertTrue(rep["built"])
                self.assertEqual(rep["gates"]["lean_lines"], 0)
                self.assertEqual(rep["gates"]["github_urls"], 0)
                if light_edition and slug == "alpha":
                    ck = rep["light"]["checks"]
                    self.assertTrue(ck["a_pass"] and ck["b_pass"], ck)
                    self.assertEqual(ck["printed_total"], 1)                # D' keeps its full form
                    self.assertEqual(ck["links"], 1)
                    self.assertEqual(ck["full_in_scope"], 1)


@unittest.skipUnless(have_latex(), "needs latexmk, lualatex, pdfinfo and pypdf")
class EndToEnd(Fixture):
    """The whole chain on the tiny workspace: the notes, the book's generated files, then both editions with their handout,
    the chapter PDFs and the light checks."""

    def build_notes_and_book(self):
        import subprocess
        import book_build
        for slug in ("alpha", "beta"):
            r = subprocess.run(["latexmk", "-lualatex", "-interaction=nonstopmode", "-halt-on-error", f"{slug}.tex"],
                               cwd=self.ws / "notes" / slug, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout[-800:])
            N = self.ws / "notes" / slug
            (N / "problems.json").write_text(json.dumps({"built": True, "problems": []}))
            (N / "reader.json").write_text(json.dumps({"pdf": f"{slug}.pdf"}))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(book_build.main([str(self.ws), "--no-pdf"]), 0)

    def test_reading_and_light_editions_of_a_tiny_book(self):
        self.build_notes_and_book()
        rbd.MIN_FREE_GIB = 0.2                                  # the fixture is a few hundred kilobytes
        for flags in ([], ["--light"]):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                rc = rbd.main([str(self.ws), "--jobs", "2", *flags])
            rep_file = self.L.reading / ("light/report-light.json" if flags else "report.json")
            rep = json.loads(rep_file.read_text())
            self.assertEqual(rc, 0, out.getvalue()[-1500:])
            self.assertEqual(rep["gates"]["notes_built"], "2 of 2")
            self.assertTrue(rep["gates"]["no_lean_line"] and rep["gates"]["no_github_link"] and rep["gates"]["chapters_pass"])
            h = rep["handout"]
            self.assertEqual(h["problems"], [])
            self.assertEqual(sum(c["pages"] for c in h["chapters"]), h["pages"])      # the chapter PDFs add up to the handout
            self.assertEqual(h["links"]["notes"], 2)
            self.assertEqual(h["counts"]["ReadingNotes"], 2)
            self.assertTrue((self.L.reading / ("light" if flags else ".") / "reading-handout"
                             ).parent.is_dir())
        # the light edition: one light form printed and linked, the checks and the report
        rep = json.loads((self.L.reading / "light" / "report-light.json").read_text())
        self.assertEqual(rep["light_summary"]["summary"]["light_forms_printed"], 1)
        self.assertEqual(rep["light_summary"]["summary"]["a_pass"], 2)
        self.assertEqual(rep["handout"]["light_links"]["handout"]["links"], 1)       # the one link to a convention
        self.assertTrue((self.L.reading / "light" / "light-report.md").is_file())
        self.assertTrue((self.L.reading / "light" / "terminology-report.md").is_file())
        # the notes and the book were not touched by either build
        self.assertEqual(rep["unchanged_check"]["changed"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
