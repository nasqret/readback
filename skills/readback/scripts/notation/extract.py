#!/usr/bin/env python3
"""Extract the notation graph of the book: dag.json and uses.json (default book/notation/ of the workspace).

    rb.py notation extract [--export DIR] [--out DIR]

Reads, and never writes: the notes (notes/<slug>/<slug>.tex with the macro files it inputs, spec.json,
concordance.json, reader.json, build/<slug>.aux), the reading order (book_outline.outline: the chapters and the order
of the notes), the overview when there is one (book/handout/overview.tex), the letter table (book/notation/letters.json,
else the letters that MEMORY.md fixes, parsed by rules), the book's page numbers (book/handout/handout.aux and
handout.toc, when built), and Lean's own data when an export directory is given (signatures.json.gz: binders and
printed signatures; export-deps.json.gz: the constants that the type and the value of each constant use). Without an
export there are no Lean full forms: every Lean-backed definition has no explicit arguments and invariant I5 cannot
compare slots (the report says so). The data model is in references/notation.md. Every count is computed
here. Standard library only.
"""
from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import json
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from book_outline import outline  # noqa: E402
from . import config as _config  # noqa: E402
from .letters import load_letters  # noqa: E402
from .texscan import GREEK as GREEK_NAMES  # noqa: E402
from .texscan import (base_letter, canon, detex, environments, group_end, invoked, is_layout, letter_like,  # noqa: E402
                      line_index, line_of, macro_defs, math_spans, read_groups, skip_ws, split_top, strip_comments,
                      uni_to_tex)

CFG: "_config.Config | None" = None          # set by run(); the paths and options of the workspace
DEFS = ("def", "abbrev", "structure", "class", "inductive", "opaque")
BLOCK_ENVS = ("definition", "setting", "conventions", "lemma", "proposition", "corollary", "remark", "example",
              "theorem", "proof")
STATEMENT_ENVS = ("definition", "setting", "conventions", "lemma", "proposition", "corollary", "remark", "example",
                  "theorem", "statement")


def jload(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def slugify(s: str) -> str:
    """ASCII for an anchor: NFKD, letters and digits kept, the rest a hyphen."""
    t = unicodedata.normalize("NFKD", s)
    out = []
    for ch in t:
        if ch.isascii() and ch.isalnum():
            out.append(ch)
        elif unicodedata.category(ch).startswith("L"):
            try:
                nm = unicodedata.name(ch).split()
                out.append(nm[-1].lower()[:6])
            except ValueError:
                out.append("-")
        else:
            out.append("-")
    return re.sub(r"-+", "-", "".join(out)).strip("-") or "x"


def anchor(prefix: str, key: str) -> str:
    """A stable anchor id: readable part plus a short digest of the exact key."""
    return f"{prefix}-{slugify(key)[:48]}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:6]}"


# =============================================================================================== reading order

def handout_pages(ws: Path) -> tuple[dict, dict]:
    """note slug -> first page in the book; overview section number -> page (from the book's .aux and .toc, when built)."""
    hd = CFG.handout_dir
    aux = hd / (CFG.book_name + ".aux")
    starts = {}
    if aux.exists():
        for m in re.finditer(r"\\newlabel\{note:([^}]+)\}\{\{[^}]*\}\{(\d+)\}", aux.read_text(encoding="utf-8", errors="replace")):
            starts[m.group(1)] = int(m.group(2))
    ov = {}
    toc = hd / (CFG.book_name + ".toc")
    if toc.exists():
        t = toc.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"\\contentsline \{section\}\{Overview of the argument\}\{(\d+)\}", t)
        if m:
            ov["start"] = int(m.group(1))
        for m in re.finditer(r"\\contentsline \{subsection\}\{(\d+)\. ([^}]*)\}\{(\d+)\}\{(section\*\.\d+)\}", t):
            ov[m.group(1)] = {"title": m.group(2), "page": int(m.group(3)), "dest": m.group(4)}
    return starts, ov


def reading_order(ws: Path) -> tuple[list[dict], list[dict]]:
    """The documents in reading order, from book_outline.outline(ws): the overview (position 0, chapter "0"), then the
    notes chapter by chapter, unit by unit."""
    out = outline(ws)
    specs = {p.parent.name: jload(p) for p in sorted((ws / "notes").glob("*/spec.json"))}
    starts, ov = handout_pages(ws)
    ovp = CFG.overview
    rel = lambda p: str(p.relative_to(ws)) if p is not None and ws in p.parents else (str(p) if p else None)
    docs = [{"pos": 0, "doc": "overview", "kind": "overview", "chapter": "0", "unit": None, "number": 0,
             "title": "Overview of the argument", "tex": rel(ovp), "pdf": rel(CFG.handout_dir / (CFG.book_name + ".pdf")),
             "handout_start": ov.get("start"), "pages": None}]
    chap, seen = [], set()
    for ch in out["chapters"]:
        c = {"id": ch["numeral"], "title": ch["title"], "units": list(ch["units"]), "docs": []}
        for slug in ch["notes"]:
            r = jload(ws / "notes" / slug / "reader.json") or {}
            docs.append({"pos": len(docs), "doc": slug, "kind": "note", "chapter": ch["numeral"],
                         "unit": str(specs.get(slug, {}).get("unit")),
                         "number": specs.get(slug, {}).get("number"), "title": specs.get(slug, {}).get("title"),
                         "tex": f"notes/{slug}/{slug}.tex", "pdf": f"notes/{slug}/{r.get('pdf', slug + '.pdf')}",
                         "pdf_sha256": r.get("pdf_sha256"), "pages": r.get("pages"),
                         "handout_start": starts.get(slug)})
            c["docs"].append(slug)
            seen.add(slug)
        chap.append(c)
    for slug in sorted(set(specs) - seen):                       # a note outside every chapter: kept, and reported
        docs.append({"pos": len(docs), "doc": slug, "kind": "note", "chapter": None, "unit": str(specs[slug].get("unit")),
                     "number": specs[slug].get("number"), "title": specs[slug].get("title"),
                     "tex": f"notes/{slug}/{slug}.tex", "pdf": f"notes/{slug}/{slug}.pdf", "pages": None,
                     "handout_start": starts.get(slug)})
    return docs, chap


# =============================================================================================== Lean's own data

OPEN = {"(": ")", "{": "}", "⦃": "⦄", "[": "]", "⟨": "⟩"}
CLOSE = set(OPEN.values())
OPENER_KIND = {"(": "explicit", "{": "implicit", "⦃": "strict", "[": "instance"}


def split_signature(sig: str) -> tuple[list, str | None]:
    """The binder groups before the top-level colon of Lean's printed signature, and the result type.
    groups: [(kind, [names], type)]; an anonymous instance binder has the name None."""
    s = sig.strip()
    m = re.match(r"[^\s{]*\.\{[^}]*\}|\S+", s)
    i = m.end() if m else 0
    groups, n = [], len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n:
            break
        ch = s[i]
        if ch in "({⦃[":
            depth, j = 0, i
            while j < n:
                c = s[j]
                if c in OPEN:
                    depth += 1
                elif c in CLOSE:
                    depth -= 1
                if depth == 0:
                    break
                j += 1
            inner = s[i + 1:j]
            d, cut = 0, -1
            for k, c in enumerate(inner):
                if c in OPEN:
                    d += 1
                elif c in CLOSE:
                    d -= 1
                elif c == ":" and d == 0 and 0 < k < len(inner) - 1 and inner[k - 1] == " " and inner[k + 1] == " ":
                    cut = k
                    break
            if cut >= 0:
                names, typ = inner[:cut].split(), inner[cut + 1:].strip()
            else:
                names, typ = [None], inner.strip()
            groups.append((OPENER_KIND[ch], names, " ".join(typ.split())))
            i = j + 1
        elif ch == ":":
            return groups, " ".join(s[i + 1:].split())
        else:
            return groups, None
    return groups, None


class Lean:
    """Lean's signatures (export/signatures.json.gz) and dependencies (export/export-deps.json.gz)."""

    def __init__(self, export: "Path | None"):
        self.path = export / "signatures.json.gz" if export else None
        self.present = bool(self.path and self.path.exists())
        S = json.load(gzip.open(self.path)) if self.present else {"project": []}
        self.version = S.get("lean_version")
        self.by_name, self.by_pos = {}, defaultdict(list)
        for x in S["project"]:
            groups, result = split_signature(x["signature"])
            npre = sum(len(g[1]) for g in groups)
            types = [g[2] for g in groups for _ in g[1]]
            bs = []
            for i, b in enumerate(x["binders"]):
                bs.append({"name": b["name"], "kind": b["kind"], "pre": i < npre,
                           "type": types[i] if i < npre and i < len(types) else None})
            x["_binders"], x["_result"] = bs, result
            self.by_name[x["name"]] = x
            p = x.get("pos")
            if p:
                self.by_pos[(x["module"], p["name_line"], p["name_col"] + 1)].append(x)
        self.deps = {}
        dp = export / "export-deps.json.gz" if export else None
        if dp is not None and dp.exists():
            for nd in json.load(gzip.open(dp))["nodes"]:
                if not nd.get("internal"):
                    self.deps[nd["name"]] = (nd.get("type_uses") or [], nd.get("value_uses") or [])
        self.deps_path = dp

    def find(self, name: str, ident: str | None) -> dict | None:
        """The constant of a concordance entry: by position (module:line:col) and name, else by name."""
        if ident:
            mod, line, col = ident.rsplit(":", 2)
            cands = self.by_pos.get((mod, int(line), int(col)), [])
            exact = [x for x in cands if x["name"] == name]
            if exact:
                return exact[0]
            aux = re.compile(r"\.(mk|rec|recOn|casesOn|noConfusion|noConfusionType|brecOn|below|ibelow|ind|eq_\d+|"
                             r"eq_def|injEq|inj|sizeOf_spec|ext|ext_iff)$")
            plain = [x for x in cands if not aux.search(x["name"])]
            if len(plain) == 1:
                return plain[0]
        return self.by_name.get(name)

    @staticmethod
    def explicit(x: dict) -> tuple[list, list]:
        """(explicit binders before the colon, explicit binders after it) of a constant."""
        pre = [b for b in x["_binders"] if b["kind"] == "explicit" and b["pre"]]
        post = [b for b in x["_binders"] if b["kind"] == "explicit" and not b["pre"]]
        return pre, post


def lean_kind(x: dict) -> str:
    """Words for what a Lean constant is, from its kind and result type."""
    res = (x.get("_result") or "").strip()
    if x["kind"] == "inductive":
        return "predicate" if res.endswith("Prop") else "structure or type"
    if res == "Prop" or res.endswith("→ Prop"):
        return "predicate"
    if res.startswith("Type") or res.endswith("→ Type") or res == "Type":
        return "type"
    pre, _ = Lean.explicit(x)
    return "function" if pre else "constant"


def compare_slots(slots: list, pre: list, post: list) -> dict:
    """How a notation's slots compare with Lean's explicit arguments (Lean is the authority)."""
    want = [b["name"] for b in pre]
    have = [str(s) for s in slots]
    missing = [w for w in want if w not in have]
    extra = [h for h in have if h not in want]
    if sorted(have) == sorted(want):
        state = "agree"
    elif len(have) < len(want) or (missing and len(have) <= len(want)):
        state = "fewer"
    elif len(have) > len(want) and len(have) - len(want) <= len(post) and not missing:
        state = "more-curried"
    elif len(have) > len(want) and not missing:
        state = "more-phantom"
    else:
        state = "renamed"
    return {"state": state, "lean_explicit": want, "lean_after_colon": [b["name"] for b in post],
            "missing": missing, "extra": extra}


# =============================================================================================== one note

TEMPLATE_NAMES = None


def template_names(ws: Path) -> set:
    global TEMPLATE_NAMES
    if TEMPLATE_NAMES is None:
        t = ws / "tools" / "note" / "template.tex"
        if not t.exists():
            t = Path(__file__).resolve().parents[2] / "assets" / "note" / "template.tex"
        TEMPLATE_NAMES = {d["name"] for d in macro_defs(strip_comments(t.read_text(encoding="utf-8")))} if t.exists() else set()
    return TEMPLATE_NAMES


def read_aux(p: Path) -> dict:
    """label -> {number, page, title, dest} from a LaTeX .aux file (hyperref's five-field \\newlabel)."""
    out = {}
    if not p.exists():
        return out
    text = p.read_text(encoding="utf-8", errors="replace")
    for m in re.finditer(r"\\newlabel\{([^}]+)\}\{", text):
        k = m.end() - 1
        e = group_end(text, k)
        if e < 0:
            continue
        inner = text[k + 1:e]
        fields, j = [], 0
        while j < len(inner) and len(fields) < 5:
            j = skip_ws(inner, j)
            if j < len(inner) and inner[j] == "{":
                f = group_end(inner, j)
                fields.append(inner[j + 1:f])
                j = f + 1
            else:
                break
        if len(fields) >= 2:
            page = int(fields[1]) if fields[1].isdigit() else None
            out[m.group(1)] = {"number": fields[0], "page": page, "title": fields[2] if len(fields) > 2 else "",
                               "dest": fields[3] if len(fields) > 3 else ""}
    return out


class Doc:
    """One note: its text, macros, sections, blocks, labels and pages."""

    def __init__(self, ws: Path, meta: dict):
        self.meta = meta
        self.slug = meta["doc"]
        self.pos = meta["pos"]
        self.dir = ws / "notes" / self.slug
        self.raw = (self.dir / f"{self.slug}.tex").read_text(encoding="utf-8")
        self.text = strip_comments(self.raw)
        self.starts = line_index(self.text)
        bd = self.text.find(r"\begin{document}")
        self.begin = bd + len(r"\begin{document}") if bd >= 0 else 0
        ed = self.text.rfind(r"\end{document}")
        self.end = ed if ed >= 0 else len(self.text)
        self.spec = jload(self.dir / "spec.json") or {}
        self.conc = (jload(self.dir / "concordance.json") or {}).get("declarations", {})
        self.reader = jload(self.dir / "reader.json") or {}
        self.aux = read_aux(self.dir / "build" / f"{self.slug}.aux")
        self._macros(ws)
        self._structure()

    # ---------------------------------------------------------------- macros
    def _macros(self, ws: Path):
        """The macro table as LaTeX would build it: the preamble in order, with \\input files spliced in."""
        self.macros, self.macro_order = {}, []
        spec_nt = {}
        for e in self.spec.get("declarations") or []:
            nt = e.get("notation")
            if isinstance(nt, dict) and nt.get("macro"):
                spec_nt[nt["macro"]] = e["key"]
                for alt in (nt.get("also") or {}):
                    spec_nt[alt] = e["key"]
        self.spec_macro_key = spec_nt
        tmpl = template_names(ws)

        def take(defs, origin):
            for d in defs:
                if d["name"] in ("csname", "expandafter"):
                    continue
                n = d["name"]
                if d["cmd"] in ("providecommand",) and n in self.macros:
                    continue
                if d["cmd"] == "newcommand" and n in self.macros:
                    continue                                      # LaTeX would stop; the first stands
                d = dict(d, origin=origin)
                if n in spec_nt and origin == "data.tex":
                    d["class"] = "notation"
                elif origin == "data.tex":
                    d["class"] = "data"
                elif n in tmpl:
                    d["class"] = "math" if re.search(r"\\math|\\operatorname", d["body"]) and not is_layout(d["body"]) else "layout"
                elif is_layout(d["body"]):
                    d["class"] = "layout"
                elif not re.search(r"[\\^_A-Za-z{}()]|#", d["body"]) or n.startswith(("Unit", "Conc", "Pin", "Artifact")):
                    d["class"] = "data"
                else:
                    d["class"] = "math"
                self.macros[n] = d
                self.macro_order.append(n)

        def walk(text: str, raw: str, origin: str, base: Path, depth=0):
            pos = 0
            for m in re.finditer(r"\\input\{([^}]+)\}", text):
                seg = text[pos:m.start()]
                take(macro_defs(seg, raw=None, origin=origin), origin)
                f = base / m.group(1)
                if not f.suffix:
                    f = f.with_suffix(".tex")
                if f.exists() and depth < 3:
                    r2 = f.read_text(encoding="utf-8")
                    walk(strip_comments(r2), r2, f.name, base, depth + 1)
                pos = m.end()
            take(macro_defs(text[pos:], raw=None, origin=origin), origin)

        pre = self.text[:self.begin]
        walk(pre, self.raw, f"{self.slug}.tex", self.dir)
        take(macro_defs(self.text[self.begin:self.end], origin=f"{self.slug}.tex (body)"), f"{self.slug}.tex (body)")
        # the comment on the definition line, from the raw sources (hints of Lean names)
        for src in [self.dir / f"{self.slug}.tex"] + sorted(self.dir.glob("*.tex")):
            if not src.exists() or src.name in ("data.tex",):
                continue
            for ln in src.read_text(encoding="utf-8").split("\n"):
                m = re.match(r"\s*\\(?:newcommand|providecommand|renewcommand)\*?\{\\([A-Za-z]+)\}", ln)
                if m and m.group(1) in self.macros and not self.macros[m.group(1)].get("comment"):
                    from .texscan import comment_of
                    self.macros[m.group(1)]["comment"] = comment_of(ln)
        self.zero_ary = {n: d["body"] for n, d in self.macros.items()
                         if d["nargs"] == 0 and d["class"] == "math"}

    def line(self, off: int) -> int:
        return line_of(self.starts, off)

    # ---------------------------------------------------------------- structure
    def _structure(self):
        t = self.text
        self.sections = []
        for m in re.finditer(r"\\sect\s*\{", t):
            if m.start() < self.begin:
                continue
            spans, j = read_groups(t, m.end() - 1, 2)
            if len(spans) == 2:
                title, label = t[spans[0][0]:spans[0][1]], t[spans[1][0]:spans[1][1]]
                a = self.aux.get(label, {})
                self.sections.append({"label": label, "title": detex(title), "number": a.get("number"),
                                      "page": a.get("page"), "dest": a.get("dest"), "start": m.start(), "kind": "sect"})
        for m in re.finditer(r"\\head\s*\{", t):
            if m.start() < self.begin:
                continue
            spans, j = read_groups(t, m.end() - 1, 1)
            if spans:
                title = detex(t[spans[0][0]:spans[0][1]])
                self.sections.append({"label": "head:" + slugify(title)[:40], "title": title, "number": None,
                                      "page": None, "dest": None, "start": m.start(), "kind": "head"})
        self.sections.sort(key=lambda s: s["start"])
        self.first_sect = next((s["start"] for s in self.sections if s["kind"] == "sect"), self.end)
        self.notation_start = next((s["start"] for s in self.sections if s["kind"] == "head" and s["title"].startswith("Notation")), self.end)
        self.back_start = min([s["start"] for s in self.sections if s["kind"] == "head"] + [self.end])
        # blocks: theorem-like environments and the tinted statement boxes
        self.blocks = []
        for b in environments(t, BLOCK_ENVS):
            if b["start"] < self.begin:
                continue
            inner = t[b["body_start"]:b["body_end"]]
            labels = re.findall(r"\\label\{([^}]+)\}", inner)
            b.update({"labels": labels, "label": labels[0] if labels else None,
                      "title": detex(b["opt"]) if b.get("opt") else ""})
            self.blocks.append(b)
        for m in re.finditer(r"\\statement\s*\{", t):
            if m.start() < self.begin:
                continue
            spans, j = read_groups(t, m.end() - 1, 2)
            if len(spans) < 2:
                continue
            a, e = spans[1]
            inner = t[a:e]
            labels = re.findall(r"\\label\{([^}]+)\}", inner)
            tm = re.search(r"\\textbf\{((?:[^{}]|\{[^{}]*\})*)\}", inner)
            title = detex(tm.group(1)) if tm else ""
            word = (title.split() or [""])[0].lower().rstrip(".")
            env = {"theorem": "theorem", "input": "input", "definition": "definition", "lemma": "lemma",
                   "proposition": "proposition", "corollary": "corollary", "setting": "setting"}.get(word, "statement")
            self.blocks.append({"env": env, "start": m.start(), "body_start": a, "body_end": e, "end": j,
                                "opt": None, "labels": labels, "label": labels[0] if labels else None,
                                "title": title, "box": True})
        self.blocks.sort(key=lambda b: (b["start"], -b["end"]))
        for i, b in enumerate(self.blocks):
            b["idx"] = i
            a = self.aux.get(b["label"] or "", {})
            b["number"], b["page"], b["dest"] = a.get("number"), a.get("page"), a.get("dest")
            if not b["title"] and a.get("title"):
                b["title"] = detex(a["title"])
            b["section"] = self.section_at(b["start"])
        # a proof belongs to the statement before it
        last = None
        for b in self.blocks:
            if b["env"] == "proof":
                b["proof_of"] = last["idx"] if last is not None else None
            elif b["env"] != "conventions":
                last = b
        self.label_block = {}
        for b in self.blocks:
            for lab in b["labels"]:
                self.label_block.setdefault(lab, b["idx"])
        # labels anywhere (equations, items), for forward references
        self.label_pos = {m.group(1): m.start() for m in re.finditer(r"\\label\{([^}]+)\}", t)}
        self.settings = [b for b in self.blocks if b["env"] == "setting"]

    def section_at(self, off: int) -> int | None:
        idx = None
        for i, s in enumerate(self.sections):
            if s["start"] <= off:
                idx = i
            else:
                break
        return idx

    def block_at(self, off: int, prefer_statement=True) -> int | None:
        """The innermost block containing an offset (a proof counts as its own block)."""
        best = None
        for b in self.blocks:
            if b["start"] <= off < b["end"]:
                if best is None or b["start"] >= self.blocks[best]["start"]:
                    best = b["idx"]
            elif b["start"] > off:
                break
        return best

    def region(self, off: int) -> str:
        if off < self.begin:
            return "preamble"
        if off >= self.notation_start and off < self.end:
            nxt = min([s["start"] for s in self.sections if s["kind"] == "head" and s["start"] > self.notation_start] + [self.end])
            return "notation" if off < nxt else "back"
        if off >= self.back_start:
            return "back"
        if off < self.first_sect:
            return "front"
        return "body"

    def page_of_label(self, label: str | None) -> int | None:
        return (self.aux.get(label or "") or {}).get("page")


# ---------------------------------------------------------------- uses, places, the notation list (methods of Doc)

def _scan_uses(self):
    """Every invocation of a math or notation macro in the body, with the arguments as written."""
    out = []
    t = self.text
    for m in re.finditer(r"\\([A-Za-z]+)(?![A-Za-z])", t[self.begin:self.end]):
        n = m.group(1)
        d = self.macros.get(n)
        if not d or d["class"] not in ("notation", "math"):
            continue
        off = self.begin + m.start()
        spans, j = read_groups(t, self.begin + m.end(), d["nargs"])
        out.append({"macro": n, "off": off, "nargs": len(spans), "want": d["nargs"],
                    "args": [t[a:b] for a, b in spans]})
    self.uses = out
    self.math = math_spans(t[self.begin:self.end])
    self.math = [(a + self.begin, b + self.begin) for a, b in self.math]
    return out


def _places(self):
    """key -> label of the statement where a declaration of the spec is treated (\\cs{key}{place})."""
    lettered = {w: lab for w, lab in self.spec.get("lettered") or []}
    out = {}
    for m in re.finditer(r"\\cs\{(\w+)\}\{((?:[^{}]|\{[^{}]*\})*)\}", self.raw):
        k, raw = m.group(1), m.group(2)
        refs = re.findall(r"\\ref\{([^}]+)\}", raw)
        flat = " ".join(raw.replace("~", " ").split())
        lab = next((lab for w, lab in lettered.items() if flat.startswith(w)), refs[0] if refs else None)
        out[k] = {"place": flat, "label": lab}
    return out


def _notation_entries(self):
    """The entries \\nt{symbols}{meaning} of the notation list, split into items with their meanings."""
    t = self.text
    stop = min([s["start"] for s in self.sections if s["kind"] == "head" and s["start"] > self.notation_start] + [self.end])
    out = []
    for m in re.finditer(r"\\nt\s*\{", t[self.notation_start:stop]):
        off = self.notation_start + m.start()
        spans, j = read_groups(t, self.notation_start + m.end() - 1, 2)
        if len(spans) < 2:
            continue
        A, B = t[spans[0][0]:spans[0][1]], t[spans[1][0]:spans[1][1]]
        out.append({"off": off, "line": self.line(off), "sym": A, "meaning": B, "items": parse_entry(A, B)})
    self.entries = out
    return out


Doc.scan_uses = _scan_uses
Doc.places = _places
Doc.notation_entries = _notation_entries

ALSO_RX = re.compile(r"(?:\$(?P<sym>[^$]+)\$|\\m\{(?P<sym2>(?:[^{}]|\{[^{}]*\})*)\})\s+(?:is\s+)?also\s+(?P<what>[^;]*?)(?=;|$|,\s*\$|,\s*\\m\{)")
INALSO_RX = re.compile(r"(?:^|,\s*)(?P<scope>(?:in|In)\s+[^;$]*?)\s+also\s+(?P<what>[^;]*)$")
PAREN_ALSO_RX = re.compile(r"\(also\s+(?P<what>(?:[^()]|\([^()]*\))*)\)")
ABBR_RX = re.compile(r"(?:(?P<scope>(?:in|In)\s+[^,;]*?),?\s+)?(?:it|they|which)\s+(?:abbreviates?|stands?\s+for|denotes?|is\s+short\s+for)\s+"
                     r"(?:\$(?P<full>[^$]+)\$|\\m\{(?P<full2>(?:[^{}]|\{[^{}]*\})*)\})")
SCOPE_RX = re.compile(r"\b(?:in|In|of)\s+((?:the\s+proofs?\s+of\s+)?(?:Lemma|Proposition|Theorem|Definition|Section|Part|Input|Setting|Remark|Corollary|Appendix|Step|Example|Claim|§|\(J?\d|\([A-Z]\d)[^,;]*)")


def detex_r(s: str) -> str:
    """detex, keeping the labels of references (\\ref{l:x} -> l:x)."""
    return detex(re.sub(r"\\(?:ref|eqref)\{([^}]*)\}", r"\1", s))


def balanced(s: str) -> str:
    """Cut a phrase at its first unbalanced closing parenthesis."""
    d = 0
    for i, c in enumerate(s):
        if c == "(":
            d += 1
        elif c == ")":
            d -= 1
            if d < 0:
                return s[:i].strip()
    return s.strip()


def comma_parts(p: str) -> list[str]:
    """A meaning split at commas outside math, braces and parentheses."""
    out, depth, cur, i, inmath = [], 0, [], 0, False
    while i < len(p):
        c = p[i]
        if c == "\\":
            cur.append(p[i:i + 2])
            i += 2
            continue
        if c == "$":
            inmath = not inmath
        elif c in "{(":
            depth += 1
        elif c in "})":
            depth -= 1
        if c == "," and depth <= 0 and not inmath:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur).strip())
    return [x for x in out if x]


def math_items(A: str) -> list[list[str]]:
    """The symbols of the first argument of \\nt, grouped by top-level semicolons: [[item, ...], ...]."""
    groups, cur = [], []
    # tokens: $...$ groups, \m{...} groups, and the plain separators between them
    i, n = 0, len(A)
    buf = []
    while i < n:
        c = A[i]
        if c == "$":
            j = A.find("$", i + 1)
            j = n if j < 0 else j
            cur += split_top(A[i + 1:j], ",;") if ";" not in A[i + 1:j] else []
            if ";" in A[i + 1:j]:
                parts = A[i + 1:j].split(";")
                for k, p in enumerate(parts):
                    cur += split_top(p, ",")
                    if k < len(parts) - 1:
                        groups.append(cur)
                        cur = []
            i = j + 1
        elif A.startswith(r"\m{", i):
            e = group_end(A, i + 2)
            e = n if e < 0 else e
            cur += split_top(A[i + 3:e], ",")
            i = e + 1
        elif c == ";":
            groups.append(cur)
            cur = []
            i += 1
        else:
            i += 1
    if cur:
        groups.append(cur)
    return [g for g in groups if g]


def meaning_parts(B: str) -> list[str]:
    """The meaning split at semicolons outside math and braces."""
    out, depth, cur, i, inmath = [], 0, [], 0, False
    while i < len(B):
        c = B[i]
        if c == "\\":
            cur.append(B[i:i + 2])
            i += 2
            continue
        if c == "$":
            inmath = not inmath
        elif c in "{":
            depth += 1
        elif c in "}":
            depth -= 1
        if c == ";" and depth <= 0 and not inmath:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur).strip())
    return [x for x in out if x]


def parse_entry(A: str, B: str) -> list[dict]:
    """Items of one notation entry: sym (TeX as written), meaning, also (secondary meanings with their scope, if
    named), abbrev (the full forms a letter is said to abbreviate), alternatives (", or" in the meaning)."""
    groups = math_items(A)
    items = [s for g in groups for s in g]
    parts = meaning_parts(B)
    also, abbr, keep = [], [], []
    for p in parts:
        own = []
        for m in ALSO_RX.finditer(p):
            sym = (m.group("sym") or m.group("sym2") or "").strip()
            what = balanced(m.group("what"))
            sc = SCOPE_RX.search(detex_r(what))
            also.append({"sym": sym, "what": detex_r(what).strip(" ,."), "scope": sc.group(1).strip() if sc else None})
        p2 = ALSO_RX.sub("", p).strip(" ,;")
        for m in ABBR_RX.finditer(p2):
            abbr.append({"full": (m.group("full") or m.group("full2")).strip(),
                         "scope": detex_r(m.group("scope") or "").strip() or None})
        p2 = ABBR_RX.sub("", p2).strip(" ,;")
        m = INALSO_RX.search(p2)
        if m:
            own.append({"what": detex_r(m.group("what")).strip(" ,."), "scope": detex_r(m.group("scope"))[3:].strip()})
            p2 = p2[:m.start()].strip(" ,;")
        for m in PAREN_ALSO_RX.finditer(p2):
            sc = SCOPE_RX.search(detex_r(m.group("what")))
            own.append({"what": detex_r(m.group("what")), "scope": sc.group(1).strip() if sc else None})
        if p2 or own:
            keep.append((p2, own))
    out = []

    def add(sym, part):
        out.append({"sym": sym, "meaning": part[0], "also": list(part[1]), "abbrev": []})

    if len(groups) > 1 and len(keep) == len(groups):
        for g, p in zip(groups, keep):
            for sym in g:
                add(sym, p)
    elif len(items) > 1 and len(keep) == len(items):
        for sym, p in zip(items, keep):
            add(sym, p)
    elif len(items) > 1 and len(keep) == 1 and len(comma_parts(keep[0][0])) == len(items):
        for sym, c in zip(items, comma_parts(keep[0][0])):
            own = [a for a in keep[0][1] if a["what"] and a["what"] in detex_r(c)] if keep[0][1] else []
            add(sym, (c, own))
    elif len(items) > 1 and len(keep) > len(items):
        for sym, p in zip(items, keep):
            add(sym, p)
        for p in keep[len(items):]:
            m = re.match(r"\s*(?:\$([^$]+)\$|\\m\{((?:[^{}]|\{[^{}]*\})*)\})\s*(.*)$", p[0])
            if m:
                add((m.group(1) or m.group(2)).strip(), (m.group(3), p[1]))
            elif out:
                out[-1]["meaning"] += "; " + p[0]
    else:
        whole = ("; ".join(p[0] for p in keep), [a for p in keep for a in p[1]])
        for sym in items:
            add(sym, whole)
    for it in out:
        if re.search(r",\s+or\s+", it["meaning"]):
            it["alternatives"] = True
    for a in also:
        tgt = [it for it in out if canon(it["sym"]) == canon(a["sym"])]
        for it in tgt:
            it["also"].append({"what": a["what"], "scope": a["scope"]})
        if not tgt and a["sym"]:
            out.append({"sym": a["sym"], "meaning": a["what"], "also": [], "abbrev": [], "secondary_only": True,
                        "scope": a["scope"]})
    for a in abbr:
        for it in out:
            it["abbrev"].append(a)
    return out


# =============================================================================================== forms

CS_ANY = re.compile(r"\\([A-Za-z]+)(?![A-Za-z])")


def expand(tex: str, macros: dict, depth: int = 0) -> str:
    """Expand a note's math and notation macros (with their arguments) in a TeX string."""
    if depth > 8:
        return tex
    res, pos, changed = [], 0, False
    for m in CS_ANY.finditer(tex):
        if m.start() < pos:
            continue
        d = macros.get(m.group(1))
        if not d or d["class"] not in ("math", "notation"):
            continue
        spans, j = read_groups(tex, m.end(), d["nargs"])
        if len(spans) < d["nargs"]:
            continue
        body = d["body"]
        for k, (a, b) in enumerate(spans, 1):
            body = body.replace("#%d" % k, "{" + tex[a:b] + "}")
        res.append(tex[pos:m.start()])
        res.append("{" + body + "}")
        pos = j
        changed = True
    res.append(tex[pos:])
    t = "".join(res)
    return expand(t, macros, depth + 1) if changed else t


def form_key(tex: str, D) -> str:
    """A note-independent key of a rendered form: every macro of the note expanded, spacing and braces normalized,
    the slots #1..#9 kept."""
    return canon(expand(tex, D.macros), D.zero_ary)


def instantiate(tex: str, args: list[str]) -> str:
    out = tex
    for k, a in enumerate(args, 1):
        out = out.replace("#%d" % k, a)
    return out


def lighten(tex: str, drop: set) -> str:
    """The form with the slots in `drop` (1-based) removed, and the empty delimiters that remain cleaned up:
    'x(#1)' -> 'x'; '\\Theta_{#1,#2}' -> '\\Theta_{#2}'; '\\operatorname{Ask}_{#1}(#2,#3)' -> '\\operatorname{Ask}(#2,#3)'."""
    t = tex
    for k in drop:
        t = t.replace("#%d" % k, "\x00")
    for _ in range(6):
        t0 = t
        t = re.sub(r"\x00\s*(?:,|;|\\,|\;)\s*", "", t)
        t = re.sub(r"(?:,|;)\s*(?:\\,|\;)?\s*\x00", "", t)
        t = t.replace("\x00", "")
        t = re.sub(r"[_^]\{\s*\}", "", t)
        t = re.sub(r"\\(?:mathsf|mathrm|mathcal|mathfrak|mathbb|mathbf|bar|hat|tilde|overline|check|text|operatorname)\{\s*\}", "", t)
        t = re.sub(r"\(\s*\)", "", t)
        t = re.sub(r"\\(?:left|bigl|Bigl)?\(\s*\\(?:right|bigr|Bigr)?\)", "", t)
        t = re.sub(r"\[\s*\]", "", t)
        t = re.sub(r"\\,\s*\\,", r"\\,", t)
        t = re.sub(r"([(\[{])\s*\\[,;]\s*", r"\1", t)
        if t == t0:
            break
    return t.strip()


def head_symbol(tex: str) -> str:
    """The symbol of a form without its slots and delimiters: 'x(#1)' -> 'x', 'N_1(#1)' -> 'N_1'."""
    return lighten(tex, set(range(1, 10)))


# =============================================================================================== introductions

INTRO_PATTERNS = [
    re.compile(r"(?:^|[\s(])(?:Let|let|Fix|fix)\s+(?P<sym>\$[^$]+\$|\\m\{(?:[^{}]|\{[^{}]*\})*\})\s+(?:be\s+)?(?P<gloss>(?:(?:a|an|the|any|some)\s+)?[^.;:$]{2,90})"),
    re.compile(r"(?:,|\band)\s+(?P<sym>\$[^$]+\$|\\m\{(?:[^{}]|\{[^{}]*\})*\})\s+(?P<gloss>(?:a|an|the)\s+[^.;:$,]{2,80}|[a-z][a-z\- ]{2,40}(?:for|of|over|in)\b[^.;:$,]{0,40})"),
    re.compile(r"(?P<sym>\$[^$]+\$|\\m\{(?:[^{}]|\{[^{}]*\})*\})\s+(?:is|are|denotes|stands for)\s+(?P<gloss>(?:a|an|the|as in)\s+[^.;:$]{2,90})"),
    re.compile(r"(?P<sym>\$[^$]+\$|\\m\{(?:[^{}]|\{[^{}]*\})*\}),\s+the\s+(?P<gloss>[^.;:$]{2,60})"),
    re.compile(r"\b(?:with|With)\s+(?:components?|parameters)\s+(?P<list>(?:(?:\$[^$]+\$|\\m\{[^{}]*\})\s*(?:,|and|,\s*and)?\s*)+)"),
    re.compile(r"\b(?:Write|write)\s+(?P<sym>\$[^$]+\$|\\m\{(?:[^{}]|\{[^{}]*\})*\})\s+for\s+(?P<gloss>[^.;]{2,90})"),
]


def lead_symbol(sym: str) -> str:
    """The symbol at the head of '$M\\ge1$', '$P=(N_0,d)$', '$\\iota\\colon\\C\\to..$': before a relation."""
    s = sym.strip()
    if s.startswith(r"\m{"):
        s = s[3:-1]
    s = s.strip("$ ")
    m = re.split(r"\\(?:ge|geq|le|leq|in|notin|colon|subset|subseteq|neq|ne|mid|nmid|to|equiv|cong|approx|sim)(?![A-Za-z])|[=<>:]|\\coloneqq", s, maxsplit=1)
    return m[0].strip()


def introductions(text: str, D=None) -> list[dict]:
    """Objects introduced in a text by 'Let $X$ be …', '$X$ is a …', 'with components $x$, …', 'write $X$ for …'."""
    zero = D.zero_ary if D is not None else {}
    out, seen = [], set()
    for k, rx in enumerate(INTRO_PATTERNS):
        for m in rx.finditer(text):
            if "list" in rx.groupindex and m.group("list"):
                for s in re.findall(r"\$([^$]+)\$|\\m\{([^{}]*)\}", m.group("list")):
                    for one in split_top(s[0] or s[1], ","):
                        c = canon(lead_symbol(one), zero)
                        if c and c not in seen:
                            seen.add(c)
                            out.append({"sym": lead_symbol(one), "canon": c, "gloss": "a component", "off": m.start(), "how": "components"})
                continue
            raw = m.group("sym")
            prev = re.findall(r"([A-Za-z]+)\W*$", text[max(0, m.start() - 12):m.start("sym")])
            if k in (2, 3) and prev and prev[-1].lower() in ("for", "of", "over", "in", "on", "at", "to", "by", "from", "with", "under", "above", "below"):
                continue                                  # '… for $P$ are a record': P is not the subject
            inner = raw[3:-1] if raw.startswith(r"\m{") else raw.strip("$")
            for one in split_top(inner, ","):
                sym = lead_symbol(one)
                c = canon(sym, zero)
                if not c or c in seen or len(c) > 40:
                    continue
                seen.add(c)
                out.append({"sym": sym, "canon": c, "gloss": detex_r(m.group("gloss")).strip(" ,.") if "gloss" in rx.groupindex else "",
                            "off": m.start(), "how": ["let", "and", "is", "appositive", "components", "write"][k]})
    out.sort(key=lambda x: x["off"])
    return out


SETTING_REF = re.compile(r"(?:Setting|Settings)~?\s*\\ref\{([^}]+)\}(?:\s*(?:and|,)\s*~?\\ref\{([^}]+)\})*")


def setting_refs(text: str) -> list[str]:
    """Labels cited as Settings in a text ('Setting~\\ref{st:data}', 'Settings \\ref{a} and~\\ref{b}')."""
    out = []
    for m in re.finditer(r"Settings?~?\s*((?:\\ref\{[^}]+\}(?:\s*(?:,|and|,\s*and)\s*~?)?)+)", text):
        out += re.findall(r"\\ref\{([^}]+)\}", m.group(1))
    return out


DEFINING_AFTER = re.compile(r"^\s*\$?\s*(?:\\,|\;|\\!|~|\s)*(?:=|:=|\\coloneqq|\\colon(?![A-Za-z])|\\eqqcolon|\\mathrel\{:\}=|\s+(?:is|are|denotes|be|stands\s+for|for)\s)")
DEFINING_BEFORE = re.compile(r"(?:\\emph\{[^{}]*$|\b(?:Let|let|Put|put|Define|define|Write|write|denote|Denote|call|called|named|set)\b[^.;]{0,60}$)")


def defining_context(D, off: int, end: int) -> str | None:
    """Whether a macro occurrence stands where it is set: followed by '=' or 'is', or after 'Let', 'put', \\emph."""
    t = D.text
    after = t[end:end + 40]
    if DEFINING_AFTER.match(after):
        return "followed by = or is"
    before = t[max(0, off - 90):off]
    before = before.split("\n\n")[-1]
    if DEFINING_BEFORE.search(before):
        return "after let/put/define"
    return None


# =============================================================================================== pages of headings

def heading_pages(pdf: Path) -> dict:
    """Pages of the unlabelled headings (Notation, References, Appendix A) of a note PDF, from its text."""
    import subprocess
    out = {}
    if not pdf.exists():
        return out
    try:
        txt = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return out
    for i, page in enumerate(txt.split("\f"), 1):
        for ln in page.split("\n"):
            s = ln.strip()
            if s == "Notation" and "Notation" not in out:
                out["Notation"] = i
            elif s == "References":
                out.setdefault("References", i)
            elif s.startswith("Appendix A") and "Appendix" not in out:
                out["Appendix"] = i
    return out


# =============================================================================================== the graph

class Graph:
    def __init__(self):
        self.nodes = {}
        self.edges = []
        self._edge_ix = {}
        self.macro_node = {}             # (doc, macro) -> definition node id
        self.form_index = defaultdict(set)
        self.lean_form_index = defaultdict(set)

    def edge(self, typ: str, a: str, b: str, **attrs):
        if a == b:
            return None
        k = (typ, a, b)
        e = self._edge_ix.get(k)
        if e is None:
            e = {"type": typ, "from": a, "to": b}
            e.update({k2: v for k2, v in attrs.items() if v is not None and k2 not in ("basis", "doc")})
            e["basis"], e["docs"] = [], []
            self._edge_ix[k] = e
            self.edges.append(e)
        if attrs.get("basis") and attrs["basis"] not in e["basis"]:
            e["basis"].append(attrs["basis"])
        if attrs.get("doc") and attrs["doc"] not in e["docs"]:
            e["docs"].append(attrs["doc"])
        return e


def make_site(D, label: str | None, role: str, basis: str, off: int | None = None, extra: dict | None = None) -> dict:
    """Where a symbol is set: the note, its section and statement, the page in the note's PDF and in the handout."""
    bi = D.label_block.get(label) if label else (D.block_at(off) if off is not None else None)
    b = D.blocks[bi] if bi is not None else None
    if off is None:
        off = b["start"] if b else (D.label_pos.get(label) if label else None)
    sec = D.section_at(off) if off is not None else None
    a = D.aux.get(label or "", {})
    page = a.get("page") or (b.get("page") if b else None)
    if page is None and b is not None and b.get("proof_of") is not None:
        page = D.blocks[b["proof_of"]].get("page")
    if page is None and sec is not None:
        page = D.sections[sec].get("page")
    hs = D.meta.get("handout_start")
    site = {"doc": D.slug, "pos": D.pos, "chapter": D.meta.get("chapter"), "role": role, "basis": basis,
            "label": label or (b["label"] if b else None), "block": bi,
            "statement": (b.get("title") or b["env"]) if b else None,
            "number": a.get("number") or (b.get("number") if b else None),
            "env": b["env"] if b else None,
            "section": D.sections[sec]["label"] if sec is not None else None,
            "section_title": D.sections[sec]["title"] if sec is not None else None,
            "page": page, "handout_page": (hs + page - 1) if hs and page else None,
            "dest": a.get("dest") or (b.get("dest") if b else None),
            "line": D.line(off) if off is not None else None, "off": off}
    if extra:
        site.update(extra)
    return site


LEAN_HINT = re.compile(r"(?:Lean[’'s]*\s*`?|`)([A-Za-z_][\w'.₀-₉ᵢ-ᵪ⁰-⁹ϑΦΨφψθΘμνρσ𝔰𝔪ϱκ]*)`?")


def lean_hint(comment: str, lean: Lean) -> str | None:
    """A Lean constant named in a macro's comment ('% Shape.ϱ', '% Lean `Data.k`'), if it exists."""
    for tok in re.findall(r"[A-Za-z_𝔰][\w'.₀-₉ϑΦΨφψθΘμνρσ𝔰𝔪ϱκ]*", comment or ""):
        tok = tok.rstrip(".")
        if "." in tok and tok in lean.by_name and lean.by_name[tok]["kind"] in ("def", "inductive"):
            return tok
    return None


def build(ws: Path, export: Path) -> tuple[dict, dict]:
    clock0 = time.time()
    docs, chapters = reading_order(ws)
    lean = Lean(export)
    G = Graph()
    notes = {}
    for meta in docs:
        if meta["kind"] != "note":
            continue
        D = Doc(ws, meta)
        D.scan_uses()
        D.cs = D.places()
        D.notation_entries()
        D.head_pages = heading_pages(ws / meta["pdf"])
        notes[D.slug] = D

    # ------------------------------------------------------------------ pass 1: the definitions of the specs
    for D in notes.values():
        letters = {k: v for k, v in (D.spec.get("letters") or {}).items()}
        for e in D.spec.get("declarations") or []:
            cd = D.conc.get(e["key"])
            if not cd or cd["kind"] not in DEFS:
                continue
            L = lean.find(cd["name"], cd.get("id"))
            name = L["name"] if L else cd["name"]
            nid = "def:lean:" + name
            node = G.nodes.get(nid)
            if node is None:
                pre, post = Lean.explicit(L) if L else ([], [])
                node = {"type": "definition", "id": nid, "origin": "lean", "anchor": anchor("d", name),
                        "kind": lean_kind(L) if L else cd["kind"],
                        "lean": {"name": name, "kind": (L or {}).get("kind", cd["kind"]), "source_kind": cd["kind"],
                                 "module": (L or {}).get("module"), "file": cd.get("file"), "lines": cd.get("lines"),
                                 "signature": (L or {}).get("signature"),
                                 "explicit": [{"name": b["name"], "type": b["type"]} for b in pre],
                                 "after_colon": [b["name"] for b in post],
                                 "ambient": [{"name": b["name"], "kind": b["kind"], "type": b["type"]}
                                             for b in (L or {}).get("_binders", []) if b["kind"] != "explicit" and b["pre"]],
                                 "result": (L or {}).get("_result"), "found": L is not None},
                        "forms": [], "sites": [], "meanings": [], "no_notation": []}
                G.nodes[nid] = node
            place = D.cs.get(e["key"], {})
            role = "defined" if cd.get("in_unit") else "recalled"
            node["sites"].append(make_site(D, place.get("label"), role, "cs", extra={"key": e["key"], "place": place.get("place")}))
            nt = e.get("notation")
            if isinstance(nt, dict) and nt.get("macro"):
                pre, post = Lean.explicit(L) if L else ([], [])
                chk = compare_slots(nt.get("slots") or [], pre, post) if L else {"state": "unknown" if lean.present else "no Lean data"}
                fk = form_key(nt.get("tex") or "", D)
                slot_tex = []
                for sl in nt.get("slots") or []:
                    v = letters.get(sl)
                    if isinstance(v, list):
                        v = v[0] if v else None
                    slot_tex.append(canon(str(v), D.zero_ary) if v else uni_to_tex(str(sl)))
                form = {"id": f"form:{D.slug}:{nt['macro']}", "doc": D.slug, "macro": nt["macro"], "slots": nt.get("slots"),
                        "slot_tex": slot_tex, "tex": nt.get("tex"), "symbol": nt.get("symbol"), "also": sorted((nt.get("also") or {}).keys()),
                        "source": "spec", "key": e["key"], "slot_check": chk, "form_key": fk,
                        "display": " ".join(expand(nt.get("tex") or "", D.macros).split()),
                        "head": head_symbol(expand(nt.get("tex") or "", D.macros))}
                node["forms"].append(form)
                G.macro_node[(D.slug, nt["macro"])] = nid
                for alt in nt.get("also") or {}:
                    G.macro_node[(D.slug, alt)] = nid
                G.form_index[fk].add(nid)
                G.lean_form_index[fk].add(nid)
            elif isinstance(nt, dict) and nt.get("none"):
                node["no_notation"].append({"doc": D.slug, "key": e["key"], "reason": nt["none"]})

    # ------------------------------------------------------------------ pass 2: the notes' own macros
    for D in notes.values():
        used = Counter(u["macro"] for u in D.uses)
        argc = defaultdict(lambda: defaultdict(Counter))
        for u in D.uses:
            for k, a in enumerate(u["args"]):
                argc[u["macro"]][k][canon(a, D.zero_ary)] += 1

        def slot_letters(n, nargs):
            out = []
            for k in range(nargs):
                c = argc[n][k]
                top = c.most_common(1)
                out.append(top[0][0] if top and top[0][1] * 2 >= sum(c.values()) else None)
            return out
        for n in D.macro_order:
            d = D.macros[n]
            if d["class"] != "math" or (D.slug, n) in G.macro_node:
                continue
            if d["nargs"] == 0:
                c = canon(d["body"], D.zero_ary)
                if letter_like(c) or not used.get(n):
                    continue                              # a letter written by a macro, or a symbol never used
            fk = form_key(d["body"], D)
            hint = lean_hint(d.get("comment", ""), lean)
            link, basis = None, None
            if hint and ("def:lean:" + hint) in G.nodes:
                link, basis = "def:lean:" + hint, "comment names the Lean constant"
            elif hint:
                link, basis = "def:lean:" + hint, "comment names the Lean constant"
            elif d["nargs"] > 0:
                sl0 = tuple(slot_letters(n, d["nargs"]))
                cands = G.lean_form_index.get(fk, set())
                same = {x for x in cands if any(tuple(f.get("slot_tex") or []) == sl0 for f in G.nodes[x]["forms"]
                                                if f.get("form_key") == fk)}
                distinctive = not letter_like(canon(head_symbol(expand(d["body"], D.macros))))
                if len(same) == 1:
                    link, basis = next(iter(same)), "same rendered form and argument letters as a notation of the specs"
                elif len(cands) == 1 and distinctive and not any(sl0):
                    link, basis = next(iter(cands)), "same rendered form as a notation of the specs"
            if link and link not in G.nodes:
                L = lean.by_name.get(hint)
                pre, post = Lean.explicit(L)
                G.nodes[link] = {"type": "definition", "id": link, "origin": "lean", "anchor": anchor("d", hint),
                                 "kind": lean_kind(L),
                                 "lean": {"name": hint, "kind": L["kind"], "source_kind": None, "module": L["module"],
                                          "file": L["module"].replace(".", "/") + ".lean",
                                          "lines": [L["pos"]["start_line"], L["pos"]["end_line"]] if L.get("pos") else None,
                                          "signature": L["signature"],
                                          "explicit": [{"name": b["name"], "type": b["type"]} for b in pre],
                                          "after_colon": [b["name"] for b in post],
                                          "ambient": [{"name": b["name"], "kind": b["kind"], "type": b["type"]}
                                                      for b in L["_binders"] if b["kind"] != "explicit" and b["pre"]],
                                          "result": L["_result"], "found": True},
                                 "forms": [], "sites": [], "meanings": [], "no_notation": []}
            if link:
                nid = link
                L = lean.by_name.get(G.nodes[nid]["lean"]["name"])
                pre, post = Lean.explicit(L) if L else ([], [])
                chk = compare_slots([f"#{i}" for i in range(1, d["nargs"] + 1)], pre, post) if L else {"state": "unknown"}
                chk = dict(chk, state=("agree" if d["nargs"] == len(pre) else "fewer" if d["nargs"] < len(pre) else "more-curried"
                                       if d["nargs"] - len(pre) <= len(post) else "more-phantom"), by="count")
            else:
                sl = slot_letters(n, d["nargs"])
                ident = fk + "|" + ",".join(x or "?" for x in sl)      # one form with the same argument letters: one object
                nid = "def:tex:" + hashlib.sha1(ident.encode("utf-8")).hexdigest()[:12]
                if nid not in G.nodes:
                    G.nodes[nid] = {"type": "definition", "id": nid, "origin": "tex", "anchor": anchor("t", ident),
                                    "kind": "symbol" if d["nargs"] == 0 else "form", "lean": None,
                                    "forms": [], "sites": [], "meanings": [], "no_notation": []}
                chk = {"state": "no Lean declaration"}
            G.nodes[nid]["forms"].append({"id": f"form:{D.slug}:{n}", "doc": D.slug, "macro": n, "slots": None,
                                          "nargs": d["nargs"], "tex": d["body"], "source": "note-macro", "origin": d["origin"],
                                          "comment": d.get("comment") or None, "link": basis, "slot_check": chk,
                                          "form_key": fk, "head": head_symbol(expand(d["body"], D.macros)),
                                          "display": " ".join(expand(d["body"], D.macros).split())})
            G.macro_node[(D.slug, n)] = nid
            G.form_index[fk].add(nid)

    # ------------------------------------------------------------------ occurrences, sites of the notes' own macros
    REG = {"front": "F", "body": "B", "notation": "N", "back": "K", "preamble": "P"}
    uses = {}
    for D in notes.values():
        first_def, first_block, first_any = {}, {}, {}
        for u in D.uses:
            nid = G.macro_node.get((D.slug, u["macro"]))
            if not nid:
                continue
            reg = D.region(u["off"])
            bi = D.block_at(u["off"])
            sec = D.section_at(u["off"])
            end = u["off"] + len(u["macro"]) + 1
            if u["args"]:
                end = D.text.find("}", u["off"]) if False else None
            row = [D.pos, D.line(u["off"]), REG.get(reg, "?"), sec, bi, u["nargs"], u["want"],
                   [a if len(a) <= 48 else a[:45] + "…" for a in u["args"]], u["macro"]]
            uses.setdefault(nid, []).append(row)
            if reg in ("body", "front"):
                first_any.setdefault(nid, u)
                env = D.blocks[bi]["env"] if bi is not None else None
                if env in (None, "definition", "setting", "conventions") and not (env is None and reg == "front"):
                    spans, j = read_groups(D.text, u["off"] + len(u["macro"]) + 1, u["want"])
                    ctx = defining_context(D, u["off"], j)
                    if ctx and nid not in first_def:
                        first_def[nid] = (u, ctx)
                if bi is not None and D.blocks[bi]["env"] in ("definition", "setting", "conventions") and nid not in first_block:
                    first_block[nid] = u
        have = {}
        for nid, nd in G.nodes.items():
            for s in nd["sites"]:
                if s["doc"] == D.slug and s.get("off") is not None:
                    have[nid] = min(have.get(nid, s["off"]), s["off"])
        for nid in set(first_def) | set(first_block):
            cands = []
            if nid in first_def:
                cands.append(("def",) + first_def[nid])
            if nid in first_block and (nid not in first_def or first_block[nid]["off"] < first_def[nid][0]["off"]):
                cands.append(("block", first_block[nid], None))
            for kind, u, ctx in cands:
                if nid in have and have[nid] <= u["off"]:
                    continue                              # set by its \cs place in this note, before
                bi = D.block_at(u["off"])
                env = D.blocks[bi]["env"] if bi is not None else None
                if kind == "def":
                    G.nodes[nid]["sites"].append(make_site(D, None, "setting" if env == "setting" else "defined-here",
                                                           "defining occurrence (" + ctx + ")", off=u["off"], extra={"macro": u["macro"]}))
                else:
                    G.nodes[nid]["sites"].append(make_site(D, None, "setting" if env == "setting" else "in-definition",
                                                           "first occurrence inside a " + env, off=u["off"], extra={"macro": u["macro"]}))
        D.first_any = first_any

    # ------------------------------------------------------------------ the notation lists: meanings and letters
    letter_nodes = {}
    for D in notes.values():
        npage = D.head_pages.get("Notation")
        hs = D.meta.get("handout_start")
        lean_letters = defaultdict(list)
        for var, texv in (D.spec.get("letters") or {}).items():
            for one in (texv if isinstance(texv, list) else [texv]):
                c = canon(str(one), D.zero_ary)
                if c:
                    lean_letters[c].append(var)
        listed = set()
        for ent in D.entries:
            for it in ent["items"]:
                sym = it["sym"]
                lhs = re.split(r"(?<![<>!\\])=", sym, maxsplit=1)[0] if "=" in sym and not sym.startswith("=") else sym
                macros_in = [n for n in invoked(lhs) if (D.slug, n) in G.macro_node]
                where = {"doc": D.slug, "pos": D.pos, "chapter": D.meta.get("chapter"), "line": ent["line"],
                         "page": npage, "handout_page": (hs + npage - 1) if hs and npage else None}
                refs = re.findall(r"\\ref\{([^}]+)\}", it["meaning"])
                meaning = {"text": detex_r(it["meaning"]), "tex": it["meaning"],
                           "display": " ".join(expand(detex_r(it["meaning"]), D.macros).split()), **where,
                           "also": it.get("also") or [], "abbrev": it.get("abbrev") or [],
                           "alternatives": bool(it.get("alternatives")), "refs": refs}
                if macros_in:
                    nid = G.macro_node[(D.slug, macros_in[0])]
                    G.nodes[nid]["meanings"].append(dict(meaning, sym=sym))
                    for lab in refs[:1]:
                        if lab in D.label_block and not any(s["doc"] == D.slug for s in G.nodes[nid]["sites"]):
                            G.nodes[nid]["sites"].append(make_site(D, lab, "pointer", "the notation list points here"))
                    continue
                c = canon(lhs, D.zero_ary)
                if not c:
                    continue
                if letter_like(c):
                    lid = f"let:{D.slug}:{c}"
                    node = letter_nodes.get(lid)
                    if node is None:
                        node = {"type": "letter", "id": lid, "symbol": lhs.strip(), "canon": c, "base": base_letter(c),
                                "scope": {"kind": "note", "doc": D.slug, "pos": D.pos, "chapter": D.meta.get("chapter")},
                                "meanings": [], "lean_names": sorted(lean_letters.get(c, [])),
                                "anchor": anchor("l", f"{D.slug}:{c}"), "site": where}
                        letter_nodes[lid] = node
                    node["meanings"].append(dict(meaning, source="notation list", secondary_only=bool(it.get("secondary_only"))))
                    for a in it.get("also") or []:
                        node["meanings"].append({"text": a["what"], "scope_text": a.get("scope"), "source": "notation list (also)",
                                                 **where, "secondary": True})
                    listed.add(c)
                else:
                    hid = "def:hand:" + hashlib.sha1(c.encode("utf-8")).hexdigest()[:12]
                    node = G.nodes.get(hid)
                    if node is None:
                        node = {"type": "definition", "id": hid, "origin": "notation list", "anchor": anchor("h", c),
                                "kind": "hand-written symbol", "lean": None, "symbol_tex": lhs.strip(), "canon": c,
                                "forms": [], "sites": [], "meanings": [], "no_notation": []}
                        G.nodes[hid] = node
                    node["meanings"].append(dict(meaning, sym=sym))
                    node.setdefault("hand_forms", []).append({"doc": D.slug, "tex": lhs.strip()})
        for c, vars_ in lean_letters.items():
            lid = f"let:{D.slug}:{c}"
            if lid in letter_nodes:
                letter_nodes[lid]["lean_names"] = sorted(set(letter_nodes[lid]["lean_names"]) | set(vars_))
            elif letter_like(c):
                letter_nodes[lid] = {"type": "letter", "id": lid, "symbol": c, "canon": c, "base": base_letter(c),
                                     "scope": {"kind": "note", "doc": D.slug, "pos": D.pos, "chapter": D.meta.get("chapter")},
                                     "meanings": [{"text": f"the Lean variable {', '.join(vars_)} (spec letters)", "source": "spec letters",
                                                   "doc": D.slug, "pos": D.pos}],
                                     "lean_names": sorted(vars_), "anchor": anchor("l", f"{D.slug}:{c}"),
                                     "site": {"doc": D.slug, "pos": D.pos, "chapter": D.meta.get("chapter"), "page": None},
                                     "unlisted": True}
    G.nodes.update(letter_nodes)
    G.notes = notes
    G.lean = lean
    G.docs = docs
    G.chapters = chapters
    G.uses = uses
    G.clock0 = clock0
    return G


# =============================================================================================== the overview

class Overview(Doc):
    """The overview (book/handout/overview.tex): a fragment of the handout, with its own sections, Settings and
    boxed statements, and no notation macros: the forms are written by hand."""

    def __init__(self, ws: Path, meta: dict, ov_pages: dict):
        self.meta = meta
        self.slug = "overview"
        self.pos = 0
        self.dir = ws / "book" / "handout"
        ovp = CFG.overview
        self.raw = ovp.read_text(encoding="utf-8") if ovp is not None and ovp.exists() else ""
        self.text = strip_comments(self.raw)
        self.starts = line_index(self.text)
        self.begin, self.end = 0, len(self.text)
        self.spec, self.conc, self.reader, self.aux = {}, {}, {}, {}
        self.ov_pages = ov_pages
        self.macros, self.macro_order = {}, []
        for d in macro_defs(self.text, origin="overview.tex"):
            d["class"] = "layout" if is_layout(d["body"]) or "tcolorbox" in d["body"] else "math"
            self.macros.setdefault(d["name"], d)
            self.macro_order.append(d["name"])
        self.zero_ary = {n: d["body"] for n, d in self.macros.items() if d["nargs"] == 0 and d["class"] == "math"}
        self.spec_macro_key = {}
        self.head_pages = {}
        t = self.text
        self.sections = []
        for m in re.finditer(r"\\ovsec\s*\{", t):
            spans, j = read_groups(t, m.end() - 1, 2)
            if len(spans) == 2:
                num, title = t[spans[0][0]:spans[0][1]], t[spans[1][0]:spans[1][1]]
                if num.startswith("#"):
                    continue
                pg = ov_pages.get(num, {})
                self.sections.append({"label": f"ov:{num}", "title": detex(title), "number": num, "page": pg.get("page"),
                                      "dest": pg.get("dest"), "start": m.start(), "kind": "sect"})
        self.first_sect = self.sections[0]["start"] if self.sections else 0
        self.notation_start = self.back_start = self.end
        self.blocks = []
        for cmd, env in (("ovset", "setting"), ("ovthm", "theorem"), ("ovstm", "statement")):
            for m in re.finditer(r"\\%s\s*\{" % cmd, t):
                if t[m.start() - 1:m.start()] == "{" or "providecommand" in t[max(0, m.start() - 20):m.start()]:
                    continue
                spans, j = read_groups(t, m.end() - 1, 2)
                if len(spans) < 2:
                    continue
                title = detex(t[spans[0][0]:spans[0][1]])
                label = "ov:" + slugify(title)[:40]
                self.blocks.append({"env": env, "start": m.start(), "body_start": spans[1][0], "body_end": spans[1][1],
                                    "end": j, "opt": None, "labels": [label], "label": label, "title": title, "box": True})
        self.blocks.sort(key=lambda b: b["start"])
        for i, b in enumerate(self.blocks):
            b["idx"] = i
            b["section"] = self.section_at(b["start"])
            sec = self.sections[b["section"]] if b["section"] is not None else {}
            b["number"], b["page"], b["dest"] = None, sec.get("page"), sec.get("dest")
        self.label_block = {b["label"]: b["idx"] for b in self.blocks}
        self.label_pos = {b["label"]: b["start"] for b in self.blocks}
        self.label_pos.update({m.group(1): m.start() for m in re.finditer(r"\\label\{([^}]+)\}", t)})
        self.settings = [b for b in self.blocks if b["env"] == "setting"]
        self.entries = []
        self.uses = []
        self.math = math_spans(t)

    def region(self, off: int) -> str:
        return "body" if off >= self.first_sect else "front"


# =============================================================================================== hand-written forms

ARG_RX = r"(?:\\[A-Za-z]+(?:\{[^{}]{0,12}\})?|[A-Za-z0-9])(?:'{1,3}|_[A-Za-z0-9]|_\{[^{}]{1,12}\})*"


def has_name(head: str) -> bool:
    """Does a head symbol carry a name (a letter, a Greek letter, an upright word), not only a style or bracket?"""
    h = re.sub(r"\\(?:mathrm|operatorname|mathsf|mathcal|mathfrak|mathbb|mathbf|mathscr|mathtt|text|symit|symrm|symsf|symbf)\{([^{}]*)\}", r" \1 ", head)
    if re.search(r"\\(?:%s)(?![A-Za-z])" % GREEK_NAMES, h):
        return True
    h = re.sub(r"\\[A-Za-z]+", " ", h)
    return bool(re.search(r"[A-Za-z]", h))


class FormMatcher:
    """Finds forms of defined symbols written by hand (not through their macro) in canonical math text."""

    def __init__(self, G: Graph):
        self.by_prefix = defaultdict(list)
        for nid, nd in G.nodes.items():
            if nd["type"] != "definition" or nd.get("origin") not in ("lean", "tex"):
                continue
            for f in nd["forms"]:
                fk = f.get("form_key") or ""
                if "#" not in fk or len(fk) > 80:
                    continue
                first = fk.index("#")
                prefix = fk[:first]
                head = canon(lighten(fk, set(range(1, 10))))
                if len(prefix) < 2 or not has_name(head):
                    continue                              # a style wrapper (\mathsf{#1}, \bar{#1}, \langle#1,#2\rangle)
                parts = re.split(r"(#\d)", fk)
                rx, seen = "", set()
                single_head = letter_like(head)
                slot_tex = f.get("slot_tex") or []
                for p in parts:
                    if re.fullmatch(r"#\d", p):
                        k = int(p[1])
                        if k in seen:
                            rx += "(?P=a%d)" % k
                        else:
                            seen.add(k)
                            lit = slot_tex[k - 1] if single_head and k - 1 < len(slot_tex) and slot_tex[k - 1] else None
                            rx += "(?P<a%d>%s)" % (k, re.escape(lit) if lit else ARG_RX)
                    else:
                        rx += re.escape(p)
                if single_head and not (slot_tex and all(slot_tex)):
                    continue                              # a one-letter head with unknown argument letters: too loose
                try:
                    self.by_prefix[prefix].append((re.compile(rx), nid, f["id"]))
                except re.error:
                    continue
        keys = sorted(self.by_prefix, key=len, reverse=True)
        self.any = re.compile("|".join(re.escape(k) for k in keys)) if keys else None

    def find(self, s: str) -> list[tuple[int, int, str, str, list]]:
        out = []
        if not self.any:
            return out
        for m in self.any.finditer(s):
            if m.start() > 0 and (s[m.start() - 1].isalpha() or s[m.start() - 1] in "\\_^"):
                continue
            for rx, nid, fid in self.by_prefix[m.group(0)]:
                mm = rx.match(s, m.start())
                if mm:
                    out.append((mm.start(), mm.end(), nid, fid, [v for k, v in sorted(mm.groupdict().items())]))
                    break
        return out


# =============================================================================================== conventions

def make_convention(cid: str, scope: dict, title: str, site: dict | None, text: str, fixes: list, **kw) -> dict:
    c = {"type": "convention", "id": cid, "anchor": anchor("c", cid), "scope": scope, "title": title, "site": site,
         "text": " ".join(detex_r(text).split())[:600], "fixes": fixes, "ambient": [], "licenses": [], "cited_by": []}
    c.update(kw)
    return c


def finish(G: Graph, ws: Path, export: Path) -> tuple[dict, dict]:
    notes, lean, docs = G.notes, G.lean, G.docs
    starts, ov_pages = handout_pages(ws)
    OV = Overview(ws, docs[0], ov_pages)
    G.ov = OV
    alldocs = {"overview": OV, **notes}

    # ------------------------------------------------------------------ slot letters of the notes' own macros, from their uses
    argstats = defaultdict(lambda: defaultdict(Counter))
    for nid, rows in G.uses.items():
        for r in rows:
            z = alldocs[docs[r[0]]["doc"]].zero_ary if docs[r[0]]["doc"] in alldocs else {}
            for k, a in enumerate(r[7]):
                argstats[(docs[r[0]]["doc"], r[8])][k][canon(a, z)] += 1
    for nd in G.nodes.values():
        if nd["type"] != "definition":
            continue
        for f in nd["forms"]:
            if f["source"] == "note-macro" and f.get("nargs"):
                st = argstats.get((f["doc"], f["macro"]), {})
                tex = []
                for k in range(f["nargs"]):
                    c = st.get(k, Counter())
                    top = c.most_common(1)
                    tex.append(top[0][0] if top and top[0][1] * 2 >= sum(c.values()) else None)
                f["slot_tex"] = tex

    # ------------------------------------------------------------------ hand-written forms: the overview and the notes
    FM = FormMatcher(G)
    hand_rows = 0
    for slug, D in alldocs.items():
        for a, b in D.math:
            if a < D.begin or a >= D.end:
                continue
            raw = D.text[a:b]
            c = canon(raw, D.zero_ary)
            for s0, s1, nid, fid, args in FM.find(c):
                if slug != "overview" and D.region(a) in ("notation", "back"):
                    continue
                bi = D.block_at(a)
                row = [D.pos, D.line(a), "B" if D.region(a) == "body" else "F", D.section_at(a), bi, len(args), len(args),
                       args, None, "hand"]
                G.uses.setdefault(nid, []).append(row)
                hand_rows += 1
                if slug == "overview":
                    if not any(s["doc"] == "overview" for s in G.nodes[nid]["sites"]):
                        env = OV.blocks[bi]["env"] if bi is not None else None
                        G.nodes[nid]["sites"].append(make_site(OV, None, "setting" if env == "setting" else "mention",
                                                               "hand-written form in the overview", off=a))
    G.hand_rows = hand_rows

    # ------------------------------------------------------------------ letters of the overview and of the letter table
    for intro in introductions(OV.text, OV):
        c = intro["canon"]
        if not letter_like(c):
            continue
        lid = f"let:overview:{c}"
        nd = G.nodes.get(lid)
        if nd is None:
            bi = OV.block_at(intro["off"])
            sec = OV.section_at(intro["off"])
            pg = OV.sections[sec]["page"] if sec is not None else None
            nd = {"type": "letter", "id": lid, "symbol": intro["sym"], "canon": c, "base": base_letter(c),
                  "scope": {"kind": "note", "doc": "overview", "pos": 0, "chapter": "0"}, "meanings": [], "lean_names": [],
                  "anchor": anchor("l", f"overview:{c}"),
                  "site": {"doc": "overview", "pos": 0, "chapter": "0", "line": OV.line(intro["off"]),
                           "page": pg, "handout_page": pg, "section": OV.sections[sec]["label"] if sec is not None else None,
                           "block": bi}}
            G.nodes[lid] = nd
        if intro["gloss"]:
            nd["meanings"].append({"text": intro["gloss"], "source": "overview text (" + intro["how"] + ")",
                                   "doc": "overview", "pos": 0, "line": OV.line(intro["off"])})
    memory, G.letters_source = load_letters(CFG)
    LAB = G.letters_source["label"]
    unit_docs = defaultdict(list)
    for d in docs:
        if d["kind"] == "note":
            unit_docs[str(d["unit"])].append(d["doc"])
    G.memory_items = memory
    for it in memory:
        c = canon(it["sym"])
        kind, val = it["scope"]
        if kind == "global":
            scope = {"kind": "global"}
            key = "global"
        elif kind == "overview":
            scope = {"kind": "note", "doc": "overview", "pos": 0, "chapter": "0"}
            key = "overview"
        elif kind == "chapter":
            scope = {"kind": "chapter", "chapter": val}
            key = "chapter-" + val
        elif kind == "unit":
            scope = {"kind": "unit", "units": val.split("/"), "docs": [s for u in val.split("/") for s in unit_docs.get(u, [])]}
            key = "unit-" + val
        else:
            scope = {"kind": "note", "doc": val, "pos": next((d["pos"] for d in docs if d["doc"] == val), None)}
            key = val
        if letter_like(c):
            lid = f"let:{key}:{c}" if kind != "overview" else f"let:overview:{c}"
            nd = G.nodes.get(lid)
            if nd is None:
                nd = {"type": "letter", "id": lid, "symbol": it["sym"], "canon": c, "base": base_letter(c), "scope": scope,
                      "meanings": [], "lean_names": [], "anchor": anchor("l", f"{key}:{c}"),
                      "site": {"doc": LAB, "line": it["line"]}}
                G.nodes[lid] = nd
            nd["meanings"].append({"text": it["gloss"], "source": LAB + " (" + it["kind"] + ")", "doc": LAB,
                                   "line": it["line"], **({"was": it["was"]} if it.get("was") else {})})
        else:
            hits = FM.find(c)
            if hits:
                s0, s1, nid, fid, args = hits[0]
                G.nodes[nid]["meanings"].append({"text": it["gloss"] or "a full form fixed by the letter table", "source": LAB,
                                                 "doc": LAB, "line": it["line"], "sym": it["sym"],
                                                 "scope_kind": kind})
                it["node"] = nid
            else:
                it["node"] = None

    # ------------------------------------------------------------------ conventions
    conv = {}
    root = make_convention("conv:global:memory", {"kind": "global"}, "One letter, one meaning (the letter table: the letters fixed so far)",
                           {"doc": LAB}, "", [])
    root["fixes"] = [{"canon": canon(i["sym"]), "sym": i["sym"], "gloss": i["gloss"], "line": i["line"]}
                     for i in memory if i["scope"][0] == "global" and i["kind"] != "full form"]
    conv[root["id"]] = root
    ff = make_convention("conv:global:full-forms", {"kind": "global"},
                         "Full forms (the signature rule): everything attached to the data is a function of D (letter table)",
                         {"doc": LAB}, "", [])
    ff["fixes"] = [{"canon": canon(i["sym"]), "sym": i["sym"], "gloss": i["gloss"], "line": i["line"], "node": i.get("node")}
                   for i in memory if i["kind"] == "full form"]
    ff["parent"] = root["id"]
    conv[ff["id"]] = ff
    for ch in G.chapters:
        items = [i for i in memory if i["scope"] == ("chapter", ch["id"])]
        if items:
            c = make_convention(f"conv:chapter:{ch['id']}", {"kind": "chapter", "chapter": ch["id"]},
                                f"Letters of Chapter {ch['id']} (letter table)", {"doc": LAB}, "",
                                [{"canon": canon(i["sym"]), "sym": i["sym"], "gloss": i["gloss"], "line": i["line"],
                                  **({"was": i["was"]} if i.get("was") else {})} for i in items])
            c["parent"] = root["id"]
            conv[c["id"]] = c
    for u in sorted({i["scope"][1] for i in memory if i["scope"][0] == "unit"}):
        items = [i for i in memory if i["scope"] == ("unit", u)]
        dd = [s for x in u.split("/") for s in unit_docs.get(x, [])]
        chs = sorted({next(d["chapter"] for d in docs if d["doc"] == s) for s in dd})
        c = make_convention(f"conv:unit:{u}", {"kind": "unit", "units": u.split("/"), "docs": dd, "chapters": chs},
                            f"Letters of unit {u} (letter table)", {"doc": LAB}, "",
                            [{"canon": canon(i["sym"]), "sym": i["sym"], "gloss": i["gloss"], "line": i["line"]} for i in items])
        c["parent"] = f"conv:chapter:{chs[0]}" if len(chs) == 1 and f"conv:chapter:{chs[0]}" in conv else root["id"]
        conv[c["id"]] = c

    def parent_of_note(meta):
        ch = meta.get("chapter")
        return f"conv:chapter:{ch}" if f"conv:chapter:{ch}" in conv else root["id"]

    for slug, D in alldocs.items():
        meta = D.meta
        note_conv_id = f"conv:{slug}:note"
        cb = next((b for b in D.blocks if b["env"] == "conventions"), None)
        text = D.text[cb["body_start"]:cb["body_end"]] if cb else ""
        site = make_site(D, cb["label"], "conventions", "conventions block") if cb else {"doc": slug, "pos": D.pos}
        nc = make_convention(note_conv_id, {"kind": "note", "doc": slug, "pos": D.pos, "chapter": meta.get("chapter")},
                             "Conventions of the note" if slug != "overview" else "The overview", site, text,
                             [dict(i, off=None) for i in introductions(text, D)] if cb else [])
        nc["ambient"] = [{"lean": k, "words": v} for k, v in (D.spec.get("ambient") or {}).items()]
        nc["parent"] = parent_of_note(meta) if slug != "overview" else root["id"]
        conv[note_conv_id] = nc
        # Settings
        for b in D.settings:
            text = D.text[b["body_start"]:b["body_end"]]
            cid = f"conv:{slug}:{b['label'] or 'setting-%d' % b['idx']}"
            c = make_convention(cid, {"kind": "setting", "doc": slug, "pos": D.pos, "chapter": meta.get("chapter"),
                                      "label": b["label"], "block": b["idx"]},
                                "Setting " + (b.get("number") or "") + (" (" + b["title"] + ")" if b.get("title") else ""),
                                make_site(D, b["label"], "setting", "Setting block") if slug != "overview" else
                                make_site(D, None, "setting", "Setting box", off=b["start"]),
                                text, [dict(i, off=None) for i in introductions(text, D)])
            c["parent"] = note_conv_id
            c["nested_in"] = [f"conv:{slug}:{lab}" for lab in setting_refs(text) if lab != b["label"]]
            conv[cid] = c
        # sections that declare their setting or fix objects ("Throughout this section …")
        for si, s in enumerate(D.sections):
            if s["kind"] != "sect":
                continue
            j = s["start"]
            spans, j2 = read_groups(D.text, j + len(r"\sect"), 2) if slug != "overview" else read_groups(D.text, j + len(r"\ovsec"), 2)
            nxt = D.text.find("\n\n", j2 + 1)
            para = D.text[j2:nxt if nxt > 0 else j2 + 600]
            b0 = next((b for b in D.blocks if b["start"] >= j2), None)
            if b0 is not None and b0["start"] < j2 + len(para):
                para = D.text[j2:b0["start"]]
            if not re.search(r"\bThroughout\b|\bIn this section\b|\bthroughout this section\b|\bFrom now on\b", para):
                continue
            cid = f"conv:{slug}:sec:{s['label']}"
            c = make_convention(cid, {"kind": "section", "doc": slug, "pos": D.pos, "chapter": meta.get("chapter"),
                                      "section": s["label"], "section_index": si},
                                f"Section {s.get('number') or ''} {s['title']}".strip(),
                                make_site(D, s["label"] if slug != "overview" else None, "section", "section head", off=s["start"]),
                                para, [dict(i, off=None) for i in introductions(para, D)])
            c["parent"] = note_conv_id
            c["nested_in"] = [f"conv:{slug}:{lab}" for lab in setting_refs(para)]
            conv[cid] = c
        # who cites each Setting
        setting_labels = {b["label"]: f"conv:{slug}:{b['label']}" for b in D.settings if b["label"]}
        for b in D.blocks:
            if b["env"] in ("setting", "conventions"):
                continue
            text = D.text[b["body_start"]:b["body_end"]]
            if b["env"] == "proof" and b.get("proof_of") is not None:
                continue
            refs = set(re.findall(r"\\ref\{([^}]+)\}", text)) & set(setting_labels)
            if slug == "overview":
                refs = {lab for lab, cid in setting_labels.items() if re.search(r"Settings?\s+(?:\d\s+and\s+)?%s\b" % re.escape(conv[cid]["title"].split()[1]) if len(conv[cid]["title"].split()) > 1 else r"$^", text)}
            b["cites"] = sorted(setting_labels[l] for l in refs)
            for cid in b["cites"]:
                conv[cid]["cited_by"].append({"doc": slug, "block": b["idx"], "label": b["label"], "title": b.get("title")})
        for b in D.blocks:
            if b["env"] == "proof" and b.get("proof_of") is not None:
                b["cites"] = D.blocks[b["proof_of"]].get("cites", [])
        for cid, c in list(conv.items()):
            if c["scope"].get("doc") == slug and c["scope"]["kind"] == "section":
                for nid in c["nested_in"]:
                    if nid in conv:
                        conv[nid]["cited_by"].append({"doc": slug, "section": c["scope"]["section"], "via": cid})
    for c in conv.values():
        c["nested_in"] = [x for x in c.get("nested_in", []) if x in conv]
    G.nodes.update(conv)

    # ------------------------------------------------------------------ in-scope edges
    for cid, c in conv.items():
        if c.get("parent") and c["parent"] in conv:
            G.edge("in-scope", cid, c["parent"], basis="nesting of scopes")
        for nid in c.get("nested_in", []):
            G.edge("in-scope", cid, nid, basis="cites the Setting")
    note_fix = defaultdict(dict)                         # doc -> canon -> convention id (the first that fixes it)
    for cid, c in conv.items():
        d = c["scope"].get("doc")
        if d:
            for f in c["fixes"]:
                note_fix[d].setdefault(f["canon"], cid)
    for nid, nd in list(G.nodes.items()):
        if nd["type"] == "letter":
            sc = nd["scope"]
            if sc["kind"] == "note":
                cid = note_fix.get(sc["doc"], {}).get(nd["canon"])
                G.edge("in-scope", nid, cid or f"conv:{sc['doc']}:note", basis="introduced by the convention" if cid else "scope of the note")
            elif sc["kind"] == "global":
                G.edge("in-scope", nid, "conv:global:memory", basis="letter table")
            elif sc["kind"] == "chapter":
                G.edge("in-scope", nid, f"conv:chapter:{sc['chapter']}", basis="letter table")
            elif sc["kind"] == "unit":
                G.edge("in-scope", nid, f"conv:unit:{'/'.join(sc['units'])}", basis="letter table")
        elif nd["type"] == "definition":
            for s in nd["sites"]:
                D = alldocs.get(s["doc"])
                if D is None or s.get("block") is None:
                    continue
                for cid in D.blocks[s["block"]].get("cites", []):
                    G.edge("in-scope", nid, cid, basis="its statement cites the Setting", doc=s["doc"])
                if D.blocks[s["block"]]["env"] == "setting":
                    G.edge("in-scope", nid, f"conv:{s['doc']}:{D.blocks[s['block']]['label']}", basis="set inside the Setting", doc=s["doc"])

    # ------------------------------------------------------------------ derived forms
    # A note macro whose body is an expression of other defined symbols and standard operators only (\lx{D} =
    # \log x(D)) needs no place of its own: it is set where its constituents are.
    STD_OPS = r"\\(?:log|exp|sqrt|frac|tfrac|dfrac|cdot|lvert|rvert|lVert|rVert|bar|overline|hat|widehat|tilde|left|right|big|Big|bigl|bigr|Bigl|Bigr|mid|#|sum|prod|min|max|le|ge|in|times|otimes|oplus|circ|ast|star|dagger|prime|operatorname\{(?:rk|deg|ord|Nm|Tr|tr|det|dim|log)\})"
    for nid, nd in G.nodes.items():
        if nd["type"] != "definition" or nd.get("origin") != "tex":
            continue
        cons = set()
        derived = True
        for f in nd["forms"]:
            D = alldocs.get(f["doc"])
            body = f.get("tex") or ""
            inner = [n for n in invoked(body) if (f["doc"], n) in G.macro_node and G.macro_node[(f["doc"], n)] != nid]
            if not inner:
                derived = False
                break
            rest = body
            for n in inner:
                d = D.macros.get(n) if D else None
                k = (d or {}).get("nargs", 0)
                rest = re.sub(r"\\%s(?![A-Za-z])" % re.escape(n) + r"(?:\s*\{(?:[^{}]|\{[^{}]*\})*\}){0,%d}" % k, " ", rest)
                cons.add(G.macro_node[(f["doc"], n)])
            rest = re.sub(STD_OPS, " ", rest)
            rest = re.sub(r"#\d", " ", rest)
            if re.search(r"[A-Za-z]", re.sub(r"\\[A-Za-z]+", " ", rest)) or re.search(r"\\(?!,|;| )[A-Za-z]+", rest):
                derived = False
                break
        if derived and cons:
            nd["derived_of"] = sorted(cons)

    # ------------------------------------------------------------------ uses edges
    # (a) the TeX of a form invokes other notations
    tex_pairs = set()
    for nid, nd in list(G.nodes.items()):
        if nd["type"] != "definition":
            continue
        for f in nd["forms"]:
            for n in invoked(f.get("tex") or ""):
                tgt = G.macro_node.get((f["doc"], n))
                if tgt and tgt != nid:
                    G.edge("uses", nid, tgt, basis="tex", doc=f["doc"])
                    tex_pairs.add((nid, tgt))
    # (b) the text of the one place where a symbol is defined (its definitional site: the statement of its owning
    # note, else its first defining occurrence in a definition or in prose), cut into segments at the first
    # occurrence of each symbol defined there; a symbol uses the defined symbols that its segment invokes
    defsite = {}
    for nid, nd in G.nodes.items():
        if nd["type"] != "definition":
            continue
        cands = [s for s in nd["sites"] if s["role"] == "defined" and s.get("block") is not None]
        cands = cands or [s for s in nd["sites"] if s["role"] == "defined-here"]
        cands = cands or [s for s in nd["sites"] if s["role"] == "recalled" and s.get("block") is not None]
        if cands:
            s0 = min(cands, key=lambda s: (s["pos"], s.get("line") or 0))
            defsite[nid] = s0
            s0["definitional"] = True
    for slug, D in notes.items():
        by_block = defaultdict(list)
        prose = []
        for nid, s in defsite.items():
            if s["doc"] != slug:
                continue
            if s.get("block") is not None:
                by_block[s["block"]].append(nid)
            elif s.get("off") is not None:
                prose.append((nid, s["off"]))
        for nid, off in prose:                           # a definition in prose: the sentence it stands in
            a = max(D.text.rfind(". ", 0, off), D.text.rfind("\n\n", 0, off), D.begin)
            e1 = [x for x in (D.text.find(". ", off), D.text.find("\n\n", off)) if x > 0]
            e = min(e1) if e1 else off + 300
            for u in D.uses:
                if a <= u["off"] < e:
                    tgt = G.macro_node.get((slug, u["macro"]))
                    if tgt and tgt != nid and (tgt, nid) not in tex_pairs:
                        G.edge("uses", nid, tgt, basis="text", doc=slug)
        occ = defaultdict(list)
        for u in D.uses:
            nid = G.macro_node.get((slug, u["macro"]))
            if nid:
                bi = D.block_at(u["off"])
                if bi is not None:
                    occ[bi].append((u["off"], nid))
        for bi, defined in by_block.items():
            b = D.blocks[bi]
            if b["env"] in ("lemma", "proposition", "corollary", "theorem", "remark", "example", "proof") and not b.get("box"):
                pass
            rows = sorted(occ.get(bi, []))
            firsts = {}
            for off, nid in rows:
                if nid in defined and nid not in firsts:
                    firsts[nid] = off
            order = sorted(firsts.items(), key=lambda kv: kv[1])
            for nid in defined:
                if nid not in firsts:
                    firsts[nid] = None
            seg_starts = [off for _, off in order]
            seg_ids = [nid for nid, _ in order]
            pre_block = [nid for off, nid in rows if not seg_starts or off < seg_starts[0]]
            for off, nid in rows:
                if seg_starts and off >= seg_starts[0]:
                    import bisect
                    k = bisect.bisect_right(seg_starts, off) - 1
                    owner = seg_ids[k]
                    if nid != owner and (nid, owner) not in tex_pairs and \
                            (firsts.get(nid) is None or firsts[nid] < seg_starts[k] or nid not in defined):
                        G.edge("uses", owner, nid, basis="text", doc=slug, block=None)
            for owner in seg_ids or defined:
                for nid in pre_block:
                    if nid != owner and nid not in defined and (nid, owner) not in tex_pairs:
                        G.edge("uses", owner, nid, basis="text", doc=slug)
    # (c) Lean: the type and the value of a constant use other constants of the graph
    lean_nodes = {nd["lean"]["name"]: nid for nid, nd in G.nodes.items() if nd["type"] == "definition" and nd.get("lean")}
    for name, nid in lean_nodes.items():
        tu, vu = lean.deps.get(name, ([], []))
        for kind, lst in (("lean-type", tu), ("lean-value", vu)):
            for u in lst:
                tgt = lean_nodes.get(u)
                if tgt and tgt != nid:
                    G.edge("uses", nid, tgt, basis=kind)

    def dkey(nid):
        s0 = defsite.get(nid)
        return (s0["pos"], s0.get("line") or 0) if s0 else None
    for e in G.edges:
        if e["type"] == "uses" and ("text" in e["basis"] or "tex" in e["basis"]):
            a, b = dkey(e["from"]), dkey(e["to"])
            if a is not None and b is not None and b > a:
                e["forward"] = True

    # ------------------------------------------------------------------ abbreviates: light forms in the text now
    light = {}
    for nid, nd in list(G.nodes.items()):
        if nd["type"] != "definition":
            continue
        for f in nd["forms"]:
            st = (f.get("slot_check") or {}).get("state")
            if st == "fewer":
                lid = "light:" + f["id"][5:]
                D = alldocs[f["doc"]]
                miss = f["slot_check"].get("missing") or []
                lic = []
                for m in miss:
                    cm = canon(uni_to_tex(m))
                    for cid, c in conv.items():
                        if c["scope"].get("doc") == f["doc"] and any(x["canon"] == cm for x in c["fixes"]):
                            lic.append(cid)
                light[lid] = {"type": "definition", "id": lid, "origin": "light form", "kind": "light form",
                              "anchor": anchor("v", lid), "lean": None, "of": nid, "doc": f["doc"], "macro": f["macro"],
                              "tex": f["tex"], "drops": miss, "licensed_by": sorted(set(lic)),
                              "forms": [], "sites": [], "meanings": [], "no_notation": []}
                G.edge("abbreviates", lid, nid, basis="notation with fewer slots than Lean's explicit arguments",
                       convention=(sorted(set(lic)) or [None])[0], doc=f["doc"])
    G.nodes.update(light)
    # letters that abbreviate a full form: the notation lists ("it abbreviates $a(D)$") and the components a
    # Setting names ("with components $x$, $x_1$, …"), matched to a form whose head is the letter
    head_index = defaultdict(set)
    for nid, nd in G.nodes.items():
        if nd["type"] == "definition" and nd.get("origin") in ("lean", "tex"):
            for f in nd["forms"]:
                h = canon(f.get("head") or "")
                st = [x for x in (f.get("slot_tex") or []) if x]
                if h and letter_like(h) and st:
                    head_index[h].add((nid, tuple(st)))
    G.head_index = head_index
    for nid, nd in list(G.nodes.items()):
        if nd["type"] != "letter" or nd["scope"]["kind"] != "note":
            continue
        doc = nd["scope"]["doc"]
        for mn in nd["meanings"]:
            for a in mn.get("abbrev") or []:
                hits = FM.find(canon(a["full"]))
                if hits:
                    cid = f"conv:{doc}:abbr:{nd['canon']}"
                    if cid not in G.nodes:
                        G.nodes[cid] = make_convention(cid, {"kind": "section" if a.get("scope") else "note", "doc": doc,
                                                             "pos": nd["scope"].get("pos"), "chapter": nd["scope"].get("chapter"),
                                                             "text_scope": a.get("scope")},
                                                       f"{nd['symbol']} abbreviates {a['full']}" + (f" ({a['scope']})" if a.get("scope") else ""),
                                                       mn and {"doc": doc, "page": mn.get("page"), "line": mn.get("line")}, "",
                                                       [{"canon": nd["canon"], "sym": nd["symbol"], "gloss": "abbreviates " + a["full"]}])
                        G.nodes[cid]["parent"] = f"conv:{doc}:note"
                        G.edge("in-scope", cid, f"conv:{doc}:note", basis="nesting of scopes")
                    G.edge("abbreviates", nid, hits[0][2], basis="the notation list says so", convention=cid, doc=doc)
        for cid, c in conv.items():
            if c["scope"].get("doc") != doc or c["scope"]["kind"] not in ("setting", "section"):
                continue
            if not any(f["canon"] == nd["canon"] and f.get("how") == "components" for f in c["fixes"]):
                continue
            fixed = {f["canon"] for f in c["fixes"]}
            for tgt, st in head_index.get(nd["canon"], ()):
                if all(x in fixed for x in st):
                    G.edge("abbreviates", nid, tgt, basis="a component named by the Setting; head of the form", convention=cid, doc=doc)
    abbreviation_conventions(G, alldocs, FM, conv, head_index)
    return conv, alldocs


MATHG = r"(?:\$[^$]+\$|\\m\{(?:[^{}]|\{[^{}]*\})*\})"
MLIST = r"%s(?:\s*(?:,|and|,\s*and)\s*~?%s)*" % (MATHG, MATHG)
ABBR_A = re.compile(r"(?:[Ww]e\s+)?\babbreviate\s+(?P<list>%s)" % MLIST)
ABBR_B = re.compile(r"(?P<lhs>%s)\s+abbreviates?\s+(?P<rhs>%s)" % (MLIST, MLIST))
BARE = re.compile(r"written with bare letters:\s*(?P<list>[^.]*)\.")


def _groups(lst: str) -> list[str]:
    return [g[0] or g[1] for g in re.findall(r"\$([^$]+)\$|\\m\{((?:[^{}]|\{[^{}]*\})*)\}", lst)]


def abbreviation_conventions(G: Graph, alldocs: dict, FM, conv: dict, head_index: dict):
    """The light forms the notes write now: 'we abbreviate $b=\\bS{S}$', '$N$, $b$ abbreviate …', 'the components
    of the record $D$ are written with bare letters: …'. Each becomes a convention with abbreviates edges."""
    for slug, D in alldocs.items():
        if slug == "overview":
            continue
        t = D.text
        found = []
        for m in ABBR_A.finditer(t, D.begin, D.back_start):
            pairs = []
            for g in _groups(m.group("list")):
                for part in split_top(g, ","):
                    if "=" in part:
                        a, b = part.split("=", 1)
                        pairs.append((a.strip(), b.strip()))
            found.append((m.start(), pairs, "we abbreviate"))
        for m in ABBR_B.finditer(t, D.begin, D.back_start):
            lhs, rhs = _groups(m.group("lhs")), _groups(m.group("rhs"))
            lhs = [x for g in lhs for x in split_top(g, ",")]
            rhs = [x for g in rhs for x in split_top(g, ",")]
            if len(lhs) > len(rhs):
                lhs = lhs[-len(rhs):]                   # '… $S\in…$, and $N$, $b$ abbreviate …': the list just before
            if len(lhs) == len(rhs):
                found.append((m.start(), list(zip(lhs, rhs)), "abbreviates"))
        for m in BARE.finditer(t, D.begin, D.back_start):
            letters = [x for g in _groups(m.group("list")) for x in split_top(g, ",")]
            found.append((m.start(), [(x, None) for x in letters], "written with bare letters"))
        for off, pairs, how in found:
            if not pairs:
                continue
            bi = D.block_at(off)
            si = D.section_at(off)
            sec = D.sections[si]["label"] if si is not None else None
            b = D.blocks[bi] if bi is not None else None
            sk = "setting" if b is not None and b["env"] == "setting" else "block" if b is not None else "section"
            cid = f"conv:{slug}:abbrev:{D.line(off)}"
            title = {"setting": "Setting " + (b.get("number") or "") if b else "", "block": (b.get("title") or b["env"]) if b else "",
                     "section": "Section " + (D.sections[si].get("number") or "") if si is not None else ""}[sk]
            fixes, licenses = [], []
            fixed_here = set()
            for cc in conv.values():
                if cc["scope"].get("doc") == slug and cc["scope"]["kind"] in ("setting", "note", "section"):
                    fixed_here |= {f["canon"] for f in cc["fixes"]}
            for lhs, rhs in pairs:
                L = canon(lead_symbol(lhs), D.zero_ary)
                if not letter_like(L):
                    continue
                tgt = None
                if rhs:
                    for n in invoked(rhs):
                        if (slug, n) in G.macro_node:
                            tgt = G.macro_node[(slug, n)]
                            break
                    if tgt is None:
                        hits = FM.find(canon(rhs, D.zero_ary))
                        tgt = hits[0][2] if hits else None
                else:
                    for nid, st in head_index.get(L, ()):
                        if all(x == "D" for x in st):
                            tgt = nid
                            break
                fixes.append({"canon": L, "sym": lead_symbol(lhs), "gloss": ("abbreviates " + rhs) if rhs else "a component written with a bare letter",
                              "node": tgt})
                if tgt:
                    licenses.append({"letter": L, "full": rhs or G.nodes[tgt]["forms"][0]["tex"] if G.nodes[tgt].get("forms") else rhs,
                                     "node": tgt})
            if not fixes:
                continue
            parent = conv.get(f"conv:{slug}:sec:{sec}") and f"conv:{slug}:sec:{sec}" or f"conv:{slug}:note"
            if sk == "setting" and b.get("label") and f"conv:{slug}:{b['label']}" in conv:
                parent = f"conv:{slug}:{b['label']}"
            c = make_convention(cid, {"kind": sk if sk != "block" else ("proof" if b["env"] == "proof" else "statement"),
                                      "doc": slug, "pos": D.pos, "chapter": D.meta.get("chapter"), "section": sec,
                                      "block": bi, "label": b.get("label") if b else None},
                                f"Abbreviations ({how}) — {title}".strip(" —"), make_site(D, None, "convention", how, off=off),
                                t[max(D.begin, off - 80):off + 300], fixes, how=how)
            c["licenses"] = licenses
            c["parent"] = parent
            G.nodes[cid] = c
            conv[cid] = c
            G.edge("in-scope", cid, parent, basis="nesting of scopes")
            for f in fixes:
                lid = f"let:{slug}:{f['canon']}"
                if lid not in G.nodes:
                    G.nodes[lid] = {"type": "letter", "id": lid, "symbol": f["sym"], "canon": f["canon"], "base": base_letter(f["canon"]),
                                    "scope": {"kind": "note", "doc": slug, "pos": D.pos, "chapter": D.meta.get("chapter")},
                                    "meanings": [], "lean_names": [], "anchor": anchor("l", f"{slug}:{f['canon']}"),
                                    "site": {"doc": slug, "pos": D.pos, "line": D.line(off)}, "unlisted": True}
                G.nodes[lid]["meanings"].append({"text": f["gloss"], "source": "abbreviation convention", "doc": slug,
                                                 "pos": D.pos, "line": D.line(off), "secondary": True, "scope_text": title,
                                                 "convention": cid})
                G.edge("in-scope", lid, cid, basis="introduced by the convention")
                if f.get("node"):
                    G.edge("abbreviates", lid, f["node"], basis=how, convention=cid, doc=slug)


# =============================================================================================== output

def doc_record(meta: dict, D) -> dict:
    r = dict(meta)
    r["sections"] = [{"label": s["label"], "title": s["title"], "number": s.get("number"), "page": s.get("page"),
                      "dest": s.get("dest"), "line": D.line(s["start"]), "kind": s["kind"]} for s in D.sections]
    r["blocks"] = [{"idx": b["idx"], "env": b["env"], "label": b.get("label"), "labels": b.get("labels"), "title": b.get("title"),
                    "number": b.get("number"), "page": b.get("page"), "dest": b.get("dest"), "line": D.line(b["start"]),
                    "line_end": D.line(b["end"]), "section": b.get("section"), "proof_of": b.get("proof_of"),
                    "cites": b.get("cites", []), "box": bool(b.get("box"))} for b in D.blocks]
    r["front_end_line"] = D.line(D.first_sect)
    r["back_start_line"] = D.line(D.back_start) if D.back_start < D.end else None
    r["notation_line"] = D.line(D.notation_start) if D.notation_start < D.end else None
    r["notation_page"] = (D.head_pages or {}).get("Notation")
    r["macro_count"] = Counter(d["class"] for d in D.macros.values())
    r["labels"] = {k: D.line(v) for k, v in D.label_pos.items()}
    r["zero_ary"] = dict(D.zero_ary)
    return r


def clean_site(s: dict) -> dict:
    return {k: v for k, v in s.items() if k != "off" and v is not None}


def run(cfg: "_config.Config") -> int:
    global CFG
    CFG = cfg
    WS, export, out = cfg.ws, cfg.export, cfg.out
    G = build(WS, export)
    conv, alldocs = finish(G, WS, export)
    rb = jload(WS / "readback.json") or {}
    art = rb.get("artifact", {})
    nodes = {}
    for nid in sorted(G.nodes):
        nd = dict(G.nodes[nid])
        if "sites" in nd:
            nd["sites"] = [clean_site(s) for s in sorted(nd["sites"], key=lambda s: (s.get("pos", 99), s.get("line") or 0))]
        if nd["type"] == "definition":
            uses = G.uses.get(nid, [])
            if nd.get("origin") == "tex":
                nd["wrapper"] = not any(has_name(canon(f.get("head") or "")) for f in nd.get("forms", []))
            nd["use_count"] = len(uses)
            nd["use_by_chapter"] = dict(Counter(G.docs[r[0]]["chapter"] for r in uses))
            nd["hand_count"] = sum(1 for r in uses if len(r) > 9 and r[9] == "hand")
            ins = [s for s in nd.get("sites", []) if s.get("role") == "defined"]
            nd["primary_site"] = nd["sites"].index(ins[0]) if ins else (0 if nd.get("sites") else None)
            nd["first_site"] = 0 if nd.get("sites") else None
            for f in nd.get("forms", []):
                f.pop("comment", None) if not f.get("comment") else None
        nodes[nid] = nd
    sources = {
        "notes": "notes/<slug>/<slug>.tex (with the files it inputs), spec.json, concordance.json, reader.json, build/<slug>.aux",
        "reading_order": {"path": "book_outline.outline", "source": outline(WS)["source"]},
        "overview": ({"path": str(cfg.overview.relative_to(WS)) if WS in cfg.overview.parents else str(cfg.overview),
                      "sha256": sha256(cfg.overview)} if cfg.overview is not None and cfg.overview.exists() else None),
        "letters": {"kind": G.letters_source["kind"], "path": G.letters_source["path"],
                    "sha256": sha256(Path(G.letters_source["path"])) if G.letters_source["path"] else None,
                    "items": len(G.memory_items)},
        "handout_pages": f"{cfg.handout_dir.name}/{cfg.book_name}.aux, .toc (when built)",
        "signatures": ({"path": str(G.lean.path), "sha256": sha256(G.lean.path), "lean_version": G.lean.version,
                        "project_constants": len(G.lean.by_name)} if G.lean.present else None),
        "dependencies": ({"path": str(G.lean.deps_path), "sha256": sha256(G.lean.deps_path),
                          "constants": len(G.lean.deps)} if G.lean.deps_path is not None and G.lean.deps_path.exists() else None),
        "shared_notation_table": {"path": "notes/notation.json", "present": (WS / "notes" / "notation.json").exists()},
    }
    docs_out = []
    for meta in G.docs:
        D = alldocs.get(meta["doc"])
        docs_out.append(doc_record(meta, D) if D is not None else meta)
    tcount = Counter(n["type"] for n in nodes.values())
    ecount = Counter(e["type"] for e in G.edges)
    dag = {"schema": "readback/notation-dag/1",
           "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "artifact": {"repository": art.get("repository") or art.get("repo") or art.get("url"),
                        "edition": art.get("edition") or rb.get("name"), "commit": art.get("commit")},
           "lean_data": bool(G.lean.present),
           "sources": sources,
           "counts": {"docs": len(G.docs), "notes": sum(1 for d in G.docs if d["kind"] == "note"),
                      "nodes": dict(tcount), "edges": dict(ecount),
                      "definition_origins": dict(Counter(n.get("origin") for n in nodes.values() if n["type"] == "definition")),
                      "uses": sum(len(v) for v in G.uses.values()), "hand_written_uses": G.hand_rows,
                      "seconds": round(time.time() - G.clock0, 1)},
           "chapters": G.chapters, "docs": docs_out, "nodes": nodes, "edges": G.edges}
    uses = {"schema": "readback/notation-uses/1", "generated": dag["generated"],
            "fields": ["pos", "line", "region (F front, B body, N notation list, K back matter)", "section index",
                       "block index", "arguments written", "arguments of the macro", "arguments (TeX, cut at 48 characters)",
                       "macro (null when written by hand)", "how (absent: through the macro; 'hand': written by hand)"],
            "rows": {nid: rows for nid, rows in sorted(G.uses.items())}}
    out.mkdir(parents=True, exist_ok=True)
    (out / "dag.json").write_text(json.dumps(dag, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / "uses.json").write_text(json.dumps(uses, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if not G.lean.present:
        print("extract: no export directory with signatures.json.gz: no Lean full forms (I5 cannot compare slots, "
              "I3 knows the explicit arguments only from the notes' specs)")
    print(f"extract: {len(G.docs)} texts ({dag['counts']['notes']} notes and the overview); nodes "
          + ", ".join(f"{v} {k}s" for k, v in sorted(tcount.items())) + "; edges "
          + ", ".join(f"{v} {k}" for k, v in sorted(ecount.items()))
          + f"; {dag['counts']['uses']} uses ({G.hand_rows} written by hand); {dag['counts']['seconds']} s")
    print(f"  wrote {out / 'dag.json'} ({(out / 'dag.json').stat().st_size // 1024} KiB) and {out / 'uses.json'} "
          f"({(out / 'uses.json').stat().st_size // 1024} KiB)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="notation extract", description=__doc__.split("\n\n")[0])
    _config.add_arguments(ap)
    a = ap.parse_args(argv)
    return run(_config.load(a))


if __name__ == "__main__":
    sys.exit(main())
