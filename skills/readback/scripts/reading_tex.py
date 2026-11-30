#!/usr/bin/env python3
"""Helpers of the reading and light editions: where things are in a workspace, and TeX text scanning.

Used by reading_build.py, reading_light.py, reading_light_text.py and reading_light_report.py; nothing here writes.
Standard library only.

Layout (every path can be changed with the options of `rb.py reading`; these are the defaults):

    notes/<slug>/<slug>.tex, spec.json, data.tex, concordance.json     the notes (never written by the editions)
    book/generated/chapters.tex                                         the book's chapters (book_build.py)
    book/summary.tex, book/overview.tex, book/generated/preamble-stack.tex
    book/reading/                                                       the policy of the editions (DATA, hand-made)
        rules.json            what the reading edition leaves out; edits of sentences that pointed into the apparatus
        light-rules.json      title page and terminology replacements of the light edition
        light-edits.json      light-only find/replace edits (process language)
        light-conventions.json, light-scopes.json                       sentences and scopes of the numbered conventions
        light-policy.json     decisions that were once code: forms written in full, the macro prefix, ...
    book/notation/phase3/letter-table.json                              the letter table (conventions and light forms)
"""
from __future__ import annotations

import json
import re
from pathlib import Path


class Layout:
    """The places of a workspace that the editions read and write."""

    def __init__(self, ws, book: str = "book", reading: str | None = None, table: str | None = None):
        self.ws = Path(ws).resolve()
        self.notes = self.ws / "notes"
        self.book = self.ws / book                      # where book_build.py wrote generated/ (the "handout")
        self.reading = self.ws / (reading or f"{book}/reading")
        self.table = self.ws / (table or "book/notation/phase3/letter-table.json")

    # the policy files (data)
    @property
    def rules(self) -> Path:
        return self.reading / "rules.json"

    @property
    def light_rules(self) -> Path:
        return self.reading / "light-rules.json"

    @property
    def light_edits(self) -> Path:
        return self.reading / "light-edits.json"

    @property
    def light_conventions(self) -> Path:
        return self.reading / "light-conventions.json"

    @property
    def light_scopes(self) -> Path:
        return self.reading / "light-scopes.json"

    @property
    def light_policy(self) -> Path:
        return self.reading / "light-policy.json"

    def note_files(self, slug: str) -> list[Path]:
        d = self.notes / slug
        files = [d / "data.tex"] + sorted(p for p in d.glob("*.tex") if p.name not in (f"{slug}.tex", "data.tex"))
        return [p for p in files if p.is_file()] + [d / f"{slug}.tex"]


def jread(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------------------------------------ TeX text
def matching_brace(s: str, i: int) -> int | None:
    """The index of the brace that closes the one at s[i] (escaped braces and comments skipped)."""
    depth, j, n = 0, i, len(s)
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "%":
            k = s.find("\n", j)
            j = n if k < 0 else k
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return None


def brace_depths(s: str) -> list[int]:
    """depth[i]: the brace depth before s[i] (escaped braces and comments skipped)."""
    depth, out, i, n = 0, [0] * (len(s) + 1), 0, len(s)
    while i < n:
        out[i] = depth
        c = s[i]
        if c == "\\" and i + 1 < n:
            out[i + 1] = depth
            i += 2
            continue
        if c == "%":
            k = s.find("\n", i)
            k = n if k < 0 else k
            for q in range(i, k):
                out[q] = depth
            i = k
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    out[n] = depth
    return out


def strip_comments(s: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", s)


def drop_command(s: str, name: str) -> str:
    """s without every \\name{...} (with its balanced argument)."""
    out, i = [], 0
    pat = re.compile(r"\\" + name + r"(?![A-Za-z@])\s*\{")
    while True:
        m = pat.search(s, i)
        if not m:
            out.append(s[i:])
            return "".join(out)
        j = matching_brace(s, m.end() - 1)
        if j is None:
            out.append(s[i:])
            return "".join(out)
        out.append(s[i:m.start()])
        i = j + 1


def tex_escape(s: str) -> str:
    return re.sub(r"([&%#_$])", r"\\\1", s)


def loose(old: str) -> re.Pattern:
    """old as a pattern in which every run of white space matches any run of white space."""
    parts = [re.escape(p) for p in re.split(r"\s+", old.strip())]
    return re.compile(r"\s+".join(parts))


def apply_edits(text: str, edits: list[dict], where: str, problems: list[str]) -> tuple[str, int]:
    """Edits {"old", "new"}: each must match exactly one place (white space aside), else it is reported, not applied."""
    done = 0
    for e in edits:
        pat = loose(e["old"])
        hits = pat.findall(text)
        if len(hits) != 1:
            problems.append(f"{where}: the edit \"{e['old'][:60]}...\" matches {len(hits)} places, not one; not applied")
            continue
        text = pat.sub(lambda m: e["new"], text, count=1)
        done += 1
    return text, done
