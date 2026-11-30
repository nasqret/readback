#!/usr/bin/env python3
"""Write the report of phase 1 and the draft notation index from the graph and the checker's findings.

    rb.py notation report [--out DIR]

Reads dag.json, uses.json, violations.json (run `rb.py notation extract` and `check` first); writes report.md,
proposal.json (the phase-2 proposal as data) and index/<chapter>.html with index/index.html. Every number in
these files is computed here from the three JSON files. Standard library only.
"""
from __future__ import annotations

import html
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from . import config as _config  # noqa: E402
from .check_dag import head_words, same_meaning  # noqa: E402
from .texscan import canon, letter_like  # noqa: E402

OUT: Path = Path(".")          # set by main(): where dag.json, uses.json and violations.json are, and where the report goes
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI"]


def lighten(tex: str, drop: set) -> str:
    from .extract import lighten as L
    return L(tex, drop)


def load():
    dag = json.loads((OUT / "dag.json").read_text(encoding="utf-8"))
    uses = json.loads((OUT / "uses.json").read_text(encoding="utf-8"))
    vio = json.loads((OUT / "violations.json").read_text(encoding="utf-8"))
    return dag, uses["rows"], vio


def fmt(n) -> str:
    return f"{n:,}".replace(",", " ") if isinstance(n, int) else str(n)


def math_html(t: str) -> str:
    """A meaning with $…$ math, for HTML: the text escaped, the math in \\( \\) for KaTeX."""
    out, parts = [], re.split(r"(\$[^$]*\$)", t or "")
    for p in parts:
        if p.startswith("$") and p.endswith("$") and len(p) > 1:
            out.append("\\(" + html.escape(katex_safe(p[1:-1])) + "\\)")
        else:
            out.append(html.escape(p))
    return "".join(out)


def katex_safe(t: str) -> str:
    t = re.sub(r"\\sym(it|up)\{([^{}]*)\}", r"\2", t or "")
    t = re.sub(r"\\sym(rm|sf|bf|cal|frak|bb|scr)\{", lambda m: "\\math" + m.group(1) + "{", t)
    t = t.replace("\\mathsfit{", "\\mathsf{")
    return t


class Report:
    def __init__(self):
        self.dag, self.rows, self.vio = load()
        self.N = self.dag["nodes"]
        self.docs = self.dag["docs"]
        self.doc_of = {d["doc"]: d for d in self.docs}
        self.pos_doc = {d["pos"]: d for d in self.docs}
        self.chapters = self.dag["chapters"]
        self.ch_docs = {c["id"]: c["docs"] for c in self.chapters}

    # ---------------------------------------------------------------------------------------------- basics
    def name(self, nid):
        n = self.N.get(nid, {})
        if n.get("lean"):
            return n["lean"]["name"]
        if n.get("forms"):
            return n["forms"][0].get("display") or n["forms"][0].get("tex")
        return n.get("symbol_tex") or n.get("symbol") or nid

    def chapter_of_node(self, n):
        if n["type"] == "letter":
            sc = n["scope"]
            if sc["kind"] == "note":
                return sc.get("chapter")
            if sc["kind"] == "chapter":
                return sc["chapter"]
            if sc["kind"] == "unit":
                return (sc.get("chapters") or [None])[0] if sc.get("chapters") else None
            return "global"
        if n["type"] == "convention":
            sc = n["scope"]
            return sc.get("chapter") or (sc.get("chapters") or [None])[0] if sc["kind"] != "global" else "global"
        s = n.get("sites") or []
        if s:
            return s[0].get("chapter")
        return None

    def form_for(self, n, chapter=None):
        """The form a symbol has in a chapter (the one of its most used note there), else its first form."""
        forms = n.get("forms") or []
        if not forms:
            return None
        if chapter:
            docs = set(self.ch_docs.get(chapter, []))
            byuse = Counter(self.pos_doc[r[0]]["doc"] for r in self.rows.get(n["id"], []))
            cands = [f for f in forms if f["doc"] in docs]
            if cands:
                return max(cands, key=lambda f: byuse.get(f["doc"], 0))
        return forms[0]

    def full_tex(self, n, f):
        """The full form, every explicit Lean argument in its slot: the form with the slots filled by their letters."""
        if f is None:
            return n.get("symbol_tex") or ""
        tex = f.get("display") or f.get("tex") or ""
        st = f.get("slot_tex") or []
        nargs = len(f.get("slots") or []) if f.get("slots") is not None else f.get("nargs", 0)
        for k in range(1, (nargs or 0) + 1):
            v = st[k - 1] if k - 1 < len(st) and st[k - 1] else (str(f["slots"][k - 1]) if f.get("slots") else "\\cdot")
            tex = tex.replace("#%d" % k, v)
        return tex

    def meaning(self, n, chapter=None, display=False):
        ms = n.get("meanings") or []
        if chapter:
            docs = set(self.ch_docs.get(chapter, []))
            m2 = [m for m in ms if m.get("doc") in docs]
            ms = m2 or ms
        for m in ms:
            if m.get("text"):
                return (m.get("display") or m["text"]) if display else m["text"]
        s = n.get("sites") or []
        if s and s[0].get("statement"):
            return f"(set in {s[0]['statement']})"
        return ""

    # ---------------------------------------------------------------------------------------------- counts
    def counts(self):
        rows = []
        tot = Counter()
        for c in self.chapters:
            ch = c["id"]
            k = Counter()
            for n in self.N.values():
                cc = self.chapter_of_node(n)
                if cc != ch:
                    continue
                if n["type"] == "definition":
                    k["definitions"] += 1
                    if n.get("origin") == "lean":
                        k["lean"] += 1
                elif n["type"] == "letter":
                    k["letters"] += 1
                else:
                    k["conventions"] += 1
            for e in self.dag["edges"]:
                n = self.N.get(e["from"])
                if n and self.chapter_of_node(n) == ch:
                    k["edge " + e["type"]] += 1
            docs = set(c["docs"])
            for nid, rs in self.rows.items():
                for r in rs:
                    if self.pos_doc[r[0]]["doc"] in docs:
                        k["macro uses" if r[8] else "hand uses"] += 1
            k["notes"] = len(c["docs"])
            k["pages"] = sum(self.doc_of[d].get("pages") or 0 for d in c["docs"])
            rows.append((ch, c["title"], k))
            tot.update(k)
        g = Counter()
        for n in self.N.values():
            if self.chapter_of_node(n) in ("global", None, "0"):
                g[n["type"]] += 1
        return rows, tot, g

    # ---------------------------------------------------------------------------------------------- phase 2
    def proposal(self):
        """Per chapter: the objects that conventions could fix, the arguments that removes, and the exceptions."""
        conv = [n for n in self.N.values() if n["type"] == "convention"]
        fixed_in_doc = defaultdict(set)
        for c in conv:
            d = c["scope"].get("doc")
            if d:
                for f in c.get("fixes", []):
                    fixed_in_doc[d].add(f["canon"])
        letter_meaning = defaultdict(list)                     # (chapter, canon) -> meanings
        for n in self.N.values():
            if n["type"] == "letter" and n["scope"]["kind"] == "note":
                for m in n["meanings"]:
                    if m.get("text") and not m.get("secondary"):
                        letter_meaning[(n["scope"].get("chapter"), n["canon"])].append((n["scope"]["doc"], m["text"]))
        out = {}
        all_written = Counter()
        for c in self.chapters:
            ch = c["id"]
            docs = set(c["docs"])
            argc = Counter()
            arg_docs = defaultdict(set)
            slot_vals = defaultdict(Counter)                   # (node, slot) -> values
            slot_of_val = defaultdict(set)
            nodes_of_val = defaultdict(set)
            doc_uses = defaultdict(Counter)
            written = 0
            for nid, rs in self.rows.items():
                n = self.N.get(nid)
                if not n or n.get("wrapper"):
                    continue
                for r in rs:
                    doc = self.pos_doc[r[0]]["doc"]
                    if doc not in docs or r[2] not in ("B", "F"):
                        continue
                    z = self.doc_of[doc].get("zero_ary") or {}
                    for k, a in enumerate(r[7]):
                        v = canon(a, z)
                        written += 1
                        slot_vals[(nid, k)][v] += 1
                        if letter_like(v):
                            argc[v] += 1
                            arg_docs[v].add(doc)
                            doc_uses[v][doc] += 1
                            slot_of_val[v].add((nid, k))
                            nodes_of_val[v].add(nid)
            all_written[ch] = written
            cands = []
            for v, k in argc.most_common(40):
                if len(arg_docs[v]) < 1 or k < 20:
                    continue
                same = sum(slot_vals[s][v] for s in slot_of_val[v])
                other = sum(sum(slot_vals[s].values()) - slot_vals[s][v] for s in slot_of_val[v])
                fixed_notes = sorted(d for d in arg_docs[v] if v in fixed_in_doc.get(d, set()))
                ms = letter_meaning.get((ch, v), [])
                main_doc = max(sorted(arg_docs[v]), key=lambda d0: doc_uses[v][d0])
                own = [t for d0, t in ms if d0 == main_doc]
                top = head_words(own[0]) if own else (Counter(head_words(t) for _, t in ms).most_common(1)[0][0] if ms else ())
                mtext = own[0] if own else next((t for _, t in ms if head_words(t) == top), ms[0][1] if ms else "")
                heads = {head_words(t) for _, t in ms}
                distinct = len({h for h in heads if h and not same_meaning(h, top)})
                share = same / (same + other) if same + other else 0
                nch = len(c["docs"])
                level = ("chapter" if share >= 0.9 and len(arg_docs[v]) >= min(2, nch) and distinct <= 2
                         else "note" if share >= 0.75 else "section or proof")
                cands.append({"object": v, "meaning": mtext[:120], "arguments_removed": same, "exceptions": other,
                              "share": round(share, 3), "definitions": len(nodes_of_val[v]), "notes": len(arg_docs[v]),
                              "notes_fixing_it_now": len(fixed_notes), "other_meanings_in_chapter": distinct,
                              "level": level, "main_note": main_doc})
            cands.sort(key=lambda x: -x["arguments_removed"])
            top8 = cands[:10]
            chosen = [x for x in top8 if x["level"] == "chapter"]
            out[ch] = {"title": c["title"], "arguments_written": written, "candidates": top8,
                       "chapter_conventions": [x["object"] for x in chosen],
                       "arguments_removed_by_chapter_conventions": sum(x["arguments_removed"] for x in chosen),
                       "arguments_removed_by_all_candidates": sum(x["arguments_removed"] for x in top8)}
        return out

    def light_forms(self, prop, k=10):
        """The ten most used symbols of the handout: full form, light form under the proposed conventions of the
        chapter where they are used most, and what the light form would collide with."""
        letters_by_ch = defaultdict(lambda: defaultdict(list))
        for n in self.N.values():
            if n["type"] == "letter" and n["scope"]["kind"] == "note":
                for m in n["meanings"]:
                    if m.get("text") and not m.get("secondary"):
                        letters_by_ch[n["scope"].get("chapter")][n["canon"]].append((n["scope"]["doc"], m["text"]))
        ranked = []
        for nid, rs in self.rows.items():
            n = self.N.get(nid)
            if not n or n["type"] != "definition" or n.get("wrapper") or n.get("origin") not in ("lean", "tex") or n.get("derived_of"):
                continue
            if not any(((f.get("slots") is not None and len(f["slots"])) or f.get("nargs")) for f in n.get("forms", [])):
                continue                                  # a symbol without arguments has no light form
            ranked.append((len(rs), nid))
        ranked.sort(reverse=True)
        out = []
        for cnt, nid in ranked[:k]:
            n = self.N[nid]
            byc = Counter(self.pos_doc[r[0]]["chapter"] for r in self.rows[nid])
            ch = byc.most_common(1)[0][0]
            f = self.form_for(n, ch)
            fixed = set()
            for x in prop.get(ch, {}).get("candidates", []):
                if x["level"] in ("chapter", "note"):
                    fixed.add(x["object"])
            st = f.get("slot_tex") or []
            drop = {i + 1 for i, v in enumerate(st) if v and v in fixed}
            full = self.full_tex(n, f)
            lt = lighten(f.get("display") or f.get("tex") or "", drop)
            for i, v in enumerate(st, 1):
                if i not in drop:
                    lt = lt.replace("#%d" % i, v or "\\cdot")
            head = canon(re.sub(r"#\d", "", lighten(f.get("display") or "", set(range(1, 10)))))
            coll = []
            for doc, t in letters_by_ch[ch].get(canon(lt), []):
                if not same_meaning(head_words(t), head_words(self.meaning(n, ch))):
                    coll.append({"doc": doc, "meaning": t[:80]})
            out.append({"node": nid, "name": self.name(nid), "uses": cnt, "by_chapter": dict(byc), "chapter": ch,
                        "full": full, "light": lt, "drops": sorted(st[i - 1] for i in drop), "meaning": self.meaning(n, ch)[:100],
                        "collides_with_letters": coll[:8], "collisions": len(coll),
                        "lean_explicit": [b["name"] for b in (n.get("lean") or {}).get("explicit", [])]})
        return out

    # ---------------------------------------------------------------------------------------------- the twenty
    def top_twenty(self):
        v = self.vio
        cand = []
        for it in v["I4_one_meaning"]["items"]:
            if it["kind"] == "a global letter of the letter table with another meaning":
                cand.append((3, it["count"], "I4", f"the global letter ${it['letter']}$ ({it['global_meaning'][:50]}) has another "
                             f"meaning in {it['count']} entries of {len({x['doc'] for x in it['notes']})} notes",
                             ", ".join(sorted({x['doc'] for x in it['notes']}))[:160], "global letter redefined"))
        comps = v["I1_acyclic"]["text and TeX uses"]["items"]
        for c in comps[:3]:
            cyc = " → ".join([e["from_name"][:28] for e in c["cycle"]] + ([c["cycle"][-1]["to_name"][:28]] if c["cycle"] else []))
            br = c["breakable"][0] if c["breakable"] else None
            cand.append((3, c["size"] * 4, "I1", f"a cycle of {c['size']} symbols in the definitions' text ({c['forward_edges_inside']} "
                         f"of {c['edges_inside']} edges are forward mentions)", cyc[:180] + (f"; break: {br['from'][:30]} → {br['to'][:30]} in {', '.join(br['docs'] or [])}" if br else ""),
                         "circular definitions in the text"))
        for it in v["I3_omitted_arguments"]["items"]:
            if it["kind"] == "notation omits a Lean argument" and it.get("uses_unlicensed"):
                cand.append((3, it["uses_unlicensed"], "I3", f"\\{it['macro']} ({it['name']}) omits Lean's argument(s) "
                             f"{', '.join(it['omits'])} in {it['uses_unlicensed']} uses, fixed by no convention in scope",
                             f"{it['doc']}, lines {', '.join(map(str, it['first_lines'][:4]))}", "omitted argument not licensed"))
        agg = Counter()
        where = {}
        for it in v["I2_defined_before_use"]["items"]:
            if it["kind"] in ("forward within the note, no reference", "set only in a later note, no pointer", "never set, not listed"):
                agg[(it["kind"], it["node"], it["doc"])] += it["uses"]
                where[(it["kind"], it["node"], it["doc"])] = it
        for (kind, nid, doc), k in agg.most_common(12):
            it = where[(kind, nid, doc)]
            sa = it.get("set_at") or {}
            cand.append((2, k, "I2", f"{it['name'][:50]}: {kind} ({k} uses)",
                         f"{doc} from line {it['first_line']}" + (f"; set at {sa.get('doc')} {sa.get('statement') or ''} p. {sa.get('page')}" if sa else ""),
                         kind))
        for it in v["I5_slots"]["items"]:
            if it["kind"] == "fewer":
                cand.append((2, it.get("uses") or 1, "I5", f"\\{it['macro']} ({it['name']}) has slots {it['slots']}, Lean's explicit "
                             f"arguments are {it['lean_explicit']}", f"{it['doc']}", "slots fewer than Lean's arguments"))
        for it in v["I4_one_meaning"]["items"]:
            if it["kind"] == "one Lean declaration in several forms" and len(it["notes"]) >= 2:
                cand.append((1, len(it["forms"]) * len(it["notes"]), "I4", f"{it['name']} is written in {len(it['forms'])} forms "
                             f"({'; '.join(it['forms'][:3])})", ", ".join(it["notes"][:6]), "one object, several symbols"))
        for it in v["I4_one_meaning"]["items"]:
            if it["kind"] == "one symbol for several Lean declarations":
                cand.append((3, 50, "I4", f"one form, ${it['form']}$, for {' and '.join(it['declarations'])} "
                             "(told apart only by their arguments: dropping them would merge the two)", ", ".join(it["notes"]), "one symbol, several objects"))
        cand.sort(key=lambda x: (-x[0], -x[1]))
        out, per = [], Counter()
        for c in cand:
            if per[c[5]] >= 4:
                continue
            per[c[5]] += 1
            out.append(c)
            if len(out) == 20:
                break
        return out

    # ---------------------------------------------------------------------------------------------- report.md
    def write_report(self, prop, lights, top):
        dag, v = self.dag, self.vio
        rows, tot, glob = self.counts()
        L = []
        A = L.append
        A("# The notation graph of the book: phase 1 (extraction, checker, report)")
        A("")
        A(f"Generated {v['generated']} by `rb.py notation report` from `dag.json` (extracted {dag['generated']}) and "
          f"`violations.json`. Every number below is computed by these scripts; no note was changed. The formal proof is a "
          f"claim: this report is about the notation of a reading of {dag['artifact']['repository']}, edition "
          f"{dag['artifact']['edition']}, commit {dag['artifact']['commit']}.")
        A("")
        A("Rebuild: `rb.py notation extract && rb.py notation check && rb.py notation report`. "
          + (f"Lean's authority: `{Path(dag['sources']['signatures']['path']).name}` (Lean {dag['sources']['signatures']['lean_version']}, "
             f"{fmt(dag['sources']['signatures']['project_constants'])} project constants, SHA-256 {dag['sources']['signatures']['sha256'][:16]}…)"
             + (f" and `{Path(dag['sources']['dependencies']['path']).name}` ({fmt(dag['sources']['dependencies']['constants'])} constants). "
                if dag['sources'].get('dependencies') else ". ")
             if dag['sources'].get('signatures') else
             "**No Lean export was given: there are no Lean full forms.** Definitions are known only from the notes' specs; "
             "the explicit arguments of a Lean declaration, invariant I5 (slots against Lean) and the Lean dependencies of I1 are "
             "not available. Give `--export DIR` (or readback.json notation.export) to extract. ")
          + f"The shared table `notes/notation.json` is "
          f"{'present' if dag['sources']['shared_notation_table']['present'] else 'absent from the workspace'}; the notations "
          "were read from the specs and the notes' own macro files instead.")
        A("")
        A("## 1. The graph")
        A("")
        c = dag["counts"]
        A(f"{c['docs']} texts in reading order (the overview, then {c['notes']} notes in {len(dag['chapters'])} chapters). Nodes: "
          f"{fmt(c['nodes'].get('definition', 0))} definitions ({', '.join(f'{fmt(v2)} {k}' for k, v2 in sorted(c['definition_origins'].items(), key=lambda kv: -kv[1]))}), "
          f"{fmt(c['nodes'].get('letter', 0))} letters (one node per letter and scope), {fmt(c['nodes'].get('convention', 0))} conventions. "
          f"Edges: {', '.join(f'{fmt(v2)} {k}' for k, v2 in sorted(c['edges'].items()))}. Uses of defined symbols recorded with their "
          f"arguments: {fmt(c['uses'])} (of which {fmt(c['hand_written_uses'])} written by hand, not through a macro).")
        A("")
        A("Per chapter (a definition counts in the chapter of the first place, in reading order, where it is set; a letter in the "
          "chapter of its note; an edge in the chapter of its source):")
        A("")
        A("| ch. | notes | pages | definitions (Lean) | letters | conventions | uses edges | in-scope | abbreviates | uses of symbols (macro / by hand) |")
        A("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for ch, title, k in rows:
            A(f"| {ch} | {k['notes']} | {fmt(k['pages'])} | {fmt(k['definitions'])} ({fmt(k['lean'])}) | {fmt(k['letters'])} | {k['conventions']} | "
              f"{fmt(k['edge uses'])} | {fmt(k['edge in-scope'])} | {k['edge abbreviates']} | {fmt(k['macro uses'])} / {fmt(k['hand uses'])} |")
        A(f"| all | {tot['notes']} | {fmt(tot['pages'])} | {fmt(tot['definitions'])} ({fmt(tot['lean'])}) | {fmt(tot['letters'])} | {tot['conventions']} | "
          f"{fmt(tot['edge uses'])} | {fmt(tot['edge in-scope'])} | {tot['edge abbreviates']} | {fmt(tot['macro uses'])} / {fmt(tot['hand uses'])} |")
        A("")
        nosite = Counter(n.get("origin") for n in self.N.values() if n["type"] == "definition" and not n.get("sites"))
        A(f"Not in the table: the overview and the letter table contribute {glob.get('letter', 0)} letters and {glob.get('convention', 0)} "
          f"conventions of global or overview scope; {sum(nosite.values())} definitions have no site at all "
          f"({', '.join(f'{v2} {k}' for k, v2 in nosite.most_common())}: symbols listed only in a notation list, light forms, and "
          "macros never set in the text).")
        A("")
        A("## 2. Violations by kind")
        A("")
        I1 = v["I1_acyclic"]
        A("**I1 — acyclic.** " + "; ".join(f"{k}: {x['edges']} edges, {x['components_with_cycles']} strongly connected components with a cycle, "
                                             f"{x['nodes_on_cycles']} nodes on them" for k, x in I1.items()) + ".")
        tt = I1["text and TeX uses"]
        A(f"Of the {tt['edges']} text and TeX edges, {tt['forward_edges']} are forward mentions (the definition of a symbol mentions one "
          "whose own definition comes later in reading order). Lean's dependency graph among the same declarations has no cycle, so "
          "every cycle of the text contains an edge that Lean does not have; the checker names one such edge per cycle (`breakable`).")
        A("")
        I2 = v["I2_defined_before_use"]["counts"]
        A("**I2 — defined before use** (each use of a defined symbol in the body of a note, through its macro or written by hand, "
          "against every place where the symbol is set: a definition, a recall, a Setting, a defining occurrence):")
        A("")
        A("| kind | uses |")
        A("|---|---:|")
        for k2 in ["uses checked", "set before", "forward, with a reference to where it is set",
                   "forward, the section's opening points to where it is set", "forward, the statement refers ahead but not to it",
                   "forward, in the front matter", "forward within the note, no reference", "set only in a later note, with a pointer",
                   "set only in a later note, no pointer", "never set; explained in the notation list", "never set, not listed"]:
            if k2 in I2:
                A(f"| {k2} | {fmt(I2[k2])} |")
        A("")
        I3 = v["I3_omitted_arguments"]["counts"]
        A("**I3 — every omitted argument fixed by a convention in scope:** " + "; ".join(f"{k}: {fmt(x)}" for k, x in I3.items()) + ".")
        A("")
        I4 = v["I4_one_meaning"]["counts"]
        A("**I4 — one meaning per letter per scope:** " + "; ".join(f"{k}: {fmt(x)}" for k, x in I4.items()) + ".")
        A("")
        I5 = v["I5_slots"]["counts"]
        A("**I5 — slots agree with Lean's explicit arguments** (Lean's arguments before the colon of its printed signature; "
          "`more-curried` shows arguments of the function value, `more-phantom` a slot Lean has no binder for; `spec` are the "
          "notations of the specs, compared by name, `note-macro` the notes' own macros attached to a Lean name, compared by "
          "count; `no notation` are spec declarations with explicit arguments that are stated in words):  "
          + "; ".join(f"{k}: {fmt(x)}" for k, x in I5.items()) + ".")
        A("")
        A("## 3. The twenty most important")
        A("")
        A("Ranked by kind (an object written two ways, a cycle, an unlicensed omission, a redefined global letter first) and by "
          "the number of uses or notes affected; at most four of one kind.")
        A("")
        A("| # | inv. | what | where |")
        A("|---:|---|---|---|")
        for i, t in enumerate(top, 1):
            A(f"| {i} | {t[2]} | {t[3].replace('|', '/')} | {t[4].replace('|', '/')} |")
        A("")
        self.findings(A, prop, lights)
        A("## 5. Proposal for phase 2: conventions per chapter")
        A("")
        A("Method (computed, not chosen by hand): over all uses of defined symbols in a chapter, count the arguments that are a "
          "single letter; for each such letter, count the uses where it fills a slot (the arguments a convention fixing it "
          "would remove), the uses of the same slots with another value (exceptions, which keep the full form or need a second "
          "convention), and the notes whose Settings already fix it. A letter is proposed for a chapter convention when it fills "
          "at least 90% of its slots and occurs in at least two notes of the chapter (or in its only note); for note conventions "
          "when it fills at least 75% (or when it has more than two other meanings in the chapter); otherwise only for the "
          "sections or proofs where it is constant. `other meanings` counts "
          "the other meanings the letter has in the chapter's notation lists: each must be renamed or scoped before the "
          "convention can hold.")
        A("")
        for ch in [c0["id"] for c0 in dag["chapters"]]:
            p = prop.get(ch)
            if not p:
                continue
            A(f"### Chapter {ch}: {p['title']}")
            A("")
            A(f"Arguments written in the chapter: {fmt(p['arguments_written'])}. Chapter conventions proposed: "
              f"{', '.join('$' + x + '$' for x in p['chapter_conventions']) or 'none'}; they remove {fmt(p['arguments_removed_by_chapter_conventions'])} "
              f"arguments ({100 * p['arguments_removed_by_chapter_conventions'] / max(1, p['arguments_written']):.0f}%); all ten candidates "
              f"together {fmt(p['arguments_removed_by_all_candidates'])} ({100 * p['arguments_removed_by_all_candidates'] / max(1, p['arguments_written']):.0f}%).")
            A("")
            A("| object | meaning in the chapter | arguments removed | exceptions | share | definitions | notes (fixing it now) | other meanings | level |")
            A("|---|---|---:|---:|---:|---:|---:|---:|---|")
            for x in p["candidates"]:
                A(f"| ${x['object']}$ | {x['meaning'][:70].replace('|', '/')} | {fmt(x['arguments_removed'])} | {fmt(x['exceptions'])} | "
                  f"{100 * x['share']:.0f}% | {x['definitions']} | {x['notes']} ({x['notes_fixing_it_now']}) | {x['other_meanings_in_chapter']} | {x['level']} |")
            A("")
        A("### The light forms of the ten most used symbols")
        A("")
        A("Full form as Lean has it (every explicit argument in its slot) and the light form under the conventions proposed for "
          "the chapter where the symbol is used most; `collides` lists the notes of that chapter where the light symbol is "
          "already a letter with another meaning, which the light edition must rename or scope.")
        A("")
        A("| symbol (Lean) | uses | chapter | full form | light form | drops | collides |")
        A("|---|---:|---|---|---|---|---|")
        for x in lights:
            A(f"| {x['name']} | {fmt(x['uses'])} | {x['chapter']} | ${katex_safe(x['full'])}$ | ${katex_safe(x['light'])}$ | "
              f"{', '.join('$' + d + '$' for d in x['drops']) or '—'} | {'; '.join(c['doc'] + ': ' + c['meaning'][:40] for c in x['collides_with_letters'][:3]) or '—'} |")
        A("")
        self.phase2_rules(A, prop)
        A("## 7. What is heuristic")
        A("")
        A("* *Sites.* A Lean declaration's site is the statement its `\\cs` place names (exact). For the notes' own macros a "
          "site is the first occurrence followed by `=`, `is`, or after *let*, *put*, `\\emph`, in a definition, a Setting, the "
          "conventions or prose; else the first occurrence in such a block. Proofs and lemmas never set a symbol here.")
        A("* *Uses between definitions.* From the TeX of forms (exact), from the text of the one definitional site of each symbol "
          "cut at the first occurrence of each symbol set there (approximate), and from Lean's type and value dependencies (exact).")
        A("* *Meanings.* Two meanings of a letter are the same when their first content words overlap; the clusters across notes "
          "are therefore an upper bound on clashes, to be read, not trusted.")
        A("* *Hand-written forms.* A form is matched by its expanded TeX; a one-letter head (k(D), E(D)) only with the exact "
          "argument letters of its slots.")
        A("* *The letter table* is `letters.json`; an older workspace without it has its letters parsed from the prose of MEMORY.md by rules (`parse_memory` in letters.py), to be read through once.")
        A("")
        (OUT / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    def findings(self, A, prop, lights):
        v = self.vio
        I1 = v["I1_acyclic"]["text and TeX uses"]
        big = I1["items"][0] if I1["items"] else None
        I2 = v["I2_defined_before_use"]["counts"]
        I5 = v["I5_slots"]["counts"]
        I4 = v["I4_one_meaning"]
        glob = [x for x in I4["items"] if x["kind"] == "a global letter of the letter table with another meaning"]
        glob.sort(key=lambda x: -x["count"])
        fewer = I5.get("spec: fewer", 0) + I5.get("note-macro: fewer", 0)
        more = sum(v2 for k, v2 in I5.items() if "more" in k)
        removed = sum(p["arguments_removed_by_chapter_conventions"] for p in prop.values())
        changed = [x for x in lights if x["drops"]]
        byl = defaultdict(list)
        for x in changed:
            byl[canon(x["light"])].append(x)
        same_light = "; ".join(f"${katex_safe(k)}$ would stand for " + " and ".join(f"${katex_safe(y['full'])}$ (Chapter {y['chapter']})" for y in v2)
                               for k, v2 in byl.items() if len(v2) > 1)
        written = sum(p["arguments_written"] for p in prop.values())
        where_fw = Counter()
        for it in v["I2_defined_before_use"]["items"]:
            if it["kind"] != "forward within the note, no reference":
                continue
            bs = [b for b in self.doc_of[it["doc"]].get("blocks", []) if b["line"] <= it["first_line"] <= b["line_end"]]
            env = bs[-1]["env"] if bs else "prose"
            where_fw["in prose" if env == "prose" else "in quoted Inputs" if env == "input" else "in statements"] += it["uses"]
        first_sec = ", ".join(f"{fmt(k2)} {w}" for w, k2 in where_fw.most_common())
        A("## 4. Findings")
        A("")
        A(f"1. **The text is not yet a DAG, and the cycles run through forward mentions.** {I1['components_with_cycles']} strongly "
          f"connected components ({I1['nodes_on_cycles']} symbols) in the uses read from the definitions' text"
          + (f", the largest with {big['size']} symbols" if big else "") + f"; {I1['forward_edges']} of {I1['edges']} edges are mentions "
          "of a symbol defined later. Lean's own dependencies among the same declarations are acyclic, so each cycle is an "
          "artefact of exposition (an appositive introduction, a recall that mentions what comes later), and each can be broken at "
          "an edge Lean does not have. In the light edition a definition may cite only what is set before it.")
        A(f"2. **Letters are the hard part, not arguments.** {len(glob)} letters that the letter table fixes globally carry another meaning "
          f"in notes ({', '.join('$' + x['letter'] + '$ in ' + str(len({y['doc'] for y in x['notes']})) + ' notes' for x in glob[:5])}); "
          f"{I4['counts'].get('two meanings in one note (two entries)', 0)} letters have two entries with different meanings inside one "
          f"note and {I4['counts'].get('second meaning in one note, unscoped', 0) + I4['counts'].get('second meaning in one note, scoped', 0)} "
          f"a declared second meaning ({I4['counts'].get('second meaning in one note, scoped', 0)} of them scoped to a lemma or a proof). "
          "Dropping arguments makes this worse: among the ten most used symbols, "
          f"{len(changed)} have a light form under the proposed conventions "
          f"({', '.join('$' + katex_safe(x['light']) + '$ for $' + katex_safe(x['full']) + '$' for x in changed)}), and "
          f"{sum(1 for x in changed if x['collisions'])} of these are already letters with another meaning in notes of their "
          "chapter" + (f"; {same_light}" if same_light else "") + ". The light edition needs a letter table per chapter first, "
          "then conventions.")
        A(f"3. **Arities against Lean: {fewer} notations show fewer arguments than Lean's explicit ones, {more} more.** The fewer "
          "are argument lists read from the text (a bound variable mistaken for none, an argument missed); the more are "
          "applications of a bundled map or of the function value written as a slot. Lean's printed signature is now the "
          f"authority in `dag.json` (`lean.explicit`). Of the uses of symbols, {fmt(I2.get('set before', 0))} of "
          f"{fmt(I2.get('uses checked', 0))} follow a place where the symbol is set; {fmt(I2.get('forward within the note, no reference', 0))} "
          f"come earlier in their note with no reference ({first_sec}, by the first use of each symbol; most stand in "
          "the sections that set up a note, which describe objects before their definitions) and "
          f"{fmt(I2.get('set only in a later note, no pointer', 0))} use a symbol that only a later note sets, with no pointer.")
        A(f"4. **Conventions already exist and work.** Settings fix $P$, $D$ and the attached objects in most notes, and some notes "
          "already write light forms under a named convention (the bare letters $x$, $x_1$, $b$, $m$, $r$ of the components of "
          "$D$; *we abbreviate $b=b(S)$* in the Filling notes). The proposal generalises them: fixing the objects of section 5 "
          f"removes {fmt(removed)} of {fmt(written)} written arguments ({100 * removed / max(1, written):.0f}%) by chapter conventions alone.")
        A("")

    def phase2_rules(self, A, prop):
        A("## 6. How the light edition would use the graph")
        A("")
        A("1. *A convention is a node.* Each chapter (and, where needed, a note, a section or a Setting) declares its fixed objects "
          "in a numbered convention: \"Throughout this chapter $P=(N_0,d)$ are parameters and $D$ admissible data for $P$.\" The "
          "graph records it (`convention`, `fixes`) and the light forms it licenses (`licenses`).")
        A("2. *A light form is an edge.* `abbreviates` goes from the light form (for instance $E$) to the full form "
          "($E(D)$, Lean `Data.E`) and names its convention; a use of the light form outside the scope of that convention is an "
          "error (invariant I3).")
        A("3. *Exceptions keep the full form.* Where a slot holds another value ($D'$, the new data of the one-sided bound), the "
          "text writes the full form; the column `exceptions` of section 5 counts them per chapter.")
        A("4. *Letters first.* Before an argument is dropped, its light symbol must be free in the scope: the collisions of "
          "section 5 are resolved by renaming the local letter (an index $k$ in a note where $k$ is to stand for $k(D)$) or by "
          "scoping it to the proof that uses it.")
        A("5. *Every use links to its site.* The index (index/*.html) gives each symbol its anchor (`anchor` in dag.json, stable: "
          "a readable part and a digest of the Lean name or of the form); the browsable site can link every occurrence to it.")
        A("")

    # ---------------------------------------------------------------------------------------------- the index
    def write_index(self, prop):
        D = OUT / "index"
        D.mkdir(exist_ok=True)
        css = ("body{font:15px/1.45 -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:#0f172a;max-width:1180px;margin:2em auto;padding:0 1em}"
               "h1{font-size:1.5em}h2{font-size:1.15em;margin-top:2em;border-bottom:1px solid #cbd5e1}table{border-collapse:collapse;width:100%}"
               "td,th{border-bottom:1px solid #e2e8f0;padding:4px 6px;vertical-align:top;text-align:left}th{background:#f8fafc;font-weight:600}"
               "td.n{text-align:right;white-space:nowrap}code{font-size:.85em;color:#3730a3}.muted{color:#64748b;font-size:.9em}"
               "tr:target{background:#fef9c3}a{color:#0e7490;text-decoration:none}a:hover{text-decoration:underline}.tex{white-space:nowrap}")
        head = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>@@TITLE@@</title>'
                '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">'
                '<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>'
                '<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js" '
                'onload="renderMathInElement(document.body,{delimiters:[{left:\'\\\\(\',right:\'\\\\)\',display:false}],throwOnError:false})"></script>'
                '<style>' + css + '</style></head><body>')
        links = []
        for c in self.chapters:
            ch = c["id"]
            docs = set(c["docs"])
            rows = []
            for nid, n in self.N.items():
                if n["type"] != "definition" or n.get("wrapper") or n.get("origin") == "light form":
                    continue
                used = sum(1 for r in self.rows.get(nid, []) if self.pos_doc[r[0]]["doc"] in docs)
                sites = [s for s in n.get("sites", []) if s.get("doc") in docs]
                if not used and not sites:
                    continue
                f = self.form_for(n, ch)
                full = self.full_tex(n, f)
                fixed = {x["object"] for x in prop.get(ch, {}).get("candidates", []) if x["level"] in ("chapter", "note")}
                st = (f or {}).get("slot_tex") or []
                drop = {i + 1 for i, v in enumerate(st) if v and v in fixed}
                light = lighten((f or {}).get("display") or (f or {}).get("tex") or "", drop) if f else full
                for i, v in enumerate(st, 1):
                    if i not in drop:
                        light = light.replace("#%d" % i, v or "\\cdot")
                s0 = (n.get("sites") or [None])[0]
                rows.append((used, nid, n, full, light, s0, sites))
            rows.sort(key=lambda x: (-(x[0]), x[1]))
            H = [head.replace("@@TITLE@@", html.escape(f"Notation index, Chapter {ch}")),
                 f"<h1>Notation index — Chapter {ch}: {html.escape(c['title'])}</h1>",
                 f"<p class='muted'>Draft (phase 1), generated {html.escape(self.dag['generated'])} from book/notation/dag.json. "
                 "The light form is a proposal (report.md, section 5); the full form shows every explicit argument of the Lean "
                 "declaration. Pages link to the note's PDF and to the handout. Anchors are stable ids of dag.json.</p>",
                 "<p><a href='index.html'>All chapters</a></p>",
                 f"<h2>Defined symbols ({len(rows)})</h2><table><tr><th>light form</th><th>full form</th><th>meaning</th><th>Lean</th>"
                 "<th>set at</th><th class='n'>uses here</th></tr>"]
            for used, nid, n, full, light, s0, sites in rows:
                where = []
                for s in (sites or ([s0] if s0 else []))[:3]:
                    d = self.doc_of.get(s.get("doc"), {})
                    pdf = "../../../" + d.get("pdf", "") if d.get("pdf") else None
                    pg = s.get("page")
                    label = f"{s.get('doc')}: {s.get('statement') or s.get('section_title') or ''}"
                    a = f"<a href='{html.escape(pdf)}#page={pg}'>{html.escape(label)}, p. {pg}</a>" if pdf and pg else html.escape(label)
                    if s.get("handout_page"):
                        a += f" <span class='muted'>(<a href='../../handout/handout.pdf#page={s['handout_page']}'>handout p. {s['handout_page']}</a>)</span>"
                    where.append(a + f" <span class='muted'>{html.escape(s.get('role', ''))}</span>")
                lean = n.get("lean")
                ln = (f"<code title='{html.escape(lean.get('signature') or '')}'>{html.escape(lean['name'])}</code>" if lean else "<span class='muted'>—</span>")
                H.append(f"<tr id='{n['anchor']}'><td class='tex'>\\({html.escape(katex_safe(light))}\\)</td>"
                         f"<td class='tex'>\\({html.escape(katex_safe(full))}\\)</td><td>{math_html(self.meaning(n, ch, display=True)[:220])}</td>"
                         f"<td>{ln}</td><td>{'<br>'.join(where)}</td><td class='n'>{used}</td></tr>")
            H.append("</table>")
            lets = defaultdict(list)
            for nid, n in self.N.items():
                if n["type"] == "letter" and n["scope"]["kind"] == "note" and n["scope"]["doc"] in docs:
                    lets[n["canon"]].append(n)
            H.append(f"<h2>Letters ({len(lets)})</h2><table><tr><th>letter</th><th>meanings in the notes of the chapter</th></tr>")
            for c2 in sorted(lets, key=lambda x: (x.lower(), x)):
                items = []
                for n in sorted(lets[c2], key=lambda n: n["scope"]["pos"]):
                    d = self.doc_of.get(n["scope"]["doc"], {})
                    ms = "; ".join((m.get("display") or m["text"])[:120] for m in n["meanings"] if m.get("text"))[:300]
                    pg = (n.get("site") or {}).get("page")
                    pdf = "../../../" + d.get("pdf", "")
                    link = f"<a href='{html.escape(pdf)}#page={pg}'>{html.escape(n['scope']['doc'])}</a>" if pg else html.escape(n["scope"]["doc"])
                    items.append(f"<span id='{n['anchor']}'>{link}: {math_html(ms)}</span>")
                H.append(f"<tr><td class='tex'>\\({html.escape(katex_safe(lets[c2][0]['symbol']))}\\)</td><td>{'<br>'.join(items)}</td></tr>")
            H.append("</table>")
            convs = [n for n in self.N.values() if n["type"] == "convention" and n["scope"].get("doc") in docs]
            H.append(f"<h2>Conventions ({len(convs)})</h2><table><tr><th>convention</th><th>scope</th><th>fixes</th><th>where</th></tr>")
            for cv in sorted(convs, key=lambda x: (x["scope"].get("pos") or 0, (x.get("site") or {}).get("line") or 0)):
                s = cv.get("site") or {}
                d = self.doc_of.get(cv["scope"].get("doc"), {})
                pg = s.get("page")
                pdf = "../../../" + d.get("pdf", "")
                link = f"<a href='{html.escape(pdf)}#page={pg}'>p. {pg}</a>" if pg else ""
                fx = ", ".join("\\(" + html.escape(katex_safe(f.get("sym") or f["canon"])) + "\\)" for f in cv.get("fixes", [])[:14])
                H.append(f"<tr id='{cv['anchor']}'><td>{html.escape(cv['title'])}</td><td>{html.escape(cv['scope']['kind'])} "
                         f"{html.escape(cv['scope'].get('doc') or '')}</td><td>{fx}</td><td>{link}</td></tr>")
            H.append("</table></body></html>")
            (D / f"{ch}.html").write_text("\n".join(H), encoding="utf-8")
            links.append((ch, c["title"], len(rows), len(lets), len(convs)))
        I = [head.replace("@@TITLE@@", "Notation index"), "<h1>Notation index of the handout (draft, phase 1)</h1>",
             f"<p class='muted'>Generated {html.escape(self.dag['generated'])}. One page per chapter: defined symbols with light "
             "and full form, letters, conventions.</p><table><tr><th>chapter</th><th class='n'>symbols</th><th class='n'>letters</th>"
             "<th class='n'>conventions</th></tr>"]
        for ch, t, a, b, cc in links:
            I.append(f"<tr><td><a href='{ch}.html'>{ch}. {html.escape(t)}</a></td><td class='n'>{a}</td><td class='n'>{b}</td><td class='n'>{cc}</td></tr>")
        I.append("</table></body></html>")
        (D / "index.html").write_text("\n".join(I), encoding="utf-8")
        return links


def main(argv=None) -> int:
    global OUT
    import argparse
    ap = argparse.ArgumentParser(prog="notation report", description=__doc__.split("\n\n")[0])
    _config.add_arguments(ap)
    ap.add_argument("--dir", default=None, help="alias of --out")
    a = ap.parse_args(argv)
    if a.dir and not a.out:
        a.out = a.dir
    OUT = _config.load(a).out
    R = Report()
    prop = R.proposal()
    lights = R.light_forms(prop)
    top = R.top_twenty()
    R.write_report(prop, lights, top)
    links = R.write_index(prop)
    (OUT / "proposal.json").write_text(json.dumps({"schema": "readback/notation-proposal/1", "generated": R.vio["generated"],
                                                    "chapters": prop, "light_forms": lights,
                                                    "top_twenty": [{"rank": i + 1, "invariant": t[2], "what": t[3], "where": t[4], "kind": t[5]}
                                                                   for i, t in enumerate(top)]},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report: wrote report.md, proposal.json and index/ ({len(links)} chapters, "
          f"{sum(x[2] for x in links)} symbol rows, {sum(x[3] for x in links)} letter rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
