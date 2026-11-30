"""Apply the decisions to the renames of the proposals and allocate the glyphs of the chapter alphabets."""
import re, copy, collections
from common import *
from renames0 import all_r0, R
import count_uses as CU

HW_CLASSES = {  # glyph classes fixed handout-wide (or for two chapters): never fresh
    "sf:K": "compact open subgroup (V, VI)", "fr:o": "ring of integers", "cal:C": "CM datum C(P)", "cal:E": "polar functions",
    "pl:\\iota": "l-adic place", "pl:\\kappa": "weight", "pl:\\nu": "character of the ideles", "pl:\\mu": "exponent", "pl:\\zeta": "zeta",
    "pl:\\varsigma": "root of unity", "pl:\\tau": "infinite place", "pl:\\sigma": "automorphism", "pl:w": "finite place", "pl:j": "lift index",
    "pl:\\ell": "prime", "pl:O": "auxiliary pair"
}
STYLE_ORDER = {"V": ["bf", "fr", "cal"], "VII": ["bf", "fr", "cal"], "VIII": ["sf", "fr", "cal"], "VI": ["fr"]}
DISALLOWED = {"V": {"sf"}, "VII": {"sf"}}   # sans-serif is the alphabet of chapter VIII
PRIORITY = ["VI", "V", "VIII", "VII"]
STY_CMD = {"bf": "mathbf", "sf": "mathsf", "fr": "mathfrak", "cal": "mathcal", "bs": "boldsymbol", "bb": "mathbb"}
GREEK_NAMES = "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega".split()

def parts_of(s):
    return [p.strip() for p in re.split(r",\s*(?![^{}]*\})", s) if p.strip()]

def fresh_style(g):
    st = split_glyph(g)[0]
    return st if st in STY_CMD else None

def mk(style, base, dec):
    if style == "pl":
        return base + dec
    return "\\%s{%s}%s" % (STY_CMD[style], base, dec)

def note_classes(note):
    cl = set()
    for c in LETTERS.get(note, {}):
        cl.add(glyph_class(c))
    return cl

def candidates(chapter, g):
    st, base, dec = split_glyph(g)
    if st not in DISALLOWED.get(chapter, set()):
        yield g
    if base.startswith("\\"):   # Greek: bold symbol only
        yield mk("bs", base, dec)
        return
    for s2 in STYLE_ORDER.get(chapter, []):
        if s2 == "cal" and not base.isupper():
            continue
        yield mk(s2, base, dec)

FORBID = {}

def why_not(gc, chapter, notes, taken, note_new, oldkey=None):
    if gc in HW_CLASSES:
        return "handout-wide glyph"
    if gc in taken and taken[gc] != chapter:
        return "alphabet of chapter %s" % taken[gc]
    for n in notes:
        if gc in note_classes(n):
            return "already a letter of %s" % n
        if gc in FORBID.get(n, set()):
            return "the head of a light form licensed in %s" % n
        if gc in note_new.get(n, {}) and note_new[n][gc] != oldkey:
            return "already assigned in %s" % n
    return None

def allocate(rs):
    taken = {}
    note_new = collections.defaultdict(dict)
    log = []
    order = {c: i for i, c in enumerate(PRIORITY)}
    hw = [r for r in rs if r.get("hw") or r.get("pkg")]
    rest = [r for r in rs if not (r.get("hw") or r.get("pkg"))]
    for r in hw:
        r["new_proposed"] = r["new"]
        for p in parts_of(r["new"]):
            for n in r["notes"]:
                note_new[n][glyph_class(p)] = "hw"
    out = list(hw)
    for r in sorted(rest, key=lambda r: order.get(r["chapter"], 99)):
        final = []
        r["new_proposed"] = r["new"]
        newp = parts_of(r["new"]); oldp = parts_of(r["old"])
        for ip, p in enumerate(newp):
            oldkey = glyph_class(oldp[ip]) if len(oldp) == len(newp) else r["old"]
            st = fresh_style(p)
            if st is None:
                final.append(p)
                continue
            ok = None
            for cand in candidates(r["chapter"], p):
                gc = glyph_class(cand)
                if why_not(gc, r["chapter"], r["notes"], taken, note_new, oldkey) is None:
                    ok = cand
                    break
            if ok is None:
                log.append(("no free glyph: second meaning declared locally instead of renamed", r["chapter"], r["notes"], p, r["source"]))
                r["status"] = "scope"
                ok = None
                final.append(None)
                continue
            if ok != p:
                log.append(("moved", r["chapter"], r["notes"], p, ok, why_not(glyph_class(p), r["chapter"], r["notes"], taken, note_new, oldkey) or ("sans-serif is the alphabet of VIII" if split_glyph(p)[0] == "sf" and r["chapter"] in DISALLOWED else "?")))
            taken.setdefault(glyph_class(ok), r["chapter"])
            for n in r["notes"]:
                note_new[n][glyph_class(ok)] = oldkey
            final.append(ok)
        if None in final:
            r["new"] = "(declared locally, no free glyph)"
        else:
            r["new"] = ", ".join(final)
        out.append(r)
    return out, taken, log

def package_renames():
    P = []
    def add(*a, **k):
        k.setdefault("pkg", True); k.setdefault("hw", True)
        P.append(R(*a, **k))
    # 1. iota: the homomorphism C -> C_ell
    add("V", ["seesaw-identity", "pair-of-lifts", "gauss-sum-operator"], r"\jmath", r"\iota", r"a ring homomorphism $\mathbb{C}\to\mathbb{C}_\ell$", "decision 4: $\\iota$ is the homomorphism $\\mathbb{C}\\to\\mathbb{C}_\\ell$ (V had $\\jmath$)", "decision 4")
    add("V", ["column-chain-divisibility", "cm-theta-jets"], "j", r"\iota", r"a ring homomorphism $\mathbb{C}\to\mathbb{C}_p$, the $p$-adic place", "decision 4: $j$ is the lift index, $\\iota$ the homomorphism (V.5 fixed $\\jmath$)", "decision 4")
    add("VII", ["crude-rows", "exchange-theorem"], "j", r"\iota", r"the $\ell$-adic place $\mathbb{C}\to\mathbb{C}_\ell$ (VII proposed $\hat\iota$)", "decision 4: $\\iota$ itself; $\\hat\\iota$ is not introduced", "decision 4")
    add("0", ["overview"], "j", r"\iota", r"a ring homomorphism $\mathbb{C}\to\mathbb{C}_\ell$ (Setting 2, Theorem A, Theorem C)", "decision 4", "decision 4")
    # 2. the lift index is j
    add("0", ["overview"], "i", "j", "the lift index", "decision 4: $j$ as in Lean", "decision 4")
    add("II", ["one-sided-bound"], "i", "j", "the lift or row index (Part II, Sections 8-12)", "decision 4 (I--IV K15: $i$ stays the exponent in Sections 1--7)", "decision 4")
    add("VII", ["exchange-top", "exchange-theorem", "crude-rows"], "i", "j", "the lift index (unit 147)", "decision 4 (MEMORY.md: unit 147 writes $i$)", "decision 4")
    # 3. fraktur o for rings of integers
    add("0", ["overview"], r"O_j", r"\mathfrak{o}_\iota", r"the ring of the complex numbers $z$ with $|\iota(z)|_\ell\le1$", "decision 4: $\\mathfrak{o}$ for rings of integers", "decision 4")
    add("III", ["cm-field"], r"\mathcal{O}, \mathcal{O}_F, \mathcal{O}_K", r"\mathfrak{o}, \mathfrak{o}_F, \mathfrak{o}_K", "rings of integers", "decision 4", "decision 4")
    add("V", ["seesaw-identity", "pair-of-lifts", "gauss-sum-operator", "data-characters-index-sets", "cm-theta-jets", "column-chain-divisibility", "index-divisibility"],
        r"\mathcal{O}_E, \hat{\mathcal{O}}, \mathcal{O}_w", r"\mathfrak{o}_E, \hat{\mathfrak{o}}, \mathfrak{o}_w", "rings of integers and integral adeles", "decision 4", "decision 4")
    add("VII", ["chain-volume", "explicit-matching", "comparison-forms", "lift-volume-height", "exchange-top", "exchange-theorem", "crude-rows", "good-forms", "label-uniqueness"],
        r"\mathcal{O}, \mathcal{O}_E, O_E, O_v, \mathsf{O}", r"\mathfrak{o}, \mathfrak{o}_E, \mathfrak{o}_v", "rings of integers (VII.U4 proposed the same)", "decision 4", "decision 4")
    add("VIII", ["galois-columns-and-rows", "short-selmer-groups", "fit-twists", "kisin-exponents", "cup-product-walk", "few-low-weights"],
        r"\mathcal{O}, \mathcal{O}_C", r"\mathfrak{o}, \mathfrak{o}_C", "the coefficient ring (ring of integers of a finite extension of $\\mathbb{Q}_\\ell$ resp. $\\mathbb{Q}_p$), the integers of $\\mathbb{C}_p$", "decision 4", "decision 4")
    # 4. O is the auxiliary pair
    add("VII", ["exchange-top"], r"\mathfrak{a}", "O", "an auxiliary pair", "decision 4: $O$ for the auxiliary pair (VII U10)", "decision 4")
    # 5. script C(P)
    add("V", ["cm-theta-jets"], r"\mathcal{E}(P)", r"\mathcal{C}(P)", "the CM datum of $P$ (Lean Parameters.cmCurve)", "decision 4: $\\mathcal{E}$ is polar functions", "decision 4", uses=32, uses_basis="uses of $\\mathcal{E}(P)$ in cm-theta-jets (V.json unresolved U3)", hw=True)
    # 6. kappa, nu, mu
    add("VII", ["crude-rows", "explicit-matching", "auxiliary-pair-theta-descent"], r"\mu", r"\nu", "a character of the ideles (a Hecke character)", "decision 4: $\\mu$ only the exponent", "decision 4")
    add("VII", ["exchange-top", "exchange-theorem", "auxiliary-pair-theta-descent"], r"\mu", r"\kappa", "a weight of forms", "decision 4", "decision 4")
    # 7. roots of unity
    add("VII", ["label-uniqueness"], r"\zeta", r"\zeta_N", "a root of unity", "decision 4: $\\zeta_N$ always with its subscript", "decision 4")
    add("VIII", ["galois-columns-and-rows", "short-selmer-groups"], r"\zeta", r"\zeta_N", "roots of unity", "decision 4", "decision 4")
    add("V", ["cm-theta-jets"], r"\zeta", r"\zeta_N", "a root of unity", "decision 4 (V C10 had dropped it from the pool)", "decision 4")
    return P

def apply_decisions(R0):
    rs = []
    withheld = []
    for r in R0:
        r = copy.deepcopy(r)
        src = r["source"]
        if src == "VII head_renames":
            r["withheld"] = True
            withheld.append(r)
            continue
        # V C12 : j / jmath
        if src == "V C12":
            if r["old"] == r"\jmath" and r["new"].startswith(r"\jmath"):
                continue                       # replaced by the package rename to iota
            if "chapter III" in " ".join(r["notes"]) or r["new"].startswith(r"\mathbf{j}"):
                r["notes"] = ["cm-field", "exchange-top", "auxiliary-pair-theta-descent"]
                r["new"] = r"\mathbf{j}"
                r["old"] = r"\jmath"
                r["meaning"] = "the purely imaginary element of the Weil data"
                r["reason"] = "one object, one letter: unit 141 already writes bold j (V C12); Chapter III and two notes of VII switch from jmath"
                r["default"] = True
        if src == "VII VII.c045":
            r["new"] = r"\kappa"; r["meaning"] = "integer weights at the infinite places"; r["reason"] = "decision 4: weights are kappa, mu is only the exponent"; r["pkg"] = True
        if src in ("V C09", "VI L3"):
            r["hw"] = True
        if src == "V C03":
            r["reason"] += "; with E(D) always written in full, bare E is a CM field and the local series needs another letter"
        rs.append(r)
    rs += package_renames()
    return rs, withheld

def uses_for(r):
    if r.get("uses") is not None:
        return r["uses"], r["uses_basis"]
    tot = 0
    per = {}
    for n in r["notes"]:
        if n == "overview":
            continue
        try:
            c = CU.count_old(n, r["old"])
        except Exception:
            c = 0
        per[n] = c
        tot += c
    return tot, "occurrences of the old letter in the note's TeX (math mode; both meanings are counted, the TeX does not separate them): an upper bound for the uses to inspect"

def final(forbid=None):
    FORBID.clear()
    if forbid:
        FORBID.update(forbid)
    R0 = all_r0()
    rs, withheld = apply_decisions(R0)
    rs, taken, log = allocate(rs)
    for i, r in enumerate(rs):
        r["uses"], r["uses_basis"] = uses_for(r) if r["chapter"] != "0" else (None, "the overview is not counted by any proposal")
        r["id"] = "R%03d" % (i + 1)
    return rs, withheld, taken, log

if __name__ == "__main__":
    rs, withheld, taken, log = final()
    print(len(rs), len(withheld), len(log))
    for l in log: print(l)
    c = collections.defaultdict(set)
    for g, ch in taken.items(): c[ch].add(g)
    for ch in c: print(ch, len(c[ch]))
