#!/usr/bin/env python3
"""The book outline of a workspace: its chapters, and the reading order of the notes of each unit.

The site, the book (the handout), the reading and light editions, the notation graph and the project website all read
the outline through `outline(ws)`, so that one place says which chapter a unit belongs to and in which order its notes
are read.

Where it comes from, first match wins:
1. readback.json, key "book":
       {"title": "…",
        "chapters": [{"numeral": "I", "title": "…", "units": ["155", "153", "154"]}, …],
        "note_order": {"141": ["seesaw-identity", "pair-of-lifts", …], …}}
   "note_order" may be partial: the notes of a unit it does not list follow in the order of their slugs.
2. An older workspace: CHAPTERS and NOTE_ORDER of book/handout/build_handout.py, read without running it.
3. Neither: one chapter per unit that has notes, in the ledger's order of units.

Standard library only.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII",
         "XVIII", "XIX", "XX"]


def _json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _from_handout_builder(ws: Path) -> dict | None:
    """CHAPTERS = [(numeral, title, [unit, …]), …] and NOTE_ORDER = {unit: [slug, …]} of an older workspace."""
    found = {}
    try:
        tree = ast.parse((ws / "book" / "handout" / "build_handout.py").read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id in ("CHAPTERS", "NOTE_ORDER"):
            try:
                found[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    chapters = [{"numeral": str(r[0]), "title": str(r[1]), "units": [str(u) for u in r[2]]}
                for r in found.get("CHAPTERS") or [] if isinstance(r, (list, tuple)) and len(r) == 3]
    if not chapters:
        return None
    order = {str(k): [str(x) for x in v] for k, v in (found.get("NOTE_ORDER") or {}).items() if isinstance(v, (list, tuple))}
    return {"chapters": chapters, "note_order": order}


def notes_by_unit(ws: Path) -> dict[str, list[str]]:
    """The slugs of the notes of every unit, from notes/<slug>/spec.json, in the order of their slugs."""
    out: dict[str, list[str]] = {}
    for spec in sorted((ws / "notes").glob("*/spec.json")):
        unit = _json(spec).get("unit")
        if unit is not None:
            out.setdefault(str(unit), []).append(spec.parent.name)
    return out


def outline(ws) -> dict:
    """{"title", "source", "chapters": [{"numeral", "title", "units", "notes"}], "note_order", "unit_chapter"}.

    "notes" of a chapter are its notes in reading order: unit by unit in the chapter's order, each unit's notes in
    "note_order" and then the rest by slug. "unit_chapter" maps a unit to the numeral of its chapter."""
    ws = Path(ws)
    cfg = _json(ws / "readback.json")
    have = notes_by_unit(ws)
    book, source = cfg.get("book"), "readback.json"
    if not (isinstance(book, dict) and book.get("chapters")):
        book, source = _from_handout_builder(ws), "book/handout/build_handout.py"
    if not book:
        units = [str(u["id"]) for u in _json(ws / "reading" / "ledger.json").get("units") or [] if str(u.get("id")) in have]
        units += [u for u in sorted(have) if u not in units]
        book = {"chapters": [{"numeral": ROMAN[i] if i < len(ROMAN) else str(i + 1), "title": f"Unit {u}", "units": [u]}
                             for i, u in enumerate(units)], "note_order": {}}
        source = "one chapter per unit"
    order = {str(k): [str(x) for x in v] for k, v in (book.get("note_order") or {}).items()}
    chapters, unit_chapter = [], {}
    for ch in book["chapters"]:
        units = [str(u) for u in ch.get("units") or []]
        notes = []
        for u in units:
            unit_chapter[u] = str(ch.get("numeral"))
            listed = [s for s in order.get(u, []) if s in have.get(u, [])]
            notes += listed + [s for s in have.get(u, []) if s not in listed]
        chapters.append({"numeral": str(ch.get("numeral")), "title": str(ch.get("title") or ""), "units": units,
                         "notes": notes})
    return {"title": str(book.get("title") or cfg.get("name") or ""), "source": source, "chapters": chapters,
            "note_order": order, "unit_chapter": unit_chapter}


if __name__ == "__main__":
    import sys
    o = outline(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(f"{o['source']}: {len(o['chapters'])} chapters, {sum(len(c['notes']) for c in o['chapters'])} notes")
    for c in o["chapters"]:
        print(f"  {c['numeral']:>4}  {c['title']}  ({len(c['units'])} units, {len(c['notes'])} notes)")
