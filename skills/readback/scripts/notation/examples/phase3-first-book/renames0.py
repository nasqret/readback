"""The renames of the five proposals as one list (R0), before the decisions are applied. Hand-written where a proposal
gives its renames as prose (I-IV, VI); read from the data where it has data (V, VII, VIII)."""
import re
from common import *

def R(chapter, notes, old, new, meaning, reason, src, **kw):
    r = dict(chapter=chapter, notes=notes if isinstance(notes, list) else [notes], old=old, new=new, meaning=meaning,
             reason=reason, source=src, uses=kw.pop("uses", None), uses_basis=kw.pop("uses_basis", None),
             edition=kw.pop("edition", "both"), default=kw.pop("default", False))
    r.update(kw)
    return r

def ch_of(note):
    return CH_OF[note]

def iv():
    out = []
    A = ABBR_IV
    out += [
      R("III", ["cm-field", "admissible-data"], r"\varsigma_{O}", r"\varsigma_{\mathfrak{o}}", "the root of unity as an element of the ring of integers (Parameters.zetaInt)",
        "one form for two declarations (K02); the ring of integers is written with fraktur o by the letter package", "I-IV K02", uses=35, uses_basis="proposal: 35 uses in the body of cm-field"),
      R("III", "admissible-data", "M", "U", "the bound of Proposition p:behrend (was M, with L)", "two meanings in one note (K04); to be read in the note (U7)", "I-IV K04", default=True),
      R("III", "admissible-data", "m'", "m_0", "a divisor of the order of the root of unity", "m' reads as the light form of m(D'); a primed light symbol is never written (K06)", "I-IV K06"),
      R("III", "admissible-data", "a", "a_0", "an integer", "global letter a is a(D) (K08)", "I-IV K08"),
      R("III", "cm-field", "a", "x_0", "elements of fields and rings", "global letter a is a(D) (K08); x,y,z are the other elements", "I-IV K08"),
      R("III", ["cm-field", "admissible-data"], "k", "n_0", "a natural number (exponents, orders, degrees, indices)", "global letter k is k(D) (K09)", "I-IV K09"),
      R("III", "cm-field", "f", r"\eta", "an endomorphism of the ring of integers", "global letter f is f(D) (K10)", "I-IV K10"),
      R("III", "admissible-data", r"\pi", r"\varrho_i", "a generator of the prime ideal p_i", "pi is the circle constant; pi_g(D), pi_N(D) are functions of D (K11)", "I-IV K11"),
      R("III", "admissible-data", r"\psi", r"\psi_6", "the class map of (D6) modulo 2^{mu+1}", "two meanings in one note (K12); to be read (U7)", "I-IV K12", default=True),
      R("III", "admissible-data", r"\tau", "s, s', s''", "elements of the finite set T in the proof of Theorem A", "tau is an infinite place (K13); to be read (U7)", "I-IV K13", default=True),
      R("III", "admissible-data", r"\tau_0", r"\gamma_0", "the second group element", "tau_0 is the place named by -1 (K13)", "I-IV K13", default=True),
      R("III", "cm-field", "u, v, v', v^*", r"\tau, \tau', \tau'', \tau^*", "infinite places (Lean variables u, v)", "infinite places are tau in Chapter III and in the notes of I and II (K14)", "I-IV K14", note_extra="u remains a unit"),
      R("II", "one-sided-bound", "w", "Y", "a generic real weight (listed with w_D(tau))", "w is a finite place, w_D(tau) the nominal weight (K16)", "I-IV K16"),
      R("III", "admissible-data", "e", r"\mathrm{e}", "the base of the natural logarithm (upright e)", "e is a sign in cm-field (K17)", "I-IV K17"),
    ]
    return out

def vv():
    out = []
    d = PRO["V"]
    for c in d["clashes"]:
        cid = c["id"]
        for r in c["renames"]:
            new = r["new"]
            if new.startswith(("no renaming", "unchanged", "drop ")):
                continue
            notes = [n.strip() for n in r["note"].split(",")]
            if r["note"].startswith("chapter III"):
                notes = ["cm-field", "admissible-data"]
            out.append(R("V", notes, c["letter"], new, r["meaning"], r["why"], "V " + cid))
    fixed = []
    for r in out:
        src = r["source"]
        n0 = r["notes"][0]
        if src == "V C05" and n0 == "column-chain-divisibility":
            continue                                   # merged into C07 (the same bold family)
        if src == "V C07":
            if n0 == "data-characters-index-sets":
                r["old"] = "k"
            elif r["new"].startswith(r"\mathbf{a}"):
                r["old"] = "a, a', d, g, h, k, y"
                r["new"] = r"\mathbf{a}, \mathbf{a}', \mathbf{d}, \mathbf{g}, \mathbf{h}, \mathbf{k}, \mathbf{y}"
            elif r["new"] == r"\varphi":
                r["old"] = "t"
        if src == "V C04" and n0 == "data-characters-index-sets":
            r["old"], r["new"] = "a, b", "u, v"
        if src == "V C13":
            r["old"], r["new"], r["uses"], r["uses_basis"] = r"\mathfrak{r}(D,p)", r"\mathrm{lg}(D,p)", 51, "V.json clashes C13: 51 uses (Lean Data.ceilLogM)"
        if src == "V C02":
            r["old"], r["new"], r["uses"], r["uses_basis"] = r"\varrho(D)", r"\mathrm{hm}(D)", 66, "V.json clashes C02: 66 uses of the number rho(D) = m/2 - 1"
            r["default"] = True
        if src == "V C08":
            r["old"], r["new"] = r"\psi_{\vartheta}, \psi_{\vartheta,w}", r"\vartheta^{\mathrm{t}}, \vartheta^{\mathrm{t}}_w"
        if src == "V C11":
            r["old"], r["new"] = r"\sigma_C", r"\mathfrak{S}_C"
        fixed.append(r)
    return fixed

def vi():
    s = "VI "
    return [
      R("VI", ["discrete-series-laplace", "real-place-local-theorem"], "N, N_a", r"\mathfrak{w}, \mathfrak{w}_a", "the exponent of a peak (DS Theorem 5) and the exponents of the moduli (RL)", "N is the level prime of the filling data N(S) (L1)", s + "L1"),
      R("VI", "filling-top-floor", "N", "(pool of the tail rule)", "a neighbourhood, local to a proof", "N = N(S) (L1)", s + "L1", pool=True),
      R("VI", ["filling-theorem", "filling-top-floor", "filling-global-to-local", "link-pairing", "filling-setup", "filling-box-partitions", "filling-energy", "filling-poincare-sieve", "real-place-tower", "real-place-local-theorem", "real-place-complex-chart", "discrete-series-laplace"][:12],
        "K(S), K_g(S), K^{col}(S), K^{\\circ}(\\mathcal{L}), K_\\varepsilon", r"\mathsf{K}(S), \mathsf{K}_g(S), \mathsf{K}^{col}(S), \mathsf{K}^{\circ}(\mathcal{L}), \mathsf{K}_\varepsilon", "compact open subgroups", "K is Q(sqrt(-d)) globally; the subgroup letter of the handout is sans-serif K (L3)", s + "L3"),
      R("VI", "real-place-tower", r"\mathsf{K}", "(pool of the tail rule)", "a set with HasMatSize 1 (Setting 4.6, unit 132)", "sans-serif K is the compact open subgroup (L3)", s + "L3", pool=True),
      R("VI", ["real-place-local-theorem", "real-place-tower", "real-place-complex-chart"], "K", "(pool of the tail rule)", "kernels and constants", "K is Q(sqrt(-d)) globally (L3)", s + "L3", pool=True),
      R("VI", ["filling-theorem", "filling-global-to-local"], r"\Theta", r"\mathfrak{k}", "a function of positive type on a finite group", "Theta_{D,vartheta} is the chain of lifts; two Theta_0 in one chapter (L4)", s + "L4"),
      R("VI", ["filling-theorem", "filling-global-to-local"], r"\Theta_0", r"\mathfrak{j}", "an index set (the fit family, the chain of lifts)", "Theta_0 of unit 132 is a numerical constant (L4)", s + "L4"),
      R("VI", ["filling-setup", "filling-box-partitions"], r"\varsigma", "(pool of the tail rule)", "the scalar of an Eichler map", "varsigma is the root of unity of E (L5)", s + "L5", pool=True),
      R("VI", ["discrete-series-laplace", "filling-box-partitions", "filling-energy", "filling-global-to-local", "real-place-complex-chart", "real-place-local-theorem"], r"\mu, \mathsf{m}", r"\nu, \nu_V", "measures (Haar measures, product measure); mathsf m of unit 132", "mu is the exponent of the data (L6)", s + "L6", default=True, same_head=True),
      R("VI", "filling-setup", "b", "a'", "a frame index (Lemma l:scales)", "b = b(S) (L9)", s + "L9"),
      R("VI", ["filling-box-partitions", "filling-setup"], "t, t'", "s, s'", "elements of GRes(S)", "t = 5r(D) is global (L9)", s + "L9"),
      R("VI", "discrete-series-laplace", "S", r"\mathfrak{g}", "the group S of DS Setting 6.5 (two-factor data)", "S is filling data (L10)", s + "L10"),
      R("VI", ["filling-theorem", "filling-top-floor", "filling-global-to-local", "link-pairing", "filling-setup", "filling-box-partitions", "filling-energy", "filling-poincare-sieve", "discrete-series-laplace"],
        "I(\\mathfrak{s}), M(\\mathfrak{s})", "\\operatorname{Ind}(\\mathfrak{s}), \\operatorname{Mid}(\\mathfrak{s})", "the index sets of a shape (Shape.BesselIndex, Shape.MiddleIndex), one declaration written in two forms",
        "a defined set takes a word, a variable keeps a letter (L8)", s + "L8"),
    ]

def vii():
    out = []
    d = PRO["VII"]
    for c in d["clashes"]:
        if c["action"] == "rename":
            out.append(R("VII", c["note"], c["letter"], c["new"], c["moved"], c["why"], "VII " + c["id"], choice=c.get("choice")))
    for h in d["head_renames"]:
        out.append(R("VII", h["note"], h["letter"], h["new"], h["existing_meaning"],
                     "the bare letter is the head of a light form of D (blocked %d use(s) of the light form)" % h["uses_unblocked"], "VII head_renames",
                     edition="light", uses=h["uses_unblocked"], uses_basis="uses of the light form that the letter blocked (VII.json head_renames)"))
    return out

def viii():
    out = []
    d = PRO["VIII"]
    for n in d["new_letters"]:
        out.append(R("VIII", n["scope"]["note"], n["replaces"], n["letter"], n["meaning"], "second meaning in one note: the first-listed meaning keeps the letter (VIII 1.4, mechanical rule)", "VIII 1.4", unit=n["scope"]["unit"]))
    seen = {(o["notes"][0], o["old"], o["new"]) for o in out}
    extra = [
      ("kisin-exponents", "D, D_k", r"\mathsf{D}, \mathsf{D}_k", "coordinates in a Hodge basis (property (D2))", "G1"),
      ("cup-product-walk", "D", r"\mathsf{D}", "an exponent function (proof of Theorem D)", "G1"),
      ("short-selmer-groups", "D_n, D_d", r"\mathsf{D}_n, \mathsf{D}_d", "polynomials X^d-1", "G1"),
      ("ties-at-auxiliary-primes", r"\mathfrak{D}", r"\mathfrak{B}", "a base datum (Setting 2.1; macro \\fD)", "G1"),
      ("fit-twists", "l", r"\ell'", "a second prime", "H1"),
      ("ties-at-auxiliary-primes", "p, p_0", r"\mathsf{p}, \mathsf{p}_0", "a polynomial and its constant coefficient", "H2"),
      ("galois-columns-and-rows", "j, j_v, j_P", r"\mathsf{j}, \mathsf{j}_v, \mathsf{j}_{\mathfrak P}", "homomorphisms to G_ell and embeddings into Qbar_ell", "H3"),
      ("kisin-exponents", r"\chi", r"\mathrm{cyc}", "the cyclotomic character (also cup-product-walk, few-low-weights)", "H4"),
      ("galois-columns-and-rows", r"\tau", r"\vartheta^{*}", "a family of twists / tame characters (also fit-twists)", "H8"),
    ]
    for note, old, new, mean, h in extra:
        out.append(R("VIII", note, old, new, mean, "chapter record " + h, "VIII " + h, unit=UNIT_OF[note], default=(h == "H8")))
    return out

def all_r0():
    return iv() + vv() + vi() + vii() + viii()

if __name__ == "__main__":
    r = all_r0()
    import collections
    print(len(r), collections.Counter(x["chapter"] for x in r))
