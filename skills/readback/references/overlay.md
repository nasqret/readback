# The typeset overlay of the reading site

The structured proofs (`reading/units/<unit>/proofs/*.json`) and the dossiers (`unit.json`: its summary and the
members' `text`) are written in plain text with Unicode mathematics, by the reading agent, and `rb.py check` binds them.
They are never edited for typesetting. The site can show their mathematics typeset (KaTeX, in the browser) from an
**overlay**: a separate JSON file per unit in which the same strings are written with TeX. The overlay is optional.
Without it, for a unit it does not cover, and for any entry that does not pass the gate below, the site shows the original
text. Nothing else about the site changes.

## Where it lives

`<workspace>/book/site/claims-tex/<unit>.json` by default; another folder (relative to the workspace) is named in
`readback.json`:

    "site": {"overlay": "typeset/claims"}

`<unit>` is the id of the unit's dossier folder in `reading/units/` (`154`, or `132-a` for a part of unit 132).

## Format

```json
{
  "schema": "readback/claims-tex/1",
  "unit": "154",
  "proofs": {
    "star_inequality.json": {"summary": "…", "steps": {"1": "…", "5.1": "…"}}
  },
  "members": {"New.Main:121:6": "…"},
  "dossier": {"summary": "…"}
}
```

Keys: the proof file's name in `reading/units/<unit>/proofs/`, each step's `id`, each member's `id`, the dossier's
summary. The schema string is not checked; older files with another one work. Every step, every non-empty proof summary,
every non-empty member text and the dossier summary of a covered unit should have an entry (`check` lists what is missing; the
site just falls back to the original for the rest and counts it).

## How a string is written

- **Prose stays prose, word for word.** Do not paraphrase, shorten, reorder or add. Only the mathematics changes form.
- **Mathematics goes in `$…$`** (inline). Use `$$…$$` only for a formula that would be unreadable inline (rare). A
  literal dollar sign is `\$`.
- **Standard LaTeX only, as KaTeX renders it.** No custom macros (`\cdot`, `\le`, `\ge`, `\ne`, `\in`, `\to`,
  `\operatorname{…}`, `\mathbb`, `\mathcal`, `\mathfrak`, `\overline`, `\lfloor x\rfloor`, `|x|`, …).
- **Unicode to TeX:** `·` to `\cdot`, `≤` to `\le`, `≥` to `\ge`, `≠` to `\ne`, `∈` to `\in`, `→` to `\to`,
  superscript and subscript digits to `^{…}` and `_{…}`, `√` to `\sqrt{…}`, `∑` to `\sum`.
- **Names of functions** (`rem`, `log`, `h_main`): `\operatorname{rem}`, `\log`, `h_{\mathrm{main}}`.
- **Lean names stay code:** a name in backticks is kept exactly, backticks included, outside the mathematics. A Lean
  name without backticks is put in backticks.
- **Words inside a formula** (a short label) use `\text{…}` or `\operatorname{…}`.
- When unsure whether a span is mathematics, leave it as prose.

## The gate (both in the tool and in the site build)

An entry is shown only when (1) every `$…$` and `$$…$$` span renders with KaTeX (`throwOnError`), (2) the
delimiters and backticks balance, and (3) every word of four or more ASCII letters of the original occurs in the
string. The site build does (1) once for the whole site through `node` and the vendored KaTeX; without `node`, (1) is
skipped and the build says `checked: false` in `site.json` ("overlay"). The counts `typeset`, `missing` and
`rejected` are printed by `rb.py site` and listed on the About page.

## The tool: `claims_overlay.py`

Run inside the workspace (or `--ws DIR`; `--overlay DIR` overrides the folder):

    python3 skills/readback/scripts/claims_overlay.py check  [UNIT ... | --all]
    python3 skills/readback/scripts/claims_overlay.py lint   [UNIT ... | --all]
    python3 skills/readback/scripts/claims_overlay.py polish [UNIT ...] [--dry]

(a workspace carries it as `tools/claims_overlay.py`.) Without units the subcommands take every unit that has an overlay
file; with no overlay at all they say so and exit 0.

- `check`: coverage (what has no entry, which entries have no original), rendering (needs `node`; KaTeX is the copy the
  site carries in `tools/site/vendor/katex/`, or the module named by the environment variable `KATEX_MODULE`; without
  them the check says that formulas were not rendered and still does the rest) and fidelity (words lost). Exit 1 on
  any problem. Run it for the units you wrote before building the site.
- `lint`: things the check does not see: a Greek letter written as a word (`\mathit{sigma}`), an item label set
  as mathematics (`($w$)`), ASCII operators inside a formula (`<=`, `->`), a Unicode math symbol left in prose, an
  empty formula. Prints counts per unit.
- `polish`: the mechanical fixes for the first three of those (an item label to an upright `(w)`, `\mathit{sigma}` to
  `\sigma`, `<=` to `\le`, `>=` to `\ge`, `->` to `\to`, `!=` to `\ne`). `--dry` only says what would change. Run `check` afterwards.

The optional KaTeX helper is `tools/site/katex_check.js` (reads `[[key, string], …]` on standard input, prints the
spans that fail); `claims_overlay.py` calls it.
