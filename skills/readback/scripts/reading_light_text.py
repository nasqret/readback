#!/usr/bin/env python3
"""Text transformations of the light edition: the terminology of the owner's decisions of 28 Nov 2026.

Applied by reading_build.py --light to the copy of each note (and, where they apply, to the summary and the overview
of the book); the notes and the full book keep their wording. Every transformation counts its hits; what could not be
decided mechanically is counted as a leftover.

The policy (the example of the skill, `references/reading.md`, "The example policy"):

1. Units. "unit 148", "units 140, 141", "unit \\emph{Columns}" become the note's title ("the note \\emph{Title}") when one
   note treats the unit, the chapter ("Chapter~VI") when several do, and "this note" for the unit of the note itself
   when one note treats it. A unit that no note treats (a background library) becomes "the part of the archive on
   \\emph{Title}". "this unit" and "the unit" become "this note". The map is `book_outline.outline(ws)` and the `unit` of
   each spec.json: notes and chapters instead of units.
2. Inputs. "Input N" becomes "Fact N" (labels, references, headings); lower-case "input(s)" is left, and counted.
3. Process text. The paragraphs "How this note was written." and "Revision." are removed; so is every sentence of plain
   prose (no formula) that speaks of the dossier, the second reader or reading, the reading agent, the referee, the
   program check, the census, leaf steps, structured proofs, or what "I read"; sentences that mix such a term with a
   formula are kept and counted.
4. "Notes on the formal text" becomes "Remarks on the formal proof".

The words are the defaults below; `light-policy.json` ("terminology") may change them for another project:
    {"terminology": {"input_word": "Input", "fact_word": "Fact",
                     "retitle_from": "Notes on the formal text", "retitle_to": "Remarks on the formal proof",
                     "process_blocks": ["How this note was written", "Revision"]}}
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reading_tex import Layout, jread, tex_escape  # noqa: E402

DEFAULTS = {"input_word": "Input", "fact_word": "Fact", "retitle_from": "Notes on the formal text",
            "retitle_to": "Remarks on the formal proof", "process_blocks": ["How this note was written", "Revision"]}

NUMS = r"\d+(?:\s*(?:,|and|to|--|–|,\s*and)\s*~?\d+)*"

PROCESS = [
    ("dossier", r"\bdossiers?\b"),
    ("second reader", r"\bsecond\s+reader\b"),
    ("second reading", r"\bsecond\s+reading\b|\breading\s+agent\b|\bother\s+agent\b"),
    ("referee", r"\breferee"),
    ("program check", r"\bprogram\s+check|\bchecked\s+by\s+(?:a\s+)?program|\bby\s+(?:a\s+)?program\b|\ba\s+program\s+(?:compared|reads|read|lists)"),
    ("census", r"\bcensus\b"),
    ("leaf steps", r"\bleaf\s+steps?\b|\\Unit(?:Steps|Proofs)\b"),
    ("structured proofs", r"\bstructured\s+proofs?\b"),
    ("first person", r"\b(?:I|we)\s+(?:read|compared|checked|did\s+not\s+(?:compare|open|read|study|run)|followed|recomputed|verified|worked\s+out)\b"),
    ("the reader's", r"\b(?:the\s+)?reader.s\s+(?:dossier|list|steps?|reading|comparisons?|corrected)"),
]
PROCESS_RE = [(n, re.compile(p, re.I if n != "first person" else 0)) for n, p in PROCESS]
SPLIT = re.compile(r"(?<=[a-z\)\}\]\d~\$])\.(?=\s+(?:[A-Z\\\$]|\\emph))")
PAREN = re.compile(r"\s*\((?:[^()$\\]|\\(?:emph|textbf|S|kw)\{[^{}]*\}|\\[a-zA-Z]+)*?\)")
CLAUSE = re.compile(r",?\s+as\s+(?:this\s+note.s\s+|the\s+|this\s+unit.s\s+)?(?:reader.s\s+)?dossier\s+reads?\s+(?:them|it)", re.I)


def balanced(t: str) -> bool:
    """Braces and \\begin/\\end pairs of a piece of TeX are balanced (so that removing it cannot unbalance the text)."""
    t = re.sub(r"\\[{}]", "", t)
    return t.count("{") == t.count("}") and len(re.findall(r"\\begin\{", t)) == len(re.findall(r"\\end\{", t))


def join_refs(refs: list) -> str:
    out = []
    for r in refs:
        if r not in out:
            out.append(r)
    if len(out) <= 1:
        return "".join(out)
    return ", ".join(out[:-1]) + " and " + out[-1]


def leftovers(text: str) -> Counter:
    """What the rules did not decide: remaining unit(s), lower-case input(s), member(s), and process terms."""
    c = Counter()
    c["unit"] = len(re.findall(r"\bunits?\b", text))
    c["input (lower case)"] = len(re.findall(r"\binputs?\b", text))
    c["member"] = len(re.findall(r"\bmembers?\b", text))
    for n, rx in PROCESS_RE:
        c[n] = len(rx.findall(text))
    c["Claude"] = len(re.findall(r"\bClaude\b", text))
    return c


class LightText:
    def __init__(self, layout: Layout):
        self.L = layout
        pol = (jread(layout.light_policy, {}) or {}).get("terminology") or {}
        self.words = {**DEFAULTS, **pol}
        self._maps: dict = {}
        self._edits = None

    # ---------------------------------------------------------------------------------------- the map of units
    def maps(self) -> dict:
        """unit -> {'notes': [slug...], 'chapter': 'VI', 'titles': {slug: title}}; unit titles; folder names -> units."""
        if self._maps:
            return self._maps
        from book_outline import outline
        out = outline(self.L.ws)
        chapter_of = out["unit_chapter"]
        by_unit: dict = {}
        for spec in sorted(self.L.notes.glob("*/spec.json")):
            s = jread(spec, {})
            u = str(s.get("unit"))
            by_unit.setdefault(u, {"notes": [], "titles": {}})
            by_unit[u]["notes"].append(spec.parent.name)
            by_unit[u]["titles"][spec.parent.name] = s.get("title") or spec.parent.name
        for u, d in by_unit.items():
            d["chapter"] = chapter_of.get(u)
        ledger = self.L.ws / "reading" / "ledger"
        units = (jread(ledger / "units.json", {}) or {}).get("units") or []
        titles = jread(ledger / "titles.json", None)
        if not isinstance(titles, dict):
            titles = {str(u.get("id")): u.get("title", "") for u in units}
        names: dict = {}
        for u in units:
            for m in u.get("modules", []):
                for seg in m.split("."):
                    names.setdefault(seg, set()).add(str(u["id"]))
        folder = {}
        for n, ids in names.items():
            h = sorted((i for i in ids if i in by_unit), key=lambda x: (len(x), x))
            if len(h) == 1:
                folder[n] = h[0]
        self._maps = {"by_unit": by_unit, "chapter_of": chapter_of, "titles": titles, "folder": folder}
        return self._maps

    def unit_ref(self, u: str, own_unit, own_slug) -> str:
        M = self.maps()
        d = M["by_unit"].get(u)
        if d:
            if len(d["notes"]) == 1:
                if u == own_unit:
                    return "this note"
                return "the note \\emph{%s}" % tex_escape(d["titles"][d["notes"][0]])
            return "Chapter~%s" % d["chapter"] if d["chapter"] else "the notes on \\emph{%s}" % tex_escape(M["titles"].get(u, u))
        t = M["titles"].get(u)
        return ("the part of the archive on \\emph{%s}" % tex_escape(t)) if t else "another part of the archive"

    # ---------------------------------------------------------------------------------------- the rules
    def units(self, text: str, own_unit, own_slug, hits: Counter) -> str:
        M = self.maps()

        def by_number(m):
            cap = m.group(1)[0].isupper()
            nums = re.findall(r"\d+", m.group(2))
            ref = join_refs([self.unit_ref(u, own_unit, own_slug) for u in nums])
            hits["unit number -> note or chapter"] += 1
            return ref[0].upper() + ref[1:] if cap else ref
        text = re.sub(r"\b([Uu]nits?)\s*~?\s*(" + NUMS + r")", by_number, text)

        def by_name(m):
            name = m.group(2).strip()
            u = M["folder"].get(name) or M["folder"].get(name.split(".")[-1]) or M["folder"].get(name.split(".")[-1].capitalize())
            ref = None
            if u:
                ref = self.unit_ref(u, own_unit, own_slug)
            else:
                for uu, t in M["titles"].items():                     # a title of a unit or a note in full
                    if t == name and uu in M["by_unit"]:
                        ref = self.unit_ref(uu, own_unit, own_slug)
                if ref is None:
                    for uu, d in M["by_unit"].items():
                        if any(tt.startswith(name) for tt in d["titles"].values()):
                            ref = self.unit_ref(uu, own_unit, own_slug)
                            break
                if ref is None and name.startswith(("Lib.", "New.")):
                    ref = "the part of the archive on \\emph{%s}" % tex_escape(name.split(".", 1)[1].replace(".", " "))
                if ref is None:
                    hits["unit name left"] += 1
                    return m.group(0)
            hits["unit name -> note or chapter"] += 1
            return ref
        text, n = re.subn(r"\bunits?\s*\\emph\{[^}]*\},\s*(?=Chapter~)", "", text)
        hits["unit name before a chapter and note dropped"] += n
        text = re.sub(r"\b(?:the |The )?(units?)\s*~?\\emph\{([^}]*)\}", by_name, text)
        for pat, rep, label in [(r"\bunits\s+on\b", "parts on", "units on -> parts on"),
                                (r"\bunit\s+on\b", "part on", "unit on -> part on"),
                                (r"(background\s+library, )unit\s+of\b", r"\1part on", "background library, unit of -> part on"),
                                (r"\bunits\s+of\s+(the\s+folders|Chapter~|the\s+argument)", r"parts of \1", "units of the folders/chapter -> parts"),
                                (r"(Notes?~[A-Z]\w*)\s+of\s+its\s+unit\b", r"\1 of its group", "Note X of its unit -> its group")]:
            text, n = re.subn(pat, rep, text)
            hits[label] += n
        multi = bool(own_unit and len((M["by_unit"].get(own_unit) or {}).get("notes", [])) > 1)
        if multi:                                     # "the other three notes of the unit": the group of notes
            text, n = re.subn(r"\bnotes\s+of\s+(?:the|this)\s+unit\b", "notes of this group", text)
            hits["notes of the unit -> notes of this group"] += n

        def this_unit(m):
            w = m.group(1)
            out = "this group of notes" if multi else "this note"
            hits["this/the unit -> " + out] += 1
            return out[0].upper() + out[1:] if w[0].isupper() else out
        text = re.sub(r"\b((?:[Tt]his|[Tt]he|[Tt]hat))\s+unit(?!\s*(?:group|element|ball|circle|vector|interval|sphere|ideal|matrix|disc|root|lattice|cube|square|norm|of\s+the\s+ring|\\m|\$))\b", this_unit, text)
        text, n = re.subn(r"\bOne\s+unit\s+of\s+the\s+Lean\s+(artifact|archive)", r"One part of the Lean \1", text)
        hits["One unit of the Lean archive -> One part"] += n
        text, n = re.subn(r"(Chapter~[IVX]+)\s*\(\1,\s*", r"\1 (", text)
        hits["'Chapter X (Chapter X, ...' shortened"] += n
        for pat, rep, label in [(r"\bone\s+units?\b", "one part", "one unit -> one part"),
                                (r"\b(other|later|earlier|previous)\s+units\b", r"\1 notes", "other units -> other notes"),
                                (r"\banother\s+unit\b", "another note", "another unit -> another note"),
                                (r"\bthe\s+other\s+unit\b", "the other note", "the other unit -> the other note"),
                                (r"\bthe\s+same\s+unit\b", "the same chapter", "the same unit -> the same chapter")]:
            text, n = re.subn(pat, rep, text)
            hits[label] += n
        return text

    def inputs(self, text: str, hits: Counter) -> str:
        """The word for a result taken from elsewhere: "Input" -> "Fact" (owner, 28 Nov 2026), in text and macros."""
        iw, fw = self.words["input_word"], self.words["fact_word"]

        def f(m):
            hits[f"{iw} -> {fw}"] += 1
            return fw + m.group(1)
        text = re.sub(r"(?<![\\A-Za-z:@])" + re.escape(iw) + r"(s?)\b", f, text)
        il, fl = iw[0].lower() + iw[1:], fw[0].lower() + fw[1:]

        def g(m):
            hits[f"{il} -> {fl} (lower case)"] += 1
            return fl + m.group(1)
        return re.sub(r"(?<![\\A-Za-z:@])" + re.escape(il) + r"(s?)\b", g, text)

    def retitle(self, text: str, hits: Counter) -> str:
        a, b = self.words["retitle_from"], self.words["retitle_to"]
        pat = re.compile(r"\s+".join(re.escape(w) for w in a.split()))
        hits[f"{a} -> {b}"] += len(pat.findall(text))
        return pat.sub(b, text)

    def process_blocks_re(self):
        names = "|".join(re.escape(x) for x in self.words["process_blocks"])
        return re.compile(r"\\subhead\{(?:" + names + r")\.\}.*?(?=\\subhead\{|\\head\{|\\sect\{|\n\\end\{(?:enumerate|itemize)\})", re.S)

    @staticmethod
    def process_sentences(text: str, hits: Counter, left: Counter) -> str:
        """Remove the sentences of plain prose that speak of the process; count the mixed ones that stay."""
        out, pos = [], 0
        for m in SPLIT.finditer(text):
            out.append(text[pos:m.end()])
            pos = m.end()
        out.append(text[pos:])
        kept = []
        for sent in out:
            trig = [n for n, rx in PROCESS_RE if rx.search(sent)]
            if not trig:
                kept.append(sent)
                continue
            plain = not re.search(r"\$|\\m\{|\\\[|\\begin\{|\\ref\{|\\item|\\sect|\\head|\\subhead|\\statement|\\label|\\cite|\\emph\{Fact|\\textbf", sent)
            if plain and len(sent) < 700 and balanced(sent):
                hits["process sentence removed: " + trig[0]] += 1
                kept.append("\n" if sent.endswith("\n") else "")
            else:
                for n in trig:
                    left[n] += 1
                kept.append(sent)
        return "".join(kept)

    @staticmethod
    def process_parentheses(text: str, hits: Counter) -> str:
        """Remove a parenthesis of plain prose that cites the process, and the clause "as the dossier reads them"."""
        def f(m):
            if balanced(m.group(0)) and any(rx.search(m.group(0)) for _, rx in PROCESS_RE):
                hits["process parenthesis removed"] += 1
                return ""
            return m.group(0)
        text = PAREN.sub(f, text)
        text, n = CLAUSE.subn("", text)
        hits["clause 'as the dossier reads them' removed"] += n
        return text

    def transform_note(self, slug: str, body: str) -> tuple[str, Counter, Counter]:
        spec = jread(self.L.notes / slug / "spec.json", {})
        own = str(spec.get("unit"))
        hits, left = Counter(), Counter()
        body, n = self.process_blocks_re().subn("", body)
        hits["paragraph removed: " + " / ".join(self.words["process_blocks"])] += n
        body = self.process_sentences(body, hits, left)
        body = self.process_parentheses(body, hits)
        body = self.retitle(body, hits)
        # the counts of the reading project in the opening box of the note
        body, n = re.subn(r"(?:all\s+)?\\UnitInNote\{\}(?:\s+named)?\s+of\s+(?:the\s+unit.s\s+|its\s+|the\s+)\\UnitMembers\{\}(?:\s+declarations|\s+members)?",
                          r"\\UnitInNote{} declarations", body)
        hits["declaration counts of the unit dropped"] += n
        body = self.units(body, own, slug, hits)
        body = self.inputs(body, hits)
        return body, hits, left

    def transform_front(self, text: str, where: str) -> tuple[str, Counter, Counter]:
        hits, left = Counter(), Counter()
        text = self.process_sentences(text, hits, left)
        text = self.retitle(text, hits)
        text = self.units(text, None, None, hits)
        text = self.inputs(text, hits)
        return text, hits, left

    # ---------------------------------------------------------------------------------------- the edit layer
    def load_edits(self) -> list[dict]:
        """book/reading/light-edits.json: per-note find/replace edits, applied to the light copy after the rules above.
        Each edit: "in" (a note slug, or "summary", "overview"), "find" (white space matches any white space), "replace",
        "kind" ("deleted": a clause or sentence that only tells who read or checked what; "rephrased": the mathematics
        kept, the process dropped), "count" (the number of places it must match; default 1)."""
        if self._edits is None:
            self._edits = (jread(self.L.light_edits, {}) or {}).get("edits", [])
        return self._edits

    def apply_light_edits(self, text: str, scope: str, hits: Counter, problems: list) -> str:
        for e in self.load_edits():
            if e["in"] != scope:
                continue
            parts = [re.escape(p) for p in re.split(r"\s+", e["find"].strip())]
            pat = re.compile(r"\s+".join(parts))
            want = e.get("count", 1)
            found = len(pat.findall(text))
            if found != want:
                problems.append(f"light-edits.json ({scope}): \"{e['find'][:60]}...\" matches {found} places, not {want}; not applied")
                continue
            rep = e["replace"]
            text = pat.sub(lambda m: rep, text)
            hits["light edit: " + e["kind"]] += found
        return text
