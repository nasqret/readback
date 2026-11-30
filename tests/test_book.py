#!/usr/bin/env python3
"""Tests of the book builder (skills/readback/scripts/book_build.py).

    python3 tests/test_book.py               # exit 0 when every test passes

The fixture is the two-note example of the skill (skills/readback/assets/reading/example/). The tests that need no
LaTeX look at the generated files; the last compiles the two notes and the book and checks the page numbers and the
links, and is skipped without latexmk, lualatex and poppler (the link check also needs pypdf).
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "readback" / "scripts"
EXAMPLE = ROOT / "skills" / "readback" / "assets" / "reading" / "example"
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True

import book_build                              # noqa: E402
from book_outline import outline               # noqa: E402


def have_latex() -> bool:
    return bool(shutil.which("latexmk") and shutil.which("lualatex") and shutil.which("pdfinfo"))


def have_pypdf() -> bool:
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


def mark_built(ws: Path, slug: str, problems=()):
    """What `rb.py note SLUG` leaves behind for a built note."""
    N = ws / "notes" / slug
    (N / "problems.json").write_text(json.dumps({"built": True, "problems": list(problems)}))
    (N / "reader.json").write_text(json.dumps({"pdf": f"{slug}.pdf", "unit": json.loads((N / "spec.json").read_text())["unit"]}))


def tiny_pdf(path: Path, pages: int = 1):
    """A valid PDF of `pages` empty pages, written by hand (pdfinfo reads it)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{3 + i} 0 R" for i in range(pages)) + f"] /Count {pages} >>"]
    objs += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>"] * pages
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name) / "ws"
        shutil.copytree(EXAMPLE, self.ws)

    def tearDown(self):
        self.tmp.cleanup()

    def run_book(self, *args):
        return book_build.main([str(self.ws), *args])


class OutlineAndChapters(Fixture):
    def test_chapters_and_the_reading_order_come_from_the_outline(self):
        o = outline(self.ws)
        self.assertEqual([c["numeral"] for c in o["chapters"]], ["I", "II"])
        self.assertEqual([c["notes"] for c in o["chapters"]], [["alpha"], ["beta"]])

    def test_a_note_never_built_is_left_out_and_said_so(self):
        ok, why = book_build.eligible_notes(self.ws, strict=False)
        self.assertEqual(ok, {})
        self.assertIn("never built", why["alpha"])

    def test_overfull_lines_do_not_keep_a_note_out_unless_strict(self):
        tiny_pdf(self.ws / "notes" / "alpha" / "alpha.pdf")
        mark_built(self.ws, "alpha", ["3 overfull lines (widest 9.1pt)"])
        self.assertIn("alpha", book_build.eligible_notes(self.ws, strict=False)[0])
        ok, why = book_build.eligible_notes(self.ws, strict=True)
        self.assertNotIn("alpha", ok)
        self.assertIn("1 problems", why["alpha"])
        tiny_pdf(self.ws / "notes" / "beta" / "beta.pdf")
        mark_built(self.ws, "beta", ["an undefined reference"])
        self.assertNotIn("beta", book_build.eligible_notes(self.ws, strict=False)[0])     # a real problem is never tolerated

    def test_generated_files_without_latex(self):
        for slug, n in (("alpha", 2), ("beta", 3)):
            tiny_pdf(self.ws / "notes" / slug / f"{slug}.pdf", n)
            mark_built(self.ws, slug)
        self.assertEqual(self.run_book("--no-pdf"), 0)
        G = self.ws / "book" / "generated"
        ch = (G / "chapters.tex").read_text()
        self.assertIn("\\handoutchapter{I}{Alpha}", ch)
        self.assertIn("\\handoutchapter{II}{Beta}", ch)
        self.assertIn("\\includenote{../notes/alpha/alpha.pdf}{Alpha: a weight with a fixed datum}{note:alpha}", ch)
        self.assertLess(ch.index("note:alpha"), ch.index("note:beta"))
        self.assertIn("\\unitentry{1}{", ch)                                               # a unit of a chapter's opener, not read
        counts = (G / "rb-counts.tex").read_text()
        self.assertIn("\\newcommand{\\rbNotes}{2}", counts)
        self.assertIn("\\newcommand{\\rbNotePages}{5}", counts)                            # computed from the PDFs
        self.assertIn("\\newcommand{\\rbPinShort}{0123456}", counts)
        main = (self.ws / "book" / "book.tex").read_text()
        self.assertIn("\\input{summary.tex}", main)                                        # the writer's summary is a hook
        self.assertIn("\\tableofcontents", main)
        self.assertIn("\\input{generated/chapters.tex}", main)
        macros = (G / "book-macros.tex").read_text()
        self.assertIn("picturecommand={\\notepagenumbers}", macros)                        # continuous page numbers are the default
        self.assertIn("writenewpax", macros)                                               # so is the restoration of the links
        rep = json.loads((self.ws / "book" / "book-report.json").read_text())
        self.assertEqual(rep["notes_included"], ["alpha", "beta"])

    def test_front_and_back_matter_are_files_the_writer_provides(self):
        for slug in ("alpha", "beta"):
            tiny_pdf(self.ws / "notes" / slug / f"{slug}.pdf")
            mark_built(self.ws, slug)
        (self.ws / "book" / "extra.tex").write_text("An extra section.\n")
        (self.ws / "book" / "end.tex").write_text("The end.\n")
        self.assertEqual(self.run_book("--no-pdf", "--front", "extra.tex=Preface", "--back", "end.tex=Afterword"), 0)
        main = (self.ws / "book" / "book.tex").read_text()
        self.assertIn("{Preface}", main)
        self.assertLess(main.index("\\input{extra.tex}"), main.index("\\tableofcontents"))
        self.assertGreater(main.index("\\input{end.tex}"), main.index("\\input{generated/chapters.tex}"))

    def test_without_a_summary_there_is_a_placeholder_that_says_so(self):
        for slug in ("alpha", "beta"):
            tiny_pdf(self.ws / "notes" / slug / f"{slug}.pdf")
            mark_built(self.ws, slug)
        (self.ws / "book" / "summary.tex").unlink()
        self.assertEqual(self.run_book("--no-pdf"), 0)
        self.assertIn("written last", (self.ws / "book" / "generated" / "summary-default.tex").read_text())

    def test_hooks_add_unit_facts_and_counts(self):
        for slug in ("alpha", "beta"):
            tiny_pdf(self.ws / "notes" / slug / f"{slug}.pdf")
            mark_built(self.ws, slug)
        (self.ws / "book" / "hooks.py").write_text(
            "def unit_facts(ctx, uid, row):\n    return ['%s proof lines' % (1000 + int(uid))]\n"
            "def counts(ctx):\n    return {'hExtra': '42'}\n")
        self.assertEqual(self.run_book("--no-pdf"), 0)
        ch = (self.ws / "book" / "generated" / "chapters.tex").read_text()
        self.assertIn("1001 proof lines", ch)
        self.assertIn("\\newcommand{\\hExtra}{42}", (self.ws / "book" / "generated" / "rb-counts.tex").read_text())


@unittest.skipUnless(have_latex(), "needs latexmk, lualatex and pdfinfo")
class CompiledBook(Fixture):
    def test_pages_labels_and_links(self):
        for slug in ("alpha", "beta"):
            r = subprocess.run(["latexmk", "-lualatex", "-interaction=nonstopmode", "-halt-on-error", f"{slug}.tex"],
                               cwd=self.ws / "notes" / slug, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout[-800:])
            mark_built(self.ws, slug)
        rc = self.run_book()
        rep = json.loads((self.ws / "book" / "book-report.json").read_text())
        self.assertEqual(rc, 0, rep)
        note_pages = sum(book_build.pdf_pages(self.ws / "notes" / s / f"{s}.pdf") for s in ("alpha", "beta"))
        self.assertEqual(rep["note_pages"], note_pages)
        pdf = self.ws / "book" / "book.pdf"
        self.assertGreater(rep["pages"], note_pages)                                       # title page, summary, contents, openers
        if have_pypdf():
            self.assertTrue(rep["page_labels"]["labels_equal_index"])                      # page labels = printed numbers
            self.assertEqual(rep["page_labels"]["printed_other"], 0)
            self.assertGreaterEqual(rep["page_labels"]["printed_equal_label"], rep["pages"] - 1)
            self.assertEqual(rep["links"]["notes"], 2)
            self.assertEqual(rep["links"]["included_pages"], note_pages)
            self.assertEqual(rep["links"]["max_rectangle_error_pt"] < 0.5, True)
        self.assertTrue(pdf.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
