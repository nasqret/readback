"""The conventions of the final table: the proposals' conventions renumbered, the decisions applied, the light forms tabulated."""
import re, collections
from common import *

U = jl(NOT / "uses.json")["rows"]

def uses_E_D(notes=None, chapter=None):
    """uses of Data.E with the written argument D in region B (the arguments that decision 4 keeps in full)."""
    n = 0
    for r in U.get("def:lean:Data.E", []):
        if r[2] != "B" or r[7] != ["D"]:
            continue
        d = POS[r[0]]
        if notes is not None and d["doc"] not in notes:
            continue
        if chapter is not None and d["chapter"] != chapter:
            continue
        n += 1
    return n

def nslots(full):
    m = re.findall(r"#(\d)", full or "")
    return max(map(int, m)) if m else None

def LF(full, light, lean=None, full_args=None, dropped=None, removed=None, exceptions=0, notes=None, status="licensed", macro=None, remark=None):
    return dict(full=full, light=light, lean=lean, full_args=full_args, dropped=dropped, removed=removed, exceptions=exceptions,
                notes=notes or [], status=status, macro=macro, remark=remark)

# --------------------------------------------------------------------------- numbering
NUM = {
 "I.0": ("I", "I.1"), "I.MI.1": ("I", "I.2"), "I.MI.2": ("I", "I.3"),
 "II.0": ("II", "II.1"), "II.OS.1": ("II", "II.2"), "II.OS.2": ("II", "II.3"), "II.OS.3": ("II", "II.4"), "II.OS.4": ("II", "II.5"),
 "III.0": ("III", "III.1"), "III.CM.1": ("III", "III.2"), "III.AD.1": ("III", "III.3"), "III.AD.2": ("III", "III.4"),
 "IV.0": ("IV", "IV.1"), "IV.HT.1": ("IV", "IV.2"),
 "VII.D": ("VII", "VII.1"), "VII.O": ("VII", "VII.2"), "VII.E": ("VII", "VII.3"), "VII.j": ("VII", "VII.4"), "VII.th": ("VII", "VII.5"),
 "VII.e": ("VII", "VII.6"), "VII.c": ("VII", "VII.7"), "VII.l": ("VII", "VII.8"), "VII.S": ("VII", "VII.9"), "VII.w": ("VII", "VII.10"),
 "VII.n": ("VII", "VII.11"), "VII.V": ("VII", "VII.12"), "VII.Sv": ("VII", "VII.13"), "VII.eps": ("VII", "VII.14"), "VII.I": ("VII", "VII.15"), "VII.m": ("VII", "VII.16"),
 "V8.0": ("VIII", "VIII.1"), "V8.1": ("VIII", "VIII.2"), "V8.138.D": ("VIII", "VIII.3"), "V8.138.ell": ("VIII", "VIII.4"), "V8.137.B": ("VIII", "VIII.5"),
 "V8.136.S": ("VIII", "VIII.6"), "V8.136.i": ("VIII", "VIII.7"), "V8.136.c": ("VIII", "VIII.8"), "V8.136.Pi": ("VIII", "VIII.9"), "V8.136.l": ("VIII", "VIII.10"),
}
for i in range(1, 8):
    NUM["V.%d" % i] = ("V", "V.%d" % i)
for k in ["VI.1", "VI.2", "VI.3", "VI.4", "VI.5", "VI.6", "VI.6b", "VI.7", "VI.8"]:
    NUM[k] = ("VI", k)

def slug_list(abbr_list):
    out = []
    for a in abbr_list:
        a = a.strip()
        out.append(ABBR_IV.get(a, a))
    return out

# --------------------------------------------------------------------------- I-IV
def conv_iv():
    out = []
    P = PRO["I-IV"]
    for c in P["conventions"]:
        ch, fid = NUM[c["id"]]
        notes = slug_list(c["note"].split(","))
        lfs = []
        for l in c["light_forms"]:
            ln = l.get("lean_name")
            ex = l.get("lean_explicit") or []
            full = l["full_form"]
            fa = ex if ln else None
            drop = [ex[i - 1] for i in l["dropped_slots"] if 0 < i <= len(ex)] if ln else l["dropped_slots"]
            st = "licensed" if l.get("licensed") else "refused"
            rem = l.get("remark")
            lfs.append(LF(full, l["light_form"], ln, fa, drop, l["arguments_removed"], l["exceptions"], notes, st, l.get("macro")))
            if not l.get("licensed"):
                lfs[-1]["remark"] = "refused: the light symbol w is a finite place; $w_D(\\tau)$ is always written in full (decision 4)"
        out.append(dict(proposal_id=c["id"], id=fid, chapter=ch, notes=notes, level=c["level"], fixes=c["fixes"], sentence=c["sentence"],
                        kind="drops_arguments" if lfs else "meaning_only", light_forms=lfs, removed_proposal=c["arguments_removed"], exceptions=c["exceptions"],
                        name=None))
    return out

# --------------------------------------------------------------------------- V
V_CONV = {"D": "V.1", "P": "V.1", "mu": "V.2", "T": "V.3", "E": "V.4", "p": "V.5"}
def conv_v():
    P = PRO["V"]
    out = []
    bycv = collections.defaultdict(lambda: collections.OrderedDict())
    for l in P["light_forms"]:
        cid = V_CONV[l["conv"]]
        key = l["name"] if l["name"] and l["name"] != "note macro" else l["full"]
        key = (key, l["full"], l["light"])
        e = bycv[cid].setdefault(key, dict(l=l, removed=0, notes=[], statuses=set(), by_note={}))
        e["by_note"][l["doc"]] = e["by_note"].get(l["doc"], 0) + l["removed"]
        e["removed"] += l["removed"]
        e["notes"].append(l["doc"])
        e["statuses"].add(l["final"])
    dropmap = {"D": "D", "P": "P", "mu": "s", "T": "T", "E": "E", "p": "p"}
    for c in P["conventions"]:
        ch, fid = NUM[c["id"]]
        lfs = []
        for key, e in sorted(bycv.get(fid, {}).items(), key=lambda kv: -kv[1]["removed"]):
            l = e["l"]
            lean = l["name"] if l["name"] and l["name"] != "note macro" else None
            st = "licensed" if e["statuses"] == {"licensed"} else "/".join(sorted(e["statuses"]))
            lfs.append(LF(l["full"], l["light"], lean, l["lean"] if lean else None, [dropmap[l["conv"]]] if lean else None, e["removed"], 0, sorted(set(e["notes"])), st, l["macro"]))
            lfs[-1]["by_note"] = dict(e["by_note"])
        out.append(dict(proposal_id=c["id"], id=fid, chapter="V", notes=c["scope"]["notes"], level=c["scope"]["kind"], where=c["scope"]["where"], fixes=c["fixes"],
                        sentence=c["sentence"], name=c["name"], kind="drops_arguments" if c["arguments_removed"] else "meaning_only", light_forms=lfs,
                        removed_proposal=c["arguments_removed"], exceptions=c.get("exceptions", 0), optional=c.get("optional", False),
                        conditional_proposal=c.get("conditional_on_renames", 0), kept_full=c.get("kept_full", 0)))
    return out

# --------------------------------------------------------------------------- VI (hand-written light-form table: the proposal gives them as text)
S, L_, T_ = "\\mathfrak{s}", "\\mathcal{L}", "T"
def conv_vi():
    P = PRO["VI"]
    vi_lf = {
     "VI.1": [LF(r"\varrho(\mathfrak{s})", r"\varrho", "Shape.ϱ", ["𝔰"], ["𝔰"]), LF(r"k(\mathfrak{s})", "k", "Shape.k", ["𝔰"], ["𝔰"]), LF(r"n(\mathfrak{s})", "n", "Shape.n", ["𝔰"], ["𝔰"]),
              LF(r"r(\mathfrak{s})", "r", "Shape.r", ["𝔰"], ["𝔰"]), LF(r"\operatorname{Ind}(\mathfrak{s})", r"\operatorname{Ind}", "Shape.BesselIndex", ["𝔰"], ["𝔰"]),
              LF(r"G_1(\mathfrak{s})", "G_1", "Shape.G₁", ["𝔰"], ["𝔰"]), LF(r"\operatorname{Fill}(E,\mathfrak{s})", r"\operatorname{Fill}(E)", "Filling", ["E", "𝔰"], ["𝔰"])],
     "VI.2": [LF(r"\mathsf{M}(\mathcal{L})", r"\mathsf{M}", "Level.groupMeasure", ["F"], ["F"]), LF(r"\mathsf{K}^{\circ}(\mathcal{L})", r"\mathsf{K}^{\circ}", "Level.congGroup", ["F"], ["F"]),
              LF(r"\theta_l(\mathcal{L})", r"\theta_l", "Level.floorMeasure", ["F", "l"], ["F"]), LF(r"\mathsf{M}_{\ge l}(\mathcal{L})", r"\mathsf{M}_{\ge l}", "Level.upperMeasure", ["F", "l"], ["F"]),
              LF(r"\nu^{\mathcal{L}}", r"\nu", "Level.stackMeasure", ["F"], ["F"], remark=r"Lean writes $\mu^F$; $\nu$ for every measure of Chapter VI (VI.8)")],
     "VI.3": [LF(r"r^{\infty}_{S}", r"r^{\infty}", "Filling.ratToInf", ["S"], ["S"]), LF(r"\mathrm{Cl}(S)", r"\mathrm{Cl}", "Filling.Classes", ["S"], ["S"]),
              LF(r"\mathsf{K}(S)", r"\mathsf{K}", "Filling.latStabilizer", ["S"], ["S"], remark=r"the subgroup was written $K(S)$ (rename L3)"), LF(r"\mathsf{G}(S)", r"\mathsf{G}", "Filling.GRes", ["S"], ["S"]),
              LF(r"N(S)", "N", None, ["S"], ["S"], remark="field of the structure Filling"), LF(r"b(S)", "b", None, ["S"], ["S"], remark="field of the structure Filling"),
              LF(r"g(S)", "g", "Filling.g", ["S"], ["S"]), LF(r"Z_S(\gamma)", r"Z(\gamma)", "Filling.frameProducts", ["S", "γ"], ["S"], remark="Lean: := (S.ratMiddle E).frameGram γ; one declaration (L2)"),
              LF(r"\mathcal{U}_{S,c}", r"\mathcal{U}_{c}", "Filling.classUnip", ["S", "c"], ["S"], remark=r"the proposal wrote $\mathcal{U}_{S,c,c'}$; Lean's Filling.classUnip has two explicit arguments (S, c): corrected here")],
     "VI.4": [LF(r"f(E)", "f", "numInfPlaces", ["E"], ["E"]), LF(r"\mathrm{rd}_E", r"\mathrm{rd}", None, ["E"], ["E"]), LF(r"\operatorname{Fill}(E,\mathfrak{s})", r"\operatorname{Fill}", "Filling", ["E", "𝔰"], ["E", "𝔰"])],
     "VI.5": [LF(r"G(T)", "G", "Shape.Form.G", ["T"], ["T"]), LF(r"\mathcal{H}_{\mathcal{L}}(T)", r"\mathcal{H}_{\mathcal{L}}", None, ["T"], ["T"], macro="Hl"), LF(r"\mathcal{U}(T)", r"\mathcal{U}", None, ["T"], ["T"], macro="UT")],
     "VI.6": [LF(r"S(D)", "S", "Data.filling", ["D"], ["D"]), LF(r"\mathrm{Col}(D)", r"\mathrm{Col}", "Data.Column", ["D"], ["D"]), LF(r"\mathrm{Row}(D)", r"\mathrm{Row}", "Data.rows", ["D"], ["D"]),
              LF(r"k(D)", "k", "Data.k", ["D"], ["D"]), LF(r"\mathsf{G}(D)", r"\mathsf{G}", "Data.G", ["D"], ["D"]),
              LF(r"E(D)", "E", "Data.E", ["D"], ["D"], removed=7, status="withdrawn by decision 4", remark="$E(D)$ is always written in full")],
    }
    out = []
    for c in P["conventions"]:
        ch, fid = NUM[c["id"]]
        lfs = vi_lf.get(c["id"], [])
        notes = [ABBR_VI.get(a, a) for a in c["notes"]]
        out.append(dict(proposal_id=c["id"], id=fid, chapter="VI", notes=notes, level=c["scope"], where=c["scope"], fixes=[c["fixes"]], sentence=c["sentence"],
                        name=None, kind="drops_arguments" if c["arguments_removed"] else "meaning_only", light_forms=lfs, removed_proposal=c["arguments_removed"],
                        exceptions=c.get("exceptions", 0), removed_by_note={ABBR_VI.get(k, k): v for k, v in (c.get("removed_by_note") or {}).items()},
                        exception_rule=c.get("exceptions_rule")))
    return out

# --------------------------------------------------------------------------- VII
def conv_vii():
    P = PRO["VII"]
    out = []
    for c in P["conventions"]:
        ch, fid = NUM[c["id"]]
        lfs = []
        for l in c["light_forms"]:
            sym = l["symbol"]
            lean = sym if sym in LEAN else None
            ex = (l.get("lean_explicit") or None) if lean else None      # the proposal's own list, compared with Lean's later
            dropped = [ex[i - 1] for i in l["dropped_slots"] if 0 < i <= len(ex)] if ex else l["dropped_slots"]
            lfs.append(LF(l["full"], l["light"], lean, ex, dropped, l["uses"], 0, [l["note"]], "licensed", None if lean else sym))
        out.append(dict(proposal_id=c["id"], id=fid, chapter="VII", notes=c["scope"], level=c["level"], where=c["level"], fixes=[c["object"]], sentence=c["sentence"],
                        name=c.get("meaning"), kind="drops_arguments", light_forms=lfs, removed_proposal=c["arguments_removed"], exceptions=c["exceptions"],
                        blocked=c.get("blocked_by_collision", 0), removed_by_note=c.get("by_note"), blockers=c.get("blockers")))
    return out

# --------------------------------------------------------------------------- VIII
def conv_viii():
    P = PRO["VIII"]
    out = []
    for c in P["conventions"]:
        ch, fid = NUM[c["id"]]
        lfs = []
        for l in c.get("licenses", []):
            if "full_tex" not in l:      # V8.137.B: macros that already carry the datum
                lfs.append(LF(r"\mathrm{%s}(\mathfrak{B},w_Q)" % l["macro"], r"\mathrm{%s}" % l["macro"], None, None, None, None, 0, ["ties-at-auxiliary-primes"], "already light (macro hides 2 arguments)", l["macro"], remark="%d uses" % l["uses"]))
                continue
            lean = l.get("lean") if l.get("lean") in LEAN else None
            ex = l.get("explicit") if lean else None
            drop = [ex[l["slot"] - 1]] if (ex and l.get("slot") and l["slot"] <= len(ex)) else None
            lfs.append(LF(l["full_tex"], l["light_tex"], lean, ex, drop, l["removed"], l["exceptions"], sorted((l.get("by_note") or {}).keys()), l.get("status", "licensed"), None if lean else l.get("lean") or l.get("macro")))
            lfs[-1]["by_note"] = dict(l.get("by_note") or {})
        sc = c["scope"]
        out.append(dict(proposal_id=c["id"], id=fid, chapter="VIII", notes=sc.get("notes") or [d["doc"] for d in DOCS if d["chapter"] == "VIII"], level=sc["kind"] + (" " + sc["unit"] if sc.get("unit") else ""),
                        where=sc["kind"] + (" " + sc["unit"] if sc.get("unit") else ""), fixes=c["fixes"] if "fixes" in c else [], sentence=c["sentence"], name=None,
                        kind="drops_arguments" if lfs else "meaning_only", light_forms=lfs, removed_proposal=c.get("removed", 0), exceptions=c.get("exceptions", 0),
                        tier=c.get("tier"), removed_firm=c.get("removed_firm", 0), by_note=c.get("by_note")))
    return out

def all_conventions():
    cs = conv_iv() + conv_v() + conv_vi() + conv_vii() + conv_viii()
    order = {c: i for i, c in enumerate(CHAPTERS)}
    def key(c):
        ids = c["id"].split(".")
        n = re.match(r"(\d+)(.*)", ids[1])
        return (order[c["chapter"]], int(n.group(1)), n.group(2))
    cs.sort(key=key)
    return cs

if __name__ == "__main__":
    cs = all_conventions()
    for c in cs:
        print(c["id"], c["proposal_id"], len(c["light_forms"]), c["removed_proposal"])
