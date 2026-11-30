"""The report of the light edition: checks (a)-(d) from light/report-light.json and the letter table.

Called by reading_build.py --light after the notes are built (and runnable alone:
python3 reading_light_report.py WORKSPACE). Writes light/light-report.md, light/terminology-report.md and
light/check-d.json (nothing else), under the reading folder of the workspace.

(d) compares, for every convention and every note, the number of arguments that the light forms removed in the PDF
(light forms printed x the slots that each drops) with the number that the table gives as "removed" for the
forms of that convention in that note, and splits the difference by cause:
* forms the table does not license in the note (withdrawn, kept full, withheld by a decision or default, refused,
  conditional, a statement-level scope) are not in the build, and their removals are in the table's `removed`
  only as "proposal" numbers;
* licensed forms for which the note has no macro of the table's full form yet (renames not applied to the note, a
  macro written another way): their removals are not made;
* matched forms: printed against the table (the rest are uses with another object, D', D_1, outside the scope, or
  counts of the table made on another state of the note).
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reading_tex import Layout  # noqa: E402

ROMAN_ORDER = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX"]


def removed_for(lf, note):
    if lf.get("by_note") and note in lf["by_note"]:
        return lf["by_note"][note]
    if len(lf.get("notes") or []) == 1:
        return lf.get("removed")
    return None


def analyse(report: dict, table: dict) -> dict:
    notes = report["notes"]
    out = {"by_convention_note": {}, "by_convention": {}, "totals": {}, "worst": []}
    tot = defaultdict(int)
    for c in table["conventions"]:
        if c["kind"] != "drops_arguments":
            continue
        for n in c["notes"]:
            L = (notes.get(n) or {}).get("light")
            if not L or "checks" not in L:
                continue
            chk = L["checks"]
            table_all = table_unalloc = 0
            for lf in c["light_forms"]:
                if n not in (lf.get("notes") or c["notes"]):
                    continue
                r = removed_for(lf, n)
                if r is None:
                    table_unalloc += lf.get("removed") or 0
                else:
                    table_all += r
            forms_c = [f for f in L["forms"] if f["conv"] == c["id"] and not f.get("alias")]
            inactive_c = [f for f in L["inactive"] if f["conv"] == c["id"]]
            matched = sum(f["removed_note"] or 0 for f in forms_c)
            by_cause = defaultdict(int)
            for f in inactive_c:
                why = f["why"]
                if why.startswith("status"):
                    key = "not licensed in the table (" + f["status"].split(":")[0].split("/")[0].strip() + ")"
                elif why.startswith("withheld"):
                    key = "withheld in this note by a decision or default"
                elif why.startswith("the scope is a statement"):
                    key = "statement-level scope, not followed mechanically"
                elif why.startswith("no macro"):
                    key = "no macro of the note has the table's full form yet (rename or notation differs)"
                elif why.startswith("conflict"):
                    key = "conflicting short forms in two conventions"
                elif why.startswith("a phrase"):
                    key = "a phrase, not a symbol"
                else:
                    key = "other: " + why[:50]
                by_cause[key] += f.get("removed_note") or 0
            printed = chk["arguments_removed_by_convention"].get(c["id"], 0)
            uses = chk["printed_by_convention"].get(c["id"], 0)
            row = {"convention": c["id"], "note": n, "table_removed_final": c.get("removed_final"),
                   "table_removed_in_note": table_all, "table_unallocated_over_notes": table_unalloc,
                   "matched_forms": len(forms_c), "table_removed_of_matched_forms": matched,
                   "light_forms_printed": uses, "arguments_removed_printed": printed,
                   "not_built_by_cause": dict(by_cause),
                   "difference_printed_minus_matched": printed - matched}
            out["by_convention_note"][f"{c['id']}|{n}"] = row
            tot["table_in_note"] += table_all
            tot["matched"] += matched
            tot["printed_uses"] += uses
            tot["printed_args"] += printed
            for k, v in by_cause.items():
                tot["cause: " + k] += v
            out["worst"].append((abs(printed - matched), c["id"], n, matched, printed))
    byc = defaultdict(lambda: defaultdict(int))
    causes_c = defaultdict(lambda: defaultdict(int))
    for k, r in out["by_convention_note"].items():
        b = byc[r["convention"]]
        b["table_removed_in_notes"] += r["table_removed_in_note"]
        b["matched"] += r["table_removed_of_matched_forms"]
        b["printed_uses"] += r["light_forms_printed"]
        b["printed_args"] += r["arguments_removed_printed"]
        b["notes_with_prints"] += 1 if r["light_forms_printed"] else 0
        b["notes"] += 1
        for cause, v in r["not_built_by_cause"].items():
            causes_c[r["convention"]][cause] += v
    final = {c["id"]: c.get("removed_final") for c in table["conventions"]}
    for cid, b in byc.items():
        b["table_removed_final"] = final.get(cid) or 0
        b["causes"] = dict(causes_c[cid])
    # per light form of the table: arguments removed according to the table, printed, and source uses of the macro
    detail = []
    for n, rn in notes.items():
        L = (rn or {}).get("light")
        if not L or "checks" not in L:
            continue
        grp = defaultdict(lambda: {"table": None, "printed_args": 0, "printed_uses": 0, "source_uses": 0, "static_uses": 0})
        for f in L["forms"]:
            g = grp[(f["conv"], f["full"], f["light"])]
            if not f.get("alias"):
                g["table"] = f["removed_note"]
            g["printed_uses"] += L["checks"]["printed_by_form"].get(f["key"], 0)
            g["printed_args"] += L["checks"]["printed_by_form"].get(f["key"], 0) * f["dropped_slots"]
            g["source_uses"] += f["uses"]
            g["static_uses"] += f.get("static_uses", 0)
        for (c, full, light_), g in grp.items():
            detail.append({"note": n, "convention": c, "full": full, "light": light_, **g})
    out["forms_detail"] = detail
    cmp_ = [d for d in detail if d["table"] is not None]
    cats = defaultdict(lambda: [0, 0, 0])            # category -> [forms, table args, printed args]
    for d in cmp_:
        t, pa, pu, su = d["table"], d["printed_args"], d["printed_uses"], d["source_uses"]
        if t == pa:
            c = "equal"
        elif pa > t and su and pu > su:
            c = "printed more than the table; the form is printed more often than its macro occurs in the source (a macro whose body uses it, used several times)"
        elif pa > t:
            c = "printed more than the table; no more than the source uses of the macro (the table's count was made on another state of the note, or leaves out uses that it treats as exceptions)"
        elif pa == 0:
            c = "nothing printed (a conflict of the table, a command the note lacks, or the form's objects never literal)"
        elif su and pu >= 0.9 * su:
            c = "fewer: every use of the macro in the source is printed light, so the table counts symbols that are typed without the macro"
        else:
            c = "fewer: some uses stay in full (another object than the fixed one, outside the scope, or the table counts raw TeX)"
        cats[c][0] += 1
        cats[c][1] += t
        cats[c][2] += pa
        d["category"] = c
    out["forms_by_category"] = {k: v for k, v in cats.items()}
    out["forms_compared"] = len(cmp_)
    out["printed_equals_static"] = sum(d["printed_uses"] == d["static_uses"] for d in cmp_)
    out["printed_within_2_of_static"] = sum(abs(d["printed_uses"] - d["static_uses"]) <= 2 for d in cmp_)
    out["static_equals_table_args"] = sum(d["static_uses"] * 1 == d["table"] for d in cmp_)
    out["forms_equal"] = sum(d["table"] == d["printed_args"] for d in cmp_)
    out["forms_printed_more"] = sum(d["printed_args"] > d["table"] for d in cmp_)
    out["forms_printed_less"] = sum(d["printed_args"] < d["table"] for d in cmp_)
    out["printed_more_than_source_uses"] = sum(1 for d in cmp_ if d["printed_uses"] > d["source_uses"] > 0)
    # per chapter: printed (listed forms and forms expanded from a rule) against the table
    chap = defaultdict(lambda: defaultdict(int))
    skipped = defaultdict(lambda: defaultdict(int))
    for n, rn in notes.items():
        L = (rn or {}).get("light")
        if not L or "checks" not in L:
            continue
        rule_keys = {f["key"]: f for f in L["forms"] if f.get("rule")}
        for f in L["forms"]:
            ch = f["conv"].split(".")[0]
            u = L["checks"]["printed_by_form"].get(f["key"], 0)
            chap[ch]["printed_rule" if f.get("rule") else "printed_listed"] += u * f["dropped_slots"]
            if f.get("rule"):
                chap[ch]["rule_forms_made"] += 1
        for k, v in (L.get("rule_skipped") or {}).items():
            skipped[k][n] += v
    for ch, v in table["counts"]["per_chapter"].items():
        chap[ch]["table_firm"] = v["firm"]
        chap[ch]["table_proposal"] = v["proposal_removed"]
    out["per_chapter"] = {k: dict(v) for k, v in chap.items()}
    out["rule_skipped"] = {k: sum(v.values()) for k, v in skipped.items()}
    out["by_convention"] = {k: dict(v) for k, v in byc.items()}
    out["totals"] = dict(tot)
    out["worst"] = sorted(out["worst"], reverse=True)[:12]
    # the table's own totals
    out["totals"]["table_proposal_removed"] = table["counts"]["total"]["proposal_removed"]
    out["totals"]["table_firm"] = table["counts"]["total"]["firm"]
    return out


def cmp_sorted(A):
    return [d for d in A["forms_detail"] if d["table"] is not None]


def checks_summary(report: dict) -> dict:
    notes = report["notes"]
    built = [n for n, r in notes.items() if r.get("built") and "light" in r and "checks" in r["light"]]
    a = [n for n in built if notes[n]["light"]["checks"].get("a_pass")]
    b = [n for n in built if notes[n]["light"]["checks"].get("b_pass")]
    return {"notes_built": len(built), "a_pass": len(a), "b_pass": len(b),
            "a_fail": sorted(set(built) - set(a)), "b_fail": sorted(set(built) - set(b)),
            "light_forms_printed": sum(notes[n]["light"]["checks"]["printed_total"] for n in built),
            "links": sum(notes[n]["light"]["checks"].get("links", 0) for n in built),
            "full_forms_in_scope": sum(notes[n]["light"]["checks"]["full_in_scope"] for n in built),
            "full_forms_out_of_scope": sum(notes[n]["light"]["checks"]["full_out_of_scope"] for n in built),
            "notes_with_light_forms": sum(1 for n in built if notes[n]["light"]["checks"]["printed_total"]),
            "guards_failed": {n: notes[n]["light"]["checks"]["guards_failed"] for n in built
                              if notes[n]["light"]["checks"]["guards_failed"]}}


def terminology_md(report: dict, policy: dict | None = None) -> str:
    """light/terminology-report.md: the replacements of the light edition with their counts, and the leftovers."""
    notes = report["notes"]
    rep, mixed, left = defaultdict(int), defaultdict(int), defaultdict(int)
    rules = defaultdict(int)
    for n, rn in notes.items():
        T = (rn.get("light") or {}).get("terminology") or {}
        for k, v in T.get("replaced", {}).items():
            rep[k] += v
        for k, v in T.get("mixed_kept", {}).items():
            mixed[k] += v
        for k, v in T.get("left", {}).items():
            left[k] += v
        for k, v in ((rn.get("light") or {}).get("terminology_hits") or {}).items():
            rules[k] += v
    front = (report.get("handout") or {}).get("light_text") or {}
    frep = defaultdict(int)
    for part in ("summary_light_text", "overview_light_text"):
        for k, v in (front.get(part) or {}).get("replaced", {}).items():
            frep[k] += v
    md = ["# Terminology of the light edition: replacements and leftovers", "",
          "Generated by `reading_light_report.py` from `light/report-light.json` (rules in `reading_light_text.py` and "
          "`light-rules.json`; the owner's decisions of 28 Nov 2026). The full book keeps its wording.", "",
          f"## Replacements made (in the {len(notes)} notes)", "", "| replacement | hits | in the summary and overview |", "|---|---|---|"]
    for k in sorted(set(rep) | set(frep), key=lambda k: -(rep.get(k, 0) + frep.get(k, 0))):
        md.append(f"| {k} | {rep.get(k, 0)} | {frep.get(k, 0)} |")
    for k, v in sorted(rules.items()):
        md.append(f"| `light-rules.json`: {k} | {v} | |")
    sr = front.get("summary_process_section_removed")
    md += ["", f"Summary: the section \"How it was read\" removed ({sr}); the title page lost the state of the reading and the line naming "
           "the Claude agents; the one sentence of the front matter, with a link to the full handout, stands on the title page. "
           "The openers of the chapters show the title of each part and its number of declarations, without unit numbers or state words.",
           "", f"## Leftovers: occurrences that the rules did not decide (all {len(notes)} notes)", "",
           "| term | still in the notes | of which in a sentence that mixes it with a formula, kept |", "|---|---|---|"]
    names = [("unit", "unit(s): mostly the mathematical unit (invertible element), also a few process uses without a safe pattern"),
             ("input (lower case)", "input(s) in lower case: inside labels or in mathematical use"),
             ("member", "member(s): mathematical (member of a set) and the project's sense, mixed; needs a context check"),
             ("dossier", "dossier"), ("second reader", "second reader"), ("second reading", "second reading, reading agent, other agent"),
             ("referee", "referee"), ("program check", "program check / by program"), ("census", "census"),
             ("structured proofs", "structured proofs"), ("first person", "first person (I read, I compared, ...)"),
             ("the reader's", "the reader's dossier / list / steps"), ("Claude", "Claude (the announcement's attribution; kept)")]
    for k, label in names:
        md.append(f"| {label} | {left.get(k, 0)} | {mixed.get(k, 0)} |")
    md += ["", "Sentences that speak of the process and contain no formula were removed; a sentence that mixes such a term with a "
           "formula or a reference (for example a comparison with the literature attributed to the second reader) is kept and "
           "counted above, because removing it would remove mathematics. These need a context check by the owner or the writer."]
    return "\n".join(md) + "\n"


def write_report(report: dict, table: dict, out: Path, extra: dict | None = None, policy: dict | None = None) -> dict:
    """Write light-report.md, terminology-report.md and check-d.json into the folder `out` (the light/ folder)."""
    policy = policy or {}
    A = analyse(report, table)
    S = checks_summary(report)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "check-d.json").write_text(json.dumps({"summary": S, "d": A, "extra": extra or {}},
                                                           ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md = ["# Light edition: checks (a)-(d)", "", "Generated by `reading_light_report.py` from `light/report-light.json` "
          "and the letter table; every number is computed.", "",
          "## (a), (b)", "",
          f"* notes built: {S['notes_built']}; light forms printed: {S['light_forms_printed']} in {S['notes_with_light_forms']} notes; "
          f"links to a convention: {S['links']}.",
          f"* (a) every light form printed is a link to a convention stated in the same note: pass in {S['a_pass']} of {S['notes_built']} notes"
          + (f"; fails: {', '.join(S['a_fail'])}" if S["a_fail"] else "") + ".",
          f"* (b) no light form where its convention is not in force: pass in {S['b_pass']} of {S['notes_built']} notes"
          + (f"; fails: {', '.join(S['b_fail'])}" if S["b_fail"] else "") + ".",
          f"* full forms passed on by an override: {S['full_forms_in_scope']} inside the scope of a convention of the macro "
          f"(another object than the fixed one: D', D_1, ...), {S['full_forms_out_of_scope']} outside it.", ""]
    if extra:
        md += ["## (c)", "", extra.get("c_text", ""), ""]
    md += ["### Per note", "", "| note | conventions stated | light forms printed | links | (a) | (b) | full forms passed on |", "|---|---|---|---|---|---|---|"]
    for n, rn in sorted(report["notes"].items()):
        L = rn.get("light") or {}
        ck = L.get("checks")
        if not ck:
            continue
        stated = ", ".join(c["id"] for c in L["conventions"] if c["stated"])
        md.append(f"| {n} | {stated} | {ck['printed_total']} | {ck.get('links', 0)} | {'yes' if ck.get('a_pass') else 'NO'} | "
                  f"{'yes' if ck.get('b_pass') else 'NO'} | {ck['full_in_scope']} in scope, {ck['full_out_of_scope']} outside |")
    conflicts = [(n, c) for n, rn in sorted(report["notes"].items()) for c in ((rn.get("light") or {}).get("conflicts") or [])]
    if conflicts:
        md += ["", "### Conflicts of the table found by the build", "",
               "Two conventions in force together give different short forms for one full form (each drops a different "
               "argument). Owner's decision of 28 Nov 2026: the more specific one wins (the one that fixes more slots, else "
               "the narrower scope), printed and linked to its own convention; where they are equally specific neither is "
               "printed." + ((" " + policy["written_in_full"]["why"] + ".") if (policy.get("written_in_full") or {}).get("why") else ""), ""]
        seen_c = set()
        for n, c in conflicts:
            key = (n, frozenset([c["conv"]] + c["with"]), c["full"])
            if key in seen_c or str(c.get("resolved", "")).startswith("loses"):
                continue
            seen_c.add(key)
            res = c.get("resolved", "neither printed")
            res = (res.split(": ")[1] + " wins") if res.startswith("wins") else res
            md.append(f"* {n}: {c['conv']} and {', '.join(c['with'])} for `{c['full']}`: {res}.")
    md += ["", "## (d) light forms printed against the table's `removed`", "",
           "### By convention", "",
           "`table (final)` is the table's own figure for the convention (`removed_final`); `table (forms)` the sum of the per-form "
           "figures in the notes that the build handles (0 where the table gives none); `matched` the part of "
           "that for forms the build found a macro for; `printed` the arguments removed in the PDFs, and in brackets the number "
           "of light forms printed. The last column says what accounts for the largest part of the gap between `table (forms)` "
           "and `printed`.", "",
           "| convention | notes (with light forms) | table (final) | table (forms) | matched | printed | main causes of the gap |", "|---|---|---|---|---|---|---|"]
    for cid, b in sorted(A["by_convention"].items(), key=lambda kv: (len(kv[0].split(".")[0]), kv[0])):
        if not b["table_removed_final"] and not b["printed_uses"]:
            continue
        if b["table_removed_in_notes"] == 0 and b["table_removed_final"] > 0:
            why = ("the table gives only a figure for the convention, for a rule over all macros of the chapter (\"omit S, T, L, E ... "
                   "from every notation that has it as its only such argument\"); the build has the forms the table lists, not the rule")
        else:
            cs = sorted(b["causes"].items(), key=lambda x: -x[1])[:3]
            why = "; ".join(f"{v} {c}" for c, v in cs if v)
            diff = b["printed_args"] - b["matched"]
            if diff:
                why += ("; " if why else "") + f"{diff:+d} between matched and printed (see below)"
        md.append(f"| {cid} | {b['notes']} ({b['notes_with_prints']}) | {b['table_removed_final']} | {b['table_removed_in_notes']} | "
                  f"{b['matched']} | {b['printed_args']} ({b['printed_uses']}) | {why} |")
    md += ["", "### By convention and note", "",
           "Numbers are arguments removed. `table` = the sum of `removed` of the convention's forms in the note (all statuses); "
           "`matched` = the same for the forms that the build matched to a macro of the note and licenses there; "
           "`printed` = light forms printed x slots dropped, counted in the PDF.", "",
           "| convention | note | table | matched | light forms printed | arguments removed | printed - matched | not built, by cause |", "|---|---|---|---|---|---|---|---|"]
    for k, r in sorted(A["by_convention_note"].items(), key=lambda kv: (kv[0].split("|")[0], kv[0])):
        causes = "; ".join(f"{v} {c}" for c, v in sorted(r["not_built_by_cause"].items(), key=lambda x: -x[1]) if v)
        if not (r["table_removed_in_note"] or r["light_forms_printed"]):
            continue
        md.append(f"| {r['convention']} | {r['note']} | {r['table_removed_in_note']} | {r['table_removed_of_matched_forms']} | "
                  f"{r['light_forms_printed']} | {r['arguments_removed_printed']} | {r['difference_printed_minus_matched']} | {causes} |")
    T = A["totals"]
    md += ["", "### Totals", ""]
    md += [f"* table (sum over conventions and notes, drop-conventions): {T.get('table_in_note', 0)}; of the forms matched: {T.get('matched', 0)}; "
           f"printed: {T.get('printed_args', 0)} arguments ({T.get('printed_uses', 0)} light forms).",
           f"* the table's own totals: proposal {T['table_proposal_removed']}, firm {T['table_firm']}."]
    for k, v in sorted(T.items()):
        if k.startswith("cause: "):
            md.append(f"* not built: {v} arguments, {k[7:]}.")
    md += ["", "### Per chapter, with the forms expanded from rules", "",
           "`listed` = forms that the table lists; `rules` = forms expanded from the rule conventions over the "
           "macros of the note (the slot that holds the fixed object is dropped from the macro's template where that is "
           "unambiguous). The table's `firm` and `proposal` are its own figures.", "",
           "| chapter | table firm | table proposal | printed, listed forms | printed, rule forms | printed, all | printed / firm |",
           "|---|---|---|---|---|---|---|"]
    for ch in sorted(table["counts"]["per_chapter"], key=lambda c: ROMAN_ORDER.index(c) if c in ROMAN_ORDER else 99):
        c = A["per_chapter"].get(ch, {})
        al = c.get("printed_listed", 0) + c.get("printed_rule", 0)
        md.append(f"| {ch} | {c.get('table_firm', 0)} | {c.get('table_proposal', 0)} | {c.get('printed_listed', 0)} | "
                  f"{c.get('printed_rule', 0)} | {al} | {al / c['table_firm']:.0%} |" if c.get("table_firm") else f"| {ch} | 0 | 0 | 0 | 0 | 0 | |")
    md += ["", "Uses of a macro with the fixed object in a rule convention that stay in full, by reason (static count in the source):", ""]
    for k, v in sorted(A["rule_skipped"].items(), key=lambda kv: -kv[1]):
        md.append(f"* {v}: {k}.")
    md += ["", "### Largest differences between printed and matched", ""]
    for d, c, n, m, p in A["worst"]:
        md.append(f"* {c} in {n}: matched {m}, printed {p}.")
    md += ["", "### Form by form", "",
           f"Of {A['forms_compared']} light forms (convention, full form, note) for which the table gives a number: "
           f"{A['forms_equal']} printed exactly that many arguments, {A['forms_printed_more']} more, {A['forms_printed_less']} fewer. "
           f"In {A['printed_more_than_source_uses']} of them the form was printed more often than its macro occurs in the source of the note "
           "(a macro whose body uses the symbol, itself used several times). An independent count in the source of each note "
           "(calls of the macro in the scope of the convention with the fixed object in the dropped slots, by brace matching) "
           f"agrees with the number printed in {A['printed_equals_static']} of the {A['forms_compared']} forms, and is within 2 of it in "
           f"{A['printed_within_2_of_static']}.", "",
           "| category of the form | forms | table | printed |", "|---|---|---|---|"] + \
          [f"| {k} | {v[0]} | {v[1]} | {v[2]} |" for k, v in sorted(A["forms_by_category"].items(), key=lambda kv: -kv[1][0])] + ["",
           "| note | convention | full form | table | printed | printed uses | source count in scope | all source uses of the macro |", "|---|---|---|---|---|---|---|---|"]
    for d in sorted(cmp_sorted(A), key=lambda d: -abs(d["printed_args"] - d["table"]))[:25]:
        md.append(f"| {d['note']} | {d['convention']} | `{d['full'].replace('|', '/')}` | {d['table']} | {d['printed_args']} | "
                  f"{d['printed_uses']} | {d['static_uses']} | {d['source_uses']} |")
    (out / "light-report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / "terminology-report.md").write_text(terminology_md(report, policy), encoding="utf-8")
    return {"summary": S, "d_totals": T}


def main(argv=None) -> int:
    ws = Path((argv or sys.argv[1:] or ["."])[0]).resolve()
    L = Layout(ws)
    out = L.reading / "light"
    rep = json.loads((out / "report-light.json").read_text(encoding="utf-8"))
    tab = json.loads(L.table.read_text(encoding="utf-8"))
    pol = json.loads(L.light_policy.read_text(encoding="utf-8")) if L.light_policy.exists() else {}
    print(json.dumps(write_report(rep, tab, out, policy=pol), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
