"""The proof in layers (scripts/layers.py): the TeX it reads, the page it writes, the tiny example end to end.

    python3 tests/test_layers.py

Covers: the scanning helpers (comments, groups, macro definitions, label numbers, heads of statements, primes,
enumeration labels, \\sideset and accents for KaTeX); the conversion of a note written for the purpose (formulas,
references with their kind word, a plain "Theorem A", lists, a statement box, a proof attached by its title, a theorem
proved by a whole section, macros that skip an argument or test for an empty one, a notation macro with \\htmlData);
the tiny example built by `rb.py site` and by `rb.py layers` (the root, the layers, the background library as the leaves,
nothing left of TeX outside the formulas, every formula rendered when node is there); and the page's own files, which
ask no other host for anything. No LaTeX is needed: the notes are given as written or prebuilt.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/readback/scripts"
SAMPLE = ROOT / "examples/tiny-sample"
sys.path.insert(0, str(SCRIPTS))
import layers  # noqa: E402

NODE = shutil.which("node") is not None


def run(ws, *args, expect=0):
    r = subprocess.run([sys.executable, "-B", str(SCRIPTS / "rb.py"), *args], cwd=ws, capture_output=True, text=True, timeout=300)
    assert r.returncode == expect, f"rb.py {' '.join(args)}: exit {r.returncode}\n{r.stdout[-800:]}{r.stderr[-800:]}"
    return r


DEMO_TEX = r"""\documentclass{article}
\newcommand{\Q}{\mathbb{Q}}
\providecommand{\Q}{\mathbb{X}}
\newcommand{\pair}[3]{\langle #2,#3\rangle}   % the first argument is not shown
\newcommand{\rhf}[1]{\varrho_{f\ifx\relax#1\relax\else,#1\fi}}
\newcommand{\polarWords}[2]{$#1$ is polar with residue~$#2$}
\DeclareMathOperator{\Res}{Res}
\begin{document}
\textbf{Summary.} A note made for the tests.

\sect{Definitions}{s:def}
\begin{definition}[the sums]\label{d:s}
For $n\ge0$ let $\sumTo{n}=0+1+\dots+n$; 100\% of them are sums.
\end{definition}

\begin{lemma}[a step]\label{l:a}
For every integer~$k$: \m{k+1>k}.
\end{lemma}
\begin{proof}
Clear from Definition~\ref{d:s}, and \polarWords{E}{r} too.
\end{proof}

\statement{arith}{\phantomsection\label{t:A}\textbf{Theorem A} (the sum)\textbf{.}\enspace For every $n$:
\[2\,\sumTo{n}=n(n+1).\]}

\statement{arith}{\phantomsection\label{t:B}\textbf{Theorem B (twice).}\enspace For every $n$, $\Res(n)=n$.}

\begin{proof}[Proof of Theorem A]
By Lemma~\ref{l:a} and Theorem~B, induction on~$n$:
\begin{enumerate}[label=\textup{(\alph*)}]
\item the case $n=0$;
\item the step, with $\pair{x}{y}{z}$, $\rhf{}$ and $\rhf{V}$, and $\tilde \mathbf{y}$.
\end{enumerate}
\end{proof}

\sect{The second theorem: proof of Theorem B}{s:b}
The proof runs through one lemma.
\begin{lemma}\label{l:b}
$\Res(1)=1$.
\end{lemma}
\begin{proof}
Direct.
\end{proof}
So Theorem~B holds, by Theorem~2$'$ of nowhere.
\end{document}
"""


def demo_note(root: Path) -> Path:
    d = root / "notes" / "demo"
    d.mkdir(parents=True)
    (d / "demo.tex").write_text(DEMO_TEX, encoding="utf-8")
    decl = {"key": "sumTo", "name": "sumTo", "id": "Demo:1:5", "binders": {},
            "notation": {"macro": "sumTo", "slots": ["n"], "tex": "S(#1)", "symbol": "S"}}
    (d / "spec.json").write_text(json.dumps({"schema": "readback/note/1", "title": "Demo", "unit": "1", "declarations": [decl]}),
                                 encoding="utf-8")
    items = [{"item": "d:s", "title": "Definition 1.1", "page": 1, "dest": "theorem.1.1", "declarations": ["sumTo"]},
             {"item": "l:a", "title": "Lemma 1.2", "page": 1, "dest": "theorem.1.2", "declarations": []},
             {"item": "t:A", "title": "Theorem A", "page": 1, "dest": "section*.1", "declarations": []},
             {"item": "t:B", "title": "Theorem B", "page": 1, "dest": "section*.2", "declarations": []},
             {"item": "l:b", "title": "Lemma 2.1", "page": 2, "dest": "theorem.2.1", "declarations": []}]
    (d / "reader.json").write_text(json.dumps({"schema": "readback/reader/1", "note": "demo", "title": "Demo", "items": items,
                                               "declarations": []}), encoding="utf-8")
    (d / "concordance.json").write_text(json.dumps({"schema": "readback/concordance/1", "declarations": {
        "sumTo": {"id": "Demo:1:5", "name": "sumTo", "kind": "def", "file": "Demo.lean", "lines": [1, 2], "statement": "def sumTo"}}}),
        encoding="utf-8")
    return d


class Helpers(unittest.TestCase):
    def test_scanning(self):
        self.assertEqual(layers.strip_comments("a % c\nb \\% d"), "a \nb \\% d")
        self.assertEqual(layers.group("{a{b}c}d", 0), ("a{b}c", 7))
        self.assertEqual(layers.bracket("[x{]}y]z", 0), ("x{]}y", 7))
        m = {}
        layers.parse_macros(DEMO_TEX.split("\\begin{document}")[0], m)
        self.assertEqual(m["Q"], (0, None, "\\mathbb{Q}"))          # \providecommand does not replace it
        self.assertEqual(m["pair"][0], 3)
        self.assertEqual(m["Res"], (0, None, "\\operatorname{Res}"))

    def test_heads_and_labels(self):
        self.assertEqual(layers.head_title(r"\textbf{Theorem A} (short forms)\textbf{.}\enspace Let $P$")[:2], ("Theorem A", "short forms"))
        self.assertEqual(layers.head_title(r"\textbf{Theorem B (twice).}\enspace For")[:2], ("Theorem B", "twice"))
        self.assertEqual(layers.head_title(r"\textbf{Theorem 1} (the RH).\enspace For")[2].strip(), "For")
        self.assertEqual(layers.primed("Theorem 2$'$"), "Theorem 2′")
        self.assertEqual(layers.Note.enum_label("\\textup{(\\alph*)}", 2), "(b)")
        self.assertEqual(layers.Note.enum_label("(\\roman*)", 4), "(iv)")
        self.assertEqual(layers.Note.enum_label(None, 3), "3.")

    def test_math_for_katex(self):
        self.assertIn("\\mathop{{}\\sum\\nolimits ^{c}}\\limits", layers.fix_math("\\sideset{}{^{c}}\\sum_{x}"))
        self.assertEqual(layers.fix_math("\\tilde \\mathbf{y}"), "\\tilde{\\mathbf{y}}")


class Conversion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.ws = Path(cls.folder.name)
        demo_note(cls.ws)
        cls.note = layers.Note(cls.ws, "demo")
        layers.find_items(cls.note)

    def html(self, label, part="st"):
        it = self.note.items[label]
        if part == "st":
            return self.note.html(it["tex"], label)
        return " ".join(self.note.html(p["tex"], label) for p in it["proofs"])

    def test_items_and_proofs(self):
        items = self.note.items
        self.assertEqual({k: v["kind"] for k, v in items.items()},
                         {"d:s": "Definition", "l:a": "Lemma", "t:A": "Theorem", "t:B": "Theorem", "l:b": "Lemma"})
        self.assertEqual((items["t:A"]["display"], items["t:A"]["title"]), ("Theorem A", "the sum"))
        self.assertEqual((items["t:B"]["display"], items["t:B"]["title"]), ("Theorem B", "twice"))
        self.assertEqual(len(items["l:a"]["proofs"]), 1)
        self.assertEqual(items["t:A"]["proofs"][0]["head"], "Proof of Theorem A")
        self.assertTrue(items["t:B"]["proofs"] and items["t:B"]["proofs"][0]["head"].startswith("Proof (§"))   # a section proves it

    def test_text(self):
        st = self.html("d:s")
        self.assertIn('<span class="m">n\\ge0</span>', st)
        self.assertIn("100%", st)
        self.assertNotIn("~", self.html("l:a"))
        pf = self.html("l:a", "proof")
        self.assertIn('<a class="r" data-n="demo/d:s">Definition 1.1</a>', pf)        # the kind word belongs to the link
        self.assertIn("is polar with residue", pf)
        a = self.html("t:A", "proof")
        self.assertIn('data-n="demo/l:a"', a)
        self.assertIn('<a class="r" data-n="demo/t:B">Theorem B</a>', a)            # a plain "Theorem~B"
        self.assertIn('<span class="li">(a)</span>', a)
        self.assertIn('<span class="li">(b)</span>', a)
        self.assertIn("\\langle y,z\\rangle", a)                                       # the argument the body skips is gone
        self.assertIn("\\varrho_{f}", a)
        self.assertIn("\\varrho_{f,V}", a)
        self.assertIn("\\tilde{\\mathbf{y}}", a)
        b = self.html("t:B", "proof")
        self.assertIn('data-n="demo/l:b"', b)                                          # the lemma inside the section is a step
        self.assertIn("Theorem 2′", b)
        for h in (st, pf, a, b):
            outside = re.sub(r'<span class="m">.*?</span>|<div class="dm"[^>]*>.*?</div>|<[^>]+>', "", h, flags=re.S)
            self.assertFalse(re.search(r"\\[A-Za-z]|[{}$]", outside), outside)

    def test_styled_group_with_blocks(self):
        # a body in italics that holds a list and a display, and an \emph that holds a list: no block may stand inside
        # <p> or <em>, or the browser closes the paragraph there and opens the <em> again inside every item of the list,
        # before its label, and the item's layout breaks (one word per line)
        h = self.note.html("{\\itshape Let $n\\ge0$. Then\\begin{enumerate}\\item[(i)] one,\\item[(ii)] two,"
                           "\\end{enumerate}and \\[n+1>0.\\] \\emph{So\\begin{itemize}\\item three\\end{itemize}}}", "t:A")
        for tag in ("p", "em"):
            for inner in re.findall(r"<%s>(.*?)</%s>" % (tag, tag), h, flags=re.S):
                self.assertNotRegex(inner, r"<(ol|ul|div|table)\b", h)
        self.assertTrue(h.startswith('<div class="sty-it">'), h)
        self.assertIn('<li><span class="li">(i)</span><div>one,</div></li>', h)
        self.assertIn('<div class="dm"', h)
        self.assertEqual(h.count('<div class="sty-it">'), 2, h)                        # the \emph is a styled block too

    def test_macros(self):
        m = self.note.katex_macros()
        self.assertEqual(m["\\sumTo"], "\\htmlData{dk=sumTo}{S(#1)}")               # made from the spec: no data.tex here
        self.assertNotIn("\\pair", m)                                                  # expanded before KaTeX
        self.assertNotIn("\\rhf", m)
        self.assertNotIn("\\polarWords", m)                                            # text, not mathematics
        self.assertEqual(m["\\Q"], "\\mathbb{Q}")


class TinyExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        tmp = Path(cls.folder.name)
        cls.ws = tmp / "ws"
        art = tmp / "artifact"
        shutil.copytree(ROOT / "examples/tiny-lean", art, ignore=shutil.ignore_patterns(".lake", "lake-manifest.json"))
        run(tmp, "init", str(cls.ws), "--artifact", str(art), "--root", "Tiny.Main", "--name", "Tiny sums")
        shutil.copytree(SAMPLE / "units/3", cls.ws / "reading/units/3")
        shutil.copytree(SAMPLE / "notes/gauss", cls.ws / "notes/gauss")
        run(cls.ws, "check", "3")
        run(cls.ws, "status")
        cls.said = run(cls.ws, "site").stdout
        cls.out = cls.ws / "site" / "layers"

    def test_built_with_the_site(self):
        self.assertIn("the proof in layers:", self.said)
        g = json.loads((self.out / "data" / "graph.json").read_text(encoding="utf-8"))
        self.assertEqual(g["schema"], "readback/layers/1")
        nodes = g["nodes"]
        self.assertEqual(nodes[g["root"]]["id"], "gauss/t:A")                      # the result no other one quotes
        self.assertEqual(g["counts"][0], 1)
        self.assertTrue(all(n.get("L") is None or n["L"] < len(g["counts"]) for n in nodes))
        lib = [n for n in nodes if n["id"].startswith("lib/")]
        self.assertTrue(lib and all(n["k"] == "B" for n in lib))                       # units outside the chapters are leaves
        self.assertTrue(all("u" not in n and "f" not in n for n in lib))
        for n in nodes:
            if n.get("up") is not None:
                self.assertEqual(nodes[n["up"]]["L"], n["L"] - 1)

    def test_no_tex_left_and_formulas_render(self):
        sh = json.loads((self.out / "data" / "n" / "gauss.json").read_text(encoding="utf-8"))
        self.assertTrue(sh["items"] and "\\sumTo" in sh["macros"])
        for it in sh["items"].values():
            for h in [it["st"]] + [p["html"] for p in it["pf"]]:
                outside = re.sub(r'<span class="m">.*?</span>|<div class="dm"[^>]*>.*?</div>|<[^>]+>', "", h, flags=re.S)
                self.assertFalse(re.search(r"\\[A-Za-z]|\$", outside), outside)
        rep = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        if NODE:
            self.assertGreater(rep["katex"]["checked"], 10)
            self.assertEqual(rep["katex"]["failed"], 0, rep["katex"].get("errors"))

    def test_zz_command_and_page(self):          # last: it rebuilds without the check
        r = run(self.ws, "layers", "--no-check")
        self.assertIn("layers:", r.stdout)
        page = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertFalse(re.search(r'(?:src|href)="(?:https?:)?//', page))             # no other host is asked
        self.assertIn('src="../assets/vendor/katex/katex.min.js"', page)
        js = (self.out / "layers.js").read_text(encoding="utf-8")
        self.assertEqual(sorted(set(re.findall(r"(?:getJSON|fetch)\('([^']*)", js))),
                         ["../stamp.json", "data/graph.json", "data/lib/", "data/n/", "data/sp/"])
        front = (self.ws / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="layers/index.html"', front)


if __name__ == "__main__":
    unittest.main()
