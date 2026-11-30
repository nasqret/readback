"""Assemble letter-table.json from the proposals, the DAG and the decisions; run the four checks."""
import re, json, copy, collections, datetime, hashlib
from common import *
import conventions as CV
import renames_final as RF
import pointers as PT
import curated0 as C0
import edits as ED

ID_NOTE = {d["doc"]: d for d in DOCS}
CH_NOTES = collections.defaultdict(list)
for d in DOCS:
    CH_NOTES[d["chapter"]].append(d["doc"])

def head_class(tex):
    """glyph class of the head of a light form if it is a single letter (possibly indexed), else None."""
    t = tex.strip()
    if "#" in t or t == "":
        return None
    if re.match(r"^\\(operatorname|mathrm|mathit)\{", t) or re.match(r"^\\(dim|log)", t) or "(" in t:
        return None
    st, base, dec = split_glyph(t)
    if st in ("pl", "bf", "sf", "fr", "cal", "bs", "bb") and (len(base) == 1 or base.startswith("\\")):
        return st + ":" + base, norm_glyph(t)
    return None

# ------------------------------------------------------------------------------------------------ conventions
def head_classes_by_note(cs):
    out = collections.defaultdict(set)
    for c in cs:
        for lf in c["light_forms"]:
            h = head_class(lf["light"])
            if h:
                for n in c["notes"]:
                    out[n].add(h[0])
    return out

FORM_RENAMES = [
    (r"\jmath", r"\iota", lambda c, lf: c["chapter"] == "V", "ring homomorphism: iota (decision 4)"),
    (r"\mathcal{O}", r"\mathfrak{o}", lambda c, lf: c["id"] == "V.4" or c["chapter"] in ("VII", "VIII"), "ring of integers: fraktur o (decision 4)"),
    (r"\mathfrak{r}", r"\mathrm{lg}", lambda c, lf: c["chapter"] == "V" and lf.get("lean") == "Data.ceilLogM", "V C13: lg"),
    (r"\varrho", r"\mathrm{hm}", lambda c, lf: c["chapter"] == "V" and lf.get("lean") == "Data.ϱ", "V C02 (default D22): hm"),
    (r"\mathcal{E}", r"\mathcal{C}", lambda c, lf: c["chapter"] == "V" and lf.get("lean") == "Parameters.cmCurve", "decision 4: the CM datum is C(P)"),
]

EXTRA_EDITS = {
    "V.5": "write iota for jmath: `iota: C -> C_p a ring homomorphism' (decision 4); the p-adic functions lg, loss, gain, o_0 as in the table",
    "V.4": "write the rings of integers with fraktur o: o_E, hat o (decision 4); in index-divisibility the generic ring O of Sections 4 and 5 is not a ring of integers and keeps its letter after a local declaration",
    "V.3": "O, the coefficient ring of the twisting datum, is a general local ring in twisted-hecke-divisors and keeps its letter there (declared locally); it is written fraktur o only where it is the ring of integers of a finite extension of Q_l",
    "V.1": "write hm (not varrho) for the number varrho(D) = m/2 - 1 (V C02, default D22) and lg (not fraktur r) for ceilLogM (V C13); iota for jmath",
    "III.2": "varsigma(P,mu) stands for Parameters.zeta and varsigma_o(P,mu) for Parameters.zetaInt (the proposal's varsigma_O; fraktur o by decision 4)",
    "II.1": "nu is a natural number here, declared as the local meaning of nu in Chapter II (decision 2; Convention 0.6 is not in force in Chapters I and II)",
    "VI.8": "nu is the letter of every measure of Chapter VI (default D03); sigma is a side in unit 148 (default D02)",
    "VII.4": "j is the lift index (Lean); the l-adic place is iota (not hat iota) by decision 4",
    "VII.2": "O is the auxiliary pair (decision 4); kappa denotes a weight",
    "VIII.2": "unit 136 is written for a prime p and applied with p = l (default D18)",
    "VIII.3": "E(D) and G_{E(D)} stay in full (decision 4); the bare component letters are not licensed where the letter is local to the note (default D11)",
    "VI.3": "the proposal's sentence writes U_{c,c'} = U_{S,c,c'}; Lean's Filling.classUnip takes (S, c): read U_c = U_{S,c}",
}

def finalize_conventions():
    cs = CV.all_conventions()
    for c in cs:
        c["edits"] = []
        c["withdrawn"] = 0
        c["conditional"] = 0
        c["optional"] = 0
        c["upper_bound"] = 0
        c["status_note"] = None
        c["edition"] = "light" if c["kind"] == "drops_arguments" else "both"
        # tiers of the proposals
        if c["id"] == "V.7":
            c["optional"] = c["removed_proposal"]; c["status_note"] = "optional in the proposal; not adopted (default D12)"
        if c["id"] == "VIII.4":
            c["optional"] = c["removed_proposal"]; c["status_note"] = "optional in the proposal; not adopted (default D12)"
        if c["id"] in ("VIII.7", "VIII.8", "VIII.9", "VIII.10"):
            c["upper_bound"] = c["removed_proposal"]; c["status_note"] = "statement-level or note-level B: upper bound, to be checked use by use (VIII U5)"
        if c["id"] in ("V.1", "V.2"):
            c["conditional"] = c.get("conditional_proposal", 0)
        for lf in c["light_forms"]:
            lf["decision"] = None
            if lf["lean"] == "Data.E" and lf["status"].startswith("licensed"):
                lf["decision"] = "withdrawn: E(D) is always written in full (decision 4)"
                lf["status"] = "withdrawn"
            if lf["lean"] == "AbsGal":
                lf["decision"] = "withdrawn: G_{E(D)} keeps E(D) in full (decision 4, VIII U2 answered b)"; lf["status"] = "withdrawn"
        # E(D): the arguments that stay in full
        if c["id"] == "VI.6":
            c["withdrawn"] = CV.uses_E_D(["filling-theorem", "filling-global-to-local", "filling-poincare-sieve"])
        elif c["id"] == "VII.1":
            c["withdrawn"] = CV.uses_E_D(c["notes"])
        elif c["id"] == "VIII.3":
            c["withdrawn"] = 191
            c["conditional"] = 198
        else:
            c["withdrawn"] = sum(lf["removed"] or 0 for lf in c["light_forms"] if lf["status"] == "withdrawn")
        if c["id"] == "III.3":
            for lf in c["light_forms"]:
                if lf["lean"] == "Parameters.E":
                    lf["status"] = "withdrawn"; lf["decision"] = "withdrawn (default D06): bare E is not licensed where E(D) is written in full"
                    c["withdrawn"] += lf["removed"]
                if lf["lean"] in ("Parameters.N₁", "Parameters.Φ"):
                    lf["status"] = "conditional"; lf["decision"] = "one symbol for Data.%s and Parameters.%s only from the numbered statement that proves them equal (decision 4; Φ by default D07)" % (("N₁",) * 2 if lf["lean"].endswith("N₁") else ("Φ",) * 2)
                    c["conditional"] += lf["removed"]
        if c["id"] == "VII.1":
            c["edits"].append("the six head renames of the proposal (comparison-forms g, k; lift-volume-height g, k; good-forms h, k) are not made; the 24 arguments of the light forms g(D), k(D), h(D) stay in full there (default D08)")
            c["withheld_head"] = 24
        if c["id"] == "VII.2":
            c["edits"].append("kappa_O is the function (tau,i) -> kappa(O,tau,i), Lean AuxPair.kappa O: 70 uses rest on default D09")
        if c["id"] in ("I.2", "II.4", "III.3", "V.1", "VI.6", "VII.1", "VIII.3"):
            c["edits"].append("delete E / E(D) from the list of light forms in the sentence; E(D) stays written in full")
        if c["id"] == "V.6":
            c["edits"].append("restate: E is a CM field with CM type when the statement has no datum D; with a datum the field is E(D) (in full); N = N(D) as before (V.1)")
        if c["id"] == "VII.3":
            c["edits"].append("E is a CM field of the note (notes without D); where D is in scope the field is E(D), written in full")
        if c["id"] == "III.3":
            c["edits"].append("add: from Section 2 (the place where N_1(P,mu(D)) = N_1(D) is stated and proved) the symbol N_1 stands for both")
        for lf in c["light_forms"]:
            for old, new, cond, why in FORM_RENAMES:
                if cond(c, lf):
                    for k in ("full", "light"):
                        if lf.get(k) and old in lf[k]:
                            lf[k] = lf[k].replace(old, new)
                            lf.setdefault("renamed_symbols", []).append(why)
        if c["id"] in EXTRA_EDITS:
            c["edits"].append(EXTRA_EDITS[c["id"]])
        c["firm"] = max(0, c["removed_proposal"] - c["withdrawn"] - c["conditional"] - c["optional"] - c["upper_bound"] - c.get("withheld_head", 0))
        c["removed_final"] = c["firm"] + c["conditional"]
    return cs

# ------------------------------------------------------------------------------------------------ letters and local declarations
SCOPED_HAND = {  # scopes that the proposals state in prose (I-IV, V)
    ("admissible-data", r"\mu"): "Section 6, proof of Theorem A (Convention III.4): the components under construction",
    ("admissible-data", "m"): "Section 6, proof of Theorem A (Convention III.4): the components under construction",
    ("admissible-data", "r"): "Section 6, proof of Theorem A (Convention III.4): the components under construction",
    ("one-sided-bound", "a"): "Part I (Sections 1-7): a natural number; Part II: a(D) (Convention II.4)",
    ("one-sided-bound", "i"): "Sections 1-7: an exponent; Sections 8-12: the lift or row index (written j by decision 4)",
}
V_C06 = {"gauss-sum-operator": "statements and proofs that do not cite Setting 1.3 (V C06)", "cm-theta-jets": "outside Definitions ask-packing and Section sharp (V C06)"}
V_C06_LETTERS = {"x", "x_1", "b", "m", "r", r"\mu", "g_0", "g_1", r"\pi_g"}
V_C15 = {"seesaw-identity", "data-characters-index-sets", "cm-theta-jets"}
V_C15_LETTERS = {"a", "f", "k", "t", "g"}
G6_LETTERS = {"b", "f", "m", "r", "N", "k", "t", "g", "x", "x_1", r"\mu"}

def build_resolution(FR):
    rn = collections.defaultdict(list)
    for r in FR:
        for n in r["notes"]:
            for p in RF.parts_of(r["old"]):
                p = re.sub(r"\(.*?\)", "", p)
                rn[(n, norm_glyph(p))].append(r)
    scopes = {}
    for c in PRO["VII"]["clashes"]:
        if "scope" in c["action"] or "split" in c["action"]:
            scopes[(c["note"], norm_glyph(c["letter"]))] = (c["moved"] or "split of one entry", "VII " + c["id"])
    for e in PRO["VIII"]["clashes"]["in_note"]:
        for m in e["minors"]:
            if m["action"] == "scope":
                scopes[(e["note"], norm_glyph(e["canon"]))] = (m["meaning"], "VIII 1.5")
            if m["action"] == "none":
                scopes[(e["note"], norm_glyph(e["canon"]))] = ("false positive of phase 1: both meanings are integers", "VIII 1.6")
    vii = {(g["note"], norm_glyph(g["letter"])): g for g in PRO["VII"]["global_reuse"]}
    return dict(rn=rn, scopes=scopes, vii=vii)

def pair_resolution(note, canon, src, withhold_ok=True):
    """how the second meaning (or the global letter reused) of (note, canon) is resolved."""
    canon = norm_glyph(canon)
    rs = [r for r in src["rn"].get((note, canon), []) if r.get("status") != "scope"]
    rs_sc = [r for r in src["rn"].get((note, canon), []) if r.get("status") == "scope"]
    ch = CH_OF[note]
    if rs:
        return dict(kind="renamed", by=rs[0]["id"], new=rs[0]["new"])
    if rs_sc:
        return dict(kind="declared", by=rs_sc[0]["id"], scope="at its place (no free glyph in the chapter alphabet)")
    if (note, canon) in src["scopes"]:
        t, who = src["scopes"][(note, canon)]
        return dict(kind="false positive" if "false positive" in t else "declared", by=who, scope=t)
    if ch == "VII" and (note, canon) in src["vii"]:
        g = src["vii"][(note, canon)]
        st = g["status"].split(":")[0]
        return dict(kind={"same meaning": "same meaning", "free": "declared", "tolerated": "declared", "renamed": "withheld"}.get(st, "declared"), by="VII global_reuse", scope=g["status"])
    if ch == "VIII" and canon in G6_LETTERS:
        return dict(kind="withheld", by="VIII G6 / U1", scope="bare component letter local to the note: the light form is withheld (default D11)")
    if ch == "VI":
        return dict(kind="renamed", by="VI tail rule", new="a letter of the pool of its role (declared in the note)")
    if note in V_C06 and canon in V_C06_LETTERS:
        return dict(kind="declared", by="V C06", scope=V_C06[note])
    if note in V_C15 and canon in V_C15_LETTERS:
        return dict(kind="withheld", by="V C15", scope="the full forms a(D), f(D), k(D), t(D), g(D) stay in this note")
    if note == "cm-theta-jets" and canon in (r"\varsigma", r"\zeta"):
        return dict(kind="renamed", by="V C10", new="dropped from the local pool of the note")
    if (note, canon) in SCOPED_HAND:
        return dict(kind="declared", by="I-IV", scope=SCOPED_HAND[(note, canon)])
    return dict(kind="default", by="D15", scope=None)

def resolve_items(FR, convs):
    src = build_resolution(FR)
    items = [x for x in VIOL["I4_one_meaning"]["items"] if x["kind"] in ("second meaning in one note", "two meanings in one note (two entries)", "alternative meanings in one entry")]
    out = []
    for x in items:
        doc, canon = x["doc"], x["canon"]
        rec = dict(note=doc, chapter=CH_OF[doc], letter=canon, kind=x["kind"], meanings=x["meanings"][:3])
        pr = pair_resolution(doc, canon, src)
        if pr["kind"] == "default" and x.get("scoped"):
            pr = dict(kind="declared", by="note text", scope=x.get("scope_text") or "scope stated in the note")
        rec.update(pr)
        rec["res"] = rec["kind"]; rec["item_kind"] = x["kind"]
        out.append(rec)
    return out

def global_reuse(FR, convs):
    src = build_resolution(FR)
    g = [x for x in VIOL["I4_one_meaning"]["items"] if x["kind"].startswith("a global letter")]
    out = []
    for x in g:
        for nn in x["notes"]:
            doc = nn["doc"]
            rec = dict(note=doc, chapter=CH_OF[doc], letter=x["canon"], global_meaning=x["global_meaning"], meaning=nn["meaning"])
            rec.update(pair_resolution(doc, x["canon"], src))
            rec["res"] = rec["kind"]; rec["item_kind"] = x["kind"]
            out.append(rec)
    return out

# ------------------------------------------------------------------------------------------------ the checks
def other_meaning_set(items, greuse):
    other = collections.defaultdict(dict)
    for x in items + greuse:
        other[x["note"]][norm_glyph(x["letter"])] = x
    return other

def apply_withholding(cs, items, greuse, FR):
    """no light form in a scope where its letter has another meaning: where the proposals did not resolve the pair, the light form is withheld in that note (default D15)."""
    src = build_resolution(FR)
    other = other_meaning_set(items, greuse)
    stat = collections.Counter()
    pairs = []
    n_forms = 0
    for c in cs:
        for lf in c["light_forms"]:
            if lf["status"] in ("withdrawn", "refused") or lf["status"].startswith("withheld"):
                continue
            h = head_class(lf["light"])
            if not h:
                continue
            n_forms += 1
            gc, canon = h
            for n in c["notes"]:
                if canon not in other.get(n, {}):
                    continue
                pr = pair_resolution(n, canon, src)
                k = pr["kind"]
                if k in ("renamed",):
                    stat["resolved: the other meaning is renamed"] += 1
                elif k in ("same meaning", "false positive"):
                    stat["resolved: same meaning or false positive"] += 1
                elif k == "withheld":
                    stat["resolved: light form withheld in the note by the proposal"] += 1
                    lf.setdefault("withheld_notes", []).append(n)
                elif k == "declared":
                    stat["declared scope of the other meaning (disjointness from the convention scope is not machine-checked)"] += 1
                    lf.setdefault("scoped_notes", []).append(n)
                else:
                    stat["withheld by default D15"] += 1
                    lf.setdefault("withheld_notes", []).append(n)
                    lf.setdefault("withheld_default", []).append(n)
                    pairs.append((c["id"], n, lf["light"]))
    # subtract the arguments that the default withholding removes
    lost = unq = 0
    for c in cs:
        c["withheld_default"] = 0
        c["withheld_default_unquantified"] = 0
        for lf in c["light_forms"]:
            for n in lf.get("withheld_default", []):
                bn = lf.get("by_note")
                if bn is not None and n in bn:
                    c["withheld_default"] += bn[n]
                elif lf.get("removed") is not None and len(c["notes"]) == 1:
                    c["withheld_default"] += lf["removed"]
                else:
                    c["withheld_default_unquantified"] += 1
        c["firm"] = max(0, c["firm"] - c["withheld_default"])
        lost += c["withheld_default"]; unq += c["withheld_default_unquantified"]
    return dict(light_forms_with_a_single_letter_head=n_forms, resolution=dict(stat), withheld_by_default=pairs, arguments_withheld_by_default=lost,
                pairs_not_quantified=unq)

def new_vs_heads(cs, FR):
    heads = collections.defaultdict(list)
    for c in cs:
        for lf in c["light_forms"]:
            if lf["status"] in ("withdrawn", "refused") or lf["status"].startswith("withheld"):
                continue
            h = head_class(lf["light"])
            if h:
                for n in c["notes"]:
                    if n not in lf.get("withheld_notes", []):
                        heads[(n, h[1])].append(c["id"])
    out = []
    for r in FR:
        if r.get("status") == "scope" or r["new"].startswith("(") or r.get("pkg") or r.get("same_head"):
            continue
        for n in r["notes"]:
            for p in RF.parts_of(r["new"]):
                if (n, norm_glyph(p)) in heads:
                    out.append((r["id"], n, p, heads[(n, norm_glyph(p))]))
    return out

def check_one_meaning(items, greuse, FR):
    st = collections.Counter(i["kind"] for i in items)
    gs = collections.Counter(i["kind"] for i in greuse)
    clash = collections.defaultdict(list)
    for r in FR:
        if r.get("status") == "scope":
            continue
        for n in r["notes"]:
            for p in RF.parts_of(r["new"]):
                clash[(n, norm_glyph(p))].append((r["id"], r["old"]))
    dup = {k: v for k, v in clash.items() if len({norm_glyph(o) for _, o in v}) > 1 and "pool" not in k[1] and not k[1].startswith("(")}
    return dict(in_note_items=len(items), in_note_by_resolution=dict(st), global_reuse_pairs=len(greuse), global_reuse_by_resolution=dict(gs),
                unresolved=sum(1 for r in items + greuse if r["kind"] == "unresolved"),
                resting_on_the_default_declaration=sum(1 for r in items + greuse if r["kind"] == "default"),
                two_old_letters_given_the_same_new_glyph_in_one_note=len(dup), dup=[(k[0], k[1], [o for _, o in v]) for k, v in dup.items()][:30])

def check_alphabets(FR, taken, hw_classes):
    alph = collections.defaultdict(set)
    for g, ch in taken.items():
        alph[ch].add(g)
    allc = collections.defaultdict(set)
    for ch, s in alph.items():
        for g in s:
            allc[g].add(ch)
    clash = {g: sorted(c) for g, c in allc.items() if len(c) > 1}
    hwclash = [(g, ch) for ch, s in alph.items() for g in s if g in hw_classes]
    return dict(alphabets={ch: sorted(s) for ch, s in alph.items()}, sizes={ch: len(s) for ch, s in alph.items()}, glyph_classes_in_two_alphabets=clash, glyph_classes_also_handout_wide=hwclash)

def lean_arity_check(cs):
    ok = bad = nolean = 0
    problems = []
    for c in cs:
        for lf in c["light_forms"]:
            ln = lf["lean"]
            if not ln:
                nolean += 1
                continue
            da = lean_arity(ln)
            fa = len(lf["full_args"]) if lf["full_args"] is not None else None
            lf["lean_arity"] = da
            lf["full_arity"] = fa
            if fa is None or da is None:
                nolean += 1
                continue
            lf["arity_ok"] = (fa == da)
            if fa == da:
                ok += 1
            else:
                bad += 1
                problems.append((c["id"], ln, "full form shows %d, Lean has %d (%s)" % (fa, da, ",".join(lean_explicit(ln)))))
    return dict(checked_with_lean_signature=ok + bad, ok=ok, wrong=bad, no_lean_declaration_or_no_signature=nolean, problems=problems)

# ------------------------------------------------------------------------------------------------ counts
def counts(cs):
    PW = dict(PRO["VIII"]["summary"])
    written = {"I": 392, "II": 1479, "III": 1812, "IV": 240, "V": 12081, "VI": 25995, "VII": 6480, "VIII": 6157}
    rows = {}
    for ch in CHAPTERS:
        rows[ch] = dict(written=written[ch], proposal_removed=0, firm=0, conditional=0, optional=0, upper_bound=0, withdrawn=0, withheld=0)
    for c in cs:
        r = rows[c["chapter"]]
        r["proposal_removed"] += c["removed_proposal"]
        r["firm"] += c["firm"]; r["conditional"] += c["conditional"]; r["optional"] += c["optional"]; r["upper_bound"] += c["upper_bound"]
        r["withdrawn"] += c["withdrawn"]; r["withheld"] += c.get("withheld_head", 0)
    tot = {k: sum(r[k] for r in rows.values()) for k in rows["I"]}
    return rows, tot
