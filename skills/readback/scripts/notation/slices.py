"""Split the checker's findings by chapter, for one agent per chapter (references/notation.md, "Running it with agents").

    rb.py notation slices [--out DIR]

Reads dag.json and violations.json; writes <out>/slices/<chapter>.json = {"chapter", "title", "notes": [slugs in reading
order], "counts", "items": [{"invariant", ...the checker's item...}]}, and <out>/slices/index.json (the sizes). An item
belongs to the chapter of its note (`chapter`, `doc`, or the notes it names); an item that spans chapters is in each of
them. The slice of a chapter is what its agent reads, with the notes' notation lists: a few thousand tokens instead of the
whole graph. Standard library only.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter

from . import config as _config

SECTIONS = (("I2", "I2_defined_before_use"), ("I3", "I3_omitted_arguments"), ("I4", "I4_one_meaning"), ("I5", "I5_slots"),
            ("I1", "I1_acyclic"))


def _docs_of(item: dict) -> set:
    out = set()
    for k in ("doc",):
        if item.get(k):
            out.add(item[k])
    for k in ("notes", "docs"):
        for x in item.get(k) or []:
            out.add(x["doc"] if isinstance(x, dict) else x)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="notation slices", description=__doc__.split("\n\n")[0])
    _config.add_arguments(ap)
    a = ap.parse_args(argv)
    cfg = _config.load(a)
    d = cfg.out
    dag = json.loads((d / "dag.json").read_text(encoding="utf-8"))
    vio = json.loads((d / "violations.json").read_text(encoding="utf-8"))
    chapter_of = {x["doc"]: x["chapter"] for x in dag["docs"]}
    slices = {c["id"]: {"chapter": c["id"], "title": c["title"], "notes": list(c["docs"]), "items": []} for c in dag["chapters"]}
    for tag, key in SECTIONS:
        sec = vio.get(key) or {}
        lists = [sec["items"]] if "items" in sec else [v["items"] for v in sec.values() if isinstance(v, dict) and "items" in v]
        for items in lists:
            for it in items:
                chs = {chapter_of.get(x) for x in _docs_of(it)} | ({it["chapter"]} if isinstance(it.get("chapter"), str) else set())
                for ch in chs & set(slices):
                    slices[ch]["items"].append(dict(it, invariant=tag))
    out = d / "slices"
    out.mkdir(parents=True, exist_ok=True)
    index = {}
    for ch, s in slices.items():
        s["counts"] = dict(Counter(f'{i["invariant"]}: {i.get("kind")}' for i in s["items"]))
        (out / f"{ch}.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        index[ch] = {"notes": len(s["notes"]), "items": len(s["items"]), "bytes": (out / f"{ch}.json").stat().st_size}
    (out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print("slices: " + ", ".join(f"{ch}: {v['items']} items ({v['bytes'] // 1024} KiB)" for ch, v in index.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
