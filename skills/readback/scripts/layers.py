#!/usr/bin/env python3
"""The proof in layers: a reader's way down from the root theorem through the results that each proof quotes.

    python3 tools/layers.py [--ws DIR] [--site DIR] [--out DIR] [--no-check]

Layer 0 is the root theorem (the first root of the kernel export). A result is in layer k when the shortest chain
of quotations from the root down to it has k steps. "Quotes" means: the note's proof of the result cites it (a \\ref,
"Lemma 4.2", "Input 3", resolved to where the quoted result is proved), or the formal proof uses it (an edge of the
kernel export between their declarations, or a use recorded by a step of the structured proof). Inputs are
transparent: a link to "Input 3" leads to the result where that input is proved. Definitions, settings and conventions
are not layers: they open as hover cards. The library results that the argument quotes by reference (the catalogue)
are the last layer, the bedrock: their proofs are not read here, their literature is given.

Reads, and never writes:
    notes/<slug>/<slug>.tex, data.tex, spec.json, reader.json, concordance.json, build/<slug>.aux, its macro files
    reading/units/<u>/unit.json and proofs/*.json, book/site/claims-tex/<u>.json (typeset steps)
    reading/ledger/owner-edges.json.gz, reading/ledger/export-deps.json.gz (the kernel's edges and roots)
    book/plan/catalogue/part-*.json (the library results the argument quotes, with the literature)
    <site>/declarations.json (the pages of the reading site)
Writes into --out (default <site>/layers): index.html, layers.js, layers.css, data/graph.json, data/n/<slug>.json,
data/lib.json, report.json. The page uses the site's vendored KaTeX and fonts (../assets/vendor).

Every formula is checked with KaTeX (node and the vendored KaTeX) unless --no-check; the report lists the failures.
Standard library only.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from book_outline import outline  # noqa: E402

esc = html.escape
ASSETS = next((d for d in (HERE.parent / "assets" / "layers", HERE / "layers") if d.is_dir()), HERE / "layers")
ENVS = ("theorem", "lemma", "proposition", "corollary", "definition", "setting", "remark", "example", "conventions")
KIND = {"theorem": "Theorem", "lemma": "Lemma", "proposition": "Proposition", "corollary": "Corollary",
        "definition": "Definition", "setting": "Setting", "remark": "Remark", "example": "Example",
        "conventions": "Conventions"}
RESULTS = {"Theorem", "Lemma", "Proposition", "Corollary", "Statement"}          # quoted results: they have layers
CODE = {"Theorem": "T", "Lemma": "L", "Proposition": "P", "Corollary": "C", "Statement": "X", "Definition": "D",
        "Setting": "S", "Conventions": "N", "Remark": "R", "Example": "E", "Input": "I"}
MATH_ENVS = ("equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*", "flalign",
             "flalign*", "alignat", "alignat*", "displaymath", "eqnarray", "eqnarray*")
LAYOUT = re.compile(r"\\(csname|expandafter|refstepcounter|par\b|fontsize|vspace|addvspace|noindent|hangindent|llap|"
                    r"rlap|Needspace|tikz|fcolorbox|parbox|setlength|leanquote|trivlist|pushQED|popQED|item\b|"
                    r"begin|end\b|label|phantomsection|href|newcommand|def\b|section|textbf|selectfont|color\b)")
REF_WORDS = ("Theorem", "Theorems", "Lemma", "Lemmas", "Proposition", "Propositions", "Corollary", "Corollaries",
             "Definition", "Definitions", "Setting", "Settings", "Input", "Inputs", "Remark", "Remarks", "Statement",
             "Statements", "Example", "Fact", "Facts")
ACCENTS = {"'": "\u0301", "`": "\u0300", '"': "\u0308", "^": "\u0302", "~": "\u0303", "=": "\u0304", ".": "\u0307",
           "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328", "r": "\u030a"}
SYMBOLS = {"S": "§", "P": "¶", "dots": "…", "ldots": "…", "textperiodcentered": "·", "textendash": "–",
           "textemdash": "—", "enspace": "\u2002", "quad": "\u2003", "qquad": "\u2003\u2003", "thinspace": "\u2009",
           "slash": "/", "ss": "ß", "oe": "œ", "OE": "Œ", "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "aa": "å", "l": "ł", "L": "Ł",
           "i": "ı", "textbackslash": "\\", "textasciitilde": "~", "copyright": "©", "textdegree": "°",
           "textquoteright": "’", "textquoteleft": "‘", "nobreakspace": "\u00a0", "space": " ", "newline": "<br>",
           "linebreak": "<br>", "TeX": "TeX", "LaTeX": "LaTeX", "qed": "", "qedhere": "", "hfill": " ",
           "break": "", "allowbreak": "", "nobreak": "", "unskip": "", "ignorespaces": "", "phantomsection": "",
           "selectfont": "", "noindent": "", "nopagebreak": "", "pagebreak": "", "smallskip": "", "medskip": "",
           "bigskip": "", "raggedright": "", "centering": "", "leanfont": "", "sffamily": "", "rmfamily": "",
           "normalfont": "", "upshape": "", "small": "", "footnotesize": "", "normalsize": "", "large": "",
           "Large": "", "relax": "", "protect": "", "leavevmode": "", "par": "\n\n", "item": "", "strut": "",
           "displaystyle": "", "linespread": "", "clearpage": "", "newpage": "", "indent": "", "frenchspacing": "",
           "ArtifactName": None}
DROP1 = {"label", "vspace", "vspace*", "hspace*", "Needspace", "needspace", "addvspace", "lean", "leanline", "quoted",
         "leanquote", "color", "pageref", "index", "hypertarget", "phantom", "enlargethispage", "nolinkurl",
         "thispagestyle", "pagestyle", "addtocounter", "setcounter", "stepcounter", "refstepcounter", "cs"}
DROP2 = {"fontsize", "setlength", "addtolength", "crow"}
WRAP = {"emph": "em", "textit": "em", "kw": "em", "textsl": "em", "textbf": "strong", "texttt": "code",
        "textsc": "span class=\"sc\"", "textsuperscript": "sup", "textsubscript": "sub", "underline": "u",
        "subhead": "strong class=\"rh\""}
PLAIN = {"textup", "textrm", "textnormal", "mbox", "text", "textmd", "textsf", "hbox", "makebox", "fbox",
         "relax", "nolinebreak", "foreignlanguage", "mathrm", "ensuremath", "centerline"}
SYM = {"symit": "\\mathit{#1}", "symbf": "\\mathbf{#1}", "symsf": "\\mathsf{#1}", "symup": "\\mathrm{#1}",
       "symcal": "\\mathcal{#1}", "symscr": "\\mathscr{#1}", "symfrak": "\\mathfrak{#1}", "symbb": "\\mathbb{#1}",
       "symbfit": "\\boldsymbol{#1}", "symbfsf": "\\mathbf{#1}", "symnormal": "#1", "symrm": "\\mathrm{#1}",
       "symtt": "\\mathtt{#1}", "qedhere": "", "mathbbm": "\\mathbb{#1}", "bm": "\\boldsymbol{#1}",
       "ensuremath": "#1", "m": "#1", "textup": "\\textrm{#1}", "nobreakdash": "", "xspace": "", "leanfont": ""}
PRIMES = {"'": "′", "''": "″", "^\\prime": "′", "\\prime": "′", "^{\\prime}": "′", "{}'": "′"}


def primed(t: str) -> str:
    """Labels such as "Theorem 2$'$": the prime as a character, as the page writes them."""
    return re.sub(r"\$\s*('{1,2}|\^?\{?\\prime\}?)\s*\$", lambda m: PRIMES.get(m.group(1), "′"), t or "")


IFX = re.compile(r"\\ifx\\relax#(\d)\\relax(.*?)\\else(.*?)\\fi", re.S)


# --------------------------------------------------------------------------------------------------- TeX scanning
def strip_comments(t: str) -> str:
    out = []
    for line in t.split("\n"):
        i = 0
        while True:
            j = line.find("%", i)
            if j < 0:
                out.append(line)
                break
            k, bs = j, 0
            while k > 0 and line[k - 1] == "\\":
                bs, k = bs + 1, k - 1
            if bs % 2 == 0:
                out.append(line[:j])
                break
            i = j + 1
    return "\n".join(out)


def group(t: str, i: int) -> tuple[str, int]:
    """t[i] == '{': the content and the index after the matching brace."""
    depth, j, n = 0, i, len(t)
    while j < n:
        c = t[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return t[i + 1:j], j + 1
        j += 1
    return t[i + 1:], n


def bracket(t: str, i: int) -> tuple[str, int]:
    """t[i] == '[': the content up to the matching ']' at brace depth 0."""
    depth, j, n = 0, i + 1, len(t)
    while j < n:
        c = t[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == "]" and depth == 0:
            return t[i + 1:j], j + 1
        j += 1
    return t[i + 1:], n


def skip_ws(t: str, i: int) -> int:
    while i < len(t) and t[i] in " \t\n":
        i += 1
    return i


def arg(t: str, i: int) -> tuple[str, int]:
    i = skip_ws(t, i)
    if i >= len(t):
        return "", i
    if t[i] == "{":
        return group(t, i)
    if t[i] == "\\":
        m = re.match(r"\\([A-Za-z@]+|.)", t[i:])
        return m.group(0), i + len(m.group(0))
    return t[i], i + 1


def oarg(t: str, i: int) -> tuple[str | None, int]:
    j = skip_ws(t, i)
    if j < len(t) and t[j] == "[":
        return bracket(t, j)
    return None, i


def env_end(t: str, name: str, start: int) -> tuple[int, int]:
    """From start (just after \\begin{name}), the index of the matching \\end{name} and the index after it."""
    b, e = "\\begin{%s}" % name, "\\end{%s}" % name
    depth, j = 1, start
    while True:
        nb, ne = t.find(b, j), t.find(e, j)
        if ne < 0:
            return len(t), len(t)
        if 0 <= nb < ne:
            depth, j = depth + 1, nb + len(b)
            continue
        depth -= 1
        if depth == 0:
            return ne, ne + len(e)
        j = ne + len(e)


def parse_macros(t: str, into: dict) -> None:
    """\\newcommand, \\renewcommand, \\providecommand, \\DeclareMathOperator, \\def: name -> (nargs, default, body)."""
    for m in re.finditer(r"\\(?:newcommand|renewcommand|providecommand)\*?\s*(\{\\([A-Za-z@]+)\}|\\([A-Za-z@]+))", t):
        name = m.group(2) or m.group(3)
        i, nargs, default = m.end(), 0, None
        j = skip_ws(t, i)
        if j < len(t) and t[j] == "[":
            n, j = bracket(t, j)
            nargs = int(n) if n.strip().isdigit() else 0
            k = skip_ws(t, j)
            if k < len(t) and t[k] == "[":
                default, j = bracket(t, k)
        j = skip_ws(t, j)
        if j < len(t) and t[j] == "{":
            body, _ = group(t, j)
            if m.group(0).startswith("\\providecommand") and name in into:
                continue
            into[name] = (nargs, default, body)
    for m in re.finditer(r"\\DeclareMathOperator(\*?)\s*\{\\([A-Za-z@]+)\}\s*\{", t):
        body, _ = group(t, m.end() - 1)
        into[m.group(2)] = (0, None, "\\operatorname%s{%s}" % (m.group(1), body))
    for m in re.finditer(r"\\def\\([A-Za-z@]+)\s*\{", t):
        body, _ = group(t, m.end() - 1)
        into.setdefault(m.group(1), (0, None, body))


def parse_aux(p: Path) -> dict:
    """\\newlabel{X}{{number}{page}{title}{dest}{}} -> X: (number, page, title, dest)."""
    out = {}
    try:
        t = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for m in re.finditer(r"\\newlabel\{([^}]*)\}\{", t):
        try:
            body, _ = group(t, m.end() - 1)
            parts, i = [], 0
            while len(parts) < 4:
                i = skip_ws(body, i)
                if i >= len(body) or body[i] != "{":
                    break
                g, i = group(body, i)
                parts.append(g)
            if len(parts) >= 4:
                num = re.sub(r"\\[A-Za-z@]+\s*|[{}]", "", parts[0]).strip()
                out[m.group(1)] = (num,) + tuple(parts[1:4])
        except Exception:
            continue
    return out


def in_math(t: str, pos: int) -> bool:
    """Is position pos of t inside inline math, a display bracket or a display environment? (cheap; for labels)"""
    before = t[:pos]
    if (len(re.findall(r"(?<!\\)\$", before)) % 2) == 1:
        return True
    if before.rfind("\\[") > before.rfind("\\]"):
        return True
    for env in ("equation", "align", "gather", "multline"):
        if max(before.rfind("\\begin{%s}" % env), before.rfind("\\begin{%s*}" % env)) > \
                max(before.rfind("\\end{%s}" % env), before.rfind("\\end{%s*}" % env)):
            return True
    return False


def roman(n: int) -> str:
    vals = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
            (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
    s = ""
    for v, r in vals:
        while n >= v:
            s, n = s + r, n - v
    return s


def split_items(t: str) -> list[tuple[str | None, str]]:
    """The \\item's of a list body at depth 0: [(label or None, content)]."""
    out, depth, i, n = [], 0, 0, len(t)
    starts = []
    while i < n:
        if t.startswith("\\begin{", i):
            name, j = group(t, i + 6)
            if name in ("enumerate", "itemize", "description"):
                depth += 1
            i = j
            continue
        if t.startswith("\\end{", i):
            name, j = group(t, i + 4)
            if name in ("enumerate", "itemize", "description"):
                depth -= 1
            i = j
            continue
        if t[i] == "\\" and t.startswith("\\item", i) and not t[i + 5:i + 6].isalpha() and depth == 0:
            starts.append(i)
            i += 5
            continue
        if t[i] == "\\":
            i += 2
            continue
        if t[i] == "{":
            _, i = group(t, i)
            continue
        i += 1
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else n
        body = t[s + 5:e]
        lab, j = oarg(body, 0)
        out.append((lab, body[j:] if lab is not None else body))
    return out


# ---------------------------------------------------------------------------------------------------- conversion
class Note:
    """One note: its TeX, macros, labels, items, and the converter's context."""

    def __init__(self, ws: Path, slug: str):
        self.ws, self.slug = ws, slug
        d = ws / "notes" / slug
        raw = (d / f"{slug}.tex").read_text(encoding="utf-8")
        pre, _, body = raw.partition("\\begin{document}")
        body = body.split("\\end{document}")[0]
        self.macros: dict = {}
        parse_macros(strip_comments(pre), self.macros)
        for name in ["data.tex"] + re.findall(r"\\input\{([^}]+)\}", raw):
            f = d / (name if name.endswith(".tex") else name + ".tex")
            if f.is_file() and name != "pointers.tex":
                parse_macros(strip_comments(f.read_text(encoding="utf-8")), self.macros)
        if (d / "pointers.tex").is_file():
            parse_macros(strip_comments((d / "pointers.tex").read_text(encoding="utf-8")), self.macros)
        self.body = strip_comments(body)
        self.aux = parse_aux(d / "build" / f"{slug}.aux")
        self.spec = json.loads((d / "spec.json").read_text(encoding="utf-8"))
        self.reader = json.loads((d / "reader.json").read_text(encoding="utf-8"))
        for it in self.reader.get("items") or []:         # without the build's .aux, the numbers of the items' titles
            m = re.search(r"([A-Z]′?|\d+(?:\.\d+)*′?)\s*$", primed(it.get("title") or ""))
            if it.get("item") and it["item"] not in self.aux and m:
                self.aux[it["item"]] = (m.group(1), str(it.get("page") or ""), "", it.get("dest") or "")
        self.conc = json.loads((d / "concordance.json").read_text(encoding="utf-8")).get("declarations", {})
        self.items: dict[str, dict] = {}            # label -> item
        self.titles: dict[str, str] = {}            # "Lemma 4.2" -> label
        self.eqs: dict[str, list] = {}              # equation label -> [number, tex]
        self.bib: dict[str, str] = {}               # cite key -> html
        self.notation: dict[str, str] = {}          # macro -> declaration key (functions the artifact defines)
        for e in self.spec.get("declarations") or []:
            n = e.get("notation")
            if isinstance(n, dict) and n.get("macro"):
                self.notation[n["macro"]] = e["key"]
                for w in (n.get("also") or {}):
                    self.notation[w] = e["key"]
                # a note that has not been built has no data.tex: its notations are made from the spec, as the build makes them
                if n["macro"] not in self.macros and isinstance(n.get("tex"), str):
                    self.macros[n["macro"]] = (len(n.get("slots") or []), None, n["tex"])
                for w, body in (n.get("also") or {}).items():
                    if w not in self.macros and isinstance(body, str):
                        self.macros[w] = (max([int(x) for x in re.findall(r"#(\d)", body)] or [0]), None, body)
        self.warn: collections.Counter = collections.Counter()
        self.math: list = []                        # every formula: (key, tex, display)
        self.refs: list = []

    # ------------------------------------------------------------------ the KaTeX macros of this note
    def katex_macros(self) -> dict:
        out = {}
        for name, (nargs, default, body) in self.macros.items():
            if "$" in body or LAYOUT.search(body) or name.startswith("LN@") or name.startswith("LQ@") \
                    or name in self.pyexp:
                continue
            if default is not None:                  # KaTeX has no optional arguments: the default is used
                body = body.replace("#1", default)
                body = re.sub(r"#(\d)", lambda m: "#%d" % (int(m.group(1)) - 1), body)
            b = fix_math(body)
            if name in self.notation:
                b = "\\htmlData{dk=%s}{%s}" % (self.notation[name], b)
            out["\\" + name] = b
        for k, v in SYM.items():
            out.setdefault("\\" + k, v)
        return out

    @property
    def pyexp(self) -> set:
        """Macros that KaTeX cannot take as they are: an \\ifx test, or an argument the body skips (KaTeX counts the
        arguments from #1 upwards and stops at the first one missing). They are expanded here, before KaTeX."""
        if not hasattr(self, "_pyexp"):
            out = set()
            for name, (nargs, default, body) in self.macros.items():
                if "$" in body or LAYOUT.search(body):
                    continue
                k = nargs - (1 if default is not None else 0)
                used = {int(x) for x in re.findall(r"#(\d)", body)}
                if "\\ifx" in body or (nargs and used and used != set(range(1, max(used) + 1))) or \
                        (nargs and not used):
                    out.add(name)
                del k
            self._pyexp = out
        return self._pyexp

    def expand_ifx(self, tex: str) -> str:
        """Macros with \\ifx\\relax#1\\relax A\\else B\\fi (an empty-argument test) are expanded here: KaTeX has no \\ifx."""
        for name in sorted(self.pyexp, key=len, reverse=True):
            nargs, default, body = self.macros[name]
            if ("\\" + name) not in tex:
                continue
            out, i = [], 0
            pat = re.compile(r"\\%s(?![A-Za-z@])" % re.escape(name))
            while True:
                m = pat.search(tex, i)
                if not m:
                    out.append(tex[i:])
                    break
                out.append(tex[i:m.start()])
                j, args = m.end(), []
                for _ in range(nargs):
                    a, j = arg(tex, j)
                    args.append(a)
                b2 = IFX.sub(lambda mm: mm.group(2) if not args[int(mm.group(1)) - 1].strip() else mm.group(3), body)
                b2 = substitute(b2, args)
                if name in self.notation:
                    b2 = "\\htmlData{dk=%s}{%s}" % (self.notation[name], b2)
                out.append("{" + b2 + "}")
                i = j
            tex = "".join(out)
        return tex

    # ------------------------------------------------------------------ conversion of a piece of text
    def html(self, s: str, key: str) -> str:
        self.key, self.refs = key, []
        pieces = self.walk(s, depth=0)
        out = assemble(pieces)
        out = self.plain_refs(out)
        # punctuation after a formula stays on its line
        out = re.sub(r'(<span class="m">[^<]*</span>)([.,;:!?)\]]+)', r'<span class="nw">\1\2</span>', out)
        return out.strip()

    def walk(self, s: str, depth: int) -> list:
        """A list of pieces: ('t', inline html), ('b', block html), ('p',) a paragraph break."""
        out, buf = [], []
        i, n = 0, len(s)

        def flush():
            if buf:
                out.append(("t", "".join(buf)))
                buf.clear()

        if depth > 40:
            self.warn["recursion"] += 1
            return [("t", esc(s))]
        while i < n:
            c = s[i]
            if c == "\\":
                m = re.match(r"\\([A-Za-z@]+\*?|.)", s[i:])
                if not m:
                    i += 1
                    continue
                name = m.group(1)
                i += len(m.group(0))
                if name in ("[",):
                    j = s.find("\\]", i)
                    j = n if j < 0 else j
                    flush()
                    out.append(("b", self.display(s[i:j], None)))
                    i = j + 2
                    continue
                if name == "(":
                    j = s.find("\\)", i)
                    j = n if j < 0 else j
                    buf.append(self.inline(s[i:j]))
                    i = j + 2
                    continue
                if name == "\\":
                    _, i = oarg(s, i)
                    buf.append("<br>")
                    continue
                if name in ",;:>":
                    buf.append("\u2009")
                    continue
                if name in "!/-@" or name == "-":
                    continue
                if name == " ":
                    buf.append(" ")
                    continue
                if name in "%&#$_{}":
                    buf.append(esc(name))
                    continue
                if name in ACCENTS:
                    a, i = arg(s, i)
                    a = a.replace("\\i", "ı").strip("{}")
                    buf.append(unicodedata.normalize("NFC", a + ACCENTS[name]))
                    continue
                if name == "begin":
                    env, i = group(s, skip_ws(s, i))
                    a, b = env_end(s, env, i)
                    flush()
                    out.extend(self.environment(env, s[i:a], depth))
                    i = b
                    continue
                if name == "end":
                    _, i = group(s, skip_ws(s, i))
                    continue
                if name in ("ref", "ref*"):
                    lab, i = arg(s, i)
                    self.reference(lab, buf)
                    continue
                if name == "eqref":
                    lab, i = arg(s, i)
                    num = self.aux.get(lab, ("?",))[0]
                    if lab in self.eqs or lab in self.aux:
                        buf.append('<a class="eq" data-eq="%s">(%s)</a>' % (esc(f"{self.slug}/{lab}"), esc(num)))
                    else:
                        buf.append("(%s)" % esc(num))
                    continue
                if name == "lyitem":                 # a statement inside a section that proves a theorem: a step
                    lab, i = arg(s, i)
                    it = self.items.get(lab)
                    if it:
                        self.refs.append(("item", lab))
                        flush()
                        ttl = assemble(self.walk(it["title"], depth + 1), inline=True) if it.get("title") else ""
                        out.append(("b", '<p class="step">→ <a class="r" data-n="%s">%s</a>%s</p>'
                                    % (esc(f"{self.slug}/{lab}"), esc(it["display"]), (" (" + ttl + ")") if ttl else "")))
                    continue
                if name == "nameref":
                    lab, i = arg(s, i)
                    buf.append(esc(self.aux.get(lab, ("", "", lab))[2]))
                    continue
                if name in ("cite", "citep", "citet"):
                    note, i = oarg(s, i)
                    keys, i = arg(s, i)
                    for k in [k.strip() for k in keys.split(",") if k.strip()]:
                        extra = (", " + "".join(t for k2, t in self.walk(note, depth + 1) if k2 == "t")) if note else ""
                        buf.append('<a class="ci" data-cite="%s">[%s%s]</a>' % (esc(k), esc(k), extra))
                        self.refs.append(("cite", k))
                    continue
                if name == "m" or name == "ensuremath":
                    a, i = arg(s, i)
                    buf.append(self.inline(a))
                    continue
                if name in ("href",):
                    url, i = arg(s, i)
                    txt, i = arg(s, i)
                    inner = assemble(self.walk(txt, depth + 1), inline=True)
                    if url.startswith("http"):
                        buf.append('<a class="x" href="%s" target="_blank" rel="noopener">%s</a>'
                                   % (esc(url.replace("\\#", "#").replace("\\%", "%")), inner))
                    else:
                        buf.append(inner)
                    continue
                if name == "url":
                    url, i = arg(s, i)
                    buf.append('<a class="x" href="%s" target="_blank" rel="noopener">%s</a>' % (esc(url), esc(url)))
                    continue
                if name == "notelink":
                    slug, i = arg(s, i)
                    dest, i = arg(s, i)
                    txt, i = arg(s, i)
                    inner = assemble(self.walk(txt, depth + 1), inline=True)
                    buf.append('<a class="nl" data-note="%s" data-dest="%s">%s</a>' % (esc(slug), esc(dest), inner))
                    continue
                if name in WRAP:
                    a, i = arg(s, i)
                    tag = WRAP[name]
                    pieces = self.walk(a, depth + 1)
                    if any(p[0] == "b" for p in pieces):            # it holds a list or a display: a block of its own
                        flush()
                        out.append(styled_block(tag, pieces))
                        continue
                    inner = assemble(pieces, inline=True)
                    buf.append("<%s>%s</%s>" % (tag, inner, tag.split()[0]))
                    continue
                if name in PLAIN:
                    if name == "makebox":
                        _, i = oarg(s, i)
                        _, i = oarg(s, i)
                    a, i = arg(s, i)
                    buf.append(assemble(self.walk(a, depth + 1), inline=True))
                    continue
                if name in DROP1:
                    if name in ("vspace*", "hspace*"):
                        pass
                    _, i = oarg(s, i)
                    _, i = arg(s, i)
                    continue
                if name in DROP2:
                    _, i = arg(s, i)
                    _, i = arg(s, i)
                    continue
                if name == "rule":               # a strut or a box drawn with \rule[raise]{width}{height}: nothing to read
                    _, i = oarg(s, i)
                    _, i = arg(s, i)
                    _, i = arg(s, i)
                    continue
                if name in ("hspace",):
                    _, i = arg(s, i)
                    buf.append(" ")
                    continue
                if name in ("statement",):
                    _, i = arg(s, i)
                    a, i = arg(s, i)
                    flush()
                    out.append(("b", '<div class="box">%s</div>' % assemble(self.walk(a, depth + 1))))
                    continue
                if name in ("sect", "head"):
                    a, i = arg(s, i)
                    if name == "sect":
                        _, i = arg(s, i)
                    flush()
                    out.append(("b", "<h4>%s</h4>" % assemble(self.walk(a, depth + 1), inline=True)))
                    continue
                if name == "nt":
                    a, i = arg(s, i)
                    b, i = arg(s, i)
                    flush()
                    out.append(("b", '<div class="nt">%s <span>%s</span></div>'
                                % (assemble(self.walk(a, depth + 1), inline=True),
                                   assemble(self.walk(b, depth + 1), inline=True))))
                    continue
                if name == "inputhead":
                    a, i = arg(s, i)
                    b, i = arg(s, i)
                    buf.append("<strong>Input</strong> (%s; %s). " % (assemble(self.walk(a, depth + 1), inline=True),
                                                                       assemble(self.walk(b, depth + 1), inline=True)))
                    continue
                if name == "src":
                    a, i = arg(s, i)
                    flush()
                    out.append(("b", '<p class="src">%s</p>' % assemble(self.walk(a, depth + 1), inline=True)))
                    continue
                if name == "footnote":
                    a, i = arg(s, i)
                    buf.append('<span class="fn">(%s)</span>' % assemble(self.walk(a, depth + 1), inline=True))
                    continue
                if name in SYMBOLS:
                    v = SYMBOLS[name]
                    if v is None:
                        v = self.expand_text(name)
                    if v == "\n\n":
                        flush()
                        out.append(("p",))
                    elif v:
                        buf.append(v if v == "<br>" else esc(v))
                    if name in ("item",):
                        _, i = oarg(s, i)
                    continue
                if name in self.macros:
                    nargs, default, body = self.macros[name]
                    args = []
                    if default is not None:
                        o, i = oarg(s, i)
                        args.append(default if o is None else o)
                        nargs -= 1
                    for _ in range(nargs):
                        a, i = arg(s, i)
                        args.append(a)
                    if True:                             # in running text a macro is text: LaTeX compiled it there
                        exp = substitute(body, args)
                        inner = assemble(self.walk(exp, depth + 1), inline=True)
                        if name in self.notation:
                            inner = '<span class="w" data-dk="%s">%s</span>' % (esc(self.notation[name]), inner)
                        buf.append(inner)
                    else:                                # a mathematical macro in running text: typeset it
                        self.warn["math macro in text: \\" + name] += 1
                        buf.append(self.inline("\\" + name + "".join("{%s}" % a for a in args)))
                    continue
                self.warn["unknown \\" + name] += 1
                continue
            if c == "$":
                if s.startswith("$$", i):
                    j = s.find("$$", i + 2)
                    j = n if j < 0 else j
                    flush()
                    out.append(("b", self.display(s[i + 2:j], None)))
                    i = j + 2
                    continue
                j = i + 1
                while j < n and not (s[j] == "$" and s[j - 1] != "\\"):
                    j += 1
                inner = s[i + 1:j].strip()
                if inner in PRIMES:                  # "Theorem 2$'$": a prime is text
                    buf.append(PRIMES[inner])
                else:
                    buf.append(self.inline(s[i + 1:j]))
                i = j + 1
                continue
            if c == "{":
                g, i = group(s, i)
                r = self.font_group(g, depth)
                if isinstance(r, tuple):                            # the group holds a list or a display
                    flush()
                    out.append(r)
                else:
                    buf.append(r)
                continue
            if c == "}":
                i += 1
                continue
            if c == "~":                             # an ordinary space: the notes' face draws U+00A0 half as wide again
                buf.append(" ")
                i += 1
                continue
            if c == "\n":
                j = i + 1
                while j < n and s[j] in " \t":
                    j += 1
                if j < n and s[j] == "\n":
                    flush()
                    out.append(("p",))
                    while j < n and s[j] in " \t\n":
                        j += 1
                    i = j
                else:
                    buf.append(" ")
                    i += 1
                continue
            if c == "-":
                if s.startswith("---", i):
                    buf.append("—")
                    i += 3
                elif s.startswith("--", i):
                    buf.append("–")
                    i += 2
                else:
                    buf.append("-")
                    i += 1
                continue
            if c == "`":
                if s.startswith("``", i):
                    buf.append("“")
                    i += 2
                else:
                    buf.append("‘")
                    i += 1
                continue
            if c == "'":
                if s.startswith("''", i):
                    buf.append("”")
                    i += 2
                else:
                    buf.append("’")
                    i += 1
                continue
            if c == "&":
                buf.append(" ")
                i += 1
                continue
            buf.append(esc(c))
            i += 1
        flush()
        return out

    def expand_text(self, name: str) -> str:
        m = self.macros.get(name)
        if not m:
            return ""
        return re.sub(r"\\[A-Za-z]+|[{}]", "", m[2]).replace("\\_", "_")

    def font_group(self, g: str, depth: int) -> str | tuple:
        """{\\itshape …}, {\\bfseries …}, {\\color{x} …}, {\\fontsize{a}{b}\\selectfont …}: the text, styled; a block
        piece when the group holds a list or a display (a theorem's body set in italics, say)."""
        tag = None
        while True:
            g2 = g.lstrip()
            m = re.match(r"\\(itshape|em|bfseries|ttfamily|leanfont|sffamily|color|fontsize|selectfont|small|"
                         r"footnotesize|normalfont|upshape|rmfamily|raggedright|setlength|addfontfeatures)\b", g2)
            if not m:
                break
            g = g2[m.end():]
            name = m.group(1)
            if name in ("itshape", "em"):
                tag = "em"
            elif name == "bfseries":
                tag = "strong"
            elif name in ("ttfamily", "leanfont"):
                tag = "code"
            elif name in ("color", "addfontfeatures"):
                _, k = arg(g, 0)
                g = g[k:]
            elif name in ("fontsize", "setlength"):
                _, k = arg(g, 0)
                _, k = arg(g, k)
                g = g[k:]
        pieces = self.walk(g, depth + 1)
        if any(p[0] == "b" for p in pieces):
            return styled_block(tag, pieces)
        inner = assemble(pieces, inline=True)
        return "<%s>%s</%s>" % (tag, inner, tag) if tag and inner.strip() else inner

    def environment(self, env: str, content: str, depth: int) -> list:
        if env in MATH_ENVS:
            return [("b", self.display(content, env))]
        if env in ("enumerate", "itemize", "description"):
            opt, k = oarg(content, 0)
            if opt is not None:
                content = content[k:]
            fmt = None
            if opt:
                m = re.search(r"label\s*=\s*", opt)
                if m:
                    j, depth2, val = m.end(), 0, []
                    while j < len(opt):
                        ch = opt[j]
                        if ch == "{":
                            depth2 += 1
                        elif ch == "}":
                            depth2 -= 1
                        elif ch == "," and depth2 == 0:
                            break
                        val.append(ch)
                        j += 1
                    fmt = "".join(val).strip()
            items = split_items(content)
            tag = "ol" if env == "enumerate" else "ul"
            lis = []
            for num, (lab, body) in enumerate(items, 1):
                if lab is not None:
                    label = assemble(self.walk(lab, depth + 1), inline=True)
                elif env == "enumerate":
                    label = self.enum_label(fmt, num)
                else:
                    label = "•"
                inner = assemble(self.walk(body, depth + 1))
                if inner.startswith("<p>") and inner.count("<p>") == 1 and inner.endswith("</p>"):
                    inner = inner[3:-4]
                lis.append('<li><span class="li">%s</span><div>%s</div></li>' % (label, inner))
            return [("b", '<%s class="ls">%s</%s>' % (tag, "".join(lis), tag))]
        if env in ENVS or env == "proof":
            opt, k = oarg(content, 0)
            body = content[k:] if opt is not None else content
            head = KIND.get(env, "Proof")
            if opt:
                head += " (%s)" % assemble(self.walk(opt, depth + 1), inline=True)
            inner = assemble(self.walk(body, depth + 1))
            return [("b", '<div class="sub"><strong>%s.</strong> %s</div>' % (head, inner))]
        if env in ("tikzpicture", "tabular", "longtable", "figure", "table"):
            self.warn["figure or table: " + env] += 1
            return [("b", '<p class="fig">A figure or table of the note is not reproduced here; it is in the '
                          'note\u2019s PDF.</p>')]
        if env in ("center", "multicols", "quote", "quotation", "minipage", "flushleft", "small", "footnotesize"):
            if env in ("multicols",):
                _, k = arg(content, 0)
                content = content[k:]
            if env == "minipage":
                _, k = oarg(content, 0)
                _, k = arg(content, k)
                content = content[k:]
            return [("b", '<div class="%s">%s</div>' % (env, assemble(self.walk(content, depth + 1))))]
        if env == "thebibliography":
            return []
        self.warn["environment " + env] += 1
        return self.walk(content, depth + 1)

    @staticmethod
    def enum_label(fmt: str | None, num: int) -> str:
        if not fmt:
            return "%d." % num
        f = re.sub(r"\\textup\{([^{}]*)\}|\\textnormal\{([^{}]*)\}|\\textrm\{([^{}]*)\}",
                   lambda m: m.group(1) or m.group(2) or m.group(3) or "", fmt)
        f = f.replace("\\alph*", chr(96 + num) if num <= 26 else str(num)).replace("\\Alph*", chr(64 + num))
        f = f.replace("\\roman*", roman(num)).replace("\\Roman*", roman(num).upper()).replace("\\arabic*", str(num))
        f = re.sub(r"\\[A-Za-z]+\*?|[{}$]", "", f)
        return esc(f)

    def inline(self, tex: str) -> str:
        tex = self.prep_math(tex)
        self.math.append((self.key, tex, False))
        return '<span class="m">%s</span>' % esc(tex)

    def display(self, tex: str, env: str | None) -> str:
        labels = re.findall(r"\\label\{([^}]*)\}", tex)
        body = self.prep_math(tex)
        if env and env.rstrip("*") in ("align", "flalign", "eqnarray"):
            body = "\\begin{aligned}%s\\end{aligned}" % body
        elif env and env.rstrip("*") in ("gather", "multline"):
            body = "\\begin{gathered}%s\\end{gathered}" % body
        elif env and env.rstrip("*") == "alignat":
            body = re.sub(r"^\s*\{\d+\}", "", body)
            body = "\\begin{aligned}%s\\end{aligned}" % body
        nums = [self.aux[x][0] for x in labels if x in self.aux]
        if nums and env and not env.endswith("*"):
            body += "\\tag{%s}" % ",\\,".join(nums)
        for x in labels:
            if x in self.aux:
                self.eqs[x] = [self.aux[x][0], body]
        self.math.append((self.key, body, True))
        idattr = ' data-eqs="%s"' % esc(" ".join(labels)) if labels else ""
        return '<div class="dm"%s>%s</div>' % (idattr, esc(body))

    def prep_math(self, tex: str) -> str:
        tex = self.expand_ifx(tex)
        tex = re.sub(r"\\label\{[^}]*\}", "", tex)
        tex = re.sub(r"\\(nonumber|notag)\b", "", tex)
        tex = re.sub(r"\\eqref\{([^}]*)\}", lambda m: "\\text{(%s)}" % self.aux.get(m.group(1), ("?",))[0], tex)
        tex = re.sub(r"\\ref\{([^}]*)\}", lambda m: "\\text{%s}" % self.aux.get(m.group(1), ("?",))[0], tex)
        tex = re.sub(r"\\(lean|cs)\{[^}]*\}", "", tex)
        tex = fix_math(tex).strip()
        if re.search(r"(?<!\\)(\\\\)*\\$", tex):
            tex += " "                               # a control space at the end ("\\ ") keeps its space
        return tex

    # ------------------------------------------------------------------ references
    def reference(self, lab: str, buf: list) -> None:
        num = self.aux.get(lab, ("?",))[0]
        target = self.items.get(lab)
        if target is None and lab in self.eqs:
            buf.append('<a class="eq" data-eq="%s">%s</a>' % (esc(f"{self.slug}/{lab}"), esc(num)))
            return
        if target is None:
            buf.append(esc(num))
            return
        # the word before the number ("Lemma~", "Definition ") belongs to the link
        tail = "".join(buf[-12:])
        word = ""
        m = re.search(r"(\b(?:%s))(\u00a0| )$" % "|".join(REF_WORDS), tail)
        if m:
            word = m.group(0)
            cut = len(word)
            while cut > 0 and buf:
                last = buf.pop()
                if len(last) <= cut:
                    cut -= len(last)
                else:
                    buf.append(last[:len(last) - cut])
                    cut = 0
        self.refs.append(("item", lab))
        buf.append('<a class="r" data-n="%s">%s%s</a>' % (esc(f"{self.slug}/{lab}"), esc(word), esc(num)))

    def plain_refs(self, h: str) -> str:
        """"Theorem 1", "Theorems A and B", "Input 3" written without \\ref: links, when the note has the item."""
        parts = re.split(r'(<span class="m">.*?</span>|<div class="dm".*?</div>|<a [^>]*>.*?</a>|<[^>]+>)', h, flags=re.S)
        word = r"(Theorem|Theorems|Lemma|Lemmas|Proposition|Propositions|Corollary|Input|Inputs|Definition|Setting|" \
               r"Statement|Statements)"
        num = r"([A-Z]′?(?![A-Za-z])|\d+(?:\.\d+)*′?)"
        pat = re.compile(word + r"([\u00a0 ])" + num + r"((?:(?:,[\u00a0 ]|[\u00a0 ]and[\u00a0 ]|[\u00a0 ]to[\u00a0 ]|–)"
                         + num.replace("(", "(?:", 1) + r")*)")

        def one(kind: str, n: str) -> str | None:
            k = kind.rstrip("s") if kind not in ("Lemmas",) else "Lemma"
            if k == "Propositions":
                k = "Proposition"
            lab = self.titles.get(f"{k} {n}")
            return lab

        def rep(m):
            kind, sp, n, rest = m.group(1), m.group(2), m.group(3), m.group(4)
            lab = one(kind, n)
            first = esc(kind + sp + n) if True else ""
            out = '<a class="r" data-n="%s">%s</a>' % (esc(f"{self.slug}/{lab}"), kind + sp + n) if lab else kind + sp + n
            if lab:
                self.refs.append(("item", lab))
            if rest:
                def rep2(mm):
                    sep, n2 = mm.group(1), mm.group(2)
                    lab2 = one(kind, n2)
                    if lab2:
                        self.refs.append(("item", lab2))
                        return sep + '<a class="r" data-n="%s">%s</a>' % (esc(f"{self.slug}/{lab2}"), n2)
                    return sep + n2
                rest = re.sub(r"(,[\u00a0 ]|[\u00a0 ]and[\u00a0 ]|[\u00a0 ]to[\u00a0 ]|–)" + num, rep2, rest)
            del first
            return out + rest

        inside_a = False
        for k in range(len(parts)):
            p = parts[k]
            if k % 2 == 1:
                continue
            if not inside_a and p:
                parts[k] = pat.sub(rep, p)
        return "".join(parts)


def substitute(body: str, args: list) -> str:
    return re.sub(r"#(\d)", lambda m: args[int(m.group(1)) - 1] if int(m.group(1)) - 1 < len(args) else "", body)


ACCENT_CMD = re.compile(r"\\(tilde|hat|bar|vec|dot|ddot|check|breve|acute|grave|widetilde|widehat|overline|underline)"
                        r"\s*(\\(?:math[a-z]+|boldsymbol|operatorname|mathbf)\s*\{[^{}]*\})")


def sideset(tex: str) -> str:
    """\\sideset{L}{R}\\op (not in KaTeX) as \\mathop{{}L\\op\\nolimits R}\\limits."""
    out, i = [], 0
    while True:
        k = tex.find("\\sideset", i)
        if k < 0:
            out.append(tex[i:])
            return "".join(out)
        out.append(tex[i:k])
        left, j = arg(tex, k + 8)
        right, j = arg(tex, j)
        op, j = arg(tex, j)
        out.append("\\mathop{{}%s%s\\nolimits %s}\\limits" % (left, op, right))
        i = j


def fix_math(tex: str) -> str:
    if "\\sideset" in tex:
        tex = sideset(tex)
    tex = ACCENT_CMD.sub(lambda m: "\\%s{%s}" % (m.group(1), m.group(2)), tex)
    tex = tex.replace("\\mbox{", "\\text{").replace("\\hbox{", "\\text{").replace("\\textup{", "\\textrm{")
    tex = tex.replace("\\hspace*{", "\\hspace{").replace("\\mathbbm{", "\\mathbb{")
    tex = re.sub(r"\\(allowbreak|nobreak)\b", "", tex)
    tex = re.sub(r"\\(leanfont|selectfont)\b", "", tex)
    tex = re.sub(r"\\intertext\{([^{}]*)\}", r"\\\\ \\text{\1} \\\\", tex)
    return tex


STYLE_BLOCK = {"em": "sty-it", "strong": "sty-bf", "code": "sty-tt"}


def styled_block(tag: str | None, pieces: list) -> tuple:
    """A styled group or argument that holds a block: its paragraphs and blocks inside a <div> that carries the style.
    A list or a display may not stand inside <p> or <em>: the browser would close the paragraph there and open the
    <em> again inside every item of a list, before its label, which breaks the item's layout."""
    body = assemble(pieces)
    cls = STYLE_BLOCK.get((tag or "").split(" ")[0])
    return ("b", '<div class="%s">%s</div>' % (cls, body) if cls else body)


def assemble(pieces: list, inline: bool = False) -> str:
    """Inline pieces become paragraphs between breaks and blocks; with inline=True everything is joined."""
    if inline:
        return "".join(p[1] if p[0] in ("t", "b") else " " for p in pieces).strip()
    out, para = [], []

    def close():
        s = "".join(para).strip()
        if s:
            out.append("<p>%s</p>" % s)
        para.clear()

    for p in pieces:
        if p[0] == "t":
            para.append(p[1])
        elif p[0] == "b":
            close()
            out.append(p[1])
        else:
            close()
    close()
    return "".join(out)


# --------------------------------------------------------------------------------------------------- the items
def head_title(t: str) -> tuple[str, str, str]:
    """'\\textbf{Theorem 1} (title).\\enspace rest' or '\\textbf{Theorem A (title).}\\enspace rest' -> (head, title, rest)."""
    i = skip_ws(t, 0)
    if not t.startswith("\\textbf", i):
        return "", "", t
    g, j = group(t, skip_ws(t, i + 7))
    head, title = g.strip(), ""
    m = re.match(r"^(.*?)\s*\((.*)\)\.?$", head, re.S)
    if m and re.match(r"^[A-Za-z]+[~\s]+[A-Z0-9.]+$", m.group(1).strip()):
        head, title = m.group(1).strip(), m.group(2).strip()
    head = head.rstrip(".")
    k = skip_ws(t, j)
    if k < len(t) and t[k] == "(":
        depth, e = 0, k
        while e < len(t):
            if t[e] == "(":
                depth += 1
            elif t[e] == ")":
                depth -= 1
                if depth == 0:
                    break
            e += 1
        title, k = t[k + 1:e].strip(), e + 1
    k = skip_ws(t, k)
    if t.startswith("\\textbf{.}", k):
        k += 10
    elif t.startswith(".", k):
        k += 1
    k = skip_ws(t, k)
    if t.startswith("\\enspace", k):
        k += 8
    return primed(re.sub(r"[~\s]+", " ", head)), title, t[k:]


def find_items(note: Note) -> None:
    t = note.body
    spans = []                                   # (start, end, label)
    for m in re.finditer(r"\\begin\{(%s)\}" % "|".join(ENVS), t):
        env = m.group(1)
        a, b = env_end(t, env, m.end())
        content = t[m.end():a]
        title, k = oarg(content, 0)
        rest = content[k:] if title is not None else content
        lm = re.match(r"\s*(?:\\phantomsection\s*)?\\label\{([^}]*)\}", rest)
        if not lm:
            lm2 = re.search(r"\\label\{([^}]*)\}", rest[:120])
            if not lm2 or "\\begin" in rest[:lm2.start()] or "$" in rest[:lm2.start()]:
                continue
            lab, rest = lm2.group(1), rest[:lm2.start()] + rest[lm2.end():]
        else:
            lab, rest = lm.group(1), rest[lm.end():]
        num = note.aux.get(lab, ("",))[0]
        kind = KIND[env]
        note.items[lab] = {"label": lab, "kind": kind, "title": (title or "").strip(), "tex": rest,
                           "display": f"{kind} {num}".strip() if kind != "Conventions" else "Conventions"
                           + (f" ({num})" if num and False else ""),
                           "start": m.start(), "end": b, "proofs": []}
        spans.append((m.start(), b, lab))
    # statement boxes: \statement{colour}{ … \phantomsection\label{X}\textbf{Theorem A (…).} … }, inputs with
    # \inputhead{title}{source}\label{X} or \inp{N}\label{X} (title; source)
    for m in re.finditer(r"\\statement\s*\{", t):
        _, j = group(t, m.end() - 1)
        j = skip_ws(t, j)
        if j >= len(t) or t[j] != "{":
            continue
        box, e = group(t, j)
        heads = []                                # (start, end, title, source) of \inputhead groups
        for hm in re.finditer(r"\\inputhead\s*\{", box):
            a1, p1 = group(box, hm.end() - 1)
            a2, p2 = arg(box, p1)
            heads.append((hm.start(), p2, a1, a2))
        labs = [lm for lm in re.finditer(r"\\label\{([^}]*)\}", box)
                if not re.match(r"(e|eq)[:.]", lm.group(1)) and not in_math(box, lm.start())]

        def head_start(pos: int) -> tuple[int, tuple | None, bool]:
            k = pos
            while True:
                seg = box[:k]
                stripped = seg.rstrip()
                hit = next((h for h in heads if h[1] == len(stripped)), None)
                if hit:
                    return hit[0], hit, False
                mm = re.search(r"(\\phantomsection|\\vspace\*?\{[^}]*\}|\\(?:inp|Inp)\{[^}]*\})\s*$", seg)
                if not mm:
                    return len(stripped), None, False
                if mm.group(1).startswith(("\\inp", "\\Inp")):
                    return mm.start(), None, True
                k = mm.start()

        for k, lm in enumerate(labs):
            lab = lm.group(1)
            hs, hinfo, is_inp = head_start(lm.start())
            nxt = head_start(labs[k + 1].start())[0] if k + 1 < len(labs) else len(box)
            text = box[lm.end():nxt]
            text = re.sub(r"(\\vspace\*?\{[^}]*\}\s*)+$", "", text.rstrip())
            src = None
            if hinfo:
                kind, title, head, src = "Input", hinfo[2], "", hinfo[3]
            elif is_inp:
                kind, head = "Input", ""
                title = ""
                q = skip_ws(text, 0)
                if text.startswith("(", q):
                    depth, e2 = 0, q
                    while e2 < len(text):
                        if text[e2] == "(":
                            depth += 1
                        elif text[e2] == ")":
                            depth -= 1
                            if depth == 0:
                                break
                        e2 += 1
                    inner = text[q + 1:e2]
                    title, _, src = inner.partition(";")
                    title, src = title.strip(), src.strip() or None
                    text = text[e2 + 1:].lstrip()
                    if text.startswith("."):
                        text = text[1:]
            else:
                head, title, text = head_title(text)
                kind = head.split(" ")[0] if head else "Statement"
            if lab in note.items:
                continue
            note.items[lab] = {"label": lab, "kind": kind, "title": title, "tex": text, "display": head or lab,
                               "start": m.start(), "end": j + len(box) + 2, "proofs": [], "source": src}
            spans.append((m.start(), j + len(box) + 2, lab))
    # inputs written as the items of a list: \item\label{i:mod} \emph{title} text
    for m in re.finditer(r"\\item\s*(?:\[[^\]]*\])?\s*\\label\{((?:i|in|inp):[^}]*)\}", t):
        lab = m.group(1)
        if lab in note.items:
            continue
        start = m.end()
        ends = [x for x in (t.find("\\item", start), t.find("\\end{enumerate}", start)) if x >= 0]
        end = min(ends) if ends else len(t)
        text, title = t[start:end], ""
        tm = re.match(r"\s*\\emph\{", text)
        if tm:
            title, k2 = group(text, tm.end() - 1)
            text = text[k2:].lstrip(" .")
        num = note.aux.get(lab, ("",))[0]
        note.items[lab] = {"label": lab, "kind": "Input", "title": title, "tex": text, "display": f"Input {num}".strip(),
                           "start": m.start(), "end": end, "proofs": [], "source": None}
        spans.append((m.start(), end, lab))
    # displays and plain references by title
    for d in note.reader.get("items") or []:
        it = note.items.get(d["item"])
        if it is not None:
            it["display"] = primed(d["title"])
            it["page"], it["dest"] = d.get("page"), d.get("dest")
            it["keys"] = d.get("declarations") or []
            if d["title"].split()[0] in CODE and it["kind"] in ("Statement",):
                it["kind"] = d["title"].split()[0]
    for lab, it in note.items.items():
        note.titles.setdefault(re.sub(r"\s+", " ", it["display"]), lab)
    # proofs
    spans.sort()
    for m in re.finditer(r"\\begin\{proof\}", t):
        a, b = env_end(t, "proof", m.end())
        content = t[m.end():a]
        opt, k = oarg(content, 0)
        body = content[k:] if opt is not None else content
        targets = []
        opt = primed(opt) if opt else opt
        if opt and re.search(r"Proof of|Outline of the proof of", opt):
            for r in re.finditer(r"\\ref\{([^}]*)\}", opt):
                if r.group(1) in note.items:
                    targets.append(r.group(1))
            for r in re.finditer(r"(Theorem|Lemma|Proposition|Corollary|Statement)s?[~\s]+([A-Z0-9][0-9.]*′?)"
                                 r"((?:[~\s]*(?:,|and)[~\s]*(?:(?:Theorem|Lemma|Proposition|Corollary)[~\s]+)?"
                                 r"[A-Z0-9][0-9.]*′?)*)", opt):
                for n in [r.group(2)] + re.findall(r"[A-Z0-9][0-9.]*′?", r.group(3) or ""):
                    lab = note.titles.get(f"{r.group(1)} {n.rstrip('.')}")
                    if lab and lab not in targets:
                        targets.append(lab)
        if not targets:
            prev = [sp for sp in spans if sp[1] <= m.start()]
            if prev:
                targets = [max(prev, key=lambda x: x[1])[2]]
        head = "Proof"
        if opt:
            head = opt
        for lab in targets:
            note.items[lab]["proofs"].append({"head": head, "tex": body})
    # a theorem proved by a whole section ("\sect{… proof of Theorem 1}{s:x}"): the section's own prose is the proof,
    # and each statement in it is a step, shown as a link one layer down
    sects = [(m.start(), m.end(), group(t, m.end() - 1)[0]) for m in re.finditer(r"\\sect\s*\{", t)]
    for k, (a0, a1, title) in enumerate(sects):
        mm = re.search(r"[Pp]roofs? of (Theorems?)[~\s]+([A-Z0-9][0-9.]*′?)", primed(title))
        if not mm:
            continue
        lab = note.titles.get("Theorem " + mm.group(2))
        if not lab or note.items[lab]["proofs"]:
            continue
        _, body_start = arg(t, group(t, a1 - 1)[1])          # after \sect{title}{label}
        end = sects[k + 1][0] if k + 1 < len(sects) else len(t)
        body = t[body_start:end]
        parts, pos = [], 0
        for em in re.finditer(r"\\begin\{(%s|proof)\}" % "|".join(ENVS), body):
            if em.start() < pos:
                continue
            env = em.group(1)
            e0, e1 = env_end(body, env, em.end())
            parts.append(body[pos:em.start()])
            if env != "proof":
                inner = body[em.end():e0]
                lm = re.search(r"\\label\{([^}]*)\}", inner[:200])
                if lm and lm.group(1) in note.items:
                    parts.append("\n\n\\lyitem{%s}\n\n" % lm.group(1))
            pos = e1
        parts.append(body[pos:])
        txt = re.sub(r"\\leanline\{[^\n]*\}", "", "".join(parts))
        note.items[lab]["proofs"].append({"head": "Proof (" + ("§" + note.aux.get(group(t, a1 - 1)[1] and
                                          arg(t, group(t, a1 - 1)[1])[0], ("",))[0]).strip() + ", "
                                          + title.strip() + ")", "tex": txt})
    # the note's summary
    sm = re.search(r"\\textbf\{Summary\.\}(.*?)(?:\n\s*\n|\\statement)", t, re.S)
    note.summary_tex = sm.group(1).strip() if sm else ""
    # bibliography
    bm = re.search(r"\\begin\{thebibliography\}\{[^}]*\}(.*?)\\end\{thebibliography\}", t, re.S)
    if bm:
        for im in re.finditer(r"\\bibitem\{([^}]*)\}(.*?)(?=\\bibitem|\Z)", bm.group(1), re.S):
            note.bib[im.group(1)] = im.group(2).strip()


# --------------------------------------------------------------------------------------------------------- build
STOP = {"the", "a", "an", "of", "for", "and", "in", "on", "to", "with", "at", "by", "is", "are", "its"}


def words(tex: str) -> set:
    t = re.sub(r"\$[^$]*\$|\\m\{[^}]*\}|\\[A-Za-z]+|[{}~]", " ", tex or "").lower()
    return {w for w in re.findall(r"[a-z][a-z\-]+", t) if w not in STOP}


def by_title(nd: dict, nodes: dict, notes: dict) -> list:
    """An input that names only a unit ("the seesaw identity; unit 141"): the result of that unit with that title."""
    units = re.findall(r"units?[~\s]+(\d+)(?:[~\s]*(?:,|and)[~\s]*(\d+))?", nd["source"] or "")
    units = {u for pair in units for u in pair if u}
    want = words(nd.get("title") or "")
    if not units or not want:
        return []
    best, score = None, 0.0
    for x, cand in nodes.items():
        if cand.get("slug") is None or cand["kind"] not in RESULTS:
            continue
        if str(notes[cand["slug"]].spec.get("unit")) not in units:
            continue
        have = words(cand.get("title") or "")
        if not have:
            continue
        sc = len(want & have) / len(want | have)
        if want <= have or have <= want:
            sc = max(sc, 0.75)
        if sc > score:
            best, score = x, sc
    return [best] if best and score >= 0.5 else []


def bucket(did: str) -> int:
    """The file of data/lib/ that holds a library declaration: 32 files of about equal size."""
    import hashlib
    return int(hashlib.sha1(did.encode("utf-8")).hexdigest()[:4], 16) % 32


def jload(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


URL_TEMPLATE = {}


def github_url(art: dict, file: str, lines) -> str | None:
    """The pinned web address of lines of a file: readback.json "artifact": {"url", "prefix", "commit"}."""
    tpl, commit = URL_TEMPLATE.get("url"), URL_TEMPLATE.get("commit") or art.get("commit")
    if not tpl or not commit:
        return None
    a, b = (list(lines or []) + [None, None])[:2]
    url = tpl.replace("{commit}", commit).replace("{path}", (URL_TEMPLATE.get("prefix") or "") + file)
    if a:
        return url.replace("{a}", str(a)).replace("{b}", str(b or a))
    return url.split("#")[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ws", default=".")
    ap.add_argument("--site", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-check", action="store_true")
    a = ap.parse_args(argv)
    ws = Path(a.ws).resolve()
    site = Path(a.site).resolve() if a.site else ws / "site"
    report = build(ws, site, Path(a.out).resolve() if a.out else None, check=not a.no_check)
    return 0 if report else 1


def build(ws: Path, site: Path, out: Path | None = None, check: bool = True, quiet: bool = False) -> dict | None:
    """Write the proof in layers into out (default site/layers); the report, or None when there is nothing to build."""
    ws, site = Path(ws), Path(site)
    out = Path(out) if out else site / "layers"
    if not any((ws / "notes").glob("*/reader.json")) or not (site / "declarations.json").is_file():
        if not quiet:
            print("layers: nothing to build (no note has been built, or the site has no declarations.json)")
        return None
    a = argparse.Namespace(no_check=not check)
    cfg = jload(ws / "readback.json", {})
    URL_TEMPLATE.update(cfg.get("artifact") or {})
    book = outline(ws)
    order = [s for ch in book["chapters"] for s in ch["notes"]]
    chapter_of = {s: ch["numeral"] for ch in book["chapters"] for s in ch["notes"]}
    decls = jload(site / "declarations.json", {})
    art = dict(decls.get("artifact") or {})
    if not art.get("commit"):
        art["commit"] = (cfg.get("artifact") or {}).get("commit")
    dindex = {d["id"]: d for d in decls.get("declarations") or []}

    # ---------------------------------------------------------------- the notes
    notes: dict[str, Note] = {}
    for slug in order:
        if (ws / "notes" / slug / f"{slug}.tex").is_file():
            n = Note(ws, slug)
            find_items(n)
            notes[slug] = n
    # where each declaration is proved: the note of its own unit, the item that treats it
    home: dict[str, str] = {}
    for slug in order:
        n = notes.get(slug)
        if not n:
            continue
        for d in n.reader.get("declarations") or []:
            if d.get("in_unit") and d.get("item") and d["item"] in n.items:
                home.setdefault(d["id"], f"{slug}/{d['item']}")
    # ---------------------------------------------------------------- the library (the bedrock)
    census = {}
    for mod in (jload(ws / "reading" / "census.json", {}) or {}).get("modules") or []:
        for d in mod.get("declarations") or []:
            census[d["id"]] = {"module": mod["module"], "name": d.get("name"), "written": d.get("written"),
                               "kind": d.get("kind"), "lines": d.get("lines")}
    by_mod = collections.defaultdict(dict)
    for did, c in census.items():
        for nm in {c.get("name"), c.get("written"), (c.get("name") or "").split(".")[-1]}:
            if nm:
                by_mod[c["module"]].setdefault(nm, did)
    by_name = collections.defaultdict(list)
    for d in decls.get("declarations") or []:
        if d.get("name"):
            by_name[d["name"]].append(d)
    lcfg = cfg.get("layers") or {}
    ledger = jload(ws / "reading" / "ledger" / "units.json") or jload(ws / "reading" / "units.proposal.json") or {}
    unit_of = {}
    for u in ledger.get("units") or []:
        for m in u.get("members") or []:
            mid = m if isinstance(m, str) else (m or {}).get("id")
            if mid:
                unit_of.setdefault(mid, str(u["id"]))
    in_chapters = set(book.get("unit_chapter") or {})
    catalogue = {}
    for p in sorted((ws / (lcfg.get("catalogue") or "book/plan/catalogue")).glob("part-*.json")):
        for row in jload(p, []):
            mod = row["file"][:-5].replace("/", ".") if row["file"].endswith(".lean") else row["file"]
            for e in row["declarations"]:
                nm = e["name"]
                did = by_mod[mod].get(nm) or by_mod[mod].get(nm.split(".")[-1])
                if did:
                    catalogue[did] = (row, e)
    cat_tex = (jload(ws / (lcfg.get("catalogue_tex") or "book/site/catalogue-tex.json"), {}) or {}).get("texts") or {}

    def typeset_of(text):
        """The TeX version of a catalogue text, when the overlay has one (it passed catalogue_tex.py check)."""
        if not isinstance(text, str) or not text.strip():
            return None
        return cat_tex.get(hashlib.sha1(text.encode("utf-8")).hexdigest()[:16])

    lib: dict[str, dict] = {}

    def lib_entry(did: str) -> dict | None:
        if did in lib:
            return lib[did]
        c = census.get(did)
        if not c:
            return None
        u = unit_of.get(did)
        if did not in catalogue and (u is None or u in in_chapters):
            return None                          # in a chapter but not stated in a note, or outside every unit
        row, e = catalogue.get(did, (None, None))
        dd = dindex.get(did, {})
        file = c["module"].replace(".", "/") + ".lean"
        kind = (e or {}).get("kind") or c.get("kind")
        cls = (e or {}).get("class") or ("definition" if kind in ("def", "abbrev", "structure", "class", "inductive",
                                                                     "instance", "opaque") else "")
        lib[did] = {"id": did, "name": (e or {}).get("name") or c.get("name"), "kind": kind, "class": cls,
                    "says": (e or {}).get("says") or "", "reference": (e or {}).get("reference"),
                    "place": (e or {}).get("place"), "relation": (e or {}).get("relation"),
                    "remark": (e or {}).get("note"), "file": file, "area": (row or {}).get("area"),
                    "known": (row or {}).get("known_result") or "", "catalogue": bool(e), "unit": u,
                    "lines": c.get("lines"), "src": dd.get("source"), "gh": github_url(art, file, c.get("lines"))}
        tex = {}
        for f, v in (("says", (e or {}).get("says")), ("reference", (e or {}).get("reference")), ("relation", (e or {}).get("relation")),
                     ("remark", (e or {}).get("note")), ("known", (row or {}).get("known_result"))):
            t = typeset_of(v)
            if t and t != v:
                tex[f] = t
        if tex:
            lib[did]["tex"] = tex
        return lib[did]

    for did in catalogue:
        lib_entry(did)

    def node_of(did: str) -> str | None:
        if did in home:
            return home[did]
        if lib_entry(did):
            return "lib/" + did
        return None

    # ---------------------------------------------------------------- kernel edges between declarations
    out_edges = collections.defaultdict(set)
    oe = ws / (lcfg.get("edges") or "reading/ledger/owner-edges.json.gz")
    if oe.is_file():
        with gzip.open(oe, "rt", encoding="utf-8") as f:
            for e in json.load(f).get("edges") or []:
                kinds = {k for ks in e.get("edge_kinds") or [] for k in (ks if isinstance(ks, list) else [ks])}
                if "value" in kinds:
                    out_edges[e["from"]].add(e["to"])
    roots = []
    ed = ws / (lcfg.get("export") or "reading/ledger/export-deps.json.gz")
    if ed.is_file():
        with gzip.open(ed, "rt", encoding="utf-8") as f:
            roots = [r["name"] for r in json.load(f).get("roots") or []]

    # ---------------------------------------------------------------- structured proofs and their typeset steps
    units = {}
    for f in sorted((ws / "reading" / "units").glob("*/unit.json")):
        units[f.parent.name] = jload(f, {})
    name_to_id = {}
    for u, d in units.items():
        for m in (d.get("members") or []) + (d.get("imports") or []):
            if isinstance(m, dict) and m.get("name") and m.get("id"):
                name_to_id.setdefault((u.split("-")[0], m["name"]), m["id"])
    proofs_by_decl = {}
    for u in units:
        ov = jload(ws / (cfg.get("site", {}).get("overlay") or "book/site/claims-tex") / f"{u.split('-')[0]}.json", {})
        for p in sorted((ws / "reading" / "units" / u / "proofs").glob("*.json")):
            pj = jload(p, {})
            did = pj.get("declaration")
            if not did:
                continue
            o = (ov.get("proofs") or {}).get(p.name) or {}
            steps = []
            for s in pj.get("steps") or []:
                uses = []
                for us in s.get("uses") or []:
                    nm = us.get("decl") if isinstance(us, dict) else us
                    if not isinstance(nm, str) or not nm:
                        continue
                    tid = name_to_id.get((u.split("-")[0], nm))
                    if not tid:
                        c = by_name.get(nm) or by_name.get(nm.split(".")[-1]) or []
                        tid = c[0]["id"] if len(c) == 1 else None
                    nd = node_of(tid) if tid else None
                    uses.append([nm, nd])
                    if tid:
                        out_edges[did].add(tid)
                steps.append({"id": s.get("id"), "parent": s.get("parent"), "kind": s.get("kind"),
                              "tex": (o.get("steps") or {}).get(str(s.get("id"))) or None,
                              "plain": s.get("claim") or "", "lines": s.get("lines"), "uses": uses})
            proofs_by_decl[did] = {"summary_tex": o.get("summary"), "summary": pj.get("summary") or "",
                                   "steps": steps, "page": (dindex.get(did) or {}).get("proof")}

    # ---------------------------------------------------------------- nodes and edges
    nodes: dict[str, dict] = {}
    shards: dict[str, dict] = {}
    report = {"notes": len(notes), "warnings": collections.Counter(), "unresolved_inputs": [],
              "reader_items_not_found": [f"{s}/{d['item']}" for s, n in notes.items()
                                         for d in n.reader.get("items") or [] if d["item"] not in n.items],
              "items_without_proof": []}
    for slug, n in notes.items():
        sh = {"slug": slug, "items": {}, "summary": "", "bib": {}, "eq": {}}
        # the declarations of every item
        for lab, it in n.items.items():
            ids = []
            for k in it.get("keys") or []:
                c = n.conc.get(k)
                if c:
                    ids.append(c["id"])
            it["ids"] = ids
        for lab, it in n.items.items():
            nid = f"{slug}/{lab}"
            key = nid
            stmt = n.html(it["tex"], key)
            srefs = list(n.refs)
            proofs = []
            prefs = []
            for pf in it["proofs"]:
                h = n.html(pf["tex"], key + "#proof")
                prefs += n.refs
                head = n.html(pf["head"], key + "#head") if pf["head"] != "Proof" else "Proof"
                head = re.sub(r"^<p>|</p>$", "", head)
                proofs.append({"head": head, "html": h})
            title = n.html(it["title"], key + "#title") if it["title"] else ""
            title = re.sub(r"^<p>|</p>$", "", title)
            lean = []
            for did in it["ids"]:
                dd = dindex.get(did) or {}
                c = next((v for v in n.conc.values() if v["id"] == did), {})
                lean.append({"id": did, "name": c.get("name") or dd.get("name"), "kind": c.get("kind"),
                             "file": c.get("file"), "lines": c.get("lines"), "statement": c.get("statement"),
                             "gh": github_url(art, c["file"], c.get("lines")) if c.get("file") else None,
                             "src": dd.get("source"), "proof": dd.get("proof"),
                             "own": did in home and home[did] == nid})
            sp = [dict(proofs_by_decl[d], decl=d, name=(dindex.get(d) or {}).get("name")) for d in it["ids"]
                  if d in proofs_by_decl and home.get(d) == nid]
            sh["items"][lab] = {"st": stmt, "pf": proofs, "ti": title, "lean": lean, "sp": sp,
                                "src": n.html(it["source"], key + "#src") if it.get("source") else ""}
            nodes[nid] = {"id": nid, "slug": slug, "label": lab, "kind": it["kind"], "display": it["display"],
                          "title": it["title"], "page": it.get("page"), "dest": it.get("dest"),
                          "srefs": srefs, "prefs": prefs, "ids": it["ids"], "source": it.get("source")}
        sh["summary"] = n.html(n.summary_tex, f"{slug}/#summary") if n.summary_tex else ""
        for k, v in n.bib.items():
            sh["bib"][k] = n.html(v, f"{slug}/#bib")
        sh["eq"] = n.eqs
        sh["macros"] = n.katex_macros()
        sh["defs"] = {}
        for macro, key in n.notation.items():
            c = n.conc.get(key)
            if c:
                sh["defs"][key] = node_of(c["id"]) or ""
        shards[slug] = sh
        report["warnings"].update({f"{slug}: {k}": v for k, v in n.warn.items()})

    # inputs: where each one is proved
    alias = {}
    for nid, nd in nodes.items():
        if nd["kind"] != "Input":
            continue
        targets = []
        for did in nd["ids"]:
            t = node_of(did)
            if t and t not in targets:
                targets.append(t)
        if not targets and nd.get("source"):
            targets = by_title(nd, nodes, notes)
        nd["is"] = targets
        if len(targets) == 1:
            alias[nid] = targets[0]
        if not targets:
            report["unresolved_inputs"].append(nid)

    def resolve(x: str) -> list[str]:
        if x in alias:
            return [alias[x]]
        nd = nodes.get(x)
        if nd and nd["kind"] == "Input":
            return nd.get("is") or [x]
        return [x]

    for nid, nd in nodes.items():
        text = []
        for kind, lab in nd["prefs"]:
            if kind != "item":
                continue
            for t in resolve(f"{nd['slug']}/{lab}"):
                if t != nid and t not in text:
                    text.append(t)
        formal = []
        for did in nd["ids"]:
            if home.get(did) != nid:
                continue
            for tid in sorted(out_edges.get(did, ())):
                t = node_of(tid)
                if t and t != nid and t not in text and t not in formal:
                    formal.append(t)
        nd["text"], nd["formal"] = text, formal
        nd["sdefs"] = []
        for kind, lab in nd["srefs"]:
            if kind == "item":
                for t in resolve(f"{nd['slug']}/{lab}"):
                    if t != nid and t not in nd["sdefs"]:
                        nd["sdefs"].append(t)
    for did, e in lib.items():
        nodes["lib/" + did] = {"id": "lib/" + did, "slug": None, "label": did, "kind": "Library",
                               "display": e["name"], "title": e["says"], "text": [], "formal": [], "ids": [did],
                               "class": e["class"]}

    # ---------------------------------------------------------------- layers
    def is_result(x: str) -> bool:
        nd = nodes.get(x)
        if not nd:
            return False
        if nd["kind"] == "Library":
            return nd.get("class") != "definition"
        return nd["kind"] in RESULTS

    root = lcfg.get("root") if lcfg.get("root") in nodes else None
    for r in roots[:1]:                          # the first root of the kernel export
        for d in decls.get("declarations") or []:
            if not root and d["name"] == r and d["id"] in home:
                root = home[d["id"]]
    if not root:                                 # else the first theorem of the root module that a note states
        rm = (cfg.get("artifact") or {}).get("root_module")
        cands = sorted((c.get("lines") or [0])[0] for did, c in census.items() if c["module"] == rm and did in home)
        firsts = [home[did] for did, c in census.items() if c["module"] == rm and did in home
                  and (c.get("lines") or [0])[0] in cands[:1] and is_result(home[did])]
        root = firsts[0] if firsts else None
    if not root:                                 # else the result of the notes that no other one quotes and that reaches most
        used = {t for x, nd in nodes.items() if is_result(x) for t in nd.get("text", []) + nd.get("formal", [])}
        tops = [x for x in nodes if is_result(x) and nodes[x]["slug"] and x not in used]

        def reach(x: str) -> int:
            seen_, todo = {x}, [x]
            while todo:
                y = todo.pop()
                for t in nodes[y].get("text", []) + nodes[y].get("formal", []):
                    if t in nodes and t not in seen_ and is_result(t):
                        seen_.add(t)
                        todo.append(t)
            return len(seen_)
        ranked = sorted(tops, key=lambda x: -reach(x))
        root = ranked[0] if ranked else next((x for x in nodes if is_result(x)), next(iter(nodes)))

    def bfs(use_formal: bool) -> dict:
        layer = {root: 0}
        frontier = [root]
        while frontier:
            nxt = []
            for x in frontier:
                nd = nodes[x]
                for t in nd.get("text", []) + (nd.get("formal", []) if use_formal else []):
                    if t in nodes and t not in layer and is_result(t):
                        layer[t] = layer[x] + 1
                        nxt.append(t)
            frontier = nxt
        return layer

    layer = bfs(True)
    text_layer = bfs(False)
    parent = {}
    for x, L in sorted(layer.items(), key=lambda kv: kv[1]):
        nd = nodes[x]
        for t in nd.get("text", []) + nd.get("formal", []):
            if layer.get(t) == L + 1 and t not in parent:
                parent[t] = x
    deepest = max(layer.values())
    counts = collections.Counter(layer.values())

    # ---------------------------------------------------------------- write
    out.mkdir(parents=True, exist_ok=True)
    if (out / "data").is_dir():
        shutil.rmtree(out / "data")
    for sub in ("n", "sp", "lib"):
        (out / "data" / sub).mkdir(parents=True, exist_ok=True)
    ids = list(nodes)
    index = {x: i for i, x in enumerate(ids)}
    note_list = []
    for s in order:
        if s not in notes:
            continue
        r = notes[s].reader
        note_list.append({"slug": s, "title": r.get("title") or s, "chapter": chapter_of.get(s),
                          "pdf": r.get("pdf"), "href": f"../note-{s}.html"})
    nidx = {s["slug"]: i for i, s in enumerate(note_list)}
    fields = [f for f in lcfg.get("fields") or [] if isinstance(f, dict) and f.get("name")]
    field_of_note = {sl: k for k, f in enumerate(fields) for sl in f.get("notes") or []}
    prefixes = sorted(((m, k) for k, f in enumerate(fields) for m in f.get("modules") or []), key=lambda x: -len(x[0]))

    def field_of(nd: dict):
        if nd["slug"]:
            return field_of_note.get(nd["slug"])
        mod = nd["label"].split(":")[0]
        return next((k for m, k in prefixes if mod == m or mod.startswith(m + ".")), None)
    graph_nodes = []
    for x in ids:
        nd = nodes[x]
        g = {"id": x, "k": CODE.get(nd["kind"], "B" if nd["kind"] == "Library" else "R"),
             "d": nd["display"] or nd["label"].rsplit(":", 1)[0]}
        if nd["kind"] == "Library":
            g["c"] = (nd.get("class") or "")[:1]
            g["b"] = bucket(nd["label"])
            if lib.get(nd["label"], {}).get("catalogue"):
                g["cat"] = 1
        else:
            g["n"] = nidx.get(nd["slug"], -1)
            if nd.get("title"):
                g["t"] = nd["title"]
            if nd.get("page"):
                g["p"] = nd["page"]
            if nd.get("dest"):
                g["dst"] = nd["dest"]
        if x in layer:
            g["L"] = layer[x]
        if nd.get("text"):
            g["u"] = [index[t] for t in nd["text"] if t in index]
        if nd.get("formal"):
            g["f"] = [index[t] for t in nd["formal"] if t in index]
        if nd.get("sdefs"):
            g["s"] = [index[t] for t in nd["sdefs"] if t in index]
        if nd.get("is"):
            g["is"] = [index[t] for t in nd["is"] if t in index]
        if x in parent:
            g["up"] = index[parent[x]]
        fk = field_of(nd)
        if fk is not None:
            g["fd"] = fk
        graph_nodes.append(g)
    names = {ch["numeral"]: ch["title"] for ch in book["chapters"]}
    lede = (cfg.get("site") or {}).get("layers_lede")
    if lede is None:                             # the front page's first sentence, and what is claimed
        what = ((cfg.get("site") or {}).get("lede") or "is what these pages read").strip().rstrip(".")
        a0 = cfg.get("artifact") or {}
        repo, edition = art.get("repository"), art.get("edition")
        lede = ("The Lean artifact " + (repo or cfg.get("name") or "") + (f", edition {edition}," if edition else "")
                + (f" at commit {str(a0.get('commit') or art.get('commit'))[:7]}" if (a0.get("commit") or art.get("commit")) else "")
                + f" {what}. That its proof is correct is a claim of its authors; these pages do not settle it.")
    graph = {"schema": "readback/layers/1", "title": book.get("title") or cfg.get("name"), "lede": lede,
             "artifact": art, "root": index[root], "deepest": deepest,
             "counts": [counts.get(k, 0) for k in range(deepest + 1)],
             "chapters": [{"numeral": c["numeral"], "title": c["title"]} for c in book["chapters"]],
             "chapter_names": names, "notes": note_list, "nodes": graph_nodes,
             "fields": [{"name": f["name"], "msc": f.get("msc", "")} for f in fields]}
    (out / "data" / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, separators=(",", ":")),
                                             encoding="utf-8")
    dump = lambda obj: json.dumps(obj, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    for s, sh in shards.items():
        sp = {}
        for lab, it in sh["items"].items():
            proofs = it.pop("sp")
            if not proofs:
                continue
            for pr in proofs:
                if pr.get("summary_tex"):
                    pr.pop("summary", None)
                for st in pr["steps"]:
                    if st.get("tex"):
                        st.pop("plain", None)
                    else:
                        st.pop("tex", None)
                    st["uses"] = [index[u[1]] if u[1] in index else u[0] for u in st["uses"]]
            sp[lab] = proofs
        (out / "data" / "n" / f"{s}.json").write_text(dump(sh), encoding="utf-8")
        if sp:
            (out / "data" / "sp" / f"{s}.json").write_text(dump(sp), encoding="utf-8")
    buckets = collections.defaultdict(dict)
    for did, e in lib.items():
        buckets[bucket(did)][did] = e
    for b, entries in buckets.items():
        (out / "data" / "lib" / f"{b}.json").write_text(dump(entries), encoding="utf-8")
    for f in ("index.html", "layers.js", "layers.css"):
        if (ASSETS / f).is_file():
            shutil.copyfile(ASSETS / f, out / f)
    # ---------------------------------------------------------------- the report
    results = [x for x in nodes if is_result(x) and nodes[x]["kind"] != "Library"]
    report.update({
        "root": root, "deepest_layer": deepest, "per_layer": [counts.get(k, 0) for k in range(deepest + 1)],
        "text_only_deepest": max(text_layer.values()),
        "results_in_notes": len(results), "results_reached": sum(1 for x in results if x in layer),
        "library_reached": sum(1 for x in layer if x.startswith("lib/")),
        "library_nodes": len(lib),
        "not_reached": [x for x in results if x not in layer][:400],
        "deepest_chain": [],
        "fields": {f["name"]: sum(1 for g in graph_nodes if g.get("fd") == k and g.get("L") is not None) for k, f in enumerate(fields)},
        "lib_typeset": sum(1 for e in lib.values() if e.get("tex", {}).get("says")),
        "nodes": len(nodes), "inputs_resolved": sum(1 for x in nodes.values() if x["kind"] == "Input" and x.get("is")),
        "inputs": sum(1 for x in nodes.values() if x["kind"] == "Input")})
    x = max(layer, key=lambda k: (layer[k], k))
    chain = [x]
    while chain[-1] in parent:
        chain.append(parent[chain[-1]])
    report["deepest_chain"] = [f"{layer[c]}: {nodes[c]['display']} ({nodes[c]['slug'] or 'library'})"
                               for c in reversed(chain)]
    if not a.no_check:
        report["katex"] = katex_check(notes, shards, out)
    report["warnings"] = dict(report["warnings"].most_common())
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    sizes = sum(p.stat().st_size for p in (out / "data").rglob("*.json"))
    print(f"layers: {len(nodes)} nodes, root {root}, {deepest + 1} layers (0..{deepest}); per layer "
          f"{report['per_layer']}; text citations alone reach depth {report['text_only_deepest']}; "
          f"{report['results_reached']}/{report['results_in_notes']} results of the notes reached; "
          f"data {sizes / 1e6:.1f} MB -> {out}")
    k = report.get("katex") or {}
    if k:
        print(f"layers: KaTeX: {k.get('checked', 0)} formulas, {k.get('failed', 0)} failed")
    return report


def katex_check(notes: dict, shards: dict, out: Path) -> dict:
    """Render every formula of every note with the note's macros (node + vendored KaTeX)."""
    js = next((d / "layers_katex.js" for d in (HERE.parent / "assets" / "site", HERE / "site") if (d / "layers_katex.js").is_file()),
              HERE / "site" / "layers_katex.js")
    if not shutil.which("node") or not js.is_file():
        return {"checked": 0, "failed": 0, "note": "node or the checker is missing; formulas not checked"}
    payload = {"notes": {s: {"macros": shards[s]["macros"], "math": n.math} for s, n in notes.items()}}
    r = subprocess.run(["node", str(js)], input=json.dumps(payload), capture_output=True, text=True)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        return {"checked": 0, "failed": -1, "error": (r.stderr or r.stdout)[:2000]}
    return res


if __name__ == "__main__":
    sys.exit(main())
