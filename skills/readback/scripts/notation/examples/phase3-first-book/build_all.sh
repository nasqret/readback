#!/bin/sh
# EXAMPLE of phase 3 (the letter table) from the first large reading: it hard-codes that workspace (its chapters I-VIII, notes,
# owner decisions, proposals in ../phase2). It does not generalise; see references/notation.md, "Phase 3", for the method.
# rebuild the letter table: JSON, TeX, PDF (LuaLaTeX). Run from anywhere; writes only in this directory.
cd "$(dirname "$0")" || exit 1
python3 -B -W ignore build_table.py && python3 -B -W ignore make_pdf.py && latexmk -lualatex -interaction=nonstopmode letter-table.tex >/dev/null 2>&1
python3 -B print_checks.py
latexmk -c letter-table.tex >/dev/null 2>&1; rm -rf _v _bad_formulas.json letter-table.aux letter-table.log letter-table.toc letter-table.out
