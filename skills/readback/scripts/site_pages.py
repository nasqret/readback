"""The static site of a Readback workspace. Called by `rb.py site`.

The site reads like a book with three ways in:

* by chapter: the front page lists the chapters of the book and a chapter page its units and their notes in reading
  order; both come from book_outline.outline(ws) (readback.json "book", else the handout's builder, else one chapter
  per unit with notes); the units of the background library stand apart;
* reading mode, per note: the PDF of the note drawn in the page by PDF.js, its statements and LEAN lines clickable
  on the pages, and beside it, for the chosen statement, its structured proof and its Lean text;
* proof mode, per declaration: the tree of the structured proof beside the Lean declaration, the chosen step's
  lines marked.

The mathematics of step claims, proof summaries and member texts comes from the optional typeset overlay
<overlay dir>/<unit>.json (default book/site/claims-tex; readback.json "site": {"overlay": DIR}) when an entry exists,
renders with KaTeX and keeps every word of four or more letters of its original; without an overlay, or for an entry
that does not pass, the original plain text is shown. KaTeX draws the formulas in the browser, so a page carries only
their TeX (build-time HTML would make the site several times larger). `claims_overlay.py` checks and polishes overlays.

Optional settings, readback.json "site": {"overlay": DIR, "stamp": FILE, "lede": TEXT}. An edition stamp (FILE, default
stamp.json in the workspace) is copied to the site root, where the page script reads it. `declarations.json` is always
written (schema readback/declarations/1).

Standard library only. Poppler (`pdfinfo`, `pdftotext`) places the statements on the pages and node checks the
overlay's formulas; without them the site is still built and says what it could not do. PDF.js, KaTeX and the fonts
are vendored in assets/site/vendor/ of the skill (tools/site/vendor/ of a workspace) with their licences; no page asks
the network for anything. PDF.js needs the site to be served over http (the README of the site says how); from a file
the reader shows the browser's own PDF viewer instead.
"""
from __future__ import annotations

import collections
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from book_outline import outline
from source_ranges import STATEMENT_RECEIPTS, SourceFile, module_path, quotation_bounds, read_statement_index

STATE = {"note": "note and structured proofs", "proofs": "structured proofs, checked",
         "dossier": "dossier, not yet checked", "unread": "not read yet"}
KEYWORDS = set("""theorem lemma def abbrev instance structure inductive class where namespace end open import mutual
private protected noncomputable by have show suffices obtain intro intros exact apply cases rcases induction with fun
match at simp simpa rw rewrite omega decide constructor refine rfl example variable section deriving if then else let
do return in from calc termination_by decreasing_by unfold exists use rename_i trivial contradiction exfalso next case
all_goals any_goals first try repeat set_option attribute macro syntax notation infix infixl infixr prefix postfix
universe axiom opaque partial unsafe native_decide classical""".split())
TOKEN = re.compile(r'(?P<lc>--.*)|(?P<st>"(?:\\.|[^"\\])*"?)|(?P<id>[^\W\d][\w\'!?]*(?:\.[^\W\d][\w\'!?]*)*)|(?P<o>.)', re.S)
MATH = re.compile(r"\$\$([\s\S]+?)\$\$|(?<!\\)\$((?:\\\$|[^$])+?)(?<!\\)\$")    # the overlay's gate finds formulas so
WORD = re.compile(r"[A-Za-z]{4,}")
DEFINITIONS = {"def", "abbrev", "structure", "class", "inductive", "instance", "opaque"}
A4 = (595.276, 841.89)
HERE = Path(__file__).resolve().parent
# the site's own files: assets/site/ of the skill, tools/site/ of a workspace
ASSETS = next((d for d in (HERE.parent / "assets" / "site", HERE / "site") if d.is_dir()), HERE / "site")
DEFAULT_OVERLAY = "book/site/claims-tex"
# the proof in layers (layers.py) is built into <site>/layers when its page is installed beside these tools
LAYERS = next((d for d in (HERE.parent / "assets" / "layers", HERE / "layers") if (d / "layers.js").is_file()), None)
esc = html.escape


# ------------------------------------------------------------------------------------------------ small helpers
def jload(p: Path, default=None):
    """A JSON file, or `default` when it is missing or (being written by another agent) not valid JSON."""
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else default
    except (OSError, ValueError, RecursionError):
        return default


def slug(s) -> str:
    return re.sub(r"[^\w.-]+", "-", str(s)).strip("-") or "x"         # letters of any alphabet stay


def distinct(names) -> dict:
    """A slug for each name, no two alike: `case one` and `case-one` must not share an anchor or a file."""
    taken, out = set(), {}
    for n in names:
        base = k = slug(n)
        i = 2
        while k in taken:
            k, i = f"{base}-{i}", i + 1
        taken.add(k)
        out[n] = k
    return out


def text(x) -> str:
    return x if isinstance(x, str) else ""


def pair(x):
    """Two line numbers, first not after last; anything else is None."""
    ok = isinstance(x, list) and len(x) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in x) and 1 <= x[0] <= x[1]
    return [x[0], x[1]] if ok else None


def many(n: int, word: str, plural: str = "") -> str:
    return f"{n:,} {word}" if n == 1 else f"{n:,} {plural or word + 's'}"


def span(a: int, b: int) -> str:
    return f"lines {a}–{b}" if b > a else f"line {a}"


def name_html(name) -> str:
    """A Lean name that may break after a dot and nowhere else."""
    return esc(name or "(anonymous)").replace(".", ".<wbr>")      # an anonymous declaration (an instance, say) has no name


def short(name) -> str:
    return (name or "(anonymous)").rsplit(".", 1)[-1]


def tool(*cmd: str) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def clean_unit(D):
    """A dossier as the pages may use it: the fields they read, each of the type they expect. What a dossier holds
    is written by another agent; a field of the wrong shape is dropped here and cannot break a page."""
    if not isinstance(D, dict):
        return None
    rows = lambda key: [x for x in D.get(key) if isinstance(x, dict)] if isinstance(D.get(key), list) else []   # noqa: E731
    return {"summary": text(D.get("summary")), "title": text(D.get("title")),
            "members": [{"id": m["id"], "text": text(m.get("text")), "triage": text(m.get("triage")),
                         **{k: m[k] for k in (*STATEMENT_RECEIPTS, "statement_lines", "sha256", "file_sha256") if k in m},
                         "case_readings": [{"lean": text(c.get("lean")), "text": text(c.get("text"))} for c in m["case_readings"] if isinstance(c, dict)]
                         if isinstance(m.get("case_readings"), list) else []} for m in rows("members") if isinstance(m.get("id"), str)],
            "imports": [{"id": text(i.get("id")), "name": text(i.get("name")), "unit": text(i.get("unit")) if not isinstance(i.get("unit"), int) else str(i["unit"]),
                         "text": text(i.get("text"))} for i in rows("imports")],
            "ambient_inputs": [{"name": text(x.get("name")), "text": text(x.get("text"))} for x in rows("ambient_inputs")]}


def clean_proof(P):
    if not isinstance(P, dict) or not isinstance(P.get("declaration"), str) or not isinstance(P.get("steps"), list):
        return None
    steps = []
    for st in P["steps"]:
        if not isinstance(st, dict) or not isinstance(st.get("id"), str) or pair(st.get("lines")) is None:
            continue
        sr = st.get("simp_reading")
        steps.append({"id": st["id"], "parent": st.get("parent") if isinstance(st.get("parent"), str) else None, "kind": text(st.get("kind")) or "step",
                      "claim": text(st.get("claim")), "lines": pair(st["lines"]), "head_lines": pair(st.get("head_lines")), "typed_fact": text(st.get("typed_fact")),
                      "uses": [x for x in st["uses"] if isinstance(x, str) or (isinstance(x, dict) and isinstance(x.get("step") or x.get("decl"), str))]
                      if isinstance(st.get("uses"), list) else [],
                      "ambient_uses": [x for x in st["ambient_uses"] if isinstance(x, str)] if isinstance(st.get("ambient_uses"), list) else [],
                      "simp_reading": {"text": text(sr.get("text")), "label": text(sr.get("label")) or "heuristic"} if isinstance(sr, dict) else None})
    return {"declaration": P["declaration"], "summary": text(P.get("summary")), "steps": steps, "dropped": len(P["steps"]) - len(steps)}


def highlight(lines: list[str]) -> list[str]:
    """Lean lines as HTML: comments (also over several lines) as <i>, keywords as <b> (the HTML element for keywords;
    the style sheet gives both a colour only), strings, `sorry`. The text is never changed."""
    out, depth = [], 0
    for ln in lines:
        parts, i = [], 0
        while i < len(ln):
            if depth or ln.startswith("/-", i):
                j = i
                while j < len(ln):
                    if ln.startswith("/-", j):
                        depth, j = depth + 1, j + 2
                    elif ln.startswith("-/", j):
                        depth, j = depth - 1, j + 2
                        if not depth:
                            break
                    else:
                        j += 1
                parts.append(f"<i>{esc(ln[i:j])}</i>")
                i = j
                continue
            m = TOKEN.match(ln, i)
            t, kind = m.group(0), m.lastgroup
            if kind == "id":
                parts.append(f'<span class="sr">{t}</span>' if t == "sorry" else f"<b>{t}</b>" if t in KEYWORDS else esc(t))
            elif kind == "lc":
                parts.append(f"<i>{esc(t)}</i>")
            elif kind == "st":
                parts.append(f'<span class="st">{esc(t)}</span>')
            else:
                parts.append(esc(t))
            i = m.end()
        out.append("".join(parts))
    return out


# ------------------------------------------------------------------------------------------------ prose and formulas
def code_spans(s: str) -> str:
    """Prose in which a name between backticks is Lean: escaped, the names set as code."""
    parts = s.split("`")
    if len(parts) % 2 == 0:                                   # an unmatched backtick stays a backtick
        parts[-2:] = [parts[-2] + "`" + parts[-1]]
    return "".join(f"<code>{name_html(p)}</code>" if i % 2 else esc(p) for i, p in enumerate(parts))


def formulas(s: str) -> list[tuple[str, bool]]:
    return [(m.group(1), True) if m.group(1) is not None else (m.group(2), False) for m in MATH.finditer(s)]


def rich(s: str, tex: bool = False) -> str:
    """A text of the reading as HTML: `code` spans as code and, in a typeset text, $…$ and $$…$$ left as TeX in a
    span that the page's script hands to KaTeX (the script also keeps a formula on one line with the characters that
    touch it, a comma after it or a bracket before it)."""
    if not tex:
        return code_spans(s)
    out, i = [], 0
    for m in MATH.finditer(s):
        out.append(code_spans(s[i:m.start()].replace("\\$", "$")))
        disp = m.group(1) is not None
        out.append(f'<span class="m{" d" if disp else ""}">{esc(m.group(1) if disp else m.group(2))}</span>')
        i = m.end()
    out.append(code_spans(s[i:].replace("\\$", "$")))
    return "".join(out)


class Overlay:
    """The typeset texts of <overlay dir>/<unit>.json (optional). An entry is used only when it exists, its formulas
    render with KaTeX (checked once for the whole site, through node), its delimiters balance, and it keeps every word
    of four or more letters of the original (the gate of `claims_overlay.py check`). Otherwise the original is shown."""

    def __init__(self, ws: Path, katex_js: Path | None, overlay_dir: str = DEFAULT_OVERLAY):
        self.data, self.bad, self.checked = {}, set(), False
        self.count = collections.Counter()
        d = ws / overlay_dir
        for f in sorted(d.glob("*.json")) if d.is_dir() else []:
            x = jload(f)
            if isinstance(x, dict) and isinstance(x.get("proofs", {}), dict) and isinstance(x.get("members", {}), dict):
                self.data[str(x.get("unit") or f.stem)] = x
        spans = sorted({sp for x in self.data.values() for s in self._strings(x) for sp in formulas(s)})
        if spans and katex_js and katex_js.is_file() and shutil.which("node"):
            script = ("const k=require(process.argv[1]);let s='';process.stdin.on('data',c=>s+=c);process.stdin.on('end',()=>{"
                      "const bad=[];JSON.parse(s).forEach(([t,d],i)=>{try{k.renderToString(t,{throwOnError:true,displayMode:d,strict:'ignore'})}"
                      "catch(e){bad.push(i)}});process.stdout.write(JSON.stringify(bad))});")
            try:
                r = subprocess.run(["node", "-e", script, str(katex_js)], input=json.dumps(spans), capture_output=True, text=True, timeout=600)
                if r.returncode == 0:
                    self.bad = {spans[i] for i in json.loads(r.stdout or "[]")}
                    self.checked = True
            except (OSError, subprocess.TimeoutExpired, ValueError):
                pass
        for k in ("typeset", "missing", "rejected"):             # the counts exist also when no overlay does
            self.count[k] += 0
        self.count["formulas"] = len(spans)
        self.count["formulas_failing"] = len(self.bad)

    @staticmethod
    def _strings(x):
        for rec in (x.get("proofs") or {}).values():
            if isinstance(rec, dict):
                if isinstance(rec.get("summary"), str):
                    yield rec["summary"]
                for s in (rec.get("steps") or {}).values() if isinstance(rec.get("steps"), dict) else []:
                    if isinstance(s, str):
                        yield s
        for s in (x.get("members") or {}).values():
            if isinstance(s, str):
                yield s
        if isinstance(x.get("dossier"), dict) and isinstance(x["dossier"].get("summary"), str):
            yield x["dossier"]["summary"]

    def _entry(self, unit: str, path: tuple):
        x = self.data.get(unit)
        for k in path:
            x = x.get(k) if isinstance(x, dict) else None
        return x if isinstance(x, str) else None

    def html(self, unit: str, path: tuple, original: str) -> str:
        """The text at `path` of the unit's overlay ("proofs", file, "steps", id), ("proofs", file, "summary") or
        ("members", id), as HTML; the original when the entry is missing or does not pass."""
        if not original:
            return ""
        s = self._entry(unit, path)
        if s is None:
            self.count["missing"] += 1
            return rich(original)
        stripped = s.replace("\\$", "")
        ok = (stripped.count("$") % 2 == 0 and s.count("`") % 2 == 0 and not any(sp in self.bad for sp in formulas(s))
              and all(w in s for w in set(WORD.findall(original))))
        if not ok:
            self.count["rejected"] += 1
            return rich(original)
        self.count["typeset"] += 1
        return rich(s, tex=True)


# ------------------------------------------------------------------------------------------------ the Lean text
class Source:
    """The Lean files of the artifact, read once, with their highlighted lines."""

    def __init__(self, root: Path, statement_index=None):
        self.root, self.raw, self.hl, self.files = root, {}, {}, {}
        self.statement_index = statement_index or {}

    def lines(self, file: str) -> list[str]:
        if file not in self.raw:
            p = self.root / file
            rows = p.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").split("\n") if p.is_file() else []
            if rows and rows[-1] == "":
                rows.pop()
            self.raw[file], self.hl[file] = rows, highlight(rows)
        return self.raw[file]

    def statement(self, decl: dict, member: dict):
        """The statement of a declaration: its first and last line, the quoted text when a receipt cuts it inside a
        line (else None), and whether it is the whole declaration."""
        file = decl["file"]
        indexed = self.statement_index.get(decl["id"])
        if indexed is not None or any(k in member for k in STATEMENT_RECEIPTS):
            if file not in self.files:
                self.files[file] = SourceFile(module_path(self.root, file).read_bytes())
            source = self.files[file]
            try:
                start, stop = quotation_bounds(source, decl, member, indexed)
            except ValueError as exc:
                raise ValueError(f"{decl['id']}: {exc}") from exc
            a, b = source.line_numbers(start, stop)
            rows = source.text[start:stop].replace("\r\n", "\n").split("\n")[:b - a + 1]
            return a, b, rows, (start, stop) == source.line_range(decl["lines"])
        a, b = decl.get("statement_lines") or decl["lines"]
        return a, b, None, [a, b] == decl["lines"]

    def box(self, file: str, a: int, b: int, *, ids: bool = False, excerpt=None, stmt=None, caption: str = "", label: str = "") -> str:   # noqa: ARG002
        """Lines a to b of a file, numbered by the style sheet (so that a copy does not take the numbers). `ids` gives
        every line the anchor L<n>; `stmt` marks the lines of the statement; `excerpt` replaces the text of the lines."""
        raw = self.lines(file)
        a, b = max(1, a), min(b, len(raw))
        colored = self.hl[file][a - 1:b] if excerpt is None else highlight(excerpt)
        rows = []
        for n, line in enumerate(colored, a):                 # a line is a child <span> of the code (the style sheet numbers it)
            rows.append("<span" + (f' id="L{n}"' if ids else "") + (' class="s"' if stmt and stmt[0] <= n <= stmt[1] else "") + f">{line}</span>")
        cap = caption or f"{file} · {span(a, b)}"
        return (f'<figure class="code" data-a="{a}" data-b="{b}"><figcaption>{esc(cap)}</figcaption>'          # the script adds Wrap and Copy
                f'<pre class="lean" tabindex="0"><code style="counter-reset:ln {a - 1}">{"".join(rows)}</code></pre></figure>')


# ------------------------------------------------------------------------------------------------ where things stand on a note's pages
def note_layout(pdf: Path, tex: Path, reader: dict) -> dict:
    """The pages of a note and where its statements and LEAN lines stand on them, as fractions of the page.

    `pdftotext -bbox` gives every word with a box as high as its font (ascender to descender): the word LEAN, set in
    6.3 pt, stands 9 pt high, a word of the body 15.5 pt. A LEAN line is that small word at the left edge followed by
    the smaller words of its line; the k-th one on the pages is the k-th `\\leanline` of the LaTeX source, which names
    its declarations. A statement starts at its named destination and ends with the first LEAN line after it that names
    one of its declarations and comes before the next statement, on its page or, when the statement is broken across
    a page, on the next; without such a line it is its first paragraph."""
    out = {"sizes": [], "items": [], "lean": [], "lean_in_tex": 0, "placed": 0, "matched": 0}
    info = tool("pdfinfo", "-f", "1", "-l", "100000", str(pdf))
    if info is None:
        return out
    sizes = {int(p): (float(w), float(h)) for p, w, h in re.findall(r"Page\s+(\d+) size:\s+([\d.]+) x ([\d.]+) pts", info)}
    m = re.search(r"^Pages:\s+(\d+)", info, re.M)
    npages = int(m.group(1)) if m else len(sizes)
    out["sizes"] = [sizes.get(p, A4) for p in range(1, npages + 1)]
    dests = {}
    num = lambda s: float(s) if re.fullmatch(r"-?[\d.]+", s) else None           # noqa: E731
    for m in re.finditer(r'^\s*(\d+) \[ (\w+)\s+([^\]]*?)\s*\] "(.*)"\s*$', tool("pdfinfo", "-dests", str(pdf)) or "", re.M):
        kind, nums = m.group(2), m.group(3).split()
        y = num(nums[1]) if kind == "XYZ" and len(nums) >= 2 else num(nums[0]) if kind in ("FitH", "FitBH") and nums else None
        dests[m.group(4)] = (int(m.group(1)), y)
    pages = [[(float(a), float(b), float(c), float(d), html.unescape(t)) for a, b, c, d, t in
              re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', pm)]
             for pm in re.findall(r"<page [^>]*>(.*?)</page>", tool("pdftotext", "-bbox", str(pdf), "-") or "", re.S)]
    pages += [[] for _ in range(npages - len(pages))]
    heights = collections.Counter(round(w[3] - w[1], 1) for ws in pages for w in ws if len(w[4]) >= 3 and w[4].isalpha())
    if not heights:
        return out
    hb = heights.most_common(1)[0][0]                          # the height of a word of the body text
    size = lambda p: out["sizes"][p - 1] if 1 <= p <= npages else A4               # noqa: E731

    def body(p):                                               # the words of the text block: no running head, no folio
        H = size(p)[1]
        return [w for w in pages[p - 1] if 0.055 * H < w[1] < 0.93 * H]

    def lines(p):
        """The lines of a page, top to bottom: [top, bottom] of words that overlap vertically."""
        rows = []
        for w in sorted(body(p), key=lambda w: w[1]):
            if rows and w[1] < rows[-1][1] - 2:
                rows[-1][1] = max(rows[-1][1], w[3])
            else:
                rows.append([w[1], w[3]])
        return rows

    # ---- the LEAN lines
    tags = [(p, i) for p, ws in enumerate(pages, 1) for i, w in enumerate(ws) if w[4] == "LEAN" and w[3] - w[1] < 0.75 * hb]
    if tags:
        edge = min(pages[p - 1][i][0] for p, i in tags)
        tags = [(p, i) for p, i in tags if pages[p - 1][i][0] - edge < 2]
    src = tex.read_text(encoding="utf-8", errors="replace").partition(r"\begin{document}")[2] if tex.is_file() else ""
    src = re.sub(r"(?<!\\)%.*", "", src)
    wanted = []
    for m in re.finditer(r"\\leanline\{", src):
        depth, j = 1, m.end()
        while j < len(src) and depth:
            depth += {"{": 1, "}": -1}.get(src[j], 0)
            j += 1
        wanted.append(re.findall(r"\\lean\{([^{}]+)\}", src[m.end():j]))
    out["lean_in_tex"] = len(wanted)
    bands = []
    for n, (p, i) in enumerate(tags, 1):
        ws = pages[p - 1]
        x0, top, x1, bot = ws[i][:4]
        for w in ws[i + 1:]:                                   # the words of the LEAN line: smaller than the body's
            if w[4] == "LEAN" or w[3] - w[1] >= 0.9 * hb or w[1] > bot + 0.6 * hb or w[3] < top - 3:
                break
            top, x1, bot = min(top, w[1]), max(x1, w[2]), max(bot, w[3])
        bands.append({"at": f"l-{n}", "page": p, "box": [x0, top, x1, bot], "keys": [], "item": None})
    if len(bands) == len(wanted):                             # the k-th tag on the pages is the k-th \leanline
        for b, keys in zip(bands, wanted):
            b["keys"] = keys
        out["matched"] = len(bands)
    left = min((pages[p - 1][i][0] for p, i in tags), default=None)
    words_x = [w for p in range(1, npages + 1) for w in body(p) if w[3] - w[1] > 0.8 * hb]
    if left is None:
        left = min((w[0] for w in words_x), default=72.0)
    right = max((w[2] for w in words_x), default=A4[0] - 72)
    left, right = left - 7, right + 5

    # ---- the statements
    def first_line(p, top):
        rows = [r for r in lines(p) if r[0] >= top - 6]
        return rows[0][0] if rows and rows[0][0] - top < 40 else top + 3

    anchors = []
    for k, it in enumerate(reader.get("items") or []):
        g = dests.get(it.get("dest") or "")
        if g and g[1] is not None and 1 <= g[0] <= npages:
            anchors.append((g[0], first_line(g[0], size(g[0])[1] - g[1]), k, it))
    anchors.sort(key=lambda a: (a[0], a[1], a[2]))
    placed = {}
    for n, (p, top, k, it) in enumerate(anchors):
        keys = set(it.get("declarations") or [])
        nxt = next((t for q, t, _, _ in anchors[n + 1:] if q == p and t > top + 2), None)
        mine = lambda b, lo, hi: keys & set(b["keys"]) and lo - 2 <= b["box"][1] and (hi is None or b["box"][1] < hi)   # noqa: E731
        end = next((b for b in bands if b["page"] == p and mine(b, top, nxt)), None)
        boxes = []
        if end:
            boxes.append([p, top, end["box"][3]])
            end["item"] = it["item"]
        elif nxt is None and p < npages:                       # a statement broken across the page
            first_next = min((t for q, t, _, _ in anchors if q == p + 1), default=None)
            end = next((b for b in bands if b["page"] == p + 1 and mine(b, 0, first_next)), None)
            if end:
                rows = lines(p)
                boxes.append([p, top, max((r[1] for r in rows if r[0] >= top - 1), default=top + 12)])
                head = lines(p + 1)
                boxes.append([p + 1, head[0][0] if head else end["box"][1], end["box"][3]])
                end["item"] = it["item"]
        if not boxes:                                          # no LEAN line: its first paragraph
            rows = [r for r in lines(p) if r[0] >= top - 1 and (nxt is None or r[0] < nxt - 1)]
            bottom = rows[0][1] if rows else top + 12
            for r in rows[1:12]:
                if r[0] - bottom > 2:
                    break
                bottom = r[1]
            boxes.append([p, top, bottom])
        placed[it["item"]] = boxes
    for b in bands:                                            # a LEAN line inside a statement belongs to it
        if b["item"] is None:
            for item, boxes in placed.items():
                if any(q == b["page"] and t - 2 <= b["box"][1] <= e for q, t, e in boxes):
                    b["item"] = item
                    break

    def frac(p, x0, y0, x1, y1):
        W, H = size(p)
        return [p, round(x0 / W, 5), round(y0 / H, 5), round(x1 / W, 5), round(y1 / H, 5)]

    items = []
    for k, it in enumerate(reader.get("items") or []):
        boxes = placed.get(it["item"], [])
        items.append({"at": "i-" + it["item"], "title": text(it.get("title")) or it["item"], "page": boxes[0][0] if boxes else int(it.get("page") or 1),
                      "dest": text(it.get("dest")),
                      "keys": [x for x in it.get("declarations") or [] if isinstance(x, str)],
                      "rg": [frac(q, left, t - 3, right, e + 3) for q, t, e in boxes], "y": boxes[0][1] if boxes else 0, "k": k})
    items.sort(key=lambda x: (x["page"], x["y"], x["k"]))
    out["items"] = [{k: v for k, v in x.items() if k not in ("y", "k")} for x in items]
    out["placed"] = sum(1 for x in items if x["rg"])
    out["lean"] = [{"at": b["at"], "page": b["page"], "box": frac(b["page"], b["box"][0] - 3, b["box"][1] - 2, right, b["box"][3] + 2)[1:],
                    "keys": b["keys"], "item": ("i-" + b["item"]) if b["item"] else None} for b in bands]
    return out


# ------------------------------------------------------------------------------------------------ the link checker
def check_links(root: Path) -> dict:
    """Every href and src of every page (and the pages and PDFs its script reads: data-proof, data-src, data-pdf), and
    every url() of the style sheets, that points inside the site: does the file exist, and does the page have the
    anchor? Fragments that a page's script reads (#at=…) are not anchors."""
    root = root.resolve()
    pages, ids, bad, n = {}, {}, [], 0
    for f in sorted(root.rglob("*.html")):
        t = f.read_text(encoding="utf-8", errors="replace")
        pages[f] = t
        ids[f] = set(re.findall(r'\sid="([^"]+)"', t))
    refs = [(f, html.unescape(u)) for f, t in pages.items() for u in re.findall(r'\s(?:href|src|data-proof|data-src|data-pdf)="([^"]*)"', t)]
    refs += [(f, u) for f in sorted(root.rglob("*.css")) for u in re.findall(r'url\(\s*["\']?([^"\')]+)', f.read_text(encoding="utf-8", errors="replace"))]
    for f, u in refs:
        if re.match(r"^(?:[a-z][a-z0-9+.-]*:|//)", u, re.I):  # another site, mailto:, data:
            continue
        n += 1
        path, _, frag = u.partition("#")
        path = path.partition("?")[0]
        target = (f.parent / path).resolve() if path else f
        if path and not target.exists():
            if LAYERS and target == root / "layers" / "index.html":
                continue                                  # written after the site by layers.py, which checks its own links
            bad.append(f"{f.relative_to(root)} -> {u}: no such file")
        elif frag and not frag.startswith("at=") and target.suffix == ".html" and frag not in ids.get(target, set()):
            bad.append(f"{f.relative_to(root)} -> {u}: no such anchor")
    return {"links": n, "broken": len(bad), "examples": bad[:25]}


# ------------------------------------------------------------------------------------------------ the site
class Site:
    def __init__(self, ws, out, cfg, census, ledger, state, src_root, version, made, notice_dirs):
        self.ws, self.out, self.cfg, self.census = ws, out, cfg, census
        art = cfg["artifact"]
        self.meta = {"name": cfg["name"], "version": version, "made": made, "commit": art.get("commit") or "",
                     "pin": ("commit " + art["commit"][:12] if art.get("commit") else "not pinned to a commit")
                            + (f", toolchain {art['toolchain']}" if art.get("toolchain") else "")}
        m = re.search(r"github\.com/([^/]+/[^/]+)/", art.get("url") or "")
        self.repo = m.group(1) if m else ""
        self.edition = (art.get("prefix") or "").strip("/").split("/")[0]
        self.src_root, self.notice_dirs = src_root, notice_dirs
        self.src = Source(src_root, read_statement_index(ws, art.get("commit")))
        self.idx = {d["id"]: dict(d, module=m["module"], file=m["file"]) for m in census["modules"] for d in m["declarations"]}
        self.by_name = {d["name"]: d for d in self.idx.values() if d.get("name")}
        self.units = [dict(u, id=str(u["id"])) for u in ledger["units"]]
        self.unit = {u["id"]: u for u in self.units}
        self.state = {str(k): v for k, v in state.items()}
        self.owner = {mid: u["id"] for u in self.units for mid in u["members"]}
        self.members_of = {u["id"]: list(u["members"]) for u in self.units}      # the ledger's members, then those a dossier attaches
        # a dossier may attach members that the ledger does not list (an instance, a coercion lemma): they belong to the
        # dossier's unit (the folder 132-a is part of unit 132)
        for f in sorted((Path(ws) / "reading" / "units").glob("*/unit.json")):
            base = f.parent.name.split("-")[0]
            if base in self.unit:
                for mem in json.loads(f.read_text(encoding="utf-8")).get("members") or []:
                    if isinstance(mem, dict) and mem.get("id") and mem["id"] not in self.owner:
                        self.owner[mem["id"]] = base
                        self.members_of[base].append(mem["id"])
        self.count = {"units": len(self.units), "unit_pages": 0, "proof_pages": 0, "steps": 0, "source_pages": 0, "note_pages": 0,
                      "chapter_pages": 0, "pdf_pages": 0, "statements": 0, "statements_marked": 0, "lean_lines_marked": 0,
                      "lean_lines_in_notes": 0, "states": {k: sum(1 for u in self.units if self.state[u["id"]] == k) for k in STATE}}
        self.src_name = distinct([m["module"] for m in census["modules"]])
        self.module_of = {m["file"]: m["module"] for m in census["modules"]}
        self.settings = cfg.get("site") if isinstance(cfg.get("site"), dict) else {}
        vendor = ASSETS / "vendor"
        self.katex = (vendor / "katex" / "katex.min.js").is_file()
        self.pdfjs = (vendor / "pdfjs" / "pdf.min.mjs").is_file()
        self.fonts = (vendor / "fonts" / "NewCM10-Book.otf").is_file()
        self.tex = Overlay(ws, vendor / "katex" / "katex.min.js", text(self.settings.get("overlay")) or DEFAULT_OVERLAY)

        book = outline(ws)
        self.note_order = book["note_order"]
        known = set(self.unit)
        self.chapters = [(c["numeral"], c["title"], [u for u in c["units"] if u in known]) for c in book["chapters"]]
        if not self.chapters:                                  # no handout: the read units are one chapter
            self.chapters = [("I", "The units that were read", [u["id"] for u in self.units if self.state[u["id"]] != "unread"])]
        self.chapter_of = {u: k for k, (_, _, us) in enumerate(self.chapters) for u in us}
        self.library = [u for u in self.units if u["id"] not in self.chapter_of]

    # ---------------------------------------------------------------- links and small parts
    def src_href(self, file: str, line: int | None = None) -> str:
        return f"src-{self.src_name.get(self.module_of.get(file), slug(file))}.html" + (f"#L{line}" if line else "")

    def unit_href(self, i: str) -> str:
        return f"unit-{slug(i)}.html"

    def chapter_href(self, k: int) -> str:
        return f"chapter-{k + 1}.html"

    def badge(self, i: str) -> str:
        st = self.state.get(i, "unread")
        return f'<span class="badge {st}">{STATE[st]}</span>'

    def unit_title(self, i: str) -> str:
        D = self.doss.get(i)
        return (D or {}).get("title") or self.unit[i]["title"] if i in self.unit else ""

    def unit_link(self, i: str, badge: bool = False) -> str:
        if i not in self.unit:
            return f"unit {esc(i)}"
        return f'<a href="{self.unit_href(i)}">Unit {esc(i)} · {esc(self.unit_title(i))}</a>' + (" " + self.badge(i) if badge else "")

    def trail_unit(self, i: str) -> list:
        """The breadcrumb down to a unit: its chapter, or the background library."""
        if i in self.chapter_of:
            k = self.chapter_of[i]
            return [(f"Chapter {self.chapters[k][0]}", self.chapter_href(k)), (f"Unit {i}", self.unit_href(i))]
        return [("Background library", "index.html#library"), (f"Unit {i}", self.unit_href(i))]

    def decl_link(self, ref: str) -> str:
        d = self.idx.get(ref) or self.by_name.get(ref)
        if not d:
            return f"<code>{name_html(ref)}</code>"
        u = self.owner.get(d["id"])
        return (f'<a href="{self.src_href(d["file"], d["lines"][0])}"><code>{name_html(d.get("name") or ref)}</code></a>'
                + (f' <a class="in" href="{self.unit_href(u)}">unit {esc(u)}</a>' if u else ""))

    def say(self, mid: str) -> str:
        """The reading of a declaration by the unit that owns it (typeset when the overlay has it), else by a unit
        that imports it."""
        if mid in self.english:
            u, t = self.english[mid]
            return self.tex.html(u, ("members", mid), t)
        return rich(self.imported.get(mid, ""))

    def note_links(self, mid: str) -> str:
        return " ".join(f'<a class="go" href="note-{slug(r["note"])}.html#at=i-{esc(d["item"])}&amp;k={esc(d["key"])}">'
                        f'{esc(d["where"])}, p. {self.page_of[(r["note"], mid, d.get("key"))]} of <i>{esc(r["title"])}</i></a>' for r, d in self.in_note.get(mid, []))

    def cases_html(self, mid: str) -> str:
        rows = "".join(f'<li><code>{esc(" ".join(c["lean"].split()))}</code><span class="claim">{rich(c["text"])}</span></li>'
                       for c in self.cases_of.get(mid, []))
        return (f'<details class="cases"><summary>Its {many(len(self.cases_of[mid]), "case")}, read one by one</summary>'
                f'<ul class="plain">{rows}</ul></details>') if rows else ""

    def page(self, path: str, title: str, trail: list, body: str, *, cls: str = "", math: bool = False, data: str = "") -> None:
        crumbs = "".join(f'<li><a href="{h}">{esc(t)}</a></li>' if h else f'<li aria-current="page">{esc(t)}</li>'
                         for t, h in [("Home", "index.html")] + trail[:-1]) + (f'<li aria-current="page">{esc(trail[-1][0])}</li>' if trail else "")
        k = math and self.katex
        head = '<link rel="icon" href="data:,">' \
            + '<link rel="stylesheet" href="assets/site.css">' \
            + ('<link rel="stylesheet" href="assets/vendor/katex/katex.min.css"><script defer src="assets/vendor/katex/katex.min.js"></script>' if k else "")
        nav = "".join(f'<a href="{h}"' + (' aria-current="page"' if path == h else "") + f">{t}</a>"
                      for t, h in ((("The proof in layers", "layers/index.html"),) if LAYERS else ()) + (("Chapters", "index.html"), ("Structured proofs", "proofs.html"), ("Lean source", "source.html"), ("About", "about.html")))
        doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} · {esc(self.meta['name'])}</title>{head}<script defer src="assets/site.js"></script></head>
<body{f' class="{cls}"' if cls else ''}><a class="skip" href="#main">Skip to the content</a>
<header class="top"><div class="id"><a class="brand" href="index.html"><b>{esc(self.meta['name'])}</b><span>a Lean artifact read back into mathematics</span></a><span class="stamp" id="stamp" aria-label="Edition"></span></div>
<nav class="nav" aria-label="Site">{nav}</nav></header>
<nav class="trail" aria-label="Breadcrumb"><ol>{crumbs if trail else '<li aria-current="page">Home</li>'}</ol></nav>
<main id="main">{body}</main>
<footer><p>Built {esc(self.meta['made'])} by readback {esc(self.meta['version'])} · artifact {esc(self.meta['pin'])} · every number is computed from the workspace ·
<a href="about.html">the Lean text's terms, the software's licences</a></p></footer>{data}
</body></html>
"""
        (self.out / path).write_text(doc, encoding="utf-8")

    # ---------------------------------------------------------------- what exists
    def gather(self):
        ws = self.ws
        self.doss, self.checks, self.proofs, self.hidden = {}, {}, {}, {}
        self.english, self.imported, self.members = {}, {}, {}
        for u in self.units:
            U = ws / "reading" / "units" / u["id"]
            chk = jload(U / "check.json")
            self.checks[u["id"]], self.proofs[u["id"]] = chk if isinstance(chk, dict) else None, {}
            shown = self.state[u["id"]] in ("note", "proofs")       # only a dossier that passes its check is shown
            self.hidden[u["id"]] = (U / "unit.json").exists() and not shown
            self.doss[u["id"]] = clean_unit(jload(U / "unit.json")) if shown else None
            files = sorted((U / "proofs").glob("*.json")) if shown and (U / "proofs").is_dir() else []
            names = distinct([pf.stem for pf in files])
            for pf in files:
                P = clean_proof(jload(pf))
                if P and P["declaration"] in self.idx:
                    self.proofs[u["id"]][P["declaration"]] = (f"proof-{slug(u['id'])}-{names[pf.stem]}.html", P, pf.name)
            for i in (self.doss[u["id"]] or {}).get("imports", []):
                if i.get("text") and i.get("id"):
                    self.imported.setdefault(i["id"], i["text"])
        for u in self.units:
            for m in (self.doss[u["id"]] or {}).get("members", []):
                if self.owner.get(m["id"]) == u["id"]:
                    self.members[m["id"]] = m
                if m.get("text") and (self.owner.get(m["id"]) == u["id"] or m["id"] not in self.english):
                    self.english[m["id"]] = (u["id"], m["text"])     # the unit's own reading wins over a consumer's
        self.proof_of = {mid: v for u in self.units for mid, v in self.proofs[u["id"]].items()}
        self.cases_of = {mid: m["case_readings"] for mid, m in self.members.items() if m.get("case_readings")}
        self.notes = []
        for rj in sorted((ws / "notes").glob("*/reader.json")):
            r = jload(rj)
            if isinstance(r, dict) and isinstance(r.get("note"), str) and (rj.parent / str(r.get("pdf", "-"))).is_file():
                self.notes.append((rj.parent, r))
        self.in_note = {}
        for N, r in self.notes:
            for d in r.get("declarations") or []:
                if isinstance(d, dict) and d.get("id"):
                    self.in_note.setdefault(d["id"], []).append((r, d))
        # the page of a statement is where the reading mode puts it (its statement region), computed once for every consumer
        self.layouts = {r["note"]: self.layout_of(N, r) for N, r in self.notes}
        self.page_moved, moved = 0, set()
        self.page_of = {}
        for mid, lst in self.in_note.items():
            for r, d in lst:
                at = "i-" + str(d["item"]) if d.get("item") else None
                page = next((x["page"] for x in self.layouts[r["note"]]["items"] if x["at"] == at), None)
                self.page_of[(r["note"], mid, d.get("key"))] = d.get("page") if page is None else page
                if page is not None and page != d.get("page"):
                    self.page_moved += 1
                    moved.add((r["note"], d.get("item")))
        self.count["pages_moved"] = {"statements": self.page_moved, "note_items": len(moved)}
        print(f"note citations: {self.page_moved} statements (in {len(moved)} note items) take the page of the reading mode instead of the concordance's")
        self.notes_of = {}
        for N, r in self.notes:
            self.notes_of.setdefault(str(r.get("unit")), []).append((N, r))
        for u, ns in self.notes_of.items():
            rank = {s: i for i, s in enumerate(self.note_order.get(u, []))}
            ns.sort(key=lambda t: (rank.get(t[1]["note"], len(rank)), t[1]["note"]))
        # the reading order of all notes: by chapter, unit, note
        self.reading = [(N, r) for _, _, us in self.chapters for u in us for N, r in self.notes_of.get(u, [])]
        seen = {r["note"] for _, r in self.reading}
        self.reading += [(N, r) for N, r in self.notes if r["note"] not in seen]

    # ---------------------------------------------------------------- the Lean source
    def source_pages(self):
        for m in self.census["modules"]:
            n = len(self.src.lines(m["file"]))
            decls = "".join(f'<li><a href="#L{d["lines"][0]}"><code>{name_html(d.get("name") or "(" + d["kind"] + ")")}</code></a> '
                            f'<span class="dim">{d["kind"]}, {span(*d["lines"])}</span></li>' for d in m["declarations"])
            u = next((self.owner[d["id"]] for d in m["declarations"] if d["id"] in self.owner), None)
            body = (f'<header class="head"><p class="kicker">Lean source</p><h1 class="mono">{name_html(m["module"])}</h1>'
                    f'<p class="meta">{esc(m["file"])} · {many(n, "line")} · {many(len(m["declarations"]), "declaration")}'
                    + (f' · read in {self.unit_link(u)}' if u else "") + "</p></header>"
                    f'<details class="list"><summary>Its {many(len(m["declarations"]), "declaration")}</summary><ul class="plain cols">{decls}</ul></details>'
                    + (self.src.box(m["file"], 1, n, ids=True, caption=f"{m['file']} · all {n} lines", label=m["module"]) if n else
                       '<p class="grey">The file is empty or missing.</p>'))
            self.page(self.src_href(m["file"]), m["module"], [("Lean source", "source.html"), (m["module"], "")], body, cls="src")
            self.count["source_pages"] += 1
        groups = collections.OrderedDict()
        for m in sorted(self.census["modules"], key=lambda m: m["module"]):
            parts = m["module"].split(".")
            groups.setdefault(".".join(parts[:2]) if len(parts) > 2 else parts[0], []).append(m)
        rows = "".join(f'<details class="list"><summary><code>{esc(g)}</code> <span class="dim">· {many(len(ms), "file")}, '
                       f'{sum(x["lines"] for x in ms):,} lines</span></summary><ul class="plain cols">'
                       + "".join(f'<li><a href="{self.src_href(x["file"])}"><code>{name_html(x["module"])}</code></a> <span class="dim">{x["lines"]:,} lines</span></li>' for x in ms)
                       + "</ul></details>" for g, ms in groups.items())
        t = self.census["totals"]
        body = (f'<header class="head"><p class="kicker">The artifact</p><h1>Lean source</h1><p class="lede">The {t["modules"]} files of the artifact at '
                f'{esc(self.meta["pin"])}: {t["lines"]:,} lines, {t["declarations"]:,} declarations. Every line has an address; the notes, units and '
                f'structured proofs link to them.</p></header>{rows}')
        self.page("source.html", "Lean source", [("Lean source", "")], body)

    # ---------------------------------------------------------------- proof mode
    def tree(self, u: str, pfile: str, P: dict, decl: dict):
        steps = P["steps"]
        ids = {s["id"] for s in steps}
        anchor = distinct([s["id"] for s in steps])
        kids = {}
        for s in steps:
            kids.setdefault(s.get("parent") if s.get("parent") in ids else None, []).append(s)

        def render(s, level) -> str:
            self.count["steps"] += 1
            sid, has = s["id"], s["id"] in kids
            a, b = s["lines"]
            uses = []
            for x in s.get("uses", []):
                step = x.get("step") if isinstance(x, dict) else (x if x in ids else None)
                step = step if step in ids else None
                ref = step or (x.get("decl") if isinstance(x, dict) else x)
                uses.append(f'<a href="#s-{anchor[step]}" data-step="{esc(step)}">step {esc(str(step))}</a>' if step else self.decl_link(str(ref)))
            uses += [f"<code>{name_html(str(x))}</code>" for x in s.get("ambient_uses", [])]
            head = s.get("head_lines") if has else None
            h = [f'<li role="treeitem" id="s-{anchor[sid]}" data-lines="{a}-{b}"' + (f' data-head="{head[0]}-{head[1]}"' if head else "")
                 + (' aria-expanded="true"' if has else "") + ">"
                 '<div class="node"><div class="row">' + ('<span class="tw" aria-hidden="true"></span>' if has else "")
                 + f'<span class="sid">{esc(sid)}</span><span class="kind">{esc(s.get("kind") or "step")}</span>'
                 + (f'<span class="sub">{many(len(kids[sid]), "step")} inside</span>' if has else "")
                 + f'<a class="ll" href="#L{a}">{span(a, b)}</a></div><div class="sb">'
                 f'<p class="claim tex">{self.tex.html(u, ("proofs", pfile, "steps", sid), s.get("claim", ""))}</p>']
            if s.get("typed_fact"):
                h.append(f'<p class="fact"><span class="lab">Lean states</span><code>{esc(s["typed_fact"])}</code></p>')
            sr = s.get("simp_reading")
            if isinstance(sr, dict) and sr.get("text"):
                h.append(f'<p class="second"><span class="lab">A reading of the automation ({esc(sr.get("label") or "heuristic")})</span>{rich(sr["text"])}</p>')
            if uses:
                h.append('<p class="uses"><span class="lab">Uses</span>' + ", ".join(uses) + "</p>")
            h.append("</div></div>")
            inner = "".join(render(c, level + 1) for c in kids.get(sid, []))
            return "".join(h) + (f'<ol role="group">{inner}</ol>' if inner else "") + "</li>"

        tree = "".join(render(s, 1) for s in kids.get(None, []))
        leaves = sum(1 for s in steps if s["id"] not in kids)
        return tree, leaves

    def proof_pages(self):
        for u in self.units:
            for mid, (href, P, pfile) in self.proofs[u["id"]].items():
                d = self.idx[mid]
                tree, leaves = self.tree(u["id"], pfile, P, d)
                a, b = d["lines"]
                sa, sb, _, _ = self.src.statement(d, self.members.get(mid, {}))
                says = self.say(mid)
                summary = self.tex.html(u["id"], ("proofs", pfile, "summary"), P.get("summary", ""))
                nsteps = len(P["steps"])
                body = (f'<header class="head proof-head"><p class="kicker">Structured proof · <a href="{self.unit_href(u["id"])}" title="{esc(self.unit_title(u["id"]))}">Unit {esc(u["id"])}</a></p>'
                        f'<h1 class="mono"><span class="kindword">{esc(d["kind"])}</span> {name_html(d.get("name"))}</h1>'
                        + (f'<div class="says tex prose"><span class="lab">What it says</span>{says}</div>' if says else "")
                        + (f'<div class="summary tex prose"><span class="lab">The argument in brief</span>{summary}</div>' if summary else "")
                        + f'<p class="meta">{many(nsteps, "step")}, {leaves} of them {"leaves" if leaves != 1 else "a leaf"} · '
                          f'<a href="{self.src_href(d["file"], a)}">{esc(d["file"])}, {span(a, b)}</a>'
                        + (f' · in the notes: {self.note_links(mid)}' if self.in_note.get(mid) else "") + "</p></header>"
                        '<div class="proofmode">'
                        '<section class="treepane" aria-label="The steps of the proof"><div class="treebar">'
                        '<button type="button" data-all="open">Expand all</button><button type="button" data-all="shut">Collapse all</button>'
                        '<span class="keys" title="Keyboard">↑ ↓ or j k: step · ← →: fold · Enter: show its lines</span></div>'
                        f'<ol class="tree" role="tree" aria-label="Steps of the proof of {esc(short(d.get("name")))}">{tree}</ol></section>'
                        f'<aside class="leanpane" aria-label="The Lean declaration">'
                        f'{self.src.box(d["file"], a, b, ids=True, stmt=(sa, sb), label=d.get("name") or "(anonymous)")}'
                        f'<p class="dim">Lines of the statement are marked in the margin. <a href="{self.src_href(d["file"], a)}">The declaration in its file</a>.</p></aside></div>')
                self.page(href, "Proof of " + (d.get("name") or "(anonymous)"),
                          self.trail_unit(u["id"]) + [("Proof of " + short(d.get("name")), "")], body, cls="wide proofpage", math=True)
                self.count["proof_pages"] += 1

    # ---------------------------------------------------------------- unit pages
    def unit_pages(self):
        for u in self.units:
            i = u["id"]
            D, chk, st = self.doss[i], self.checks[i], self.state[i]
            members = {m["id"]: m for m in (D or {}).get("members", [])}
            rows = []
            for mid in self.members_of[i]:
                d = self.idx.get(mid)
                if not d:
                    continue
                m, pr = members.get(mid, {}), self.proofs[i].get(mid)
                sa, sb, excerpt, _ = self.src.statement(d, m)
                says = self.tex.html(i, ("members", mid), m.get("text", "")) if m.get("text") else ""
                links = ((f'<a class="go" href="{pr[0]}">Structured proof, {many(len(pr[1]["steps"]), "step")}</a> ' if pr else "")
                         + self.note_links(mid))
                rows.append(f'<li class="decl" id="m-{slug(mid)}" data-name="{esc((d.get("name") or "").lower())}"><p class="dh"><span class="kind">{esc(d["kind"])}</span>'
                            f'<a href="{self.src_href(d["file"], d["lines"][0])}"><code>{name_html(d.get("name"))}</code></a>'
                            f'<span class="dim">{span(*d["lines"])}</span>' + (f'<span class="dim">{esc(m["triage"])}</span>' if m.get("triage") else "") + "</p>"
                            + (f'<div class="claim tex">{says}</div>' if says else "")
                            + (f'<p class="links">{links}</p>' if links.strip() else "")
                            + self.cases_html(mid)
                            + f'<details class="own"><summary>The Lean statement</summary>{self.src.box(d["file"], sa, sb, excerpt=excerpt)}</details></li>')
            inputs = ""
            if D and D.get("imports"):
                groups = {}
                for x in D["imports"]:
                    groups.setdefault(str(x.get("unit") or self.owner.get(x.get("id")) or ""), []).append(x)
                for g, items in groups.items():
                    lis = "".join(f'<li><p class="dh">{self.decl_link(x.get("id") or x.get("name", ""))}</p>'
                                  + (f'<p class="claim">{rich(x["text"])}</p>' if x.get("text") else "") + "</li>" for x in items)
                    inputs += (f'<details class="list"><summary>{self.unit_link(g) if g in self.unit else "Outside the units"} '
                               f'<span class="dim">· {many(len(items), "declaration")}</span></summary><ul class="plain">{lis}</ul></details>')
            ambient = (D or {}).get("ambient_inputs", [])
            amb = "".join(f'<li><p class="dh"><code>{name_html(x["name"])}</code></p><p class="claim">{rich(x["text"])}</p></li>' for x in ambient)
            takes = ", ".join(self.unit_link(str(c)) for c in u.get("imports", []) if str(c) in self.unit) or "nothing in the ledger"
            used_by = ", ".join(self.unit_link(str(c)) for c in u.get("consumers", []) if str(c) in self.unit) or "nothing in the ledger"
            nts = self.notes_of.get(i, [])
            notes = "".join(f'<li><a class="go" href="note-{slug(r["note"])}.html">{esc(r["title"])}</a> <span class="dim">{many(int(r.get("pages") or 0), "page")}'
                            f' · <a href="notes/{esc(Path(r["pdf"]).name)}">PDF</a></span></li>' for N, r in nts)
            cnt = (chk or {}).get("counts", {})
            check = ('<p class="grey">A dossier of this unit exists and does not pass the check on the present sources, so nothing of it is shown here. '
                     + esc("; ".join(str(x) for x in (chk or {}).get("problems", [])[:3])[:400]) + "</p>" if self.hidden[i] else
                     '<p class="grey">No program check has been run on this unit.</p>' if not chk else
                     f'<p>{cnt.get("statements_at_their_lines", 0)} of {cnt.get("members", 0)} statements stand at the lines the dossier gives; '
                     f'{cnt.get("proofs", 0)} structured proofs with {cnt.get("steps", 0)} steps, {cnt.get("leaves", 0)} of them leaves, the longest of {cnt.get("longest_leaf", 0)} lines; '
                     f'{cnt.get("steps_quoting_their_lines", 0)} steps quote exactly their lines. Checked {esc(str(chk.get("checked", "")))}.</p>'
                     + "".join(f'<p class="bad">Problem: {esc(str(p))}</p>' for p in chk.get("problems", [])))
            where = (f'Chapter {self.chapters[self.chapter_of[i]][0]} · ' if i in self.chapter_of else "Background library · ")
            mods = "".join(f'<li><a href="{self.src_href(self.census_file(x))}"><code>{name_html(x)}</code></a></li>' for x in u.get("modules", []))
            body = (f'<header class="head"><p class="kicker">{where}Unit {esc(i)}</p><h1>{esc(self.unit_title(i))}</h1>'
                    f'<p class="meta">{self.badge(i)} · {many(len(rows), "declaration")}'
                    + (f' · {many(len(self.proofs[i]), "structured proof")}' if self.proofs[i] else "")
                    + (f' · {many(len(nts), "note")}' if nts else "") + "</p>"
                    + (f'<div class="lede prose tex">{self.tex.html(i, ("dossier", "summary"), D["summary"])}</div>' if D and D.get("summary") else
                       "" if D else '<p class="lede grey">This unit has not been read. Below are its declarations as the census sees them: names, kinds and places, without a reading.</p>')
                    + "</header>"
                    + (f'<section><h2>Notes</h2><ul class="plain notes">{notes}</ul></section>' if notes else "")
                    + f'<section><h2>What it holds <span class="dim">· {many(len(rows), "declaration")}</span></h2>'
                    + ('<p class="filter"><label>Find a declaration <input type="search" data-filter placeholder="name"></label></p>' if len(rows) > 12 else "")
                    + f'<ul class="plain decls">{"".join(rows)}</ul></section>'
                    + f'<section><h2>What it takes for granted</h2><p>{takes}</p>{inputs}'
                    + (f'<details class="list"><summary>From Lean\'s own library <span class="dim">· {many(len(ambient), "fact")}</span></summary><ul class="plain">{amb}</ul></details>' if ambient else "")
                    + "</section>"
                    + f'<section><h2>Where it is used</h2><p>{used_by}</p></section>'
                    + (f'<section><h2>Its files</h2><details class="list"><summary>{many(len(u.get("modules", [])), "module")}</summary><ul class="plain cols">{mods}</ul></details></section>' if mods else "")
                    + f'<section><h2>The program check</h2>{check}<p class="dim">The check shows that the dossier describes the lines it cites. Whether the English is right is read when a note is written.</p></section>')
            self.page(self.unit_href(i), f"Unit {i}: {self.unit_title(i)}", self.trail_unit(i)[:-1] + [(f"Unit {i}", "")], body, math=True)
            self.count["unit_pages"] += 1

    def census_file(self, module: str) -> str:
        if not hasattr(self, "_file_of"):
            self._file_of = {m["module"]: m["file"] for m in self.census["modules"]}
        return self._file_of.get(module, module)

    # ---------------------------------------------------------------- reading mode
    def layout_of(self, N, r):
        pdf = N / r["pdf"]
        L = note_layout(pdf, N / f"{r['note']}.tex", r)
        if not L["sizes"]:                                 # no poppler: PDF.js still draws the pages, at the size of A4
            L["sizes"] = [A4] * max(1, int(r.get("pages") or 1))
            L["items"] = [{"at": "i-" + it["item"], "title": text(it.get("title")) or it["item"], "page": int(it.get("page") or 1),
                           "dest": text(it.get("dest")), "keys": [x for x in it.get("declarations") or [] if isinstance(x, str)], "rg": []}
                          for it in r.get("items") or [] if isinstance(it, dict) and it.get("item")]
        return L

    def note_pages(self):
        order = [r["note"] for _, r in self.reading]
        for N, r in self.notes:
            pdf, ns = N / r["pdf"], slug(r["note"])
            shutil.copy2(pdf, self.out / "notes" / pdf.name)
            L = self.layouts[r["note"]]
            self.count["pdf_pages"] += len(L["sizes"])
            self.count["statements"] += len(L["items"])
            self.count["statements_marked"] += L["placed"]
            self.count["lean_lines_in_notes"] += L["lean_in_tex"]
            self.count["lean_lines_marked"] += L["matched"]
            decl = {d["key"]: d for d in r.get("declarations") or [] if isinstance(d, dict) and d.get("key")}
            u = str(r.get("unit") or "")
            cards, data_decls = [], {}
            for k, d in decl.items():
                c = self.idx.get(d.get("id"))                   # only what the census knows: a note's index cannot point elsewhere
                if c is None:
                    continue
                a, b = c["lines"]
                sa, sb, excerpt, whole = self.src.statement(c, self.members.get(c["id"], {}))
                owner, pr = self.owner.get(c["id"]), self.proof_of.get(c["id"])
                data_decls[k] = {"file": c["file"], "a": a, "b": b, "name": c.get("name") or ""}
                why = ("" if pr else "def" if c["kind"] in DEFINITIONS else
                       "lib" if owner and owner not in self.chapter_of and self.state.get(owner) == "unread" else "none" if owner else "nounit")
                says = self.say(c["id"])
                # The card carries the reading and the statement; the script makes its two tabs and fills them from the
                # proof's page (the tree and the whole declaration) or from the source page (the whole declaration).
                stmt_box = (self.src.box(c["file"], a, b, stmt=(sa, sb)) if whole else
                            self.src.box(c["file"], sa, sb, excerpt=excerpt, stmt=(sa, sb), caption=f"{c['file']} · the statement, {span(sa, sb)}"))
                cards.append(
                    f'<article class="decl" data-key="{esc(k)}" data-a="{a}" data-b="{b}" data-sa="{sa}" data-sb="{sb}" data-file="{esc(c["file"])}" '
                    f'data-src="{self.src_href(c["file"])}"' + (f' data-proof="{pr[0]}" data-steps="{len(pr[1]["steps"])}"' if pr else f' data-why="{why}"')
                    + (f' data-unit="{esc(owner)}"' if owner else "") + (' data-whole=""' if whole else "") + ' hidden>'
                    f'<header class="dhead"><p class="dh"><span class="kind">{esc(c["kind"])}</span><code class="name">{name_html(c.get("name"))}</code></p>'
                    f'<p class="meta">{esc(text(d.get("where")))} of the note'
                    + (f' · <a href="{self.unit_href(owner)}" title="{esc(self.unit_title(owner))}">unit {esc(owner)}</a>' if owner else "")
                    + f' · <a href="{self.src_href(c["file"], a)}">{esc(c["file"])}, {span(a, b)}</a></p></header>'
                    + (f'<div class="says tex prose">{says}</div>' if says else "")
                    + self.cases_html(c["id"])
                    + f'<div class="lean0">{stmt_box}</div></article>')
            data = {"note": r["note"], "pdf": f"notes/{pdf.name}", "pages": [[round(w, 3), round(h, 3)] for w, h in L["sizes"]],
                    "items": [x for x in L["items"]], "lean": L["lean"], "decls": data_decls}
            stmts = "".join(f'<li><a href="#at={esc(x["at"])}" data-at="{esc(x["at"])}">{esc(x["title"])}<small>p. {x["page"]}</small></a></li>' for x in L["items"])
            pages = "".join(f'<div class="pg" id="pg-{n}" data-n="{n}" style="--pw:{w:.2f};--ph:{h:.2f}"></div>' for n, (w, h) in enumerate(L["sizes"], 1))
            k = self.chapter_of.get(u)
            pos = order.index(r["note"]) if r["note"] in order else -1
            prev_n = self.reading[pos - 1][1] if pos > 0 else None
            next_n = self.reading[pos + 1][1] if 0 <= pos < len(self.reading) - 1 else None
            siblings = [x[1]["note"] for x in self.notes_of.get(u, [])]
            where = ((f'Chapter {self.chapters[k][0]} · ' if k is not None else "") + (f'Unit {esc(u)}' if u in self.unit else "")
                     + (f' · note {siblings.index(r["note"]) + 1} of {len(siblings)}' if len(siblings) > 1 and r["note"] in siblings else ""))
            pdfname = esc(Path(r["pdf"]).name)
            viewer = (f'<section class="viewer" aria-label="The note, page by page" data-pdf="notes/{pdfname}">'
                      '<div class="vbar" role="toolbar" aria-label="The pages">'
                      '<button type="button" data-zoom="-1" title="Smaller (−)" aria-label="Smaller">−</button>'
                      '<button type="button" data-zoom="0" class="zoomval" title="Fit the width (0)">100%</button>'
                      '<button type="button" data-zoom="1" title="Larger (+)" aria-label="Larger">+</button>'
                      f'<span class="pageno"><label>Page <input type="text" inputmode="numeric" value="1" size="3" aria-label="Page number"></label> of {len(L["sizes"])}</span>'
                      f'<a class="dl" href="notes/{pdfname}" download>PDF</a></div>'
                      f'<div class="pdfscroll" tabindex="0" aria-label="Pages of the note"><div class="pages">{pages}</div></div>'
                      f'<noscript><p class="grey">The pages are drawn by a script. <a href="notes/{pdfname}">Open the PDF</a>.</p></noscript></section>')
            side = ('<aside class="side" aria-label="The chosen statement"><div class="side-head">'
                    f'<p class="kicker">{where}</p><h1>{esc(r["title"])}</h1>'
                    f'<p class="meta">{many(int(r.get("pages") or len(L["sizes"])), "page")} · {many(len(L["items"]), "statement")} · '
                    f'<a href="notes/{pdfname}">PDF</a> · SHA-256 <code title="{esc(text(r.get("pdf_sha256")))}">{esc(text(r.get("pdf_sha256"))[:10])}</code></p>'
                    '<div class="picker"><button type="button" data-move="-1" aria-label="Previous statement (k)" title="Previous statement (k)">‹</button>'
                    '<button type="button" class="cur" aria-expanded="false" aria-controls="stmts"><b>Choose a statement</b><small></small></button>'
                    '<button type="button" data-move="1" aria-label="Next statement (j)" title="Next statement (j)">›</button></div>'
                    f'<ol class="stmts" id="stmts" hidden>{stmts}</ol></div>'
                    '<div class="side-body" tabindex="-1"><div class="sel"><p class="hint">Choose a statement on the pages, or with the arrows above, '
                    'to see its structured proof and its Lean text here.</p></div>'
                    '<nav class="dchips" aria-label="Its declarations" hidden></nav>'
                    f'{"".join(cards)}'
                    '<nav class="pager" aria-label="Notes">'
                    + (f'<a rel="prev" href="note-{slug(prev_n["note"])}.html">← {esc(prev_n["title"])}</a>' if prev_n else "<span></span>")
                    + (f'<a rel="next" href="note-{slug(next_n["note"])}.html">{esc(next_n["title"])} →</a>' if next_n else "")
                    + "</nav></div></aside>")
            blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
            trail = (self.trail_unit(u) if u in self.unit else []) + [(r["title"], "")]
            self.page(f"note-{ns}.html", r["title"], trail, f'<div class="reading">{viewer}{side}</div>', cls="readpage", math=True,
                      data=f'<script type="application/json" id="note-data">{blob}</script>')
            self.count["note_pages"] += 1

    # ---------------------------------------------------------------- chapters and the front page
    def chapter_stats(self, us):
        notes = [r for u in us for _, r in self.notes_of.get(u, [])]
        return (len(us), len(notes), sum(int(r.get("pages") or 0) for r in notes), sum(len(self.proofs[u]) for u in us))

    def note_li(self, r, outline: bool) -> str:
        nodes = (r.get("outline") or {}).get("nodes") or []
        ol = ("<ul class=\"outline\">" + "".join(f'<li><b>{esc(text(x.get("title")))}</b>' + (f' — {esc(text(x.get("about")))}' if x.get("about") else "") + "</li>"
                                                for x in nodes if isinstance(x, dict)) + "</ul>") if outline and nodes else ""
        return (f'<li class="note"><a class="nt" href="note-{slug(r["note"])}.html">{esc(r["title"])}</a>'
                f'<span class="pp">{many(int(r.get("pages") or 0), "page")} · <a href="notes/{esc(Path(r["pdf"]).name)}">PDF</a></span>{ol}</li>')

    def chapter_pages(self):
        for k, (n, title, us) in enumerate(self.chapters):
            nu, nn, npg, npr = self.chapter_stats(us)
            blocks = []
            for i in us:
                D = self.doss.get(i)
                nts = self.notes_of.get(i, [])
                blocks.append(f'<section class="ublock" id="u{esc(i)}"><h2><a href="{self.unit_href(i)}"><span class="uid">Unit {esc(i)}</span>{esc(self.unit_title(i))}</a></h2>'
                              f'<p class="meta">{self.badge(i)} · {many(len(self.unit[i]["members"]), "declaration")}'
                              + (f' · {many(len(self.proofs[i]), "structured proof")}' if self.proofs[i] else "") + "</p>"
                              + (f'<div class="prose tex">{self.tex.html(i, ("dossier", "summary"), D["summary"])}</div>' if D and D.get("summary") else "")
                              + (f'<h3>{"Its notes, in reading order" if len(nts) > 1 else "Its note"}</h3><ol class="notes">'
                                 + "".join(self.note_li(r, True) for _, r in nts) + "</ol>" if nts else '<p class="grey">No note yet.</p>')
                              + f'<p><a class="go" href="{self.unit_href(i)}">The unit: its declarations, inputs and check</a></p></section>')
            prev_c = f'<a rel="prev" href="{self.chapter_href(k - 1)}">← Chapter {self.chapters[k - 1][0]}: {esc(self.chapters[k - 1][1])}</a>' if k else "<span></span>"
            next_c = (f'<a rel="next" href="{self.chapter_href(k + 1)}">Chapter {self.chapters[k + 1][0]}: {esc(self.chapters[k + 1][1])} →</a>'
                      if k + 1 < len(self.chapters) else "")
            body = (f'<header class="head"><p class="kicker">Chapter {esc(n)} of {len(self.chapters)}</p><h1>{esc(title)}</h1>'
                    f'<p class="meta">{many(nu, "unit")} · {many(nn, "note")}, {many(npg, "page")} · {many(npr, "structured proof")}</p></header>'
                    + "".join(blocks) + f'<nav class="pager" aria-label="Chapters">{prev_c}{next_c}</nav>')
            self.page(self.chapter_href(k), f"Chapter {n}: {title}", [(f"Chapter {n}", "")], body, math=True)
            self.count["chapter_pages"] += 1

    def front(self):
        t = self.census["totals"]
        chs = []
        for k, (n, title, us) in enumerate(self.chapters):
            nu, nn, npg, npr = self.chapter_stats(us)
            notes = "".join(self.note_li(r, False) for u in us for _, r in self.notes_of.get(u, []))
            units = " · ".join(f'<a href="{self.unit_href(i)}">{esc(i)}</a>' for i in us)
            chs.append(f'<li class="ch"><span class="chn" aria-hidden="true">{esc(n)}</span><div class="chm">'
                       f'<h3><a href="{self.chapter_href(k)}"><span class="vh">Chapter {esc(n)}: </span>{esc(title)}</a></h3>'
                       f'<p class="meta">{many(nn, "note")}, {many(npg, "page")} · {many(npr, "structured proof")} · units {units}</p>'
                       f'<ol class="notes">{notes}</ol></div></li>')
        lib = "".join(f'<tr><td class="num">{esc(u["id"])}</td><td><a href="{self.unit_href(u["id"])}">{esc(u["title"])}</a></td>'
                      f'<td class="num">{len(self.members_of[u["id"]])}</td><td>{self.badge(u["id"])}</td></tr>' for u in self.library)
        reach = jload(self.ws / "reading" / "ledger" / "kernel-reach.json")
        finals = ""
        if isinstance(reach, dict) and isinstance(reach.get("root_axioms"), dict) and reach["root_axioms"]:
            trs = "".join(f'<tr><td>{self.decl_link(str(nm))}</td><td>{", ".join(f"<code>{esc(str(x))}</code>" for x in ax) if ax else "no axiom"}</td></tr>'
                          for nm, ax in sorted(reach["root_axioms"].items()) if isinstance(ax, list))
            finals = ('<section id="axioms"><h2>The final theorems, and what they rest on</h2><p class="dim">From the reading agent\'s export of Lean\'s kernel'
                      + (f' (Lean {esc(str(reach["lean_version"]))})' if reach.get("lean_version") else "")
                      + ': the axioms each final theorem depends on. This site repeats the record; it does not run Lean.</p>'
                      f'<div class="scroll"><table><thead><tr><th>Theorem</th><th>Axioms</th></tr></thead><tbody>{trs}</tbody></table></div></section>')
        repo = f'<a href="https://github.com/{esc(self.repo)}">{esc(self.repo)}</a>' if self.repo else "its repository"
        nn = sum(len(v) for v in self.notes_of.values())
        npr = sum(len(v) for v in self.proofs.values())
        body = (f'<header class="hero"><p class="kicker">A Lean artifact, read back into mathematics</p><h1>{esc(self.meta["name"])}</h1>'
                f'<div class="lede prose"><p>The Lean artifact {repo}{f", edition <i>{esc(self.edition)}</i>," if self.edition else ""}'
                + (f' at commit <code>{esc(self.meta["commit"][:7])}</code>' if self.meta["commit"] else "")
                + f' {esc(text(self.settings.get("lede")) or "is what this site reads")}. '
                'That its proof is correct is a claim of its authors; this site does not settle it. It shows what the Lean text '
                f'says, read back into ordinary mathematics: {many(nn, "note")} in {many(len(self.chapters), "chapter")}, each beside its Lean text, and '
                f'{many(npr, "structured proof")}, each step beside the Lean lines it renders.</p></div>'
                f'<p class="facts">{t["modules"]:,} modules · {t["lines"]:,} lines · {t["declarations"]:,} declarations · <code>sorry</code> in the source: {t["sorry"]} · '
                f'<code>axiom</code> declarations in the source: {len(t["axioms"])}</p></header>'
                '<section class="ways" aria-label="How to read">'
                + ('<div><h3><a href="layers/index.html">The proof in layers</a></h3><p>Start at the final theorem and go down through what its proof quotes, '
                   'one layer at a time, as deep as you like: definitions on hover, the Lean text and the literature at hand, your own notes beside '
                   'each result.</p></div>' if LAYERS else '')
                + '<div><h3>Reading mode</h3><p>A note on the left, page by page; choose a statement on the page '
                'to see its structured proof and its Lean text beside it.</p></div><div><h3>Proof mode</h3><p>The steps of a proof as a tree, each beside the Lean lines '
                'it renders. Keys: ↑ ↓ to move, ← → to fold.</p></div><div><h3>The Lean source</h3><p>Every file of the artifact, every line with its own address.</p></div></section>'
                f'<section id="chapters"><h2>The argument, in {many(len(self.chapters), "chapter")}</h2><ol class="chapters">{"".join(chs)}</ol></section>'
                + (f'<section id="library" class="library"><details><summary><h2>Background library</h2><span class="dim">{many(len(self.library), "unit")} '
                   f'of the artifact\'s own library that the argument uses, {many(sum(len(self.members_of[u["id"]]) for u in self.library), "declaration")}; '
                   'not read. Open the list.</span></summary><p class="dim">The second reader\'s ledger groups these declarations into units. They are not part of the '
                   'chapters: their statements are shown, without a reading.</p><div class="scroll"><table><thead><tr><th class="num">Unit</th><th>Title</th>'
                   f'<th class="num">Declarations</th><th>State</th></tr></thead><tbody>{lib}</tbody></table></div></details></section>' if self.library else "")
                + finals
                + '<section><h2>How far to trust this site</h2><div class="prose"><p>A program compared every quotation and every line range with the Lean source. '
                  'That shows the dossiers describe the lines they cite; it does not show that the English is right. A note says what its author read and what was '
                  'taken for granted. Whether the artifact compiles, and on which axioms its theorems rest, is said by Lean and recorded in the notes, not by this site. '
                  '<a href="about.html">More about this site</a>.</p></div></section>')
        self.page("index.html", "Chapters", [], body, cls="frontpage")

    def proofs_index(self):
        blocks = []
        groups = [(f"Chapter {n}: {t}", us) for n, t, us in self.chapters] + [("Background library", [u["id"] for u in self.library])]
        for title, us in groups:
            rows = "".join(f'<tr><td><a href="{href}"><code>{name_html(self.idx[mid].get("name"))}</code></a></td><td class="num">{esc(u)}</td>'
                           f'<td class="num">{len(P["steps"])}</td><td class="num">{self.idx[mid]["lines"][1] - self.idx[mid]["lines"][0] + 1}</td></tr>'
                           for u in us for mid, (href, P, _) in self.proofs[u].items())
            if rows:
                n = sum(len(self.proofs[u]) for u in us)
                blocks.append(f'<details class="list" open><summary><b>{esc(title)}</b> <span class="dim">· {many(n, "structured proof")}</span></summary>'
                              '<div class="scroll"><table><thead><tr><th>Declaration</th><th class="num">Unit</th><th class="num">Steps</th>'
                              f'<th class="num">Lean lines</th></tr></thead><tbody>{rows}</tbody></table></div></details>')
        n = sum(len(v) for v in self.proofs.values())
        body = (f'<header class="head"><p class="kicker">Proof mode</p><h1>Structured proofs</h1><p class="lede">{many(n, "structured proof")} with '
                f'{self.count["steps"]:,} steps. A structured proof is a tree of steps; each step says one thing and names the Lean lines that prove it. '
                'A program checked that every step quotes exactly its lines.</p>'
                '<p class="filter"><label>Find a declaration <input type="search" data-filter-rows placeholder="name"></label></p></header>' + "".join(blocks))
        self.page("proofs.html", "Structured proofs", [("Structured proofs", "")], body)

    def about(self):
        terms = []
        for d in self.notice_dirs or (self.src_root,):
            for f in sorted(d.iterdir()) if d.is_dir() else []:
                if f.is_file() and re.match(r"(?i)^(licen[cs]e|copying|notice|authors|copyright)([.-].*)?$", f.name) and f.stat().st_size <= 300000 and f.name not in terms:
                    (self.out / "terms").mkdir(exist_ok=True)
                    (self.out / "terms" / (f.name + ".txt")).write_bytes(f.read_bytes())
                    terms.append(f.name)
        self.count["terms_files"] = len(terms)
        terms_html = ('<section id="terms"><h2>The artifact\'s own terms</h2>'
                      + ('<p>Found with the Lean sources and copied here unchanged. The Lean text on this site belongs to its authors and is shown under these terms.</p>'
                         '<ul class="plain">' + "".join(f'<li><a href="terms/{esc(n)}.txt">{esc(n)}</a></li>' for n in terms) + "</ul>" if terms else
                         '<p class="grey">No licence or notice file was found with the Lean sources. The Lean text shown on this site belongs to its authors: '
                         'find out its terms before this site is published anywhere.</p>') + "</section>")
        soft = ""
        if (self.out / "assets" / "vendor").is_dir():
            v = "assets/vendor/"
            soft = ('<section id="software"><h2>Software and fonts</h2><div class="prose"><p>The site carries these, unchanged, each with its licence '
                    f'(<a href="{v}NOTICE.txt">the notice</a>):</p><ul>'
                    f'<li>PDF.js 6.2.108 by Mozilla draws the pages of the notes; Apache License 2.0 (<a href="{v}pdfjs/LICENSE">licence</a>, <a href="{v}pdfjs/NOTICE">notice</a>).</li>'
                    f'<li>KaTeX 0.18.4 draws the formulas; MIT License (<a href="{v}katex/LICENSE">licence</a>).</li>'
                    f'<li>New Computer Modern 7.0.1 by Antonis Tsolomitis, the face of the notes, sets the text; GUST Font License (<a href="{v}fonts/GUST-FONT-LICENSE.txt">licence</a>).</li>'
                    f'<li>JetBrains Mono 2.305 sets the Lean text; SIL Open Font License 1.1 (<a href="{v}fonts/OFL-JetBrainsMono.txt">licence</a>).</li></ul></div></section>')
        tx = self.tex.count
        body = ('<header class="head"><p class="kicker">About</p><h1>About this site</h1></header>'
                '<section><h2>How far to trust it</h2><div class="prose"><p>A program compared every quotation and every line range with the Lean source. That shows '
                'the dossiers describe the lines they cite; it does not show that the English is right. A note says what its author read and what was taken for granted. '
                'Whether the artifact compiles, and on which axioms its theorems rest, is said by Lean and recorded in the notes, not by this site.</p>'
                + ('<p>The formulas in the structured proofs and in the readings of declarations are typeset from an overlay that rewrites the plain text with TeX. '
                   f'An overlay entry is shown only when its formulas render and it keeps every word of the original; {tx["typeset"]:,} texts are typeset, '
                   f'{tx["missing"]:,} have no overlay entry yet and {tx["rejected"]:,} entries did not pass, so those are shown as written.</p>' if self.tex.data else
                   '<p>The texts of the structured proofs and of the readings are shown as written; no typeset overlay was supplied.</p>')
                + '</div></section>'
                '<section><h2>How to open it</h2><div class="prose"><p>The pages of the notes are drawn by PDF.js, which a browser runs only for a site served over http. '
                'Served from GitHub Pages it works as it is; on your own computer run <code>./serve.sh</code> in the folder of the site and open the address it prints. '
                'Opened as a file, the reading pages fall back to the browser\'s own PDF viewer.</p></div></section>'
                + terms_html + soft)
        self.page("about.html", "About this site", [("About", "")], body)

    def declarations_index(self):
        """site/declarations.json: every declaration of the census, with its pages, for sites that link to this one."""
        from urllib.parse import quote
        item_ids = {r["note"]: {"i-" + it["item"] for it in r.get("items") or [] if isinstance(it, dict) and it.get("item")} for _, r in self.notes}
        rows, n_proof, n_note = [], 0, 0
        for m in self.census["modules"]:
            for d in m["declarations"]:
                mid, u = d["id"], self.owner.get(d["id"])
                a = d["lines"][0]
                pr = self.proof_of.get(mid)
                notes = []
                for r, nd in self.in_note.get(mid, []):
                    at = "i-" + str(nd["item"]) if nd.get("item") else None
                    k = nd.get("key")
                    if at in item_ids.get(r["note"], ()):
                        h = "#at=" + quote(at, safe="") + ("&k=" + quote(k, safe="") if k else "")
                    else:
                        h = ("#d-" + quote(k, safe="")) if k else ""
                    notes.append({"slug": r["note"], "title": r["title"], "label": nd.get("where"), "page": self.page_of[(r["note"], mid, nd.get("key"))],
                                  "href": f"note-{slug(r['note'])}.html" + h})
                n_proof += bool(pr)
                n_note += bool(notes)
                rows.append({"id": mid, "name": d.get("name") or None, "kind": d["kind"], "module": m["module"], "line": a, "unit": u,
                             "chapter": self.chapters[self.chapter_of[u]][0] if u in self.chapter_of else None,
                             "source": self.src_href(m["file"], a),
                             "unit_page": (self.unit_href(u) + "#m-" + slug(mid)) if u in self.unit else None,
                             "proof": pr[0] if pr else None, "notes": notes})
        chapters = [{"numeral": n, "title": t, "href": self.chapter_href(k),
                     "notes": [r["note"] for x in us for _, r in self.notes_of.get(x, [])]} for k, (n, t, us) in enumerate(self.chapters)]
        art = self.cfg["artifact"]
        doc = {"schema": "readback/declarations/1", "made": self.meta["made"],
               "artifact": {"repository": self.repo or None, "edition": self.edition or None, "commit": art.get("commit")},
               "note": "Paths are relative to this file. 'id' is MODULE:LINE:COL as in the dossiers.",
               "chapters": chapters, "declarations": rows}
        (self.out / "declarations.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        self.count["declarations_indexed"] = {"declarations": len(rows), "with_proof": n_proof, "with_note": n_note}
        print(f"declarations.json: {len(rows)} declarations, {n_proof} with a proof page, {n_note} with a note")

    def stamp(self):
        """The optional edition stamp: readback.json "site": {"stamp": FILE} (default stamp.json in the workspace), a JSON
        object {"edition", "date", "commit", "editions_url", "commit_url"} copied to the site root, where the page script
        reads it. A file that is not a JSON object with an "edition" is ignored and said so."""
        f = self.ws / (text(self.settings.get("stamp")) or "stamp.json")
        self.count["stamp"] = False
        if not f.is_file():
            return
        d = jload(f)
        if not isinstance(d, dict) or d.get("edition") is None:
            print(f"stamp: {f} is not a JSON object with an \"edition\"; the site shows no stamp")
            return
        (self.out / "stamp.json").write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        self.count["stamp"] = True

    def extras(self):
        (self.out / "serve.sh").write_text(
            '#!/bin/sh\n# Serve the reading site at http://127.0.0.1:${1:-8000}/ (PDF.js needs http; a file:// page cannot load it).\n'
            'cd "$(dirname "$0")" || exit 1\n'
            'exec python3 -c \'import http.server, mimetypes, sys; mimetypes.add_type("text/javascript", ".mjs"); '
            'http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), http.server.SimpleHTTPRequestHandler).serve_forever()\' "${1:-8000}"\n',
            encoding="utf-8")
        (self.out / "serve.sh").chmod(0o755)
        c = self.count
        (self.out / "README.md").write_text(
            f"# {self.meta['name']}: the reading site\n\n"
            f"Built {self.meta['made']} by `rb.py site` (readback {self.meta['version']}); artifact {self.meta['pin']}.\n\n"
            "Open `index.html` through a web server, not as a file. The reading mode needs http: PDF.js draws the pages of\n"
            "each note (a browser runs it only over http), and the column beside the pages reads each structured proof and\n"
            "each whole declaration from their own pages. Here:\n\n    ./serve.sh            # then open http://127.0.0.1:8000/\n\n"
            "(`serve.sh 8123` uses another port; it serves `.mjs` files as JavaScript, which older Pythons do not.)\n"
            "On GitHub Pages the folder works as it is. Opened as a file, the chapters, units, structured proofs and Lean\n"
            "source read as usual; a reading page then shows the note in the browser's own PDF viewer, moved to the page of\n"
            "the chosen statement, without marks on the pages, and beside it the statement of each declaration.\n\n"
            f"Pages: {c['chapter_pages']} chapters, {c['note_pages']} notes ({c['pdf_pages']} PDF pages), {c['unit_pages']} units, "
            f"{c['proof_pages']} structured proofs, {c['source_pages']} Lean files.\n"
            "Software and fonts: see `assets/vendor/NOTICE.txt`. The Lean text belongs to its authors: see `about.html`.\n", encoding="utf-8")


def build_site(ws: Path, out: Path, cfg: dict, census: dict, ledger: dict, state: dict, src_root: Path, version: str, made: str,
               notice_dirs: tuple = ()) -> dict:
    (out / "assets").mkdir(parents=True)                     # `out` is new: the caller swaps it in when all pages are written
    (out / "notes").mkdir()
    for f in ("site.css", "site.js"):
        shutil.copy2(ASSETS / f, out / "assets" / f)
    if (ASSETS / "vendor").is_dir():
        shutil.copytree(ASSETS / "vendor", out / "assets" / "vendor")
    S = Site(ws, out, cfg, census, ledger, state, src_root, version, made, notice_dirs)
    S.gather()
    S.source_pages()
    S.proof_pages()
    S.unit_pages()
    S.note_pages()
    S.chapter_pages()
    S.front()
    S.proofs_index()
    S.about()
    S.declarations_index()
    S.stamp()
    S.extras()
    count = S.count
    count["overlay"] = dict(S.tex.count, checked=S.tex.checked, units=len(S.tex.data))
    count["links"] = check_links(out)
    count["bytes"] = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    (out / "site.json").write_text(json.dumps({"schema": "readback/site/1", "made": made, "version": version, "counts": count}, indent=1) + "\n", encoding="utf-8")
    return count


if __name__ == "__main__":                                    # python3 tools/site_pages.py --check-links site/
    if len(sys.argv) == 3 and sys.argv[1] == "--check-links":
        r = check_links(Path(sys.argv[2]))
        print(f"{r['links']:,} internal links, {r['broken']} broken")
        for x in r["examples"]:
            print("  " + x)
        sys.exit(1 if r["broken"] else 0)
    sys.exit("usage: python3 tools/site_pages.py --check-links SITE_DIR")
