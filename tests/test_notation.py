"""The notation graph tools on a tiny workspace of two notes: one letter clash, one forward use.

alpha (unit 1, chapter I) writes $K$ for a group and uses G(x) before the note beta (unit 2, chapter II) defines it;
the letter table fixes K globally as a number field. Expected: I4 reports the global letter K with another meaning in
alpha, I2 reports G(x) as set only in a later note, `pointers` writes one pointer from alpha to the definition in beta,
and a second check then counts the use as 'with a pointer'. Run: python3 tests/test_notation.py
"""
import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/readback/scripts"))

from notation import cli, config  # noqa: E402
from notation import extract as X  # noqa: E402

PREAMBLE = r"""\documentclass{article}
\newcommand{\sect}[2]{\section{#1}\label{#2}}
\newcommand{\head}[1]{\section*{#1}}
\newcommand{\nt}[2]{\item #1: #2}
\newcommand{\Gw}[1]{G(#1)}
\newenvironment{definition}{\par}{\par}
\newenvironment{lemma}{\par}{\par}
\newenvironment{proof}{\par}{\par}
"""
ALPHA = PREAMBLE + r"""\begin{document}
\sect{Statements}{s:statements}
Let $K$ be a finite group and $x$ an element of $K$. The group $\Gw{x}$ of the element is used here.
\begin{lemma}\label{l:alpha}
If $\Gw{x}$ equals the trivial group then $x$ is good.
\end{lemma}
\head{Notation}
\nt{$K$}{a finite group}
\nt{$x$}{an element of $K$}
\end{document}
"""
BETA = PREAMBLE + r"""\begin{document}
\sect{Definitions}{s:defs}
Let $K$ be a number field.
\begin{definition}\label{d:G}
Put $\Gw{x} = \operatorname{Gal}(K(x)/K)$ for $x \in K$.
\end{definition}
\head{Notation}
\nt{$K$}{a number field}
\nt{$\Gw{x}$}{the Galois group of $x$}
\end{document}
"""


def put(p: Path, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main(list(argv))
    return rc, out.getvalue()


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        ws = cls.ws = Path(cls.tmp.name)
        put(ws / "readback.json", {"name": "tiny", "artifact": {"url": "https://example.org/art"},
                                   "site_url": "https://example.org/site",
                                   "book": {"chapters": [{"numeral": "I", "title": "First", "units": ["1"]},
                                                         {"numeral": "II", "title": "Second", "units": ["2"]}]}})
        for slug, unit, tex in (("alpha", "1", ALPHA), ("beta", "2", BETA)):
            n = ws / "notes" / slug
            put(n / f"{slug}.tex", tex)
            put(n / "spec.json", {"unit": unit, "title": slug.title(), "declarations": []})
            put(n / "concordance.json", {"declarations": {}})
        # the build of beta: Definition 2.1 has the named destination theorem.2.1
        put(ws / "notes/beta/build/beta.aux", r"\newlabel{d:G}{{2.1}{3}{Definition}{theorem.2.1}{}}" "\n"
                                              r"\newlabel{s:defs}{{2}{3}{Definitions}{section.2}{}}" "\n")
        put(ws / "notes/alpha/build/alpha.aux", r"\newlabel{s:statements}{{1}{1}{Statements}{section.1}{}}" "\n")
        put(ws / "book/notation/letters.json", {"schema": "readback/notation-letters/1", "items": [
            {"sym": "K", "gloss": "a number field", "scope": "global"}]})
        cls.out = ws / "book/notation"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def v(self):
        return json.loads((self.out / "violations.json").read_text(encoding="utf-8"))


class NotationTests(Fixture):
    def test_1_extract_check(self):
        rc, text = run("extract", "--ws", str(self.ws))
        self.assertEqual(rc, 0, text)
        self.assertIn("no export directory", text)                       # no Lean full forms: said, not hidden
        dag = json.loads((self.out / "dag.json").read_text(encoding="utf-8"))
        self.assertEqual([d["doc"] for d in dag["docs"]], ["overview", "alpha", "beta"])   # the order of the outline
        self.assertEqual([c["id"] for c in dag["chapters"]], ["I", "II"])
        self.assertFalse(dag["lean_data"])
        self.assertEqual(dag["sources"]["letters"]["kind"], "letters.json")
        self.assertIsNone(dag["sources"]["signatures"])
        rc, text = run("check", "--ws", str(self.ws))
        self.assertEqual(rc, 0, text)
        self.assertIn("no Lean export", text)
        self.assertEqual(self.v()["I1_acyclic"]["text and TeX uses"]["components_with_cycles"], 0)
        self.assertEqual(self.v()["I5_slots"]["items"], [])              # nothing to compare without Lean

    def test_2_letter_clash(self):
        run("extract", "--ws", str(self.ws))
        run("check", "--ws", str(self.ws))
        items = self.v()["I4_one_meaning"]["items"]
        clash = [i for i in items if i["kind"] == "a global letter of the letter table with another meaning"]
        self.assertEqual([i["canon"] for i in clash], ["K"])
        self.assertEqual({n["doc"] for n in clash[0]["notes"]}, {"alpha"})   # beta agrees with the table, alpha does not

    def test_3_forward_use_and_pointer(self):
        run("extract", "--ws", str(self.ws))
        run("check", "--ws", str(self.ws))
        c = self.v()["I2_defined_before_use"]["counts"]
        self.assertGreaterEqual(c.get("set only in a later note, no pointer", 0), 1, c)
        # dry run: nothing is written; --print shows the paragraph, linked to the destination of Definition 2.1 of beta
        rc, text = run("pointers", "--ws", str(self.ws), "--print")
        self.assertEqual(rc, 0, text)
        self.assertFalse((self.ws / "notes/alpha/pointers.tex").exists())
        self.assertIn(r"\notelink{beta}{theorem.2.1}{$\Gw{x}$} (Definition~2.1)", text)
        self.assertIn(r"\href{https://example.org/site/notes/#1.pdf\#nameddest=#2}", text)   # from site_url
        # --write, then the checker recognises the use as pointed
        rc, text = run("pointers", "--ws", str(self.ws), "--write")
        self.assertEqual(rc, 0, text)
        tex = (self.ws / "notes/alpha/pointers.tex").read_text(encoding="utf-8")
        self.assertRegex(tex, r"(?m)^% pointer \S+ -> beta#theorem\.2\.1$")
        self.assertFalse((self.ws / "notes/beta/pointers.tex").exists())
        run("check", "--ws", str(self.ws))
        c2 = self.v()["I2_defined_before_use"]["counts"]
        self.assertGreaterEqual(c2.get("set only in a later note, with a pointer", 0), 1, c2)
        self.assertLess(c2.get("set only in a later note, no pointer", 0), c.get("set only in a later note, no pointer", 0))

    def test_4_report(self):
        run("extract", "--ws", str(self.ws))
        run("check", "--ws", str(self.ws))
        rc, text = run("report", "--ws", str(self.ws))
        self.assertEqual(rc, 0, text)
        report = (self.out / "report.md").read_text(encoding="utf-8")
        self.assertIn("No Lean export was given", report)


    def test_5_slices(self):
        run("extract", "--ws", str(self.ws))
        run("check", "--ws", str(self.ws))
        rc, text = run("slices", "--ws", str(self.ws))
        self.assertEqual(rc, 0, text)
        a = json.loads((self.out / "slices/I.json").read_text(encoding="utf-8"))
        self.assertEqual(a["notes"], ["alpha"])
        self.assertTrue(any(i["invariant"] == "I4" and i.get("canon") == "K" for i in a["items"]))


class ConfigTests(unittest.TestCase):
    def test_defaults_and_overrides(self):
        with tempfile.TemporaryDirectory() as d:
            ws = Path(d).resolve()
            put(ws / "readback.json", {"notation": {"book_word": "book", "out": "x/out"}, "notes_url": "https://h/notes"})
            c = config.load(ws=str(ws))
            self.assertEqual(c.notes_url, "https://h/notes/")
            self.assertEqual(c.out, ws / "x/out")
            self.assertEqual(c.book_word, "book")
            self.assertIsNone(c.export)
            self.assertIsNone(c.overview)
            c = config.load(ws=str(ws), notes_url="https://o/")
            self.assertEqual(c.notes_url, "https://o/")

    def test_letters_from_memory(self):
        from notation.letters import load_letters, parse_memory
        with tempfile.TemporaryDirectory() as d:
            ws = Path(d).resolve()
            put(ws / "MEMORY.md", "* Letters fixed so far: $\\Lambda$ the von Mangoldt function; Chapter II: k a number field\n")
            c = config.load(ws=str(ws))
            items, src = load_letters(c)
            self.assertEqual(src["kind"], "MEMORY.md")
            put(c.letters_file, {"items": [{"sym": "N₀", "gloss": "a level", "scope": "chapter:II"}]})
            items, src = load_letters(c)
            self.assertEqual(src["kind"], "letters.json")
            self.assertEqual((items[0]["sym"], items[0]["scope"]), ("N_0", ("chapter", "II")))


class LeanSplit(unittest.TestCase):
    def test_signature_split(self):
        groups, res = X.split_signature("f {α : Type} (x : α) (n : ℕ) : ℕ")
        self.assertEqual(len(groups), 3)
        self.assertEqual(res.strip(), "ℕ")


if __name__ == "__main__":
    unittest.main()
