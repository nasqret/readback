#!/usr/bin/env python3
"""Build the reading edition and the light edition of a book: the same mathematics, without the Lean apparatus.

    rb.py reading [--light] [--notes SLUG ...] [--handout-only] [--source-only] [--jobs N]
    rb.py reading --record-hashes | --rehash SLUG "TITLE" | --normal-check SLUG ...
    (or: python3 reading_build.py WORKSPACE [same options])

The book (book_build.py) must have written its generated files first (`rb.py book --no-pdf` is enough): the chapters
and the order of the notes are the book's. The notes are built normally (`rb.py note SLUG`): the editions read their
data.tex. Nothing under notes/ or in the book's folder is written, except by --normal-check, which runs the normal
build of the notes it names.

What the reading edition leaves out, and how (references/reading.md says the same for a reader):
* in every note, a copy of notes/<slug>/<slug>.tex is made in <reading>/build/notes/<slug>/ and compiled there against
  the note's own folder (TEXINPUTS), so that data.tex and the macro files are the normal build's. The copy inputs
  reading-mode.tex right before \\begin{document}: the LEAN lines, Lean names and quotations print nothing, and no
  hyperlink leaves the document. The copy has no Appendix A (the concordance with the quoted Lean statements), and
  leaves out of the section "Notes on the formal text" the remarks that rules.json lists as purely about Lean
  bookkeeping, each with the SHA-256 of the text that was read (a remark that has changed since is kept, and the build
  says so); the edits of rules.json adjust the sentences that pointed into the removed apparatus. A lint refuses a copy
  that still names the concordance, Appendix A, a LEAN line, a quotation or a link;
* the reading handout is the book's design with the book's title page and status box, its summary and overview
  (pointers adjusted, a closing table cut: rules.json), the chapters with the reading notes in the order of the book,
  and a last page that says where the apparatus is;
* chapters/: the reading handout cut at the top level of its outline (front-matter.pdf, I.pdf ... back-matter.pdf);
* the gates: every reading note builds; pdftotext of every reading PDF has no line with the word LEAN and no
  github.com, and pdfinfo -url lists no github.com link; report.json records them with the page counts.

--light adds the light layer (reading_light.py): short forms of the notation, each introduced by a numbered convention,
the terminology of the owner's decisions (reading_light_text.py), and the checks (a) to (d). Its outputs are beside
those of the reading edition, under <reading>/light/.

Every number in the generated files is computed here. Needs LuaLaTeX with latexmk and poppler; pypdf is used, when it
is installed, for the link checks, the chapter PDFs and the light checks (without it they are reported as not run).
"""
from __future__ import annotations

import argparse
from collections import Counter
import concurrent.futures as cf
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from reading_tex import (Layout, apply_edits, brace_depths, drop_command, jread, matching_brace,  # noqa: E402
                         strip_comments)
import reading_light as light                     # noqa: E402  (short forms of the notation; used only with --light)
import reading_light_text as light_text           # noqa: E402  (the terminology of the light edition)

ASSETS = (HERE.parent / "assets" / "reading") if (HERE.parent / "assets" / "reading").is_dir() else HERE / "reading"
MIN_FREE_GIB = float(os.environ.get("READING_MIN_FREE_GIB", 2.0))      # the safety margin; the environment may lower it

SECT = r"\sect{Notes on the formal text}{s:notes}"
APPENDIX = r"\head{Appendix A. Concordance with the Lean artifact}"
NOTATION = r"\head{Notation}"
BOX = re.compile(r"Appendix~A\s+is\s+the\s+concordance\s+of\s+\\ConcDecls\{\}\s+(declarations?)\.")
# what a reading copy must not contain after its transformation (outside comments and outside the gobbled LEAN lines)
LINT = [(re.compile(r"Appendix~?\s*A\b"), "a pointer to Appendix A"),
        (re.compile(r"[Cc]oncordance"), "the concordance"),
        (re.compile(r"\bLEAN\b"), "the word LEAN"),
        (re.compile(r"\\(?:quoted|leanquote)\s*\{"), "a quoted Lean statement"),
        (re.compile(r"\\(?:ConcordanceRows|crow)\b"), "a row of the concordance"),
        (re.compile(r"\\lean\s*\{"), "a Lean name outside a LEAN line (it would vanish from its sentence)"),
        (re.compile(r"\\(?:href|url)\b"), "a hyperlink"),
        (re.compile(r"github", re.I), "github")]
POINTERS_INPUT = re.compile(r"^\\input\{pointers\.tex\}[ \t]*$", re.M)


# ------------------------------------------------------------------------------------------------ remarks
HEAD = re.compile(r"\s*(?:\\item(?:\[[^\]]*\])?\s*)?(?:\\noindent\s*)?\\(?:subhead|textbf|emph)\s*\{")


def title_of(text: str) -> str | None:
    """The run-in title of a remark: the argument of its \\subhead, \\textbf or \\emph (after \\item)."""
    m = HEAD.match(text)
    if not m:
        return None
    j = matching_brace(text, m.end() - 1)
    return text[m.end():j] if j is not None else None


def segment(sec: str) -> list[dict]:
    """The remarks of the section "Notes on the formal text": blocks that begin with \\subhead{...} or with a
    paragraph that opens with \\textbf{...} or \\emph{...} (the text before the first is the lead block), and the
    items of the top-level lists inside a block."""
    bd = brace_depths(sec)
    marks = [(m.start(), 1 if m.group(1) == "begin" else -1)
             for m in re.finditer(r"\\(begin|end)\{(?:enumerate|itemize|description)\}", sec) if bd[m.start()] == 0]

    def ldepth(pos):
        return sum(x for p, x in marks if p < pos)

    starts = set()
    for m in re.finditer(r"\\subhead\{", sec):
        if bd[m.start()] == 0 and ldepth(m.start()) == 0:
            starts.add(m.start())
    for m in re.finditer(r"(?:\A|\n[ \t]*\n)[ \t]*((?:\\noindent\s*)?\\(?:textbf|emph)\{)", sec):
        if bd[m.start(1)] == 0 and ldepth(m.start(1)) == 0:
            starts.add(m.start(1))
    starts = sorted(starts)
    blocks = []
    if not starts or sec[:starts[0]].strip():
        blocks.append({"start": 0, "end": starts[0] if starts else len(sec)})
    for k, p in enumerate(starts):
        blocks.append({"start": p, "end": starts[k + 1] if k + 1 < len(starts) else len(sec)})
    for b in blocks:
        items, depth = [], 0
        for m in re.finditer(r"\\(begin|end)\{(?:enumerate|itemize|description)\}|\\item\b", sec[b["start"]:b["end"]]):
            p = b["start"] + m.start()
            if bd[p] != 0:
                continue
            if m.group(1) == "begin":
                depth += 1
                if depth == 1:
                    b.setdefault("lists", []).append([])
            elif m.group(1) == "end":
                if depth == 1 and items and items[-1]["end"] is None:
                    items[-1]["end"] = p
                depth -= 1
            elif depth == 1:
                if items and items[-1]["end"] is None:
                    items[-1]["end"] = p
                items.append({"start": p, "end": None, "list": len(b["lists"]) - 1})
        b["items"] = [it for it in items if it["end"] is not None]
        b["title"] = title_of(sec[b["start"]:b["end"]])
        for it in b["items"]:
            it["title"] = title_of(sec[it["start"]:it["end"]])
    return blocks


def sha(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def find_remark(sec: str, blocks: list[dict], title: str) -> list[tuple[str, dict, dict | None]]:
    hits = []
    for b in blocks:
        if b["title"] == title:
            hits.append(("block", b, None))
        for it in b["items"]:
            if it["title"] == title:
                hits.append(("item", it, b))
    return hits


def leanline_count(notes: Path, slug: str) -> tuple[int, int]:
    """The LEAN lines of a note, and how many of them carry a remark beside the Lean names (it goes with the line)."""
    tex = strip_comments((notes / slug / f"{slug}.tex").read_text(encoding="utf-8").partition("\\begin{document}")[2])
    n = remarks = 0
    for m in re.finditer(r"\\leanline(?![A-Za-z@])\s*\{", tex):
        j = matching_brace(tex, m.end() - 1)
        if j is None:
            continue
        n += 1
        rest = re.sub(r"\\lean\{[^{}]*\}|\\sep\b", "", tex[m.end():j])
        remarks += bool(rest.strip(" \n\t;,."))
    return n, remarks


# ------------------------------------------------------------------------------------------------ LaTeX and PDFs
def texinputs(*dirs: Path) -> str:
    return os.pathsep.join(["."] + [str(d) for d in dirs]) + os.pathsep


def latexmk(cwd: Path, name: str, inputs: str, reproducible: bool) -> tuple[int, str]:
    env = dict(os.environ, TEXINPUTS=inputs)
    if reproducible:                                   # as the normal build of a note (tools/rb.py)
        env.update(SOURCE_DATE_EPOCH="1700000000", FORCE_SOURCE_DATE="1")
    r = subprocess.run(["latexmk", "-lualatex", "-interaction=nonstopmode", "-halt-on-error", name],
                       cwd=cwd, capture_output=True, text=True, env=env)
    log = cwd / (Path(name).stem + ".log")
    return r.returncode, log.read_text(encoding="utf-8", errors="replace") if log.exists() else r.stdout[-4000:]


def log_problems(log: str) -> tuple[list[str], list[str]]:
    problems, warnings = [], []
    errs = re.findall(r"^! .*$", log, re.M)
    if errs:
        problems.append("LaTeX error: " + " | ".join(errs[:3]))
    undef = sorted(set(re.findall(r"LaTeX Warning: (?:Reference|Citation) `([^']+)'", log)))
    if undef:
        problems.append(f"{len(undef)} undefined references: " + ", ".join(undef[:6]))
    miss = re.findall(r"Missing character: .*", log)
    if miss:
        problems.append(f"{len(miss)} missing glyphs: " + miss[0][:100])
    over = [float(x) for x in re.findall(r"Overfull \\hbox \((\d+\.\d+)pt too wide", log) if float(x) > 1.0]
    if over:
        warnings.append(f"{len(over)} overfull lines (widest {max(over):.1f}pt)")
    return problems, warnings


def pdf_pages(pdf: Path) -> int:
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    return int(next((l.split()[1] for l in info.splitlines() if l.startswith("Pages:")), 0))


def pdf_gates(pdf: Path) -> dict:
    text = subprocess.run(["pdftotext", "-q", str(pdf), "-"], capture_output=True, text=True).stdout
    urls = [l.split()[-1] for l in subprocess.run(["pdfinfo", "-url", str(pdf)], capture_output=True, text=True)
            .stdout.splitlines()[1:] if l.strip()]
    lean = [l.strip() for l in text.splitlines() if re.search(r"\bLEAN\b", l)]
    return {"lean_lines": len(lean), "lean_examples": lean[:3], "urls": len(urls),
            "github_urls": sum("github.com" in u for u in urls), "github_in_text": len(re.findall(r"github\.com", text)),
            "pass": not lean and not any("github.com" in u for u in urls) and "github.com" not in text}


def light_pdf_links(pdf: Path) -> dict:
    """Links to conventions (named destinations containing 'lc:') in a PDF, and how many do not resolve inside it."""
    from pypdf import PdfReader
    rd = PdfReader(str(pdf))
    names = set(rd.named_destinations.keys())
    n = bad = 0
    for page in rd.pages:
        for ref in page.get("/Annots") or []:
            a = ref.get_object()
            if a.get("/Subtype") != "/Link":
                continue
            act = a.get("/A") or {}
            d = act.get("/D") if act.get("/S") == "/GoTo" else a.get("/Dest")
            if isinstance(d, str) and "lc:" in d:
                n += 1
                bad += d not in names
    return {"links": n, "unresolved": bad}


def between(text: str, a: str, b: str) -> str:
    if text.count(a) != 1:
        raise ValueError(f"\"{a}\" occurs {text.count(a)} times in the handout's file, not once")
    i = text.index(a)
    j = text.index(b, i)
    return text[i:j + len(b)]


def snapshot_diff(before: dict, after: dict) -> dict:
    changed = sorted(k for k in before if k in after and before[k] != after[k])
    return {"files": len(after), "pdfs": sum(k.endswith(".pdf") for k in after),
            "changed": changed, "added": sorted(set(after) - set(before)), "removed": sorted(set(before) - set(after))}


def light_checks(slug: str, d: Path, pdf: Path, L: dict) -> dict:
    """Checks (a) and (b) for one light note, from the log that the build of the note wrote (<slug>.lightlog: one line
    for every light form printed and for every full form that an override passed on) and from the PDF."""
    from collections import Counter
    from pypdf import PdfReader
    res: dict = {"problems": []}
    logf = d / f"{slug}.lightlog"
    lines = logf.read_text(encoding="utf-8", errors="replace").splitlines() if logf.is_file() else []
    printed, fulls, bad, recs = Counter(), Counter(), [], []
    for ln in lines:
        f = ln.split("|")
        if f[0] == "L" and len(f) >= 5:
            printed[f[2]] += 1
            recs.append((f[1], f[2], int(f[3]) * 1000 + int(f[4]), f[5] if len(f) > 5 else "?"))
        elif f[0] == "F" and len(f) >= 4:
            fulls[(f[1], int(f[2]) * 1000 + int(f[3]))] += 1
        elif f[0] == "B":
            bad.append(f[1])
    forms = {x["key"]: x for x in L["forms"]}
    stated = {c["id"] for c in L["conventions"] if c["stated"]}
    res["printed_total"] = sum(printed.values())
    res["printed_by_form"] = dict(printed)
    by_conv, args = Counter(), Counter()
    for key, n in printed.items():
        c = forms[key]["conv"]
        by_conv[c] += n
        args[c] += n * forms[key]["dropped_slots"]
    res["printed_by_convention"] = dict(by_conv)
    res["arguments_removed_by_convention"] = dict(args)
    res["guards_failed"] = sorted(set(bad))
    # (a): every light form printed is a link, and the link goes to a convention stated in the same note
    try:
        rd = PdfReader(str(pdf))
        names = set(rd.named_destinations.keys())
        links, unresolved, foreign = Counter(), [], []
        for page in rd.pages:
            for ref in page.get("/Annots") or []:
                a = ref.get_object()
                if a.get("/Subtype") != "/Link":
                    continue
                act = a.get("/A") or {}
                dest = act.get("/D") if act.get("/S") == "/GoTo" else a.get("/Dest")
                if isinstance(dest, str) and dest.startswith("lc:"):
                    links[dest] += 1
                    if dest not in names:
                        unresolved.append(dest)
                    if dest[3:] not in stated:
                        foreign.append(dest)
        res["links"] = sum(links.values())
        res["links_by_convention"] = {k[3:]: v for k, v in links.items()}
        res["anchors"] = sorted(n[3:] for n in names if n.startswith("lc:"))
        res["a_pass"] = (sum(links.values()) == len(recs) and not unresolved and not foreign
                         and all(c in res["anchors"] for c in {r[0] for r in recs}))
        res["debug_prints_by_page"] = dict(Counter(r[3] for r in recs))
        pl = Counter()
        for pi, page in enumerate(rd.pages, 1):
            for ref in page.get("/Annots") or []:
                a = ref.get_object()
                act = a.get("/A") or {}
                if a.get("/Subtype") == "/Link" and str(act.get("/D", "")).startswith("lc:"):
                    pl[str(pi)] += 1
        res["debug_links_by_page"] = dict(pl)
        if not res["a_pass"]:
            res["problems"].append(f"check (a): {len(recs)} light forms printed, {sum(links.values())} links, "
                                   f"{len(unresolved)} unresolved, {len(foreign)} to a convention not stated here")
    except Exception as exc:                                  # noqa: BLE001
        res["a_pass"] = False
        res["problems"].append(f"check (a) could not be made: {exc}")
    # (b): no light form where its convention is not in force
    viol = []
    for conv, key, pos, _pg in recs:
        rs = L["ranges"].get(conv)
        if not rs or not any(lo <= pos <= hi for lo, hi in rs) or conv not in stated:
            viol.append((conv, key, pos))
    res["b_violations"] = len(viol)
    res["b_pass"] = not viol
    if viol:
        res["problems"].append(f"check (b): {len(viol)} light forms outside the scope of their convention, e.g. {viol[:3]}")
    # the full forms that an override passed on: inside the scope of a convention of the macro (another object than
    # the fixed one: D', D_1, ...) or outside it
    macro_conv = {}
    for x in L["forms"]:
        macro_conv.setdefault(x["macro"], set()).add(x["conv"])
    inside = outside = 0
    for (m, pos), n in fulls.items():
        if any(any(lo <= pos <= hi for lo, hi in (L["ranges"].get(c) or [])) for c in macro_conv.get(m, ())):
            inside += n
        else:
            outside += n
    res["full_in_scope"] = inside
    res["full_out_of_scope"] = outside
    return res


def have_pypdf() -> bool:
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


# ------------------------------------------------------------------------------------------------ one edition
class Edition:
    """The reading edition (light=False) or the light edition (light=True) of the book of one workspace."""

    def __init__(self, L: Layout, light_edition: bool = False):
        self.L = L
        self.light = light_edition
        R = L.reading
        self.build = R / "build" / "light" if light_edition else R / "build"
        self.out = R / "light" if light_edition else R
        self.out_notes = self.out / "notes"
        self.out_chapters = self.out / "chapters"
        self.out_handout = self.out / ("reading-handout-light.pdf" if light_edition else "reading-handout.pdf")
        self.name = "reading-handout-light.tex" if light_edition else "reading-handout.tex"
        self.howto_name = "how-to-read-light.tex" if light_edition else "how-to-read.tex"
        self.report_file = self.out / ("report-light.json" if light_edition else "report.json")
        self.edition = "light edition" if light_edition else "reading edition"
        self._cache: dict = {}
        self.lt = light_text.LightText(L)
        self.macro_prefix = (jread(L.light_policy, {}) or {}).get("macro_prefix", "rb")
        self.rules = jread(L.rules, {}) or {}
        self.policy = jread(L.light_policy, {}) or {}
        self.light_rules = (jread(L.light_rules, {}) or {}) if light_edition else {}

    # -------------------------------------------------------------------------------------- templates (a file of the
    # workspace's reading folder wins over the skill's)
    def template(self, name: str) -> Path:
        f = self.L.reading / name
        return f if f.is_file() else ASSETS / name

    def input_dirs(self, *first: Path) -> str:
        return texinputs(*first, self.L.reading, ASSETS)

    # -------------------------------------------------------------------------------------- notes
    def note_slugs(self) -> list[str]:
        return sorted(p.parent.name for p in self.L.notes.glob("*/spec.json") if (p.parent / f"{p.parent.name}.tex").is_file())

    def light_data(self) -> tuple[dict, dict, dict, dict]:
        if not self._cache:
            self._cache["table"] = light.load_table(self.L)
            self._cache["scopes"] = light.load_scopes(self.L)
            self._cache["ctext"] = light.load_conventions(self.L)
            self._cache["rules"] = self.light_rules
        c = self._cache
        return c["table"], c["scopes"], c["ctext"], c["rules"]

    def terminology(self, text: str, where: str, rules: dict) -> tuple[str, dict]:
        """The replacements of light-rules.json for `where` ("notes", "summary", "overview"): regular expressions over
        the TeX, in which `.` also matches a newline; returns the text and the number of hits of each rule."""
        hits = {}
        for r in rules.get("replace", []):
            if where not in r.get("where", ["notes"]):
                continue
            pat = re.compile(r["find"], re.S)
            text, n = pat.subn(r["replace"], text)
            if n:
                hits[r["id"]] = n
        return text, hits

    def formal_section(self, tex: str) -> tuple[int, int]:
        if tex.count(SECT) != 1 or tex.count(APPENDIX) != 1:
            raise ValueError(f"expected one \"{SECT}\" and one \"{APPENDIX}\", found {tex.count(SECT)} and {tex.count(APPENDIX)}")
        a, b = tex.index(SECT) + len(SECT), tex.index(APPENDIX)
        if b < a:
            raise ValueError("the concordance stands before the notes on the formal text")
        return a, b

    def apply_light_hooks(self, slug: str, tex: str, rep: dict, P: list[str]) -> str:
        table, scopes, ctext, rules = self.light_data()
        info = light.build_for_note(self.L, slug, table, scopes, ctext, self.policy)
        # the layer comes after the reading mode, the block of conventions after the title (before the summary)
        tex = tex.replace("\\input{reading-mode.tex}\n", "\\input{reading-mode.tex}\n\\input{light-mode.tex}\n\\input{light-layer.tex}\n", 1)
        mdoc = re.search(r"^\\begin\{document\}", tex, re.M)
        head, sep, body = tex[:mdoc.start()], "\\begin{document}", tex[mdoc.end():]
        head = self.lt.inputs(head, Counter())              # macros of the note that print the word (\Inp, \inp, \ip)
        body, thits, tleft = self.lt.transform_note(slug, body)
        body, hits = self.terminology(body, "notes", rules)
        body = self.lt.apply_light_edits(body, slug, thits, P)          # the light-only edit layer (light-edits.json)
        pat = re.compile(r"^\\textbf\{Summary\.\}", re.M)
        if len(pat.findall(body)) != 1:
            P.append("the light edition: no single line \\textbf{Summary.} after the title; the block of conventions is not inserted")
        else:
            body = pat.sub(lambda m: info["block"] + "\n\\textbf{Summary.}", body, count=1)
        tex = head + sep + body
        rep["layer"] = info["layer"]
        rep["light"] = {"conventions": info["conventions"], "forms": info["forms"], "inactive": info["inactive"],
                        "ranges": info["ranges"], "terminology_hits": hits,
                        "conflicts": info.get("conflicts", []), "rule_skipped": info.get("rule_skipped", {}),
                        "rule_made": info.get("rule_made", 0),
                        "terminology": {"replaced": dict(thits), "mixed_kept": dict(tleft), "left": dict(light_text.leftovers(body))}}
        return tex

    def inline_pointers(self, slug: str, tex: str, P: list[str]) -> str:
        """The forward pointers of a note (notes/<slug>/pointers.tex, optional) are part of its text. The copy has them
        in place of its \\input, without the comment lines, so that the lint, the light rules and the terminology
        read them like the rest of the note; \\notelink is defined in the file itself."""
        f = self.L.notes / slug / "pointers.tex"
        hits = POINTERS_INPUT.findall(tex)
        if not hits and not f.exists():
            return tex
        if len(hits) != 1 or not f.is_file():
            P.append(f"the note has {len(hits)} lines \\input{{pointers.tex}} and "
                     f"{'a' if f.is_file() else 'no'} file pointers.tex: the forward pointers are not in the reading copy")
            return tex
        text = "\n".join(l for l in f.read_text(encoding="utf-8").split("\n") if not l.startswith("%")).strip("\n")
        return POINTERS_INPUT.sub(lambda m: text, tex, count=1)

    def reading_source(self, slug: str) -> tuple[str, dict]:
        """The reading copy of a note, and what was done to it."""
        tex = (self.L.notes / slug / f"{slug}.tex").read_text(encoding="utf-8")
        R = self.rules.get("notes", {}).get(slug, {})
        rep = {"dropped": [], "kept_stale": [], "edits": 0, "problems": [], "warnings": []}
        P = rep["problems"]
        tex = self.inline_pointers(slug, tex, P)
        # 1. the remarks on the formal text that concern only its bookkeeping
        a, b = self.formal_section(tex)
        sec = tex[a:b]
        blocks = segment(sec)
        spans, items_dropped = [], False
        for d in R.get("drop", []):
            hits = find_remark(sec, blocks, d["block"])
            if len(hits) != 1:
                P.append(f"the rule for the remark \"{d['block']}\" matches {len(hits)} remarks, not one; nothing left out for it")
                continue
            kind, x, parent = hits[0]
            text = sec[x["start"]:x["end"]]
            if d.get("sha256") != sha(text):
                rep["kept_stale"].append(d["block"])
                P.append(f"the remark \"{d['block']}\" has changed since it was classified (SHA-256); it is kept. Read it, "
                         f"then --rehash {slug} \"{d['block']}\" if it is still purely about Lean bookkeeping")
                continue
            if kind == "item":
                spans.append((x["start"], x["end"], "\\readingskipitem\n"))
                items_dropped = True
            else:
                spans.append((x["start"], x["end"], ""))
            rep["dropped"].append(d["block"])
        for bl in blocks:                                   # a list must keep one item at least
            for k in range(len(bl.get("lists", []))):
                its = [it for it in bl["items"] if it["list"] == k]
                if its and all(any(s == it["start"] for s, _, _ in spans) for it in its):
                    P.append(f"every remark of a list in \"{bl['title']}\" would be left out: drop the block instead")
        for s, e, r in sorted(spans, reverse=True):
            sec = sec[:s] + r + sec[e:]
        if spans:
            sec = "\n\\readingdropnote{%d}\n" % (1 if items_dropped else 0) + sec
        tex = tex[:a] + sec + tex[b:]
        # 2. the sentences that pointed into the removed apparatus
        tex, rep["edits"] = apply_edits(tex, R.get("edit", []), slug, P)
        # 3. Appendix A: the concordance, the quoted Lean statements and their legend, up to the notation
        i = tex.index(APPENDIX)
        j = tex.find(NOTATION, i)
        if j < 0:
            P.append("no \\head{Notation} after the concordance: Appendix A is not removed")
        else:
            cut = tex[i:j]
            if brace_depths(cut)[-1] != 0:
                P.append("Appendix A is not a balanced piece of the text; not removed")
            else:
                tex = tex[:i] + tex[j:]
        # 4. the sentence of the opening box that pointed to Appendix A
        tex, n = BOX.subn(lambda m: "\\ReadingBoxSentence{%s}" % m.group(1), tex)
        if n != 1:
            P.append(f"the sentence \"Appendix~A is the concordance ...\" of the opening box occurs {n} times, not once")
        # 5. the reading mode, right before \begin{document}
        if len(re.findall(r"^\\begin\{document\}", tex, re.M)) != 1:
            P.append("not exactly one line \\begin{document}")
        tex = re.sub(r"^\\begin\{document\}", lambda m: "\\input{reading-mode.tex}\n\\begin{document}", tex, count=1, flags=re.M)
        # 5b. the light edition: the layer of short forms, the block of conventions, the terminology rules
        if self.light:
            tex = self.apply_light_hooks(slug, tex, rep, P)
        # 6. the lint
        body = drop_command(strip_comments(tex.partition("\\begin{document}")[2]), "leanline")
        # the forward pointers define \notelink with an \href; the reading mode makes \href print only its text, and
        # the gates (no external link in the PDF) check that none is left
        body = re.sub(r"\\providecommand\{\\notelink\}\[3\]\{\\href\{[^}]*\}\{#3\}\}", "", body)
        for pat, what in LINT:
            for m in pat.finditer(body):
                ctx = " ".join(body[max(0, m.start() - 70):m.end() + 40].split())
                P.append(f"the reading copy still has {what}: ...{ctx}...")
        left = len(re.findall(r"\\leanfont\b", body))
        if left:
            rep["warnings"].append(f"{left} names in the Lean font remain in kept remarks or in the text (not links)")
        return tex, rep

    def build_note(self, slug: str, compile_it: bool) -> dict:
        src, rep = self.reading_source(slug)
        d = self.build / "notes" / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{slug}.tex").write_text(src, encoding="utf-8")
        layer = rep.pop("layer", None)
        if layer is not None:
            (d / "light-layer.tex").write_text(layer, encoding="utf-8")
        rep["lean_lines_removed"], rep["lean_lines_with_a_remark"] = leanline_count(self.L.notes, slug)
        full = self.L.notes / slug / f"{slug}.pdf"
        rep["full_pages"] = pdf_pages(full) if full.is_file() else None
        if full.is_file() and (self.L.notes / slug / f"{slug}.tex").stat().st_mtime > full.stat().st_mtime:
            rep["warnings"].append("the note's source is newer than its PDF: build it normally first (rb.py note)")
        if not compile_it:
            return rep
        t0 = time.time()
        rc, log = latexmk(d, f"{slug}.tex", self.input_dirs(self.L.notes / slug), reproducible=True)
        rep["seconds"] = round(time.time() - t0, 1)
        probs, warns = log_problems(log)
        if rc != 0:
            probs.insert(0, f"latexmk failed (exit {rc}); see {d.relative_to(self.L.ws)}/{slug}.log")
        rep["problems"] += probs
        rep["warnings"] += warns
        pdf = d / f"{slug}.pdf"
        rep["built"] = rc == 0 and pdf.is_file()
        if rep["built"]:
            self.out_notes.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pdf, self.out_notes / f"{slug}.pdf")
            rep["pages"] = pdf_pages(self.out_notes / f"{slug}.pdf")
            rep["gates"] = pdf_gates(self.out_notes / f"{slug}.pdf")
            if not rep["gates"]["pass"]:
                rep["problems"].append(f"the PDF fails a gate: {rep['gates']}")
            if self.light:
                rep["light"]["checks"] = light_checks(slug, d, self.out_notes / f"{slug}.pdf", rep["light"])
                for pr in rep["light"]["checks"].get("problems", []):
                    rep["problems"].append("light edition: " + pr)
        return rep

    # -------------------------------------------------------------------------------------- the handout
    def title_source(self) -> str:
        """The book's title page (the titlepage environment): generated/titlepage.tex of the book, else the one in the
        file that rules.json ("titlepage": {"source": "handout.tex"}) names."""
        B = self.L.book
        src = (self.rules.get("titlepage") or {}).get("source")
        cands = [B / src] if src else [B / "generated" / "titlepage.tex"]
        for f in cands:
            if f.is_file():
                return between(f.read_text(encoding="utf-8"), "\\begin{titlepage}", "\\end{titlepage}")
        sys.exit(f"reading: no title page: {', '.join(str(c.relative_to(self.L.ws)) for c in cands)} is missing; build the book first "
                 "(rb.py book --no-pdf writes generated/titlepage.tex)")

    def reading_handout_sources(self, notes: dict) -> tuple[Path, dict]:
        """Write the generated inputs of the reading handout into build/handout/; return the folder and facts."""
        B, rules = self.L.book, self.rules
        H = self.build / "handout"
        H.mkdir(parents=True, exist_ok=True)
        P, facts = [], {}
        if not (B / "generated" / "chapters.tex").is_file():
            sys.exit(f"reading: {B.relative_to(self.L.ws)}/generated/chapters.tex is missing; build the book first (rb.py book --no-pdf)")
        # the title page of the book, with the line of the edition changed and the note of this edition added
        title = self.title_source()
        LR = self.light_data()[3] if self.light else {}
        tp = (LR.get("titlepage") or rules.get("titlepage") or {}).get("edit")
        if tp is None:                                    # no rule: the note of this edition closes the title page
            word = "LightEditionNote" if self.light else "ReadingEditionNote"
            tp = [{"old": "\\end{titlepage}", "new": "\\%s\n\\end{titlepage}" % word}]
        title, _ = apply_edits(title, tp, "title page", P)
        (H / "titlepage.tex").write_text("% generated by reading_build.py from the book's title page\n" + title + "\n", encoding="utf-8")
        # the summary: pointers adjusted, its last section replaced by how-to-read.tex
        sfile = B / "summary.tex"
        if sfile.is_file():
            s = sfile.read_text(encoding="utf-8")
            s, _ = apply_edits(s, (rules.get("summary") or {}).get("edit", []), "summary", P)
            if self.light:
                for rm in LR.get("summary_remove", []):          # a section that only says how the notes were made
                    s, n = re.subn(re.escape(rm["start"]) + r".*?(?=" + re.escape(rm["until"]) + ")", "", s, flags=re.S)
                    facts["summary_process_section_removed"] = facts.get("summary_process_section_removed", 0) + n
                s, h1, l1 = self.lt.transform_front(s, "summary")
                s, facts["summary_terminology"] = self.terminology(s, "summary", LR)
                s = self.lt.apply_light_edits(s, "summary", h1, P)
                facts["summary_light_text"] = {"replaced": dict(h1), "mixed_kept": dict(l1), "left": dict(light_text.leftovers(s))}
            anchor = (rules.get("summary") or {}).get("replace_from")
            if anchor:
                heading = (rules.get("summary") or {}).get("heading_macro") or anchor[:anchor.index("{") + 1]   # \smsec{ of \smsec{How to read it}
                if s.count(anchor) != 1 or heading in s.partition(anchor)[2]:
                    P.append(f"summary: \"{anchor}\" is not the last section; its replacement is not made")
                else:
                    s = s.partition(anchor)[0] + "\\input{%s}\n" % self.howto_name
            (H / "summary-reading.tex").write_text("% generated by reading_build.py from the book's summary.tex\n" + s, encoding="utf-8")
        # the overview: pointers adjusted, the closing table of Lean names cut
        ofile = B / "overview.tex"
        if ofile.is_file():
            o = ofile.read_text(encoding="utf-8")
            o, _ = apply_edits(o, (rules.get("overview") or {}).get("edit", []), "overview", P)
            if self.light:
                o, h2, l2 = self.lt.transform_front(o, "overview")
                o, facts["overview_terminology"] = self.terminology(o, "overview", LR)
                o = self.lt.apply_light_edits(o, "overview", h2, P)
                facts["overview_light_text"] = {"replaced": dict(h2), "mixed_kept": dict(l2), "left": dict(light_text.leftovers(o))}
            a = (rules.get("overview") or {}).get("cut_from")
            if a:
                if o.count(a) != 1:
                    P.append(f"overview: \"{a}\" occurs {o.count(a)} times; the closing table is not cut")
                else:
                    i = o.index(a)
                    k = o.rfind("\n", 0, i) + 1                   # the line of the heading, and a \Needspace line before it
                    prev = o.rfind("\n", 0, k - 1) + 1
                    if o[prev:k].strip().startswith("\\Needspace"):
                        k = prev
                    e = o.find("\\end{longtable}", i)
                    e = o.find("\n", e) if e >= 0 else -1
                    if e < 0:
                        P.append("overview: the closing table has no \\end{longtable}; not cut")
                    else:
                        facts["overview_rows_cut"] = len(re.findall(r"\\\\\[3pt\]", o[k:e]))
                        o = o[:k] + o[e + 1:]
            body = strip_comments(o)
            for pat, what in [(re.compile(r"\\code\{[^}]*\.lean\}"), "a Lean file name"), (re.compile(r"\\(?:href|url)\b"), "a link")]:
                if pat.search(body):
                    P.append(f"overview: the reading copy still has {what}")
            (H / "overview-reading.tex").write_text("% generated by reading_build.py from the book's overview.tex\n" + o, encoding="utf-8")
        # the chapters, in the book's order, with the reading notes
        ch = (B / "generated" / "chapters.tex").read_text(encoding="utf-8")
        order, chapter_of, current = [], {}, None
        out = ["% generated by reading_build.py from the book's generated/chapters.tex: the reading notes"]
        for line in ch.splitlines():
            m = re.match(r"\\handoutchapter\{([IVX]+)\}", line)
            if m:
                current = m.group(1)
            m = re.match(r"\\includenote\{([^}]*)\}\{(.*)\}\{note:([^}]*)\}$", line)
            if m:
                slug = m.group(3)
                order.append(slug)
                chapter_of[slug] = current
                line = "\\includenote{%s/%s.pdf}{%s}{note:%s}" % (os.path.relpath(self.out_notes, H), slug, m.group(2), slug)
            out.append(line)
        if self.light:                                      # the openers: no unit numbers, no state words, no proof lines
            rx = (LR.get("chapter_openers") or {}).get("find", r"\{(\d+ declarations?)(?:,.*?proof lines)?\}\s*$")
            to = (LR.get("chapter_openers") or {}).get("replace", r"{\1}")
            out = [re.sub(rx, to, ln) if ln.startswith("\\unitentry") else ln for ln in out]
        (H / "chapters-reading.tex").write_text("\n".join(out) + "\n", encoding="utf-8")
        missing = sorted(set(self.note_slugs()) - set(order))
        if missing:
            P.append(f"the book's chapters do not include {len(missing)} notes: {', '.join(missing)} "
                     "(build the book's generated files again: rb.py book --no-pdf)")
        if len(set(order)) != len(order):
            P.append("a note occurs twice in the book's chapters")
        absent = [s for s in order if not (self.out_notes / f"{s}.pdf").is_file()]
        if absent:
            P.append(f"{len(absent)} reading notes are not built: {', '.join(absent[:5])}")
        # the counts of this edition (every number computed here); the macros are \<prefix><Name>
        full = self.full_book_pdf()
        pages = sum(pdf_pages(self.out_notes / f"{s}.pdf") for s in order if (self.out_notes / f"{s}.pdf").is_file())
        big = lambda n: f"{n:,}".replace(",", "\\,")                                   # noqa: E731
        dropped = sum(len(r.get("dropped", [])) for r in notes.values())
        rows = 0
        for s in order:
            rows += len((jread(self.L.notes / s / "concordance.json", {}) or {}).get("declarations", {}))
        counts = {"ReadingNotes": len(order), "ReadingNotePages": big(pages),
                  "FullHandoutPages": big(pdf_pages(full)) if full else "?",
                  "LeanLinesRemoved": big(sum(r.get("lean_lines_removed", 0) for r in notes.values())),
                  "ConcordanceRows": big(rows), "RemarksLeftOut": big(dropped), "OverviewRowsCut": facts.get("overview_rows_cut", 0)}
        px = self.macro_prefix
        lines = ["% generated by reading_build.py: the counts of the reading edition",
                 "\\providecommand{\\%sNotePages}{0}" % px,
                 "\\let\\%sFullNotePages\\%sNotePages" % (px, px),
                 "\\renewcommand{\\%sNotePages}{%s}" % (px, big(pages))]
        lines += ["\\newcommand{\\%s%s}{%s}" % (px, k, v) for k, v in counts.items()]
        (H / "reading-counts.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
        shutil.copyfile(self.template(self.name), H / "reading-handout.tex")
        facts.update(order=order, chapter_of=chapter_of, problems=P, counts=counts)
        return H, facts

    def full_book_pdf(self) -> Path | None:
        """The book's own PDF (book.json of the book's folder names it; else the first <name>.pdf beside generated/)."""
        name = (jread(self.L.book / "book.json", {}) or {}).get("name")
        for f in ([self.L.book / f"{name}.pdf"] if name else []) + [self.L.book / "handout.pdf", self.L.book / "book.pdf"]:
            if f.is_file():
                return f
        return None

    def split_chapters(self, pdf: Path) -> list[dict]:
        """Cut the reading handout at the top level of its outline: front matter, one PDF per chapter, back matter."""
        from book_links import cut_chapters
        title = (jread(self.L.book / "book.json", {}) or {}).get("title") or (jread(self.L.ws / "readback.json", {}) or {}).get("name", "")
        out = cut_chapters(pdf, self.out_chapters, f"{title} ({self.edition})")
        for c in out:
            f = self.out_chapters.parent / c["file"]
            c["file"] = str(f.relative_to(self.L.reading))
            c["pages"] = pdf_pages(f)
            c["gates"] = pdf_gates(f)
        return out

    def build_handout(self, notes: dict) -> dict:
        H, facts = self.reading_handout_sources(notes)
        rep = {"problems": facts["problems"], "warnings": [], "counts": facts["counts"]}
        if self.light:
            rep["light_text"] = {k: v for k, v in facts.items() if k.endswith(("terminology", "light_text")) or k == "summary_process_section_removed"}
        t0 = time.time()
        rc, log = latexmk(H, "reading-handout.tex", self.input_dirs(H, self.L.book), reproducible=False)
        rep["seconds"] = round(time.time() - t0, 1)
        probs, warns = log_problems(log)
        if rc != 0:
            probs.insert(0, f"latexmk failed (exit {rc}); see {H.relative_to(self.L.ws)}/reading-handout.log")
        rep["problems"] += probs
        rep["warnings"] += warns
        pdf = H / "reading-handout.pdf"
        if rc != 0 or not pdf.is_file():
            return rep
        self.out_handout.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, self.out_handout)
        final = self.out_handout
        rep["pages"] = pdf_pages(final)
        full = self.full_book_pdf()
        rep["full_pages"] = pdf_pages(full) if full else None
        rep["gates"] = pdf_gates(final)
        if not rep["gates"]["pass"]:
            rep["problems"].append(f"the reading handout fails a gate: {rep['gates']}")
        if not have_pypdf():
            rep["warnings"].append("pypdf is not installed: the link check, the chapter PDFs and the light link checks were not run")
            return rep
        try:                                               # the internal links of the notes survive their inclusion
            from book_links import check_note_links
            rep["links"] = check_note_links(final, {s: self.out_notes / f"{s}.pdf" for s in facts["order"]})
            if self.light:
                from pypdf import PdfReader as _PR
                allowed = remote = 0
                for page in _PR(str(final)).pages:
                    for ref in page.get("/Annots") or []:
                        a = ref.get_object()
                        act = a.get("/A") or {}
                        if act.get("/S") == "/GoToR":
                            remote += 1                               # the link to the full book (a file link, not a URI)
                        elif act.get("/S") == "/URI" and str(act.get("/URI")).endswith(".pdf") and not str(act.get("/URI")).startswith("http"):
                            allowed += 1
                rep["links"]["links_to_the_full_handout"] = allowed + remote
                rep["links"]["external_links"] -= allowed
            if rep["links"].get("external_links"):
                rep["problems"].append(f"{rep['links']['external_links']} external links in the reading handout")
        except Exception as exc:                           # noqa: BLE001  (a report, not a stop)
            rep["problems"].append(f"the link check of the included notes failed: {exc}")
        if self.light:
            rep["light_links"] = {"handout": light_pdf_links(final)}
        try:
            rep["chapters"] = self.split_chapters(final)
            if self.light:
                for c in rep["chapters"]:
                    rep["light_links"][c["file"]] = light_pdf_links(self.L.reading / c["file"])
                tot = sum(v["links"] for k, v in rep["light_links"].items() if k != "handout")
                if tot != rep["light_links"]["handout"]["links"] or any(v["unresolved"] for v in rep["light_links"].values()):
                    rep["problems"].append("light edition: links to conventions in the chapter PDFs do not add up to those of the "
                                           f"handout ({tot} against {rep['light_links']['handout']['links']}), or are unresolved")
            for c in rep["chapters"]:
                if not c["gates"]["pass"]:
                    rep["problems"].append(f"{c['file']} fails a gate: {c['gates']}")
            if sum(c["pages"] for c in rep["chapters"]) != rep["pages"]:
                rep["problems"].append("the chapter PDFs do not add up to the reading handout")
        except Exception as exc:                           # noqa: BLE001
            rep["problems"].append(f"the chapters could not be cut: {exc}")
        return rep

    # -------------------------------------------------------------------------------------- maintenance
    def save_rules(self) -> None:
        self.L.rules.write_text(json.dumps(self.rules, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def record_hashes(self, only: tuple[str, str] | None = None) -> int:
        n = 0
        for slug, R in self.rules.get("notes", {}).items():
            tex = (self.L.notes / slug / f"{slug}.tex").read_text(encoding="utf-8")
            a, b = self.formal_section(tex)
            sec = tex[a:b]
            blocks = segment(sec)
            for d in R.get("drop", []):
                if only and (slug, d["block"]) != only:
                    continue
                if d.get("sha256") and not only:
                    continue
                hits = find_remark(sec, blocks, d["block"])
                if len(hits) != 1:
                    print(f"  {slug}: \"{d['block']}\" matches {len(hits)} remarks; no hash recorded")
                    continue
                x = hits[0][1]
                d["sha256"] = sha(sec[x["start"]:x["end"]])
                n += 1
                print(f"  {slug}: \"{d['block']}\" {d['sha256'][:12]}")
        self.save_rules()
        print(f"reading: {n} hashes recorded in {self.L.rules.relative_to(self.L.ws)}")
        return 0

    def normal_check(self, slugs: list[str]) -> dict:
        """Rebuild notes normally (rb.py note SLUG) and compare: problems.json, and the PDF before and after."""
        rb = self.L.ws / "tools" / "rb.py"
        rb = rb if rb.is_file() else HERE / "rb.py"
        out = {}
        for slug in slugs:
            pdf = self.L.notes / slug / f"{slug}.pdf"
            before = hashlib.sha256(pdf.read_bytes()).hexdigest() if pdf.is_file() else None
            r = subprocess.run([sys.executable, str(rb), "note", slug], cwd=self.L.ws, capture_output=True, text=True)
            pj = jread(self.L.notes / slug / "problems.json", {})
            after = hashlib.sha256(pdf.read_bytes()).hexdigest() if pdf.is_file() else None
            out[slug] = {"exit": r.returncode, "built": pj.get("built"), "problems": pj.get("problems"),
                         "pdf_unchanged": before == after, "pdf_sha256": after,
                         "output": (r.stdout.strip().splitlines() or [""])[0][:200]}
            print(f"  normal build of {slug}: exit {r.returncode}, {len(pj.get('problems') or [])} problems, "
                  f"PDF {'identical to' if before == after else 'differs from'} the one before")
        return out

    def snapshot(self) -> dict[str, str]:
        """SHA-256 of every file of the notes (not their build folders) and of the book's folder (not the editions'
        own folder), for check (c)."""
        out = {}
        skip = {"build", "__pycache__", ".git"}
        for root in (self.L.notes, self.L.book):
            for dp, dns, fns in os.walk(root):
                dns[:] = [d for d in dns if d not in skip and Path(dp, d).resolve() != self.L.reading.resolve()]
                for fn in fns:
                    f = Path(dp) / fn
                    try:
                        out[str(f.relative_to(self.L.ws))] = hashlib.sha256(f.read_bytes()).hexdigest()
                    except OSError:
                        pass
        return out


# ------------------------------------------------------------------------------------------------ main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rb.py reading", description=__doc__.split("\n\n")[0])
    ap.add_argument("workspace", nargs="?", help="the workspace (default: the one around the current folder)")
    ap.add_argument("--book", default="book", metavar="DIR", help="the book's folder, with generated/ (default: book)")
    ap.add_argument("--reading", metavar="DIR", help="the policy and output folder (default: <book>/reading)")
    ap.add_argument("--table", metavar="FILE", help="the letter table (default: book/notation/phase3/letter-table.json)")
    ap.add_argument("--notes", nargs="+", metavar="SLUG", help="build only these reading notes (no handout)")
    ap.add_argument("--handout-only", action="store_true", help="the handout and the chapters from the built notes")
    ap.add_argument("--source-only", action="store_true", help="write and lint the reading sources, no LaTeX")
    ap.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 2), help="notes compiled at once")
    ap.add_argument("--record-hashes", action="store_true", help="fill in the SHA-256 of rules without one")
    ap.add_argument("--rehash", nargs=2, metavar=("SLUG", "TITLE"), help="record the SHA-256 of one remark again, after re-reading it")
    ap.add_argument("--normal-check", nargs="+", metavar="SLUG", help="rebuild these notes normally and compare")
    ap.add_argument("--light", action="store_true", help="the light edition: short forms of the notation, each introduced "
                    "by a numbered convention (outputs in <reading>/light/, build in <reading>/build/light/)")
    args = ap.parse_args(argv)
    ws = Path(args.workspace) if args.workspace else None
    if ws is None:
        sys.path.insert(0, str(HERE))
        import rb
        ws = rb.find_ws()
    L = Layout(ws, args.book, args.reading, args.table)
    ed = Edition(L, args.light)
    if args.record_hashes:
        return ed.record_hashes()
    if args.rehash:
        return ed.record_hashes(tuple(args.rehash))
    free = shutil.disk_usage(L.ws).free / 2**30
    if free < MIN_FREE_GIB and not args.source_only:
        sys.exit(f"reading: {free:.1f} GiB free on the volume, less than {MIN_FREE_GIB}; nothing built "
                 "(READING_MIN_FREE_GIB lowers the margin)")
    report_file = ed.report_file
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report = jread(report_file, {}) or {}
    report.update({"schema": "readback/reading-edition/1", "built": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()),
                   "free_gib_at_start": round(free, 1)})
    if args.normal_check:
        report["normal_check"] = ed.normal_check(args.normal_check)
        report_file.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        bad = [s for s, v in report["normal_check"].items() if v["exit"] != 0 or v["problems"]]
        return 1 if bad else 0
    slugs = args.notes or ed.note_slugs()
    before = None
    if ed.light:
        ed.light_data()                                # read the letter table once, before the threads start
        before = ed.snapshot()
    notes = report.get("notes", {})
    if not args.handout_only:
        print(f"reading: {len(slugs)} notes, {args.jobs} at a time" + (" (sources only)" if args.source_only else "")
              + (" [light edition]" if ed.light else ""))
        with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futs = {pool.submit(ed.build_note, s, not args.source_only): s for s in slugs}
            for f in cf.as_completed(futs):
                s = futs[f]
                try:
                    notes[s] = f.result()
                except Exception as exc:               # noqa: BLE001
                    notes[s] = {"problems": [f"the build stopped: {exc!r}"], "warnings": []}
                r = notes[s]
                print(f"  {s}: " + (f"{r.get('pages')} pages (full {r.get('full_pages')}), " if r.get("pages") else "")
                      + f"{len(r.get('dropped', []))} remarks left out, {r.get('edits', 0)} edits, "
                      f"{len(r.get('problems', []))} problems" + (f", {'; '.join(r['warnings'])}" if r.get("warnings") else ""))
                for p in r.get("problems", []):
                    print("    PROBLEM:", p)
    report["notes"] = dict(sorted(notes.items()))
    if not args.notes and not args.source_only:
        print("reading: the reading handout")
        report["handout"] = ed.build_handout(report["notes"])
        h = report["handout"]
        print(f"  {ed.out_handout.name}: {h.get('pages')} pages (the full book: {h.get('full_pages')}); "
              f"{len(h['problems'])} problems" + (f"; {'; '.join(h['warnings'])}" if h.get("warnings") else ""))
        for c in h.get("chapters", []):
            print(f"  {c['file']}: {c['pages']} pages ({c['part']})")
        for p in h["problems"]:
            print("    PROBLEM:", p)
    built = [s for s, r in report["notes"].items() if r.get("built")]
    total = lambda k: sum(r.get(k) or 0 for r in report["notes"].values())          # noqa: E731
    report["totals"] = {"notes": len(report["notes"]), "reading_note_pages": total("pages"),
                        "full_note_pages": total("full_pages"), "lean_lines_removed": total("lean_lines_removed"),
                        "lean_lines_with_a_remark": total("lean_lines_with_a_remark"),
                        "remarks_left_out": sum(len(r.get("dropped", [])) for r in report["notes"].values()),
                        "edits": total("edits")}
    report["gates"] = {
        "notes_built": f"{len(built)} of {len(ed.note_slugs())}",
        "no_lean_line": all(r.get("gates", {}).get("lean_lines", 1) == 0 for r in report["notes"].values())
        and report.get("handout", {}).get("gates", {}).get("lean_lines", 0) == 0,
        "no_github_link": all(r.get("gates", {}).get("github_urls", 1) == 0 for r in report["notes"].values())
        and report.get("handout", {}).get("gates", {}).get("github_urls", 0) == 0,
        "chapters_pass": all(c["gates"]["pass"] for c in report.get("handout", {}).get("chapters", []))}
    if ed.light:
        import reading_light_report as light_report
        diff = snapshot_diff(before, ed.snapshot())
        report["unchanged_check"] = diff
        rel = lambda p: p.relative_to(L.ws)                                          # noqa: E731
        c_text = (f"`rb.py reading --light` works on copies in `{rel(ed.build)}/` and writes only under `{rel(L.reading)}/`. "
                  f"SHA-256 of the {diff['files']} files of `notes/` (without `build/`) and `{rel(L.book)}/` ({diff['pdfs']} PDFs, "
                  f"including the book's PDF and every note's PDF) before and after this build: "
                  f"{len(diff['changed'])} changed, {len(diff['added'])} added, {len(diff['removed'])} removed during the build"
                  + (" (these are edits of other agents working on the notes at the same time, not of this build: "
                     + ", ".join(diff["changed"][:6] + diff["added"][:3] + diff["removed"][:3]) + ")"
                     if diff["changed"] or diff["added"] or diff["removed"] else "") + ".")
        report["light_summary"] = light_report.write_report(report, light.load_table(L), ed.out, {"c_text": c_text}, ed.policy)
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    problems = sum(len(r.get("problems", [])) for r in report["notes"].values()) + len(report.get("handout", {}).get("problems", []))
    print(f"reading: {report['gates']}; {problems} problems; {report_file.relative_to(L.ws)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
