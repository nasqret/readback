"""Command line of the notation tools: `rb.py notation <extract|check|report|pointers|letters|all> [options]`.

    extract    dag.json, uses.json            (needs the notes built; --export DIR adds Lean's full forms)
    check      violations.json                (invariants I1-I5; --strict exits 1 on a hard violation)
    report     report.md, proposal.json, index/*.html
    pointers   forward-pointer paragraphs     (dry run unless --write; --print shows the text; --check-pdf)
    slices     the findings split by chapter, one file per chapter (for one agent per chapter)
    letters    --from-memory: write book/notation/letters.json from MEMORY.md (once, to read and correct it)
    all        extract, check and report in turn

Common options (see config.py): --ws, --out, --export, --notes-url, --letters, --overview, --handout-dir, --book-name,
--book-word.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config as _config

COMMANDS = ("extract", "check", "report", "pointers", "slices", "letters", "all")


def cmd_letters(argv) -> int:
    from .letters import parse_memory, to_json
    ap = argparse.ArgumentParser(prog="notation letters")
    _config.add_arguments(ap)
    ap.add_argument("--from-memory", action="store_true", help="parse MEMORY.md and write the letter table")
    ap.add_argument("--force", action="store_true", help="overwrite an existing letters.json")
    a = ap.parse_args(argv)
    cfg = _config.load(a)
    if not a.from_memory:
        ap.error("only --from-memory exists: letters.json is written by hand otherwise (references/notation.md)")
    if not cfg.memory_file.exists():
        print(f"letters: no {cfg.memory_file}")
        return 1
    if cfg.letters_file.exists() and not a.force:
        print(f"letters: {cfg.letters_file} exists (use --force to overwrite it)")
        return 1
    items = parse_memory(cfg.memory_file)
    cfg.letters_file.parent.mkdir(parents=True, exist_ok=True)
    cfg.letters_file.write_text(json.dumps(to_json(items), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"letters: wrote {len(items)} items to {cfg.letters_file}; read it through: the parse is by rules")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help") or argv[0] not in COMMANDS:
        print(__doc__)
        return 0 if not argv or argv[0] in ("-h", "--help") else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "extract":
        from .extract import main as m
    elif cmd == "check":
        from .check_dag import main as m
    elif cmd == "report":
        from .report import main as m
    elif cmd == "pointers":
        from .pointers import main as m
    elif cmd == "slices":
        from .slices import main as m
    elif cmd == "letters":
        m = cmd_letters
    else:
        from .check_dag import main as c
        from .extract import main as e
        from .report import main as r
        for f in (e, c, r):
            rc = f(rest)
            if rc:
                return rc
        return 0
    return m(rest)
