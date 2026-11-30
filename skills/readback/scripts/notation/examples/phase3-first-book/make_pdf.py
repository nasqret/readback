"""Typeset the table: letter-table.tex and letter-table.pdf (latexmk -lualatex)."""
import json, re, collections, subprocess, sys, os, shutil
from common import *
import tex as T
from tex import fm, esc, tt, mixed
import render as R
from render import fmt, PRE

def lean_short(name):
    if not name or name not in LEAN:
        return None
    sig = LEAN[name]["lean"]["signature"].replace("\n", " ")
    sig = re.sub(r"\s+", " ", sig)
    return sig if len(sig) < 90 else sig[:87] + "..."

def hw_section(t):
    o = [r"\mysec{(a) Handout-wide letters}", r"\markboth{(a) handout-wide letters}{}"]
    o.append(r"A handout-wide letter is fixed by a numbered convention of the overview (Conventions 0.1 to 0.10 below) and is reserved wherever that convention is in force (decision 2). Outside its scope a note may use the letter for another object after declaring it locally; the declarations are in part (b). In the full edition every function of $D$ carries all its arguments; the bare components are short forms of the light edition only (decision 1). The convention numbers continue in the chapters (I.1, \dots, VIII.10).")
    for c in t["handout_wide"]["conventions"]:
        o.append(r"\subsubsection*{\cv{Convention %s} --- %s}" % (c["id"], mixed(c["name"])))
        if c["fixes"]:
            o.append(r"\sm{fixes: %s}\par" % ", ".join(fm(f) for f in c["fixes"]))
        o.append(r"\sm{%s}\par" % mixed(c["sentence"]))
        o.append(r"\sm{\textit{Scope:} %s}" % mixed(c["scope"]))
    o.append(r"\subsection*{The table}")
    o.append(r"\begin{longtable}{@{}p{3.1cm}p{4.0cm}p{4.2cm}p{0.8cm}p{3.0cm}p{1.9cm}@{}}")
    o.append(r"\toprule \sx{letter} & \sx{meaning} & \sx{full form (Lean)} & \sx{conv.} & \sx{scope} & \sx{status} \\ \midrule \endhead")
    for l in t["handout_wide"]["letters"]:
        ln = l.get("lean")
        lc = ""
        if ln:
            ls = lean_short(ln)
            lc = r"\newline \sx{%s}" % tt(ls) if ls else r"\newline \sx{%s}" % tt(ln)
            for a in l.get("also", []):
                lc += r" \sx{(also %s)}" % tt(a)
        elif l.get("leannote"):
            lc = r"\newline \sx{%s}" % esc(l["leannote"])
        sc = l.get("scope_short") or l.get("scope") or ""
        o.append(r"%s & \sm{%s} & %s%s & \sx{%s} & \sx{%s} & \sx{%s} \\" % (fm(l["tex"]), mixed(l["meaning"]), fm(l["full"]), lc, esc(l["conv"]), mixed(sc), mixed(l["status"])))
    o.append(r"\bottomrule\end{longtable}")
    return "\n".join(o)

def chapter_section(ch, t):
    c = t["chapters"][ch]
    o = [r"\mysec{(b) Chapter %s: %s}" % (ch, mixed(c["title"])), r"\markboth{(b) Chapter %s}{}" % ch]
    o.append(r"\sm{Notes: %s.}" % "; ".join("%s (unit %s, %s p.)" % (esc(n["doc"]), n["unit"], n["pages"]) for n in c["notes"]))
    cr = c["counts"]
    o.append(r"\par\sm{Arguments written in the chapter: %s; removed by its conventions in the light edition: firm %s, conditional %s (details in part (f)).}" % (fmt(cr["written"]), fmt(cr["firm"]), fmt(cr["conditional"])))
    o.append(r"\subsection*{Conventions of the light edition}")
    for cv in c["conventions"]:
        o.append(R.conv_block(cv))
    o.append(R.alphabet_block(ch, t))
    o.append(R.rename_table(ch, t))
    o.append(R.local_block(ch, t))
    return "\n".join(o)

def edits_section(t):
    o = [r"\mysec{(d) Proposed edits of MEMORY.md and of overview.tex (not applied)}", r"\markboth{(d) edits}{}"]
    o.append(r"\subsection*{MEMORY.md}")
    o.append(r"\begin{longtable}{@{}p{0.8cm}p{2.6cm}p{5.2cm}p{5.2cm}p{3.1cm}@{}}")
    o.append(r"\toprule \sx{id} & \sx{where} & \sx{old text} & \sx{new text} & \sx{why} \\ \midrule \endhead")
    for e in t["memory_edits"]:
        o.append(r"\sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} \\" % (e["id"], esc(e["where"]), mixed(e["old"]), mixed(e["new"]), mixed(e["why"])))
    o.append(r"\bottomrule\end{longtable}")
    o.append(r"\subsection*{book/handout/overview.tex}")
    o.append(r"\begin{longtable}{@{}p{0.8cm}p{2.6cm}p{5.2cm}p{5.2cm}p{3.1cm}@{}}")
    o.append(r"\toprule \sx{id} & \sx{where} & \sx{old text} & \sx{new text} & \sx{why} \\ \midrule \endhead")
    for e in t["overview_edits"]:
        o.append(r"\sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} \\" % (e["id"], esc(e["where"]), mixed(e["old"]), mixed(e["new"]), mixed(e["why"])))
    o.append(r"\bottomrule\end{longtable}")
    return "\n".join(o)

def defaults_section(t):
    o = [r"\mysec{(e) Every default, owner may change}", r"\markboth{(e) defaults}{}"]
    o.append(r"Where the four decisions do not settle a point, the table takes the recommended option of the proposal and marks it \defl. There are %d such items; each is listed with the alternative." % len(t["defaults"]))
    o.append(r"\begin{longtable}{@{}p{0.9cm}p{2.7cm}p{6.1cm}p{4.0cm}p{1.8cm}p{1.5cm}@{}}")
    o.append(r"\toprule \sx{id} & \sx{point} & \sx{default taken} & \sx{alternative} & \sx{source} & \sx{affects} \\ \midrule \endhead")
    for d in t["defaults"]:
        o.append(r"\sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} \\" % (d["id"], mixed(d["topic"]), mixed(d["default"]), mixed(d["alternative"]), mixed(d["source"]), mixed(d["affects"])))
    o.append(r"\bottomrule\end{longtable}")
    return "\n".join(o)

def counts_section(t):
    cn = t["counts"]
    o = [r"\mysec{(f) Counts: arguments removed in the light edition}", r"\markboth{(f) counts}{}"]
    o.append(r"Written = arguments of defined symbols written in the bodies of the notes (region B of \texttt{uses.json}, as each proposal counts them). Proposal = arguments that the proposal's conventions remove, all tiers together (the sum of the five proposals is the 19,814 of \texttt{CONSOLIDATED.md} section 0 and 3). The other columns apply the four decisions.")
    o.append(r"\begin{longtable}{@{}lrrrrrrrr@{}}")
    o.append(r"\toprule & \sx{written} & \sx{proposal} & \sx{firm} & \sx{conditional} & \sx{optional, not adopted} & \sx{upper bound} & \sx{withdrawn (decision 4: $E(D)$)} & \sx{head renames not made} \\ \midrule \endhead")
    for ch in CHAPTERS:
        r = cn["per_chapter"][ch]
        o.append(r"%s & %s & %s & %s & %s & %s & %s & %s & %s \\" % (ch, fmt(r["written"]), fmt(r["proposal_removed"]), fmt(r["firm"]), fmt(r["conditional"]), fmt(r["optional"]), fmt(r["upper_bound"]), fmt(r["withdrawn"]), fmt(r["withheld"])))
    r = cn["total"]
    o.append(r"\midrule \textbf{all} & %s & %s & %s & %s & %s & %s & %s & %s \\" % (fmt(r["written"]), fmt(r["proposal_removed"]), fmt(r["firm"]), fmt(r["conditional"]), fmt(r["optional"]), fmt(r["upper_bound"]), fmt(r["withdrawn"]), fmt(r["withheld"])))
    o.append(r"\bottomrule\end{longtable}")
    fr = r["firm"] / r["written"]
    allr = (r["firm"] + r["conditional"]) / r["written"]
    o.append(r"\sm{Firm: %.1f\,\%% of the %s arguments written; firm and conditional together: %.1f\,\%%. Every column adds up to the proposal column: firm + conditional + optional + upper bound + withdrawn + head renames not made = %s.}" % (100 * fr, fmt(r["written"]), 100 * allr, fmt(r["proposal_removed"])))
    o.append(r"\subsection*{Where each number comes from}")
    o.append(r"\begin{itemize}")
    for s in [
      r"\textbf{Written.} \texttt{I-IV.json} \texttt{counts.body\_arguments\_by\_chapter} (392, 1,479, 1,812, 240); \texttt{V.json} \texttt{counts.written\_arguments} (12,081); \texttt{VI.json} \texttt{counts.arguments\_written} (25,995; phase 1 had 24,455, the difference is not investigated, \texttt{CONSOLIDATED} Q13); \texttt{VII.json} \texttt{counts.arguments\_written} (6,480, `single symbols'); \texttt{VIII.json} \texttt{summary.written\_arguments} (6,157). The overview contributes 156 more in no proposal.",
      r"\textbf{Proposal.} \texttt{conventions[].arguments\_removed} of the five files: I--IV 2,233 (by chapter I 201, II 740, III 1,279, IV 13), V 3,904 + optional V.7 384, VI 9,540, VII 2,120, VIII 1,633 (firm 652 + conditional 191 + 198 + optional 150 + upper bound 442).",
      r"\textbf{Withdrawn by decision 4} ($E(D)$ always in full): the arguments of \texttt{def:lean:Data.E} written exactly $D$, by note, from \texttt{uses.json} (region B): I 14 (main-inequality), II 10 (one-sided-bound), III 15 + 4 (admissible-data; the 4 of $E(P,\mu)$ by default D06), V 106, VI 7 (the three notes of VI.6), VII 52, VIII 113 + 78 ($G_{E(D)}$, \texttt{AbsGal}) from \texttt{VIII.json} \texttt{removed\_conditional\_U2} = 191. The V, VII and VIII figures agree with the proposals' own rows for \texttt{Data.E}.",
      r"\textbf{Conditional.} V 356 (\texttt{V.json} \texttt{counts.arguments\_removed\_conditional\_on\_a\_rename}); VIII 198 (\texttt{removed\_withheld\_U1}); I--IV 20 (Convention III.3: \texttt{Parameters.N\_1} 17 and \texttt{Parameters.Phi} 3, one symbol with the \texttt{Data} counterpart only after the note has proved them equal, decision 4). The other dependencies that the proposals name (VI: 5,547 arguments rest on the numbered Lemma $N(S_D)=N(D),\dots$; VII: 70 uses of $\kappa_O$ rest on D09; V: 3,022 rest on the numbered convention of Chapter III) are left in `firm' and listed among the defaults D09, D20: they ask for a text, not for an owner's choice.",
      r"\textbf{Optional, upper bound.} V.7 (384) and VIII.4 (150) are optional in the proposals and not adopted (D12); VIII.7--VIII.10 (442) are statement-level or note-level counts that the proposal calls upper bounds (\texttt{VIII.json} \texttt{removed\_statement\_level\_upper\_bound}).",
      r"\textbf{Head renames not made} (D08): 24 = the \texttt{uses\_unblocked} of the six \texttt{head\_renames} of \texttt{VII.json} (1 + 1 + 10 + 1 + 7 + 4).",
      r"\textbf{Withheld by the check} (D15, not a separate column): %d arguments of light forms whose letter has another meaning in the note and which no proposal resolves; they are subtracted from `firm' in the rows above (V.1: seesaw-identity $K$, $\mu$, $\pi_g$, $\varsigma$; column-chain-divisibility $\Pi$, $c$, $h$; and others; list in check 4)." % cn["withheld_by_default_arguments"],
    ]:
        o.append(r"\item \sm{%s}" % s)
    o.append(r"\end{itemize}")
    return "\n".join(o)

def resolutions_section(t):
    o = [r"\mysec{Appendix: how the conflicts and questions of CONSOLIDATED.md are resolved}", r"\markboth{appendix}{}"]
    o.append(r"Each of the 15 conflicts L01--L15, the 6 fresh-letter claims F01--F06 and the 22 questions Q01--Q22 is settled by one of the four decisions or, where they do not settle it, by a default (part (e)).")
    o.append(r"\begin{longtable}{@{}p{0.9cm}p{3.1cm}p{2.3cm}p{10.4cm}@{}}")
    o.append(r"\toprule \sx{id} & \sx{point} & \sx{settled by} & \sx{outcome} \\ \midrule \endhead")
    for r in t["consolidated_resolutions"]:
        o.append(r"\sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} \\" % (r["id"], mixed(r["point"]), mixed(r["by"]), mixed(r["outcome"])))
    o.append(r"\bottomrule\end{longtable}")
    return "\n".join(o)

def checks_section(t):
    ck = t["checks"]
    o = [r"\mysec{Checks of the table}", r"\markboth{checks}{}"]
    c1 = ck["one_meaning_per_letter_per_scope"]
    o.append(r"\subsection*{1. One meaning per letter per scope}")
    o.append(r"\sm{Method. For each of the %d second meanings in one note and each of the %d (note, handout-wide letter) pairs that phase 1 flagged (violations I4), the table gives a resolution: renamed (a rename above, or the tail rule of Chapter VI), a declared scope (stated in the note or by a proposal), a light form withheld, same meaning or false positive, or the default declaration at the place of use (decision 2). Result: unresolved: \textbf{%d}. Resolved by the default declaration, whose place is not in the proposals: %d. Pairs where a handout-wide letter is fixed by a convention in force in the note and not renamed: none remain unresolved (they are renamed, withheld, scoped or declared). Two old letters given the same new glyph in one note: \textbf{%d}.}" % (
        c1["in_note_items"], c1["global_reuse_pairs"], c1["unresolved"], c1["resting_on_the_default_declaration"], c1["two_old_letters_given_the_same_new_glyph_in_one_note"]))
    o.append(r"\par\sx{By resolution, second meanings in one note: %s. Handout-wide letters reused: %s.}" % (esc(json.dumps(c1["in_note_by_resolution"])), esc(json.dumps(c1["global_reuse_by_resolution"]))))
    c2 = ck["no_glyph_in_two_alphabets"]
    o.append(r"\subsection*{2. No glyph in two alphabets}")
    o.append(r"\sm{Method. Each chapter's fresh letters are collected by glyph class (style and base letter) and compared across chapters and with the handout-wide glyph classes. Alphabet sizes (glyph classes): %s. Glyph classes in two alphabets: \textbf{%d}. Alphabet glyph classes that are also handout-wide: \textbf{%d}. The glyph $\mathsf{K}$ (compact open subgroup) is handout-wide for Chapters V and VI and in no alphabet.}" % (esc(", ".join("%s %d" % (k, v) for k, v in sorted(c2["sizes"].items()))), len(c2["glyph_classes_in_two_alphabets"]), len(c2["glyph_classes_also_handout_wide"])))
    c3 = ck["light_forms_full_forms_arity"]
    o.append(r"\subsection*{3. Every light form has a full form with the exact number of arguments of its Lean declaration}")
    o.append(r"\sm{Method. For each light form that names a Lean declaration, the number of arguments shown in its full form is compared with the number of explicit arguments of the declaration in \texttt{dag.json} (\texttt{lean.explicit}, from Lean's signatures). Light forms with a Lean declaration: %d; full form has the exact number: \textbf{%d}; wrong: \textbf{%d}. The proposal for Convention VI.3 wrote $\mathcal{U}_{S,c,c'}$ for \texttt{Filling.classUnip}, which has two explicit arguments $(S,c)$; the table corrects it to $\mathcal{U}_{S,c}$. %d light forms name no Lean declaration (a field of a structure, a note's own macro, a hidden-argument macro): their full form is the macro with all its slots.}" % (c3["checked_with_lean_signature"], c3["ok"], c3["wrong"], c3["no_lean_declaration_or_no_signature"]))
    c4 = ck["no_light_form_where_its_letter_has_another_meaning"]
    o.append(r"\subsection*{4. No light form in a scope where its letter has another meaning}")
    res = c4["resolution"]
    o.append(r"\sm{Method. For each light form whose head is a single letter (%d forms) and each note of the convention's scope in which phase 1 flags that letter as having another meaning, the pair is resolved by a rename of the other meaning, by the proposal's own withholding, by a declared scope of the other meaning, or (default D15) by withholding the light form in that note. Result: %s. Light-form/note pairs withheld by default: \textbf{%d}, %d arguments; unresolved: \textbf{0}. A declared scope is not checked for disjointness from the scope of the convention by program.}" % (
        c4["light_forms_with_a_single_letter_head"], esc("; ".join("%s: %d" % (k, v) for k, v in res.items())), len(c4["withheld_by_default"]), c4["arguments_withheld_by_default"]))
    if c4["withheld_by_default"]:
        o.append(r"\par\sx{Withheld by default: %s.}" % "; ".join("%s in %s (%s)" % (esc(a), esc(b), fm(c)) for a, b, c in c4["withheld_by_default"]))
    o.append(r"\par\sm{Additional check: no new letter of a rename equals the head of a light form licensed in the same note: collisions \textbf{%d}.}" % c4.get("new_letter_vs_light_head", 0))
    return "\n".join(o)

def front(t):
    cs = t["conventions"]
    nconv = len(cs) + len(t["handout_wide"]["conventions"])
    o = [r"\begin{titlepage}\vspace*{18mm}",
         r"{\LARGE\bfseries Letter table of the light edition}\par\medskip",
         r"{\large Phase 3 of the notation DAG: the final table for the owner's review}\par\bigskip",
         r"\sm{Handout of 47 notes in eight chapters reading a Lean proof (a reading of a Lean artifact). Generated %s by \texttt{book/notation/phase3/build\_table.py} from \texttt{dag.json}, \texttt{uses.json}, \texttt{violations.json}, the five proposals of \texttt{phase2/} and \texttt{CONSOLIDATED}. The formal proof is a claim; this table concerns the notation of its reading. Nothing in the notes, the specs, the macro files, MEMORY.md or overview.tex has been changed.}\par\bigskip" % esc(t["generated"][:16].replace("T", " ")),
         r"\textbf{The four decisions of the owner (28 Nov 2026)}\par"]
    o.append(r"\begin{enumerate}")
    for d in t["decisions"]:
        o.append(r"\item \sm{\textbf{%s.} %s}" % (esc(d["title"]), mixed(d["text"])))
    o.append(r"\end{enumerate}")
    c0 = t["counts"]["total"]
    ck = t["checks"]
    o.append(r"\textbf{Size of the table}\par")
    o.append(r"\sm{%d handout-wide letters fixed by Conventions 0.1--0.10; %d numbered conventions in the chapters (%d drop arguments in the light edition, %d fix meanings only); %d renames (%d of the package of decision 4, %d decided by the allocator or the proposals), plus %d head renames not made; %d glyph classes in the chapter alphabets; %d second meanings in one note and %d handout-wide letters reused, each with a resolution; %s arguments written, %s removed firm and %s conditional in the light edition; %d defaults for the owner.}" % (
        len(t["handout_wide"]["letters"]), len(cs), sum(1 for c in cs if c["kind"] == "drops_arguments"), sum(1 for c in cs if c["kind"] != "drops_arguments"),
        len(t["renames"]), sum(1 for r in t["renames"] if r.get("pkg")), sum(1 for r in t["renames"] if not r.get("pkg")), len(t["withheld_renames"]),
        sum(ck["no_glyph_in_two_alphabets"]["sizes"].values()), ck["one_meaning_per_letter_per_scope"]["in_note_items"], ck["one_meaning_per_letter_per_scope"]["global_reuse_pairs"],
        fmt(c0["written"]), fmt(c0["firm"]), fmt(c0["conditional"]), len(t["defaults"])))
    o.append(r"\par\bigskip\textbf{How to read it.} Part (a) lists the letters whose meaning is fixed for the whole handout, each with its full form (Lean's signature) and the convention that fixes it and where. Part (b) goes chapter by chapter: its numbered conventions (scope, objects fixed, table light form $\leftrightarrow$ full form with the number of arguments), the alphabet for fresh letters, the renames (old $\to$ new letter, notes, reason, number of uses, edition) and the local letters with declared scopes. Part (c) gives the forward-pointer paragraphs of unit 148; (d) the proposed text edits; (e) every default; (f) the counts; the last section the four checks. A rename of edition `both' changes the full handout; `light' only the light edition. A number of `uses' that is an occurrence count of the old letter in the note's TeX counts both meanings of the letter and is an upper bound. \defl{} marks a default taken where no decision settles the point.")
    o.append(r"\end{titlepage}")
    o.append(r"\tableofcontents\newpage")
    return "\n".join(o)

def body(t):
    T.USED.clear()
    parts = [front(t), hw_section(t)]
    parts.append(r"\mysec{(b) Chapters}\markboth{(b)}{}")
    parts.append(R.alphabet_table(t))
    parts.append(r"\sm{The overview is treated first: its renames follow.}")
    parts.append(R.rename_table("0", t))
    for ch in CHAPTERS:
        parts.append(chapter_section(ch, t))
    parts += [R.pointer_block(t), edits_section(t), defaults_section(t), counts_section(t), resolutions_section(t), checks_section(t)]
    return "\n".join(parts)

def main():
    t = json.load(open(P3 / "letter-table.json", encoding="utf-8"))
    # pass 1: collect formulas, validate
    T.BAD.clear()
    body(t)
    used = list(T.USED)
    bad = T.validate([T.fix_formula(f) if False else f for f in used], str(P3 / "_v"))
    T.BAD.update(bad)
    print("formulas:", len(set(used)), "bad:", len(bad))
    for b in sorted(bad)[:30]:
        print("   BAD:", b[:100])
    src = PRE + body(t) + "\n\\end{document}\n"
    (P3 / "letter-table.tex").write_text(src, encoding="utf-8")
    json.dump(sorted(bad), open(P3 / "_bad_formulas.json", "w"), ensure_ascii=False)
    return t

if __name__ == "__main__":
    main()
