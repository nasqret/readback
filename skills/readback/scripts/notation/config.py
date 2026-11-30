"""Where the notation tools read and write, and their options.

Everything is relative to the workspace (`--ws`, default the current directory). Defaults, each overridable by
readback.json (key "notation", a dictionary) or by a command-line option:

| setting         | readback.json                     | option         | default |
|-----------------|-----------------------------------|----------------|---------|
| output          | notation.out                      | --out          | book/notation |
| Lean export     | notation.export                   | --export       | export/ or ../export/ if it holds signatures.json.gz, else none |
| notes URL       | notation.notes_url, or "notes_url", or "site_url" + "/notes/" | --notes-url | none: relative links `<slug>.pdf#nameddest=...` |
| letter table    | notation.letters                  | --letters      | book/notation/letters.json, else MEMORY.md |
| overview        | notation.overview                 | --overview     | book/handout/overview.tex, if it exists |
| book directory  | notation.handout_dir              | --handout-dir  | book/handout |
| book name       | notation.book_name                | --book-name    | handout (the .aux and .toc that give page numbers) |
| word for pointers | notation.book_word              | --book-word    | handout ("later in the handout") |

The export directory is optional: without it there are no Lean full forms, and the report says so.
Standard library only.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    ws: Path
    out: Path
    export: "Path | None"
    notes_url: str
    letters_file: Path
    memory_file: Path
    overview: "Path | None"
    handout_dir: Path
    book_name: str = "handout"
    book_word: str = "handout"
    raw: dict = field(default_factory=dict)


def add_arguments(ap) -> None:
    ap.add_argument("--ws", default=".", help="the workspace (default: the current directory)")
    ap.add_argument("--out", default=None, help="where dag.json, uses.json, violations.json and the report are (default book/notation)")
    ap.add_argument("--export", default=None, help="directory with signatures.json.gz (and export-deps.json.gz); optional")
    ap.add_argument("--notes-url", default=None, help="base URL of the published note PDFs, ending in '/' (for pointers)")
    ap.add_argument("--letters", default=None, help="the letter table (default book/notation/letters.json, else MEMORY.md)")
    ap.add_argument("--overview", default=None, help="the overview's TeX file (default book/handout/overview.tex if present)")
    ap.add_argument("--handout-dir", default=None)
    ap.add_argument("--book-name", default=None)
    ap.add_argument("--book-word", default=None)


def _json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load(args=None, **kw) -> Config:
    """Config from parsed arguments (an object with the attributes of add_arguments) and/or keyword overrides."""
    g = lambda k, d=None: kw.get(k, getattr(args, k, None) if args is not None else None) or d
    ws = Path(g("ws", ".")).resolve()
    rb = _json(ws / "readback.json")
    n = rb.get("notation") if isinstance(rb.get("notation"), dict) else {}

    def pick(opt, key, default=None):
        v = g(opt)
        return v if v is not None else n.get(key, default)

    rel = lambda v: None if v in (None, "") else (Path(v) if Path(v).is_absolute() else ws / v)
    out = rel(pick("out", "out", "book/notation"))
    export = rel(pick("export", "export"))
    if export is None:
        for cand in (ws / "export", ws.parent / "export"):
            if (cand / "signatures.json.gz").exists():
                export = cand
                break
    notes_url = pick("notes_url", "notes_url") or rb.get("notes_url") or (
        (rb["site_url"].rstrip("/") + "/notes/") if rb.get("site_url") else "")
    if notes_url and not notes_url.endswith("/"):
        notes_url += "/"
    hd = rel(pick("handout_dir", "handout_dir", "book/handout"))
    ov = rel(pick("overview", "overview"))
    if ov is None:
        ov = hd / "overview.tex"
    if not ov.exists():
        ov = None
    return Config(ws=ws, out=out, export=export, notes_url=notes_url,
                  letters_file=rel(pick("letters", "letters", "book/notation/letters.json")),
                  memory_file=ws / n.get("memory", "MEMORY.md"), overview=ov, handout_dir=hd,
                  book_name=pick("book_name", "book_name", "handout"), book_word=pick("book_word", "book_word", "handout"),
                  raw=n)
