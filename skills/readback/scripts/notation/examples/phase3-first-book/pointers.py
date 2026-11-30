"""Decision 3: the forward-pointer paragraphs of the notes of the cycle of unit 148."""
import collections, re
from common import *

def find_node(sym):
    """a symbol string of the cycle (a Lean name or a form such as N(#1)) -> the definition node."""
    if ("def:lean:" + sym) in NODES:
        return NODES["def:lean:" + sym]
    c = []
    for k, v in NODES.items():
        if v["type"] != "definition" or v.get("origin") == "lean":
            continue
        for f in v.get("forms", []):
            if f.get("tex") == sym or f.get("form_key") == sym:
                c.append(v)
                break
    if not c:
        return None
    def has_vi(v):
        return sum(1 for s in v.get("sites", []) if s["chapter"] == "VI")
    c.sort(key=lambda v: (-has_vi(v), -(v.get("use_count") or 0)))
    return c[0]

def site_of(v):
    if not v:
        return None
    ps = v.get("primary_site")
    sites = v.get("sites", [])
    if ps is None and sites:
        ps = 0
    if ps is None:
        return None
    s = sites[ps]
    return dict(doc=s["doc"], pos=s["pos"], chapter=s["chapter"], number=s.get("number"), section=s.get("section_title"), label=s.get("label"), line=s.get("line"),
                page=s.get("page"), handout_page=s.get("handout_page"), dest=s.get("dest"), role=s.get("role"))

def pretty(v, sym):
    if v and v.get("origin") == "lean":
        f = [x for x in v.get("forms", []) if x["doc"].startswith(("filling", "link", "real", "discrete"))]
        tex = (f[0]["tex"] if f else (v["forms"][0]["tex"] if v.get("forms") else None))
        return v["lean"]["name"], tex
    if v and v.get("forms"):
        return None, v["forms"][0]["tex"]
    return None, sym

def node_matches(nid, sym):
    v = NODES.get(nid)
    if not v:
        return False
    if v.get("origin") == "lean":
        return v["lean"]["name"] == sym
    for f in v.get("forms", []):
        if f.get("tex") == sym or f.get("form_key") == sym:
            return True
    return False

FWD = [e for e in DAG["edges"] if e["type"] == "uses" and e.get("forward")]

def build():
    cyc = PRO["VI"]["cycles"][0]
    out = {"cycle_size": cyc["size"], "forward_edges": cyc["forward_edges"], "notes": {}}
    for abbr, srcs in cyc["forward_sources_by_note"].items():
        slug = ABBR_VI[abbr]
        targets = collections.OrderedDict()
        for e in FWD:
            if slug not in e.get("docs", []):
                continue
            for s in srcs:
                if not node_matches(e["from"], s["symbol"]):
                    continue
                for t in s["mentions_later"]:
                    if node_matches(e["to"], t):
                        v = NODES[e["to"]]
                        key = e["to"]
                        st = site_of(v)
                        lean, tex = pretty(v, t)
                        rec = targets.setdefault(key, dict(symbol=t, node=key, lean=lean, tex=tex, set_at=st, mentioned_by=[]))
                        if s["symbol"] not in rec["mentioned_by"]:
                            rec["mentioned_by"].append(s["symbol"])
        later = [t for t in targets.values() if t["set_at"] and DOC[t["set_at"]["doc"]]["pos"] > DOC[slug]["pos"]]
        same = [t for t in targets.values() if t["set_at"] and t["set_at"]["doc"] == slug]
        other = [t for t in targets.values() if t not in later and t not in same]
        out["notes"][slug] = dict(abbr=abbr, unit=UNIT_OF[slug], pos=DOC[slug]["pos"], forward_sources=len(srcs),
                                   forward_mentions_proposal=sum(len(s["mentions_later"]) for s in srcs),
                                   symbols_from_later_notes=sorted(later, key=lambda t: (DOC[t["set_at"]["doc"]]["pos"], t["set_at"]["line"] or 0)),
                                   symbols_later_in_same_note=same, symbols_unplaced=other)
    return out

if __name__ == "__main__":
    o = build()
    for n, d in o["notes"].items():
        print(n, d["forward_sources"], d["forward_mentions_proposal"], len(d["symbols_from_later_notes"]), len(d["symbols_later_in_same_note"]), len(d["symbols_unplaced"]))
        for t in d["symbols_from_later_notes"][:4]:
            print("   ", t["symbol"], "->", t["set_at"]["doc"], t["set_at"]["number"], t["set_at"]["line"])
