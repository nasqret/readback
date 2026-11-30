"""The handout-wide letter table: which letters (and which full forms) the book fixes, and in which scope.

The notation graph (extract.py) needs to know the letters that the whole book, a chapter or a unit fixes: one letter, one
meaning (invariant I4) is checked against them. They are data, in one file, `book/notation/letters.json`:

    {"schema": "readback/notation-letters/1",
     "items": [
       {"sym": "\\Lambda", "gloss": "the von Mangoldt function", "scope": "global"},
       {"sym": "k", "gloss": "a number field", "scope": "chapter:V"},
       {"sym": "X", "gloss": "a finite set", "scope": "unit:141/150"},
       {"sym": "x", "gloss": "a point of the lattice", "scope": "note:seesaw-identity"},
       {"sym": "\\Sigma", "gloss": "the set of places", "scope": "overview"},
       {"sym": "m(D)", "gloss": "the multiplicity, a function of the data D", "scope": "global", "kind": "full form"},
       {"sym": "\\kappa", "gloss": "the exponent", "scope": "chapter:VII", "kind": "renaming", "was": "k"}]}

* `sym`: the symbol as TeX (Unicode such as `N₀` is converted); `gloss`: what it denotes, in words.
* `scope`: `global` (the whole book), `overview` (the overview only), `chapter:<numeral>` (a chapter of the outline),
  `unit:<id>` or `unit:<id>/<id>` (the notes of those units), `note:<slug>`.
* `kind`: `letter` (default), `full form` (a function written with all its arguments, by the signature rule) or
  `renaming` (with `was`, the old symbol).
* `line` (optional): a number for the place in the source; else the position in the list.

Fallback for an older workspace without that file: the letters that MEMORY.md fixes, parsed by rules (`parse_memory`;
bullets that contain "letters", scopes `Chapter V:`, `unit 141:`, `(N3: slug)`). `rb.py notation letters --from-memory`
writes the table from them once, so that the data can be read and corrected.

Standard library only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .texscan import uni_to_tex

# =============================================================================================== the table

def _scope(s) -> tuple:
    if isinstance(s, (list, tuple)):
        return (str(s[0]), None if len(s) < 2 or s[1] is None else str(s[1]))
    s = str(s or "global")
    if ":" in s:
        k, v = s.split(":", 1)
        return (k.strip(), v.strip())
    return (s.strip(), None)


def from_json(path: Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for i, it in enumerate(data.get("items") or [], 1):
        tex = uni_to_tex(str(it.get("sym", "")).strip(" .:"))
        if not tex:
            continue
        kind = it.get("kind") or "letter"
        out.append({"sym": tex, "gloss": str(it.get("gloss", "")).strip(" :,."), "scope": _scope(it.get("scope")),
                    "line": it.get("line") or i, "kind": kind, "raw": it.get("raw") or "",
                    **({"was": uni_to_tex(str(it["was"]))} if it.get("was") else {})})
    return out


def to_json(items: list[dict]) -> dict:
    """The table for letters.json, from parsed items (the reader of MEMORY.md)."""
    rows = []
    for it in items:
        k, v = it["scope"]
        row = {"sym": it["sym"], "gloss": it["gloss"], "scope": k if v is None else f"{k}:{v}"}
        if it["kind"] != "letter":
            row["kind"] = it["kind"]
        if it.get("was"):
            row["was"] = it["was"]
        rows.append(row)
    return {"schema": "readback/notation-letters/1", "items": rows}


def load_letters(cfg) -> tuple[list[dict], dict]:
    """(items, source): the table from letters.json when it exists, else parsed from MEMORY.md, else empty.
    `source` = {"kind": "letters.json" | "MEMORY.md" | "none", "path": ..., "label": the name shown in the graph}."""
    lp, mp = cfg.letters_file, cfg.memory_file
    if lp is not None and lp.exists():
        return from_json(lp), {"kind": "letters.json", "path": str(lp), "label": lp.name}
    if mp is not None and mp.exists():
        return parse_memory(mp), {"kind": "MEMORY.md", "path": str(mp), "label": mp.name}
    return [], {"kind": "none", "path": None, "label": "letters.json"}


# =============================================================================================== MEMORY.md (fallback)



MEM_SCOPE = re.compile(r"(?P<m>Chapters?\s+(?P<ch>[IVX]+(?:\s*[–-]\s*[IVX]+)?)|units?\s+(?P<u>\d+(?:/\d+)*)(?:\s*\((?P<uw>[^)]*)\))?)\s*:")
MEM_NOTE = re.compile(r"\((?P<n>N\d):\s*(?P<slug>[a-z0-9-]+)\)")


def _mem_items(seg: str) -> list[str]:
    """Items of a MEMORY segment: split at ';' and, inside a list, at ',' (outside parentheses and backticks)."""
    out, depth, cur, tick = [], 0, [], False
    for c in seg:
        if c == "`":
            tick = not tick
        if not tick:
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
        if c in ";," and depth <= 0 and not tick:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
    out.append("".join(cur))
    return [x.strip(" .\n") for x in out if x.strip(" .\n")]


SYM_HEAD = re.compile(r"^(?:the\s+|places\s+|letters\s+)?(?P<sym>(?:\\check\\Psi|\\[A-Za-z]+|[^\s:(,=]+?)(?:_\{[^}]*\}|\^\{?[^\s(]*\}?|_[^\s(:]+)?(?:\([^)]*\))?)(?=\s|:|$|=)")


WORDISH = re.compile(r"^[a-z][a-z\-]{1,}$")
KNOWN_NAMES = {"tops", "rem", "budget", "par", "deg", "idem", "rd", "res", "cov", "tw", "per", "thick", "rows", "columns",
               "rp", "Pl", "Ask", "Col", "Row"}
MATH_TOKEN = re.compile(r"(?<![A-Za-z])((?:[^\x00-\x7F\s,;:()\[\]→“”\"'’‘—–]|[A-Za-z](?![A-Za-z]))[^\s,;:]*?)(?=[\s,;:]|$)")


def _first_math(item: str) -> tuple[str, int, int] | None:
    """The first math symbol of a phrase ('polar functions ℰ with residue ω' -> ℰ)."""
    for m in MATH_TOKEN.finditer(item):
        tok = m.group(1).strip(".")
        if "(" in tok and tok.count("(") > tok.count(")"):          # extend to the closing parenthesis
            e = item.find(")", m.end(1))
            if e > 0:
                tok = item[m.start(1):e + 1]
                return tok, m.start(1), e + 1
        if tok and tok.lower() not in ("a", "i") or tok in ("a", "i") and re.search(r"\bis\s+%s\b|\b%s\s+in\b" % (tok, tok), item):
            if re.fullmatch(r"[A-Za-z]", tok) and re.search(r"\b%s\s+(?:of|is)\b" % re.escape(tok), item) is None and tok in "aAI":
                continue
            return tok, m.start(1), m.end(1)
    return None


def parse_memory(path: Path) -> list[dict]:
    # fallback reader of the letters of an older workspace: MEMORY.md is prose, parsed by rules (see load_letters)
    """The letters that MEMORY.md fixes: symbol (TeX), gloss, scope (global, chapter, unit, note, overview), the
    source line, and renamings (old -> new)."""
    lines = path.read_text(encoding="utf-8").split("\n")
    bullets, cur = [], None
    for i, ln in enumerate(lines, 1):
        if ln.startswith("* "):
            cur = {"line": i, "text": ln[2:]}
            bullets.append(cur)
        elif cur is not None and ln.strip():
            cur["text"] += "\n" + ln
        elif not ln.strip():
            cur = None
    out = []

    def emit(sym, gloss, sc, line, kind, raw, **kw):
        tex = uni_to_tex(sym.strip(" .:"))
        if not tex or tex.lower() in ("and", "or", "the", "a", "an", "setting"):
            return
        out.append(dict({"sym": tex, "gloss": gloss.strip(" :,."), "scope": sc, "line": line, "kind": kind, "raw": raw}, **kw))

    for b in bullets:
        txt = b["text"]
        if not (re.search(r"\bletters\b", txt) or "full forms (signature rule)" in txt or "(fix pass)" in txt):
            continue
        if "notation DAG" in txt:
            continue
        body = txt
        lead = re.match(r"^\s*[\d-]+(?:\s*\([^)]*\))?:\s*", body)
        if lead:
            body = body[lead.end():]
        parts = re.split(r"\n\s*-\s+", body)
        head, subs = parts[0], parts[1:]
        chunks = [head] + subs
        segments = []
        for chunk in chunks:
            kind = "full form" if "full forms (signature rule)" in txt and "New letters" not in chunk else "letter"
            if "New letters of the overview" in chunk:
                a, b2 = chunk.split("New letters of the overview", 1)
                segments.append((("global", None), a, "full form" if "full forms" in txt else kind))
                segments.append((("overview", None), b2.lstrip(": "), "letter"))
                continue
            pos, scope = 0, ("global", None)
            for m in MEM_SCOPE.finditer(chunk):
                segments.append((scope, chunk[pos:m.start()], kind))
                scope = ("chapter", m.group("ch")) if m.group("ch") else ("unit", m.group("u"))
                pos = m.end()
            segments.append((scope, chunk[pos:], kind))
        for scope, seg, kind in segments:
            seg = " ".join(seg.split())
            pieces, last = [], 0
            for m in MEM_NOTE.finditer(seg):
                pieces.append((seg[last:m.start()], ("note", m.group("slug"))))
                last = m.end()
            pieces.append((seg[last:], None))
            for text, note in pieces:
                sc = note or scope
                lead2 = re.search(r"(?:binding[^:]*|letters[^:;]*?|added by[^:]*|the overview[^:]*fixed these forms[^:]*):\s*", text)
                if lead2 and lead2.start() < 200:
                    text = text[lead2.end():]
                for item in [y for x in _mem_items(text) for y in re.split(r"\.\s+(?=[A-Z])", x)]:
                    item = re.sub(r"`[^`]*`", lambda m: m.group(0).replace(",", " "), item)
                    if not item or len(item) > 170 or item.startswith(("Setting", "notes follow", "MEMORY", '"', "“", "Chapter I writes")):
                        continue
                    m = re.match(r"^(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)+) (?:adds|writes)\s+(?:the [a-z ]+ )?(?P<rest>.+)$", item)
                    if m:
                        rest = m.group("rest")
                        for _ in range(3):
                            rest = re.sub(r"\s\((?:[^()]|\([^()]*\))*\)", "", rest)
                        for piece in re.split(r"\s+and\s+", rest):
                            tok = piece.split()[0].strip(" .") if piece.split() else ""
                            if tok and not WORDISH.match(tok):
                                emit(tok, m.group("rest"), ("note", m.group("slug")), b["line"], "letter", item)
                        continue
                    m = re.match(r"^(?P<gloss>.*?)\b(?P<old>\S+)\s*→\s*(?P<new>\[[^\]]*\]|\S+)$", item)
                    if m:
                        emit(m.group("new"), (m.group("gloss") + " (was " + m.group("old") + ")").strip(), sc, b["line"],
                             "renaming", item, was=uni_to_tex(m.group("old")))
                        continue
                    m = re.match(r"^the old (?P<old>\S+) is (?P<new>\S+)$", item)
                    if m:
                        emit(m.group("new"), "was " + m.group("old"), sc, b["line"], "renaming", item, was=uni_to_tex(m.group("old")))
                        continue
                    m = re.match(r"^(?:the )?(?P<gloss>[a-z][a-z ]+?) (?:of (?P<of>.+?) )?is (?P<sym>\S+)(?: (?P<rest>.*))?$", item)
                    if m and not WORDISH.match(m.group("sym")):
                        where = m.group("rest") or ""
                        sc2 = sc
                        cm = re.search(r"in Chapter ([IVX]+)", where)
                        if cm:
                            sc2 = ("chapter", cm.group(1))
                        emit(m.group("sym"), m.group("gloss") + (" of " + m.group("of") if m.group("of") else "") + (" " + where if where else ""),
                             sc2, b["line"], kind, item)
                        continue
                    m = re.match(r"^(?P<sym>\S+) in the overview$", item)
                    if m:
                        emit(m.group("sym"), "the lift index", ("overview", None), b["line"], kind, item)
                        continue
                    if ": " in item:
                        pre_, post_ = item.split(": ", 1)
                        if re.match(r"^[a-z]+(?:\s+[a-zA-Z]+){2,}$", pre_):
                            item = post_                              # '… written as functions of D: m(D)'
                    m = SYM_HEAD.match(item)
                    sym = m.group("sym").strip(":") if m else ""
                    if re.fullmatch(r"[A-Z][a-z]{3,}", sym or "") and sym not in KNOWN_NAMES:
                        continue                                      # 'the Filling notes say …': not a symbol
                    if not sym or (WORDISH.match(sym) and sym not in KNOWN_NAMES):
                        fm = _first_math(item)
                        if not fm:
                            continue
                        sym, a0, a1 = fm
                        gloss = (item[:a0] + " " + item[a1:]).strip()
                    else:
                        gloss = item[m.end():].strip(" :")
                    if re.match(r"^[∣≤≥<>∈]", gloss):
                        continue
                    am = re.match(r"^and (\S+)\s*(.*)$", gloss)
                    if am and not WORDISH.match(am.group(1)):
                        emit(sym, am.group(2), sc, b["line"], kind, item)
                        emit(am.group(1), am.group(2), sc, b["line"], kind, item)
                        continue
                    emit(sym, gloss, sc, b["line"], kind, item)
    return out


