#!/usr/bin/env python3
"""Check the invariants of the notation graph: dag.json and uses.json -> violations.json (default book/notation/).

    rb.py notation check [--strict]

The invariants (references/notation.md, "The invariants"), each reported with its places:
  I1  acyclic: the uses of definitions in the text and the TeX of forms, Lean's dependencies, the nesting of the
      conventions, the abbreviations;
  I2  defined before use in reading order, or an explicit forward reference;
  I3  every argument a symbol omits is fixed by a convention in scope;
  I4  one meaning per letter per scope, and the clashes across chapters (and: one symbol, one object);
  I5  every macro's slots agree with Lean's explicit arguments (Lean, export/signatures.json.gz, is the authority;
      without an export directory there is nothing to compare and I5 reports that).
Reads only the two JSON files; writes violations.json beside them. Exit status 0 unless --strict and a hard
violation exists. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import config as _config

STOP = set("a an the of in on for to and or with its their it is are be as at by from that this these those some any "
           "every each all which where when whose who than then there here also only same other another such into "
           "over under above below between both either neither not no our we one two three said given fixed".split())


# ----------------------------------------------------------------------------------------------- meanings

def plain(text: str) -> str:
    t = re.sub(r"\$[^$]*\$", " ", text or "")
    t = re.sub(r"\\[A-Za-z]+\*?(\{[^{}]*\})?", " ", t)
    t = re.sub(r"\([^()]*\)", " ", t)
    t = re.sub(r"[{}~\\^_]", " ", t)
    return " ".join(t.split())


def head_words(text: str, n: int = 3) -> tuple:
    """The first content words of a meaning, lower case and singular: 'infinite places, or …' -> ('infinite', 'place')."""
    t = plain(text).lower()
    t = re.split(r"[;,:]|\bor\b|\bwhere\b|\bwith\b", t)[0]
    words = []
    for w in re.findall(r"[a-zà-ÿ][a-zà-ÿ\-']*", t):
        if w in STOP or len(w) < 2:
            continue
        if w.endswith("ies") and len(w) > 4:
            w = w[:-3] + "y"
        elif w.endswith("ses") and len(w) > 4:
            w = w[:-2]
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
            w = w[:-1]
        words.append(w)
        if len(words) >= n:
            break
    return tuple(words)


def same_meaning(a: tuple, b: tuple) -> bool:
    if not a or not b:
        return True                                   # an empty meaning says nothing: no clash
    sa, sb = set(a), set(b)
    if sa & sb and len(sa & sb) * 2 >= min(len(sa), len(sb)):
        return True
    return a[0] == b[0] or a[-1] == b[-1]


def clusters(items: list[tuple]) -> list[list[int]]:
    """Union-find on meanings by same_meaning; returns the groups of indices."""
    parent = list(range(len(items)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if same_meaning(items[i], items[j]):
                parent[find(i)] = find(j)
    g = defaultdict(list)
    for i in range(len(items)):
        g[find(i)].append(i)
    return list(g.values())


# ----------------------------------------------------------------------------------------------- graph helpers

def sccs(adj: dict) -> list[list[str]]:
    """Strongly connected components with more than one node (Tarjan, iterative)."""
    index, low, st, on, out, i = {}, {}, [], set(), [], [0]
    nodes = set(adj) | {v for vs in adj.values() for v in vs}
    for v0 in sorted(nodes):
        if v0 in index:
            continue
        stack = [(v0, iter(sorted(adj.get(v0, ()))))]
        index[v0] = low[v0] = i[0]
        i[0] += 1
        st.append(v0)
        on.add(v0)
        while stack:
            u, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                if stack:
                    low[stack[-1][0]] = min(low[stack[-1][0]], low[u])
                if low[u] == index[u]:
                    comp = []
                    while True:
                        w = st.pop()
                        on.discard(w)
                        comp.append(w)
                        if w == u:
                            break
                    if len(comp) > 1:
                        out.append(sorted(comp))
            elif nxt not in index:
                index[nxt] = low[nxt] = i[0]
                i[0] += 1
                st.append(nxt)
                on.add(nxt)
                stack.append((nxt, iter(sorted(adj.get(nxt, ())))))
            elif nxt in on:
                low[u] = min(low[u], index[nxt])
    return out


def short_cycle(comp: list[str], adj: dict) -> list[str]:
    """One shortest cycle inside a strongly connected component (breadth-first from its first node)."""
    S = set(comp)
    best = None
    for s in comp[:40]:
        prev, frontier, seen = {s: None}, [s], {s}
        found = None
        while frontier and not found:
            nxt = []
            for u in frontier:
                for v in adj.get(u, ()):
                    if v not in S:
                        continue
                    if v == s:
                        found = u
                        break
                    if v not in seen:
                        seen.add(v)
                        prev[v] = u
                        nxt.append(v)
                if found:
                    break
            frontier = nxt
        if found:
            path, x = [], found
            while x is not None:
                path.append(x)
                x = prev[x]
            cyc = list(reversed(path)) + [s]
            if best is None or len(cyc) < len(best):
                best = cyc
    return best or comp[:2]


# ----------------------------------------------------------------------------------------------- the checks

class Checker:
    def __init__(self, dag: dict, uses: dict, ws: "Path | None" = None):
        self.ws = ws
        self.dag, self.N, self.E = dag, dag["nodes"], dag["edges"]
        self.rows = uses["rows"]
        self.docs = dag["docs"]
        self.doc_of = {d["doc"]: d for d in self.docs}
        self.pos_doc = {d["pos"]: d for d in self.docs}
        self.out = {}

    def name(self, nid: str) -> str:
        n = self.N.get(nid, {})
        if n.get("lean"):
            return n["lean"]["name"]
        if n.get("forms"):
            return n["forms"][0].get("tex") or nid
        return n.get("symbol_tex") or n.get("symbol") or nid

    def where(self, s: dict | None) -> dict:
        if not s:
            return {}
        return {k: s.get(k) for k in ("doc", "chapter", "section", "label", "statement", "page", "handout_page", "line") if s.get(k) is not None}

    # I1 ------------------------------------------------------------------------------------------------
    def acyclic(self):
        res = {}
        lean_pairs = {(e["from"], e["to"]) for e in self.E if e["type"] == "uses" and set(e["basis"]) & {"lean-type", "lean-value"}}
        groups = {
            "text and TeX uses": [e for e in self.E if e["type"] == "uses" and set(e["basis"]) & {"text", "tex"}],
            "Lean dependencies": [e for e in self.E if e["type"] == "uses" and set(e["basis"]) & {"lean-type", "lean-value"}],
            "nesting of conventions": [e for e in self.E if e["type"] == "in-scope" and e["from"].startswith("conv:")],
            "abbreviations": [e for e in self.E if e["type"] == "abbreviates"],
        }
        for gname, es in groups.items():
            adj = defaultdict(set)
            for e in es:
                adj[e["from"]].add(e["to"])
            comps = sccs(adj)
            items = []
            emap = {(e["from"], e["to"]): e for e in es}
            for c in sorted(comps, key=len, reverse=True):
                cyc = short_cycle(c, adj)
                edges = []
                for a, b in zip(cyc, cyc[1:]):
                    e = emap.get((a, b), {})
                    edges.append({"from": a, "to": b, "from_name": self.name(a), "to_name": self.name(b),
                                  "basis": e.get("basis"), "docs": e.get("docs"), "forward": bool(e.get("forward")),
                                  "in_lean": (a, b) in lean_pairs})
                inner = [emap[(a, b)] for a in c for b in adj.get(a, ()) if b in set(c) and (a, b) in emap]
                items.append({"size": len(c), "nodes": c[:60], "names": [self.name(x) for x in c[:12]],
                              "cycle": edges, "edges_inside": len(inner),
                              "forward_edges_inside": sum(1 for e in inner if e.get("forward")),
                              "lean_confirmed_inside": sum(1 for e in inner if (e["from"], e["to"]) in lean_pairs),
                              "breakable": [{"from": self.name(x["from"]), "to": self.name(x["to"]), "docs": x["docs"]}
                                            for x in edges if not x["in_lean"]][:6]})
            res[gname] = {"edges": len(es), "nodes": len(adj), "components_with_cycles": len(comps),
                          "nodes_on_cycles": sum(len(c) for c in comps),
                          "forward_edges": sum(1 for e in es if e.get("forward")), "items": items}
        self.out["I1_acyclic"] = res

    # I2 ------------------------------------------------------------------------------------------------
    def before_use(self):
        label_line = {d["doc"]: d.get("labels", {}) for d in self.docs}
        sec_label_line = {d["doc"]: {s["label"]: s["line"] for s in d.get("sections", [])} for d in self.docs}
        raw_cache = {}
        WS = self.ws or Path(".")

        def text_of(doc):
            if doc not in raw_cache:
                t = self.doc_of[doc].get("tex")
                p = WS / t if t else None
                raw_cache[doc] = p.read_text(encoding="utf-8").split("\n") if p is not None and p.exists() else []
            return raw_cache[doc]

        def paragraph(doc, line, block):
            """The text of the statement block of a use (or of its paragraph when it stands in prose)."""
            L = text_of(doc)
            d = self.doc_of[doc]
            if block is not None and block < len(d.get("blocks", [])):
                b = d["blocks"][block]
                if b["env"] == "proof" and b.get("proof_of") is not None:
                    pass
                a, e = b["line"], b["line_end"]
                if e - a < 80:
                    return "\n".join(L[a - 1:e])
            a = line
            while a > 1 and L[a - 2].strip():
                a -= 1
            e = line
            while e < len(L) and L[e].strip():
                e += 1
            return "\n".join(L[a - 1:e])

        pointer_file = {}

        def pointed(doc, nid, target_doc):
            """A use counts as pointed when the note's generated pointers.tex (book/notation/pointers.py) records it."""
            if doc not in pointer_file:
                pth = WS / "notes" / doc / "pointers.tex"
                pointer_file[doc] = set(re.findall(r"^% pointer (\S+) -> ([^#\s]+)#", pth.read_text(encoding="utf-8"), re.M)) if pth.exists() else set()
            return (nid, target_doc) in pointer_file[doc]

        FWD_WORDS = re.compile(r"\bbelow\b|\blater\b|\bunits?~?\s*\d{3}\b|\bChapters?~?\s*[IVX]+\b|\bNote~?\s*[A-Z]\b|"
                               r"\bthe note \\emph\{|\bthe (?:first|second|third) part\b|\bdefined in\b|\bset-up of this unit\b|"
                               r"\bInputs?~?\\ref|\bof the handout\b|\boverview\b")
        def section_intro_refs(doc, sec):
            """The labels that the opening paragraph of a section refers to ('The objects are defined in §2')."""
            d = self.doc_of[doc]
            if sec is None or sec >= len(d.get("sections", [])):
                return set()
            L = text_of(doc)
            a = d["sections"][sec]["line"]
            e = a
            while e < len(L) and (e == a or L[e - 1].strip()) and not L[e - 1].lstrip().startswith("\\begin{"):
                e += 1
            return set(re.findall(r"\\ref\{([^}]+)\}", "\n".join(L[a - 1:e])))

        counts = Counter()
        agg = {}
        for nid, rows in self.rows.items():
            n = self.N.get(nid)
            if not n or n["type"] != "definition" or n.get("wrapper"):
                continue
            sites = sorted(((s["pos"], s.get("line") or 0, s) for s in n.get("sites", []) if s.get("pos") is not None),
                           key=lambda t: (t[0], t[1]))
            if n.get("derived_of"):
                # an expression of other symbols (\lx{D} = \log x(D)): set where the last of its constituents is set
                firsts = []
                for c in n["derived_of"]:
                    cs = sorted((s["pos"], s.get("line") or 0, s) for s in self.N.get(c, {}).get("sites", []) if s.get("pos") is not None)
                    firsts.append(cs[0] if cs else None)
                if firsts and all(firsts):
                    last = max(firsts, key=lambda t: (t[0], t[1]))
                    sites = [(last[0], last[1], dict(last[2], role="constituents set", basis="derived form"))]
            for r in rows:
                pos, line, reg, sec, blk = r[0], r[1], r[2], r[3], r[4]
                if reg not in ("B", "F"):
                    continue
                doc = self.pos_doc[pos]["doc"]
                counts["uses checked"] += 1
                before = [s for p, l, s in sites if (p, l) <= (pos, line)]
                if before:
                    counts["set before"] += 1
                    continue
                if not sites:
                    listed = any(m.get("doc") == doc for m in n.get("meanings", []))
                    kind = "never set; explained in the notation list" if listed else "never set, not listed"
                else:
                    later_here = [s for p, l, s in sites if p == pos]
                    if later_here:
                        tgt = later_here[0]
                        para = paragraph(doc, line, blk)
                        refs = set(re.findall(r"\\ref\{([^}]+)\}", para))
                        lbls = {tgt.get("label"), tgt.get("section")} - {None}
                        intro = section_intro_refs(doc, sec)
                        if refs & lbls:
                            kind = "forward, with a reference to where it is set"
                        elif intro & lbls:
                            kind = "forward, the section's opening points to where it is set"
                        elif any(label_line[doc].get(x, 0) > line for x in refs):
                            kind = "forward, the statement refers ahead but not to it"
                        elif reg == "F":
                            kind = "forward, in the front matter"
                        else:
                            kind = "forward within the note, no reference"
                    else:
                        para = paragraph(doc, line, blk)
                        kind = ("set only in a later note, with a pointer" if pointed(doc, nid, sites[0][2]["doc"]) or FWD_WORDS.search(para)
                                else "set only in a later note, no pointer")
                counts[kind] += 1
                key = (nid, doc, kind)
                a = agg.get(key)
                if a is None:
                    tgt = sites[0][2] if sites else None
                    agg[key] = {"node": nid, "name": self.name(nid), "doc": doc, "chapter": self.pos_doc[pos]["chapter"],
                                "kind": kind, "first_line": line, "uses": 1, "hand": 1 if len(r) > 9 and r[9] == "hand" else 0,
                                "set_at": self.where(tgt)}
                else:
                    a["uses"] += 1
                    a["first_line"] = min(a["first_line"], line)
                    a["hand"] += 1 if len(r) > 9 and r[9] == "hand" else 0
        items = sorted(agg.values(), key=lambda x: (-x["uses"], x["doc"], x["first_line"]))
        self.out["I2_defined_before_use"] = {"counts": dict(counts),
                                              "by_kind": dict(Counter(x["kind"] for x in items)),
                                              "items": items}

    # I3 ------------------------------------------------------------------------------------------------
    def omitted_arguments(self):
        conv = {k: v for k, v in self.N.items() if v["type"] == "convention"}
        parent = {k: v.get("parent") for k, v in conv.items()}

        def chain(cid):
            out, seen = [], set()
            while cid and cid not in seen and cid in conv:
                seen.add(cid)
                out.append(cid)
                cid = parent.get(cid)
            return out

        sec_conv = defaultdict(dict)
        for cid, c in conv.items():
            if c["scope"]["kind"] == "section":
                sec_conv[c["scope"]["doc"]][c["scope"].get("section")] = cid

        def in_scope(doc, sec, blk):
            d = self.doc_of[doc]
            out = chain(f"conv:{doc}:note")
            if blk is not None and blk < len(d.get("blocks", [])):
                for cid in d["blocks"][blk].get("cites", []):
                    out += chain(cid)
            if sec is not None and sec < len(d.get("sections", [])):
                lab = d["sections"][sec]["label"]
                if lab in sec_conv.get(doc, {}):
                    cid = sec_conv[doc][lab]
                    out += chain(cid) + [x for y in conv[cid].get("nested_in", []) for x in chain(y)]
            return list(dict.fromkeys(out))

        def fixed_by(cids, letters):
            for cid in cids:
                fx = {f["canon"] for f in conv[cid]["fixes"]}
                amb = " ".join(f"{a['lean']} {a['words']}" for a in conv[cid].get("ambient", []))
                for L in letters:
                    if L in fx or (L and re.search(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(L), amb)):
                        return cid
            return None

        light = [n for n in self.N.values() if n.get("origin") == "light form"]
        items, counts = [], Counter()
        for ln in light:
            full = self.N.get(ln["of"], {})
            form = next((f for f in full.get("forms", []) if f["doc"] == ln["doc"] and f["macro"] == ln["macro"]), None)
            rows = [r for r in self.rows.get(ln["of"], []) if self.pos_doc[r[0]]["doc"] == ln["doc"] and r[8] == ln["macro"]]
            spec_letters = {}
            missing = ln.get("drops") or []
            lic, unlic, where = 0, 0, Counter()
            for r in rows:
                if r[2] not in ("B", "F"):
                    continue
                cids = in_scope(ln["doc"], r[3], r[4])
                ok = all(fixed_by(cids, [m, m.replace("ϑ", "\\vartheta")]) for m in missing)
                if ok:
                    lic += 1
                else:
                    unlic += 1
                    where[r[1]] += 1
            counts["licensed uses"] += lic
            counts["unlicensed uses"] += unlic
            items.append({"kind": "notation omits a Lean argument", "node": ln["of"], "name": self.name(ln["of"]),
                          "doc": ln["doc"], "macro": ln["macro"], "tex": ln.get("tex"),
                          "lean_explicit": (full.get("lean") or {}).get("explicit"), "omits": missing,
                          "uses_licensed": lic, "uses_unlicensed": unlic, "first_lines": sorted(where)[:8],
                          "signature": (full.get("lean") or {}).get("signature")})
        # uses written with fewer braced arguments than the macro takes
        short = Counter()
        short_where = defaultdict(list)
        for nid, rows in self.rows.items():
            if self.N.get(nid, {}).get("wrapper"):
                continue
            for r in rows:
                if r[8] and r[5] < r[6] and r[2] in ("B", "F"):
                    short[(nid, self.pos_doc[r[0]]["doc"], r[8])] += 1
                    if len(short_where[(nid, self.pos_doc[r[0]]["doc"], r[8])]) < 5:
                        short_where[(nid, self.pos_doc[r[0]]["doc"], r[8])].append(r[1])
        for (nid, doc, macro), k in sorted(short.items(), key=lambda kv: -kv[1]):
            items.append({"kind": "macro used with fewer braced arguments", "node": nid, "name": self.name(nid), "doc": doc,
                          "macro": macro, "uses_unlicensed": k, "first_lines": short_where[(nid, doc, macro)]})
            counts["uses with fewer braced arguments"] += k
        # letters written for full forms (the light forms the text has now)
        for e in self.E:
            if e["type"] == "abbreviates" and e["from"].startswith("let:"):
                L = self.N[e["from"]]
                items.append({"kind": "letter abbreviates a full form", "letter": L["symbol"], "doc": L["scope"].get("doc"),
                              "node": e["to"], "name": self.name(e["to"]), "convention": e.get("convention"),
                              "licensed": bool(e.get("convention")), "basis": e["basis"]})
                counts["letters standing for full forms"] += 1
        # implicit arguments shown as fixed letters inside a notation (\operatorname{Tab}_{D}(#1))
        for nid, n in self.N.items():
            if n["type"] != "definition" or not n.get("lean"):
                continue
            amb = {a["name"] for a in n["lean"].get("ambient", []) if a.get("name")}
            for f in n.get("forms", []):
                if f["source"] != "spec":
                    continue
                t = re.sub(r"#\d", "", f.get("tex") or "")
                shown = [a for a in amb if a and re.search(r"(?<![A-Za-z\\])%s(?![A-Za-z])" % re.escape(a), t)]
                if shown:
                    cids = in_scope(f["doc"], None, None)
                    unfixed = [a for a in shown if not fixed_by(cids + [c for c in conv if conv[c]["scope"].get("doc") == f["doc"]], [a])]
                    items.append({"kind": "implicit argument shown as a fixed letter", "node": nid, "name": self.name(nid),
                                  "doc": f["doc"], "macro": f["macro"], "tex": f["tex"], "letters": shown,
                                  "fixed_by_a_convention": not unfixed, "unfixed": unfixed})
                    counts["notations showing an implicit argument as a fixed letter"] += 1
                    if unfixed:
                        counts["… of which the letter is fixed by no convention of the note"] += 1
        self.out["I3_omitted_arguments"] = {"counts": dict(counts), "by_kind": dict(Counter(x["kind"] for x in items)),
                                            "items": items}

    # I4 ------------------------------------------------------------------------------------------------
    def one_meaning(self):
        letters = [n for n in self.N.values() if n["type"] == "letter"]
        items, counts = [], Counter()
        # (a) inside one note
        for L in letters:
            if L["scope"]["kind"] != "note":
                continue
            prim = [m for m in L["meanings"] if not m.get("secondary") and m.get("source", "").startswith("notation list")]
            sec = [m for m in L["meanings"] if m.get("secondary")]
            alt = [m for m in prim if m.get("alternatives")]
            heads = [head_words(m["text"]) for m in prim]
            groups = clusters(heads) if len(heads) > 1 else [[0]] if heads else []
            if len(groups) > 1:
                items.append({"kind": "two meanings in one note (two entries)", "letter": L["symbol"], "canon": L["canon"],
                              "doc": L["scope"]["doc"], "chapter": L["scope"].get("chapter"),
                              "meanings": [prim[g[0]]["text"][:120] for g in groups], "scoped": False})
                counts["two meanings in one note (two entries)"] += 1
            for m in sec:
                items.append({"kind": "second meaning in one note", "letter": L["symbol"], "canon": L["canon"],
                              "doc": L["scope"]["doc"], "chapter": L["scope"].get("chapter"),
                              "meanings": [prim[0]["text"][:120] if prim else "", m["text"][:120]],
                              "scoped": bool(m.get("scope_text")), "scope_text": m.get("scope_text")})
                counts["second meaning in one note, " + ("scoped" if m.get("scope_text") else "unscoped")] += 1
            for m in alt:
                items.append({"kind": "alternative meanings in one entry", "letter": L["symbol"], "canon": L["canon"],
                              "doc": L["scope"]["doc"], "chapter": L["scope"].get("chapter"), "meanings": [m["text"][:160]],
                              "scoped": False})
                counts["alternative meanings in one entry (', or')"] += 1
        # (b) letters the letter table fixes globally, given another meaning in a note
        glob = {}
        for L in letters:
            if L["scope"]["kind"] == "global":
                glob[L["canon"]] = L
        by_canon = defaultdict(list)
        for L in letters:
            if L["scope"]["kind"] == "note":
                for m in L["meanings"]:
                    if m.get("secondary") or not m.get("text"):
                        continue
                    by_canon[L["canon"]].append((L, m))
        for c, G in glob.items():
            gm = [head_words(m["text"]) for m in G["meanings"] if m.get("text")]
            if not gm or not any(gm):
                continue
            bad = []
            for L, m in by_canon.get(c, []):
                h = head_words(m["text"])
                if h and not any(same_meaning(h, g) for g in gm if g):
                    bad.append({"doc": L["scope"]["doc"], "chapter": L["scope"].get("chapter"), "meaning": m["text"][:120]})
            if bad:
                items.append({"kind": "a global letter of the letter table with another meaning", "letter": G["symbol"], "canon": c,
                              "global_meaning": G["meanings"][0]["text"][:120], "notes": bad[:40], "count": len(bad)})
                counts["global letters given another meaning"] += 1
                counts["… notes in which they are"] += len({b["doc"] for b in bad})
        # (c, d) one letter across the notes of a chapter, and across chapters
        cross = []
        for c, lst in by_canon.items():
            heads = [head_words(m["text"]) for L, m in lst]
            groups = clusters(heads)
            if len(groups) < 2:
                continue
            gs = []
            for g in sorted(groups, key=len, reverse=True):
                docs = sorted({lst[i][0]["scope"]["doc"] for i in g})
                chs = sorted({str(lst[i][0]["scope"].get("chapter")) for i in g})
                gs.append({"meaning": lst[g[0]][1]["text"][:100], "notes": docs, "chapters": chs, "n": len(g)})
            chap_sets = [set(g["chapters"]) for g in gs]
            within = sorted({ch for i in range(len(chap_sets)) for j in range(i + 1, len(chap_sets)) for ch in chap_sets[i] & chap_sets[j]})
            cross.append({"letter": lst[0][0]["symbol"], "canon": c, "meanings": len(gs), "groups": gs[:12],
                          "chapters_with_two_meanings": within,
                          "chapters": sorted({ch for g in gs for ch in g["chapters"]})})
        cross.sort(key=lambda x: (-x["meanings"], x["canon"]))
        for x in cross:
            x["kind"] = "one letter, several meanings across notes"
            items.append(x)
        counts["letters with several meanings across notes"] = len(cross)
        counts["… of which two meanings fall in one chapter"] = sum(1 for x in cross if x["chapters_with_two_meanings"])
        # (e) symbols of definitions: one rendered form for several Lean declarations, one declaration in several forms
        by_form = defaultdict(set)
        by_decl = defaultdict(set)
        for nid, n in self.N.items():
            if n["type"] != "definition" or n.get("origin") != "lean":
                continue
            for f in n.get("forms", []):
                if f.get("form_key"):
                    st = tuple(x or "?" for x in (f.get("slot_tex") or []))
                    by_form[(f["form_key"], st)].add(nid)
                    by_decl[nid].add(f["form_key"])
        for (fk, st), ns in sorted(by_form.items()):
            if len(ns) > 1:
                items.append({"kind": "one symbol for several Lean declarations", "form": fk, "slot_letters": list(st),
                              "declarations": sorted(self.name(x) for x in ns),
                              "notes": sorted({f["doc"] for x in ns for f in self.N[x]["forms"] if f.get("form_key") == fk})})
                counts["one symbol for several Lean declarations"] += 1
        for nid, fks in sorted(by_decl.items()):
            if len(fks) > 1:
                items.append({"kind": "one Lean declaration in several forms", "node": nid, "name": self.name(nid),
                              "forms": sorted(fks), "notes": sorted({f["doc"] for f in self.N[nid]["forms"]})})
                counts["one Lean declaration in several forms"] += 1
        self.out["I4_one_meaning"] = {"counts": dict(counts), "by_kind": dict(Counter(x["kind"] for x in items)),
                                      "items": items}

    # I5 ------------------------------------------------------------------------------------------------
    def slots(self):
        items, counts = [], Counter()
        for nid, n in sorted(self.N.items()):
            if n["type"] != "definition" or not n.get("lean"):
                continue
            for f in n.get("forms", []):
                chk = f.get("slot_check") or {}
                st = chk.get("state")
                if not st or st in ("no Lean declaration", "no Lean data"):
                    continue
                counts[(f["source"], st)] += 1
                if st != "agree":
                    items.append({"kind": st, "source": f["source"], "node": nid, "name": n["lean"]["name"], "doc": f["doc"],
                                  "macro": f["macro"], "slots": f.get("slots") if f.get("slots") is not None else f.get("nargs"),
                                  "lean_explicit": chk.get("lean_explicit"), "lean_after_colon": chk.get("lean_after_colon"),
                                  "missing": chk.get("missing"), "extra": chk.get("extra"), "signature": n["lean"].get("signature"),
                                  "uses": sum(1 for r in self.rows.get(nid, []) if r[8] == f["macro"] and self.pos_doc[r[0]]["doc"] == f["doc"])})
            for x in n.get("no_notation", []):
                ex = n["lean"].get("explicit") or []
                if ex:
                    items.append({"kind": "no notation (explicit arguments in words)", "source": "spec", "node": nid,
                                  "name": n["lean"]["name"], "doc": x["doc"], "reason": x["reason"],
                                  "lean_explicit": [b["name"] for b in ex], "signature": n["lean"].get("signature")})
                    counts[("spec", "no notation")] += 1
        nf = sum(1 for n in self.N.values() if n["type"] == "definition" and n.get("lean") and not n["lean"].get("found"))
        self.out["I5_slots"] = {"counts": {f"{a}: {b}": v for (a, b), v in sorted(counts.items())},
                                "lean_not_found": nf, "items": items}

    def run(self):
        t0 = time.time()
        self.acyclic()
        self.before_use()
        self.omitted_arguments()
        self.one_meaning()
        self.slots()
        self.out["seconds"] = round(time.time() - t0, 1)
        return self.out


def summary(out: dict) -> list[str]:
    L = []
    a = out["I1_acyclic"]
    L.append("I1 acyclic: " + "; ".join(f"{k}: {v['components_with_cycles']} cycles ({v['nodes_on_cycles']} nodes)" for k, v in a.items()))
    b = out["I2_defined_before_use"]
    L.append("I2 defined before use: " + ", ".join(f"{k} {v}" for k, v in b["counts"].items()))
    c = out["I3_omitted_arguments"]
    L.append("I3 omitted arguments: " + ", ".join(f"{k} {v}" for k, v in c["counts"].items()))
    d = out["I4_one_meaning"]
    L.append("I4 one meaning: " + ", ".join(f"{k} {v}" for k, v in d["counts"].items()))
    e = out["I5_slots"]
    L.append("I5 slots: " + ", ".join(f"{k} {v}" for k, v in e["counts"].items()))
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="notation check")
    _config.add_arguments(ap)
    ap.add_argument("--strict", action="store_true", help="exit 1 when a hard violation exists")
    ap.add_argument("--dir", default=None, help="alias of --out")
    a = ap.parse_args(argv)
    if a.dir and not a.out:
        a.out = a.dir
    cfg = _config.load(a)
    d = cfg.out
    dag = json.loads((d / "dag.json").read_text(encoding="utf-8"))
    uses = json.loads((d / "uses.json").read_text(encoding="utf-8"))
    out = Checker(dag, uses, cfg.ws).run()
    out = {"schema": "readback/notation-violations/1", "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "dag_generated": dag["generated"], "lean_data": dag.get("lean_data", True), **out}
    (d / "violations.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for ln in summary(out):
        print(ln)
    if not out["lean_data"]:
        print("check_dag: no Lean export was given to extract: I5 and the Lean full forms of I3 are not checked")
    print(f"check_dag: wrote {d / 'violations.json'} ({(d / 'violations.json').stat().st_size // 1024} KiB) in {out['seconds']} s")
    hard = (out["I1_acyclic"]["text and TeX uses"]["components_with_cycles"]
            + out["I2_defined_before_use"]["counts"].get("forward within the note, no reference", 0)
            + out["I3_omitted_arguments"]["counts"].get("unlicensed uses", 0))
    return 1 if a.strict and hard else 0


if __name__ == "__main__":
    sys.exit(main())
