"""Build letter-table.json (and return the table for the typesetter)."""
import json, collections, datetime, re, sys
from common import *
import assemble as A
import renames_final as RF
import pointers as PT
import curated0 as C0
import edits as ED

SRC_FILES = ["book/notation/dag.json", "book/notation/uses.json", "book/notation/violations.json", "book/notation/phase2/I-IV.json", "book/notation/phase2/V.json",
             "book/notation/phase2/VI.json", "book/notation/phase2/VII.json", "book/notation/phase2/VIII.json", "book/notation/phase2/CONSOLIDATED.json", "MEMORY.md"]

SCOPE_SHORT = {"0.1": "Setting 1 and Chapters I-III; III.1, V.1, VI.6, VII.1, VIII.3", "0.2": "whole handout ($\\zeta(s)$, $\\zeta_N$, $E(D)$); $K$, $\\varsigma$: as 0.1",
               "0.3": "full edition: whole handout; light edition: the scopes of the licensing conventions", "0.4": "Chapters III-V, VII; declared otherwise in VI.8 and in Chapter VIII",
               "0.5": "whole handout", "0.6": "Chapters V, VII, VIII, overview; declared otherwise in II.1, VI.1, VI.8", "0.7": "whole handout; $O$: VII, VIII (unit 138)",
               "0.8": "$\\mathcal{E}$: Chapters I, IV; $\\mathcal{C}(P)$, $C(P)$: whole handout", "0.9": "whole handout", "0.10": "whole handout"}

DEFAULTS = [
 ("D01", "Scales in Chapters I-IV", "Chapters I-IV write the scales $x(D)$, $x_1(D)$ in full and keep $x$ the free real variable (I--IV K07, U2); no light $x$, $x_1$ there.", "License light $x$, $x_1$ in III and rename the real variable of AD and CM.", "I-IV U2", "107 arguments"),
 ("D02", "$\\sigma$ in unit 148", "$\\sigma$ stays a side (full, cut) in unit 148; Convention VI.8 adds the sentence `field automorphisms of $\\mathbb{C}$ do not occur in this chapter' (VI L7, U2).", "A new letter for the side.", "VI U2", "not counted"),
 ("D03", "$\\nu$ in Chapters II and VI", "$\\nu$ stays a natural number in Chapter II (Convention II.1) and is the letter of every measure in Chapter VI (VI L6, Convention VI.8); the package meaning (character of the ideles) is reserved in Chapters V, VII, VIII only.", "Reserve $\\nu$ handout-wide and give Chapter VI measures another letter.", "VI L6; decision 4", "not counted"),
 ("D04", "Scope of $\\kappa$ and $\\nu$", "Reserved in the notes where they have the package meaning (weights; characters of the ideles); a note where they stand for something else declares it locally.", "Reserve them in the whole of Chapters V, VII, VIII.", "VII U3; decision 2", "not counted"),
 ("D05", "The Weil element", "Written $\\mathbf{j}$ everywhere (V C12): cm-field, exchange-top and auxiliary-pair-theta-descent switch from $\\jmath$; unit 141 already writes $\\mathbf{j}$.", "Keep $\\jmath$ (MEMORY.md, Chapter III) and let unit 141 switch from $\\mathbf{j}$.", "V C12, U2", "not counted"),
 ("D06", "$E(P,\\mu)$", "Bare $E$ for $E(P,\\mu)$ in cm-field only (III.2: $P$, $\\mu$ fixed for the whole note); not in admissible-data (III.3); V.2 keeps $E(P)$.", "No bare $E$ for $E(P,\\mu)$ anywhere (110 arguments more in full form).", "I--IV III.CM.1; decision 4", "4 arguments (III.3), 110 kept in III.2"),
 ("D07", "Pairs of Lean declarations other than $N_1$", "$\\mathrm{Pl}$ (Data.$\\Phi$, Parameters.$\\Phi$) is treated like $N_1$: one symbol only after the note has proved them equal; $M_\\omega$ has no Data counterpart.", "Only $N_1$ is conditional.", "I--IV U6; decision 4 (`likewise'?)", "3 arguments"),
 ("D08", "Light-form heads taken by a local letter in VII", "The six head renames of VII ($g$, $k$ in comparison-forms and lift-volume-height; $h$, $k$ in good-forms) are not made; the light forms $g(D)$, $k(D)$, $h(D)$ are withheld in those notes.", "Rename the local letters (needs six glyphs from the alphabet of VII).", "VII head_renames; decision 4 (alphabets)", "24 arguments"),
 ("D09", "$\\kappa_O$ as a partial application", "$\\kappa_O$ is the function $(\\tau,i)\\mapsto\\kappa(O,\\tau,i)$, Lean `AuxPair.kappa O`; $\\kappa(\\tau,i)$ its application (VII.2).", "License only $\\kappa(\\tau,i)$ and write $\\kappa_O$ as a subscripted symbol.", "VII U6; Q09", "70 uses"),
 ("D10", "Ring slot and implicit argument in VI", "$G_E(S)$, $T^{\\mathrm{rat}}_E(S)$ keep the ring $E$ (a value of the Lean argument R); $T$ is omitted (VI.5) only in a statement with a level in scope.", "Add named abbreviations $G(S):=G_E(S)$.", "VI U8, U9; Q09", "311 and 818 arguments"),
 ("D11", "Bare components of $D$ where the letter is local (VIII)", "In Chapter VIII a bare $m,r,t,f,g,k,\\mu,N,h$ is not a light form of a component of $D$ in a note where the letter is a local object: the 198 arguments stay in full.", "Rename the 66 local letters (sans-serif rule) and license the 198 removals.", "VIII U1; Q01", "198 arguments"),
 ("D12", "Optional conventions", "V.7 (a fixed twist, 384 arguments) and VIII.4 (the subscript $\\ell$, 150 arguments) are not adopted.", "Adopt them.", "V U6, VIII U6; Q17", "534 arguments"),
 ("D13", "Light letters taken in Chapter V", "207 arguments of Chapter V stay in full form (light letters $f,g,t,u_0,\\mathfrak{a},a,h,w,C,A,\\alpha(P,\\mu),\\Delta$ are taken).", "Rename the local meanings as V C07 does for column-chain-divisibility.", "V U7; Q18", "207 arguments"),
 ("D14", "Mechanical renames of Chapter VIII", "The 89 second meanings are renamed by the sans-serif rule (VIII 1.4); where the alphabet of VIII has no free glyph in the note, the second meaning is declared locally (see D17).", "Declare the second meanings locally instead of renaming them.", "VIII U4; Q06", "89 renames"),
 ("D15", "Second meanings and global letters not resolved by a proposal", "Where no proposal renames or scopes a second meaning (or a global letter reused), the note declares it locally at its place (decision 2); where a light form's head is such a letter in the note, the light form is withheld there.", "Rename the local meaning from the alphabet of the chapter.", "decision 2; checks 1 and 4", "counted in the checks"),
 ("D16", "Extent of a convention", "A convention runs from its Setting to the end of the note (V U4); statement-level conventions of VIII (VIII.7, .8, .10) and the note-level VIII.9 are upper bounds until checked use by use; the sentence `from now on $P$, $D$ are fixed' is added in main-inequality for Definitions 2.4--2.7 (I--IV U8).", "A convention holds only in the statements that cite it.", "V U4, VIII U5, I--IV U8; Q12", "700 and 109 arguments"),
 ("D17", "Alphabet re-lettering", "Where a proposal's glyph is taken by a chapter that comes earlier in the order VI, V, VIII, VII (or by a letter of the note), the allocator picks the next free style (listed in the renames tables as `proposed' against `final'); where no glyph is free, the second meaning is declared locally.", "Other glyphs chosen by hand; a larger alphabet (blackboard bold, typewriter).", "decision 4; VI U5", "see the tables"),
 ("D18", "Prime of unit 136", "The notes of unit 136 are written for a prime $p$ and applied with $p=\\ell$ (VIII.2).", "Rename $p$ to $\\ell$ in unit 136.", "VIII U8; Q22", "not counted"),
 ("D19", "The family of twists in unit 138", "$\\tau$ (a family of twists) is renamed $\\vartheta^{*}$ in galois-columns-and-rows and fit-twists; $\\tau$ stays the tame generator.", "Declare both meanings of $\\tau$.", "VIII H8, U3", "not counted"),
 ("D20", "Statements that later conventions cite", "A numbered convention of Chapter III states `the bare components of $D$' (V U8) and a numbered Lemma states $N(S_D)=N(D)$, $b(S_D)=b(D)$, $g(S_D)=g_0g_1$, $\\mathfrak{s}(S_D)=\\mathfrak{s}(D)$ (VI U6).", "Leave the statements in the Settings and in inputs.", "V U8, VI U6; Q19", "3,022 and 5,547 arguments rest on them"),
 ("D21", "Bare $\\zeta$ as a local letter", "$\\zeta(s)$ and $\\zeta_N$ are the reserved forms; a bare $\\zeta$ may be a local letter after a declaration (14 notes use it for points, residues, polynomials, \\dots).", "Reserve $\\zeta$ completely: rename those uses.", "decision 4; VII U8; VIII G5", "14 notes"),
 ("D22", "The number $\\varrho(D)$", "Renamed $\\mathrm{hm}$ in seesaw-identity and data-characters-index-sets (V C02, 66 uses); $\\varrho$ stays the Heisenberg operator there and the shape component $\\varrho(\\mathfrak{s})$ in VI.1.", "Keep $\\varrho(D)$ and rename the Heisenberg operator.", "V C02; VI L1", "66 uses"),
 ("D23", "One declaration, two forms", "The form of the note that sets the symbol is canonical (VI multi_forms: 25 declarations); $Z_S(\\gamma)$ is the light form of $Z_{T_S}(\\gamma)$ (VI L2); $B_\\mu$ as in the note that sets it.", "Name an owner-chosen form per declaration.", "VI U7; VII U7; Q10", "25 declarations"),
 ("D24", "Letters read from notation lists", "The renames K04, K12, K13 (I--IV), the entries attached to a neighbouring letter (V U9), the free-letter check that does not see running text (VII U9) and 12 letters in one entry of galois-columns-and-rows (VIII U7) are taken as the proposals read them; phase 4 checks each against its note.", "Read each note first.", "Q11", "to be checked"),
 ("D25", "$\\mathfrak{l}$ and the L-value datum", "$\\mathfrak{l}$ only for the L-value datum of exchange-theorem (VII.8); $\\mathfrak{o}$ for rings of integers; $O$ the pair (decision 4).", "Another letter for the datum.", "VII U4", "not counted"),
]

def build():
    cs = A.finalize_conventions()
    FR, withheld, taken, log = RF.final(A.head_classes_by_note(cs))
    items = A.resolve_items(FR, cs)
    greuse = A.global_reuse(FR, cs)
    check_light = A.apply_withholding(cs, items, greuse, FR)
    check_one = A.check_one_meaning(items, greuse, FR)
    check_light['new_letter_vs_light_head'] = len(A.new_vs_heads(cs, FR))
    check_light['new_letter_vs_light_head_list'] = A.new_vs_heads(cs, FR)[:20]
    check_alph = A.check_alphabets(FR, taken, RF.HW_CLASSES)
    check_arity = A.lean_arity_check(cs)
    rows, tot = A.counts(cs)
    pointers = PT.build()
    # every letter of the handout with its scope and its status
    src = A.build_resolution(FR)
    flagged = {(i["note"], norm_glyph(i["letter"])): i for i in items}
    gflag = {(i["note"], norm_glyph(i["letter"])): i for i in greuse}
    letters = []
    for key, d in LETTERS.items():
        for canon, v in d.items():
            sc = v["scope"]
            if sc["kind"] == "note":
                note, scope, ch = sc["doc"], "note", sc.get("chapter") or CH_OF.get(sc["doc"], "0")
            elif sc["kind"] == "global":
                note, scope, ch = None, "handout", "all"
            elif sc["kind"] == "chapter":
                note, scope, ch = None, "chapter " + str(sc.get("chapter") or sc.get("doc")), sc.get("chapter")
            else:
                note, scope, ch = None, "unit " + str(sc.get("doc") or ""), sc.get("chapter")
            rec = dict(letter=canon, chapter=ch, note=note, scope=scope, meaning=(v["meanings"][0]["text"][:160] if v["meanings"] else ""))
            if note:
                k = (note, norm_glyph(canon))
                rr = [r for r in src["rn"].get(k, [])]
                if rr:
                    rec["status"] = "first meaning kept; another meaning " + ("renamed to %s (%s)" % (rr[0]["new"], rr[0]["id"]) if rr[0].get("status") != "scope" else "declared locally (%s)" % rr[0]["id"])
                elif k in flagged:
                    rec["status"] = flagged[k]["res"]; rec["declared_scope"] = flagged[k].get("scope")
                elif k in gflag:
                    rec["status"] = "handout-wide letter: " + gflag[k]["res"]
                else:
                    rec["status"] = "kept"
            else:
                rec["status"] = "kept"
            letters.append(rec)
    # per chapter
    chapters = {}
    for ch in CHAPTERS:
        chapters[ch] = dict(id=ch, title=CH_TITLE[ch], notes=[dict(doc=d["doc"], unit=d["unit"], pos=d["pos"], title=d["title"], pages=d["pages"]) for d in DOCS if d["chapter"] == ch],
                            conventions=[c for c in cs if c["chapter"] == ch],
                            alphabet=sorted(check_alph["alphabets"].get(ch, [])),
                            renames=[r for r in FR if r["chapter"] == ch],
                            local_letters=[i for i in items if i["chapter"] == ch] + [g for g in greuse if g["chapter"] == ch],
                            counts=rows[ch])
    chapters["0"] = dict(id="0", title="The overview and the whole handout", notes=[dict(doc="overview", unit=None, pos=0, title="Overview", pages=None)], conventions=[],
                         renames=[r for r in FR if r["chapter"] == "0"], alphabet=[], local_letters=[], counts=None)
    table = dict(
        schema="readback/notation-phase3/1", generated=datetime.datetime.now().isoformat(timespec="seconds"),
        status="final letter table for the owner's review; no note, spec, macro file, MEMORY.md or overview.tex has been changed. The formal proof is a claim; this table concerns the notation of its reading.",
        decisions=[dict(n=a, title=b, text=c) for a, b, c in C0.DECISIONS],
        sources={p: dict(sha256=sha(ROOT / p)) for p in SRC_FILES},
        handout_wide=dict(conventions=[dict(c, scope_short=SCOPE_SHORT[c["id"]]) for c in C0.CONV0], letters=[dict(l, scope_short=SCOPE_SHORT.get(l["conv"], l.get("scope"))) for l in C0.HW]),
        letters=letters, chapters=chapters, conventions=cs, renames=FR, withheld_renames=withheld, allocation_log=[list(map(str, l)) for l in log],
        local_letters=dict(in_note_items=items, global_letter_reuse=greuse),
        forward_pointers=pointers, consolidated_resolutions=[dict(id=a, point=b_, by=c_, outcome=d_) for a, b_, c_, d_ in ED.RESOLUTIONS], memory_edits=ED.MEMORY_EDITS, overview_edits=ED.OVERVIEW_EDITS, defaults=[dict(id=a, topic=b, default=c, alternative=d, source=e, affects=f) for a, b, c, d, e, f in DEFAULTS],
        counts=dict(per_chapter=rows, total=tot, written_source="proposals: I-IV.json counts.body_arguments_by_chapter; V.json counts.written_arguments; VI.json counts.arguments_written; VII.json counts.arguments_written; VIII.json summary.written_arguments",
                    withheld_by_default_arguments=check_light["arguments_withheld_by_default"]),
        summary=dict(handout_wide_letters=len(C0.HW), handout_wide_conventions=len(C0.CONV0), chapter_conventions=len(cs), conventions_dropping_arguments=sum(1 for c in cs if c['kind'] == 'drops_arguments'),
                     light_forms=sum(len(c['light_forms']) for c in cs), renames=len(FR), withheld_head_renames=len(withheld), letters_listed=len(letters), defaults=len(DEFAULTS),
                     alphabet_glyph_classes=sum(check_alph['sizes'].values())),
        checks=dict(one_meaning_per_letter_per_scope=check_one, no_glyph_in_two_alphabets=check_alph, light_forms_full_forms_arity=check_arity, no_light_form_where_its_letter_has_another_meaning=check_light),
    )
    return table

if __name__ == "__main__":
    t = build()
    out = P3 / "letter-table.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(t, f, ensure_ascii=False, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else str(o))
    print(out, out.stat().st_size)
