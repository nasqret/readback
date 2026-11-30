"""The light layer of the reading edition: short forms of the notation, each introduced by a numbered convention.

Imported by reading_build.py (`rb.py reading --light`); nothing here writes. Every path comes from a reading_tex.Layout;
the decisions that are the project's (which symbols are written in full whatever the table says) are DATA in
book/reading/light-policy.json ("written_in_full"), not code. The letter table is documented in references/reading.md.

What it does, for one note (the copy in build/light/notes/<slug>/, never the note itself):

* reads the letter table (book/notation/phase3/letter-table.json: the conventions of the owner's letter table, with their light
  forms) and, for every convention that names the note, every light form whose status is "licensed" (or
  "licensed-after-rename", but only when the note's own macro already has the table's full form) and that the table
  does not withhold in this note (withheld_notes);
* finds the note's macro for the form: the note's own \\newcommand lines and those of data.tex and of the note's
  other macro files make a registry (name, number of slots, body); a form is matched by the body of a macro (the
  table's full form with the slots as #1, #2, ..., or with the objects written out, as in V.1), and, for the forms
  with a Lean name, by the notation of the declaration in spec.json;
* writes light-layer.tex: for each macro matched, an override that prints the light form, as a link to the
  convention's anchor, exactly when (1) the position in the note (section and theorem counter) is in the scope of
  the convention and (2) every slot that the light form drops holds, literally (expl3 \\tl_if_eq:nnTF, no expansion),
  the object that the convention fixes (D, P, \\mu, ...); otherwise the original macro is called, so that every
  argument is still received and D', D_1, \\mathcal D keep the full form;
* writes the block "Conventions of this edition" that opens the note after its title: for every convention in
  force in the note its number, its scope, the objects it fixes, and its light forms with their full forms, the
  full forms being the note's own macros called with the fixed objects;
* at run time every printed light form and every full form that an override passed through is written to
  <slug>.lightlog (section, theorem counter, page), which check (a)-(d) of build_reading.py read.
"""
from collections import Counter
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reading_tex import Layout  # noqa: E402

ENVS = ("theorem", "lemma", "proposition", "corollary", "definition", "setting", "remark", "example")
ACTIVE = ("licensed", "licensed-after-rename", "licensed/licensed-after-rename")
GREEK = {"α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\varepsilon", "ζ": r"\zeta", "η": r"\eta",
         "θ": r"\theta", "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi",
         "π": r"\pi", "ρ": r"\rho", "σ": r"\sigma", "τ": r"\tau", "φ": r"\varphi", "χ": r"\chi", "ψ": r"\psi",
         "ω": r"\omega", "ϑ": r"\vartheta", "ℓ": r"\ell", "ϱ": r"\varrho", "Φ": r"\Phi", "Ψ": r"\Psi", "Θ": r"\Theta"}
SUBS = {"₀": "_0", "₁": "_1", "₂": "_2"}


# ---------------------------------------------------------------------------------------------- TeX scanning
def strip_comments(s: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", s)


def match_brace(s: str, i: int) -> int | None:
    depth, j, n = 0, i, len(s)
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return None


def norm(t: str) -> str:
    """A form without white space (and without the thin spaces \\, \\; \\! \\ ), for comparisons."""
    t = re.sub(r"\\[,;:! ]", "", t)
    return re.sub(r"\s+", "", t)


def cs_names(t: str) -> list[str]:
    return sorted(set(re.findall(r"\\([A-Za-z@]+)", t)))


def parse_newcommands(text: str) -> dict[str, dict]:
    """name -> {n, body} for the \\newcommand{\\x}[n]{body} (and \\renewcommand, \\providecommand) of a text.
    A command with an optional argument, or defined in another way, is not listed."""
    out = {}
    for m in re.finditer(r"\\(?:re|provide)?newcommand\*?\s*\{?\\([A-Za-z@]+)\}?\s*(?:\[(\d)\])?\s*(\[[^\]]*\])?\s*\{", text):
        if m.group(3):
            continue
        j = match_brace(text, m.end() - 1)
        if j is None:
            continue
        out[m.group(1)] = {"n": int(m.group(2) or 0), "body": text[m.end():j]}
    return out


def scan_note(L: Layout, slug: str) -> dict:
    """Macros, positions and the first use of the macros of a note."""
    texts = [p.read_text(encoding="utf-8", errors="replace") for p in L.note_files(slug)]
    macros = {}
    for t in texts:
        macros.update(parse_newcommands(strip_comments(t)))
    tex = strip_comments(texts[-1])
    body = tex.partition("\\begin{document}")[2]
    # positions: (section, theorem counter) of every theorem-like environment and of every \sect
    pos, sec, thm = [], 0, 0
    labels = {}
    for m in re.finditer(r"\\sect\{|\\begin\{(" + "|".join(ENVS) + r")\}|\\label\{([^}]*)\}", body):
        if m.group(0) == "\\sect{":
            sec += 1
            thm = 0
            pos.append(("section", sec, 0, m.start()))
        elif m.group(1):
            thm += 1
            pos.append((m.group(1), sec, thm, m.start()))
        else:
            labels.setdefault(m.group(2), (sec, thm))
    uses = {}
    for name in macros:
        uses[name] = len(re.findall(r"\\" + re.escape(name) + r"(?![A-Za-z@])", body))
    return {"macros": macros, "body": body, "positions": pos, "labels": labels, "uses": uses, "sections": sec}


def env_name(scan: dict, sec: int, thm: int) -> str | None:
    for kind, s, t, _ in scan["positions"]:
        if (s, t) == (sec, thm) and kind != "section":
            return kind.capitalize()
    return None


# ---------------------------------------------------------------------------------------------- the table
def load_table(L: Layout) -> dict:
    return json.loads(L.table.read_text(encoding="utf-8"))


def load_conventions(L: Layout) -> dict:
    return json.loads(L.light_conventions.read_text(encoding="utf-8")) if L.light_conventions.exists() else {}


def load_policy(L: Layout) -> dict:
    return json.loads(L.light_policy.read_text(encoding="utf-8")) if L.light_policy.exists() else {}


def written_in_full(policy: dict, lf: dict) -> str | None:
    """The reason, when the policy says that this form is written in full whatever the table says. In
    light-policy.json: {"written_in_full": {"why": "...", "forms": ["E(P,\\mu)", ...], "contains": ["E({P},{\\mu})"],
    "lean": ["Parameters.E"]}}; forms are compared without white space and thin spaces (norm)."""
    w = policy.get("written_in_full") or {}
    n = norm(lf["full"])
    if (n in {norm(x) for x in w.get("forms", [])} or any(norm(x) in n for x in w.get("contains", []))
            or (lf.get("lean") and lf["lean"] in w.get("lean", []))):
        return w.get("why") or "written in full by a decision of the owner"
    return None


def tex_of_name(n: str) -> str:
    """A name of a Lean argument or of a slot, as TeX (Greek letters, subscripts)."""
    for k, v in SUBS.items():
        n = n.replace(k, v)
    return "".join((GREEK[ch] + " ") if ch in GREEK else ch for ch in n).strip()


def slots_in(t: str) -> list[int]:
    return sorted({int(x) for x in re.findall(r"#(\d)", t)})


def literal_for(conv: dict, lf: dict, k_index: int, n_dropped: int, name: str | None, taken: set, hints: dict | None = None) -> str | None:
    """The object that a slot dropped by the form holds: the TeX of the convention's fixed object that the argument
    stands for (the name of the Lean argument, or, when only the slot is known, the fixed objects in order; a
    hint of light-conventions.json names the object for an argument whose name is not its letter)."""
    fixes = [f for f in conv["fixes"] if isinstance(f, str) and len(f) <= 24 and " " not in f.strip()]
    if name and hints and name in hints:
        return hints[name]
    if name:
        cand = tex_of_name(name)
        if cand in fixes:
            return cand
        if name in fixes:
            return name
        rest = [f for f in fixes if f not in taken and f not in [tex_of_name(x) for x in (lf.get("full_args") or [])]]
        if len(rest) == 1:
            return rest[0]
        return None
    if len(fixes) == 1:
        return fixes[0]
    if n_dropped == len(fixes):
        return fixes[k_index]
    return fixes[0] if fixes else None


def split_top(s: str) -> list[str]:
    """s split at the commas that are not inside braces, parentheses or brackets."""
    out, cur, depth, i = [], "", 0, 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            cur += s[i:i + 2]
            i += 2
            continue
        if c in "{([":
            depth += 1
        elif c in "})]":
            depth -= 1
        if c == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    out.append(cur)
    return out


def drop_slot(body: str, k: int) -> str | None:
    """The template `body` of a macro without slot #k, when that is unambiguous: #k stands alone as an item of a
    subscript or superscript group (X_{#k,#j} -> X_{#j}, X_{#k} -> X), of a parenthesis (X(#k,#j) -> X(#j), X(#k) -> X),
    or as an unbraced subscript (X_#k -> X). Anything else (the slot inside a larger expression, a text argument, a
    left-right pair of parentheses, a slot that occurs twice) gives None."""
    tok = "#%d" % k
    if len(re.findall(re.escape(tok) + r"(?!\d)", body)) != 1:
        return None
    i = body.index(tok)
    if i > 0 and body[i - 1] in "_^" and not (i > 1 and body[i - 2] == "\\"):
        out = body[:i - 1] + body[i + len(tok):]
        return out.strip() or None
    stack, groups, j = [], [], 0
    while j < len(body):
        c = body[j]
        if c == "\\":
            j += 2
            continue
        if c in "{(":
            stack.append((j, c))
        elif c in "})" and stack:
            o, oc = stack.pop()
            if (oc, c) in (("{", "}"), ("(", ")")):
                groups.append((o, j, oc))
        j += 1
    inner = [g for g in groups if g[0] < i < g[1]]
    if not inner:
        return None
    o, c, kind = min(inner, key=lambda g: g[1] - g[0])
    items = split_top(body[o + 1:c])
    idx = [n for n, it in enumerate(items) if it.replace("\\,", "").strip() == tok]
    if len(idx) != 1:
        return None
    rest = [it for n, it in enumerate(items) if n != idx[0]]
    if kind == "{":
        if o == 0 or body[o - 1] not in "_^":
            return None
        start = o - 1
    else:
        if body[max(0, o - 5):o] == "\\left":
            return None
        start = o
    if rest:
        new = body[:o + 1] + ",".join(rest) + body[c:]
    else:
        new = body[:start] + body[c + 1:]
    new = new.strip()
    return new or None


def specificity(a: dict):
    """More slots fixed beats fewer; then a narrower scope beats a wider one."""
    return (len(a["lit"]), -sum(hi - lo for lo, hi in a["ranges"]))


def subtract(ranges, cut):
    """The intervals of `ranges` without the intervals of `cut` (closed integer intervals)."""
    out = []
    for lo, hi in ranges:
        parts = [(lo, hi)]
        for c0, c1 in cut:
            nxt = []
            for a, b in parts:
                if c1 < a or c0 > b:
                    nxt.append((a, b))
                    continue
                if a < c0:
                    nxt.append((a, c0 - 1))
                if c1 < b:
                    nxt.append((c1 + 1, b))
            parts = nxt
        out += parts
    return out


def static_count(scan: dict, a: dict) -> int:
    """How many calls of the macro in the source of the note, inside the scope of the alternative, hold the fixed
    objects in the dropped slots (a count of the text, by brace matching, without expanding anything): the number
    that the PDF should show if no macro is used inside another one."""
    body = scan["body"]
    marks = sorted([(0, 0)] + [(sec * 1000 + thm, pos) for kind, sec, thm, pos in scan["positions"]])
    total = 0
    for lo, hi in a["ranges"]:
        start = next((p for c, p in marks if c >= lo), len(body)) if lo > 0 else 0
        end = next((p for c, p in marks if c > hi), len(body))
        for m in re.finditer(r"\\" + re.escape(a["macro"]) + r"(?![A-Za-z@])", body[start:end]):
            i = start + m.end()
            args = []
            for _ in range(a["n"]):
                while i < len(body) and body[i] in " \n\t":
                    i += 1
                if i >= len(body) or body[i] != "{":
                    break
                j = match_brace(body, i)
                if j is None:
                    break
                args.append(re.sub(r"\s+", "", body[i + 1:j]))
                i = j + 1
            if len(args) == a["n"] and all(args[k - 1] == re.sub(r"\s+", "", v) for k, v in a["lit"].items()):
                total += 1
    return total


def removed_for(lf: dict, note: str):
    """The arguments that the table says this light form removes in the note (None: the table gives only a total
    for several notes)."""
    if lf.get("by_note") and note in lf["by_note"]:
        return lf["by_note"][note]
    if len(lf.get("notes") or []) == 1:
        return lf.get("removed")
    return None


def substitute_slots(light: str, lits: dict) -> str | None:
    """light with the first occurrence of each literal in lits (slot -> TeX text) replaced by its slot #k, all at
    once (so that a replacement is never searched again); None if a literal does not occur."""
    spans = []
    for k, v in sorted(lits.items()):
        pat = re.compile(r"(?<![A-Za-z\\])" + re.escape(v) + r"(?![A-Za-z])")
        hit = None
        for m in pat.finditer(light):
            if all(m.end() <= a or m.start() >= b for a, b, _ in spans):
                hit = m
                break
        if hit is None:
            return None
        spans.append((hit.start(), hit.end(), k))
    out = light
    for a, b, k in sorted(spans, reverse=True):
        out = out[:a] + "#%d" % k + out[b:]
    return out


def match_form(conv: dict, lf: dict, note: str, scan: dict, spec: dict, hints: dict | None = None) -> dict:
    """Match one light form to a macro of the note. Returns {'ok': True, ...} or {'ok': False, 'why': ...}."""
    full, light = lf["full"], lf["light"]
    if "\\text{" in full or "\\text{" in light:
        return {"ok": False, "why": "a phrase (it contains words), not a symbol: kept in full"}
    macros = scan["macros"]
    template = "#" in full
    names = list(lf.get("full_args") or [])
    # 1. candidates by the body
    cands = []
    kind = None
    if template:
        for name, m in macros.items():
            if m["n"] == len(slots_in(full)) and norm(m["body"]) == norm(full):
                cands.append(name)
        kind = "body"
    else:
        for name, m in macros.items():
            if m["n"] == 0:
                continue
            pat = re.escape(norm(m["body"]))
            seen_slots: set = set()

            def _slot(mm, seen=seen_slots):
                k = mm.group(1)
                if k in seen:
                    return "(?P=s%s)" % k
                seen.add(k)
                return "(?P<s%s>[^{},()]+?)" % k
            pat = re.sub(r"\\#(\d)", _slot, pat)
            mm = re.fullmatch(pat, norm(full))
            if mm and len(set(re.findall(r"#(\d)", m["body"]))) == m["n"]:
                cands.append((name, {int(k[1:]): v for k, v in mm.groupdict().items()}))
        kind = "literal"
    if not cands and lf["status"] == "licensed" and lf.get("lean"):
        # 2. by the Lean name: the notation of the declaration in spec.json
        last = lf["lean"].split(".")[-1]
        for d in spec.get("declarations", []):
            nt = d.get("notation") or {}
            if "macro" not in nt or nt["macro"] not in macros:
                continue
            if d["name"].split(".")[-1] == last or d["name"] == lf["lean"]:
                m = macros[nt["macro"]]
                nslots = len(slots_in(full)) if template else len(names) or len(nt.get("slots", []))
                if m["n"] == nslots and (not names or len(names) == m["n"]):
                    cands.append(nt["macro"] if template else (nt["macro"], None))
                    kind = "lean"
        if kind == "lean" and not template:
            kind = "lean-literal"
    if not cands:
        return {"ok": False, "why": "no macro of the note has this form (the note's current notation differs from the table's, or the rename is not applied yet)"}
    out = []
    for c in cands:
        if isinstance(c, tuple):
            name, lits = c
        else:
            name, lits = c, None
        m = macros[name]
        n = m["n"]
        if template:
            sl = slots_in(full)
            kept = set(slots_in(light))
            dropped = [k for k in sl if k not in kept]
            if not dropped:
                return {"ok": False, "why": "the light form drops no slot"}
            dn = [x for x in (lf.get("dropped") or []) if isinstance(x, str)]
            if lf.get("dropped") and all(isinstance(x, int) for x in lf["dropped"]):
                dn = [None] * len(dropped)
            elif len(dn) != len(dropped):
                dn = [None] * len(dropped)
            lit = {}
            taken: set = set()
            for i, k in enumerate(dropped):
                L = literal_for(conv, lf, i, len(dropped), dn[i], taken, hints)
                if L is None:
                    return {"ok": False, "why": f"the object that slot #{k} stands for is not determined"}
                taken.add(L)
                lit[k] = L
            light_body = light
            free = {k: None for k in sl if k in kept}
            for i, nm in enumerate(names):
                if i + 1 in free:
                    free[i + 1] = tex_of_name(nm)
        else:
            kept_slots = []
            lit = {}
            if lits is None:
                # a form written with its objects (as in V.1), whose macro is found through the Lean name: the slots
                # are those of the Lean arguments; a dropped argument holds the object that the convention fixes, a
                # free one is the letter of its name in the light form
                dn = [x for x in (lf.get("dropped") or []) if isinstance(x, str)]
                if not names or len(names) != n or not dn:
                    return {"ok": False, "why": "a form written with its objects whose macro is found only by the Lean name, and the arguments are not named"}
                lits = {}
                taken: set = set()
                for i, nm in enumerate(names):
                    k = i + 1
                    if nm in dn:
                        L = literal_for(conv, lf, dn.index(nm), len(dn), nm, taken, hints)
                        if L is None:
                            return {"ok": False, "why": f"the object that the argument {nm} stands for is not determined"}
                        taken.add(L)
                        lits[k] = L
                        lit[k] = L
                    else:
                        v = tex_of_name(nm)
                        if not re.search(r"(?<![A-Za-z\\])" + re.escape(v) + r"(?![A-Za-z])", light):
                            return {"ok": False, "why": f"the free argument {nm} does not occur in the light form"}
                        lits[k] = v
                        kept_slots.append(k)
            else:
                for k, v in sorted(lits.items()):
                    if re.search(r"(?<![A-Za-z\\])" + re.escape(v) + r"(?![A-Za-z])", light):
                        kept_slots.append(k)
                    else:
                        lit[k] = v
            if not lit:
                return {"ok": False, "why": "the light form drops no slot"}
            light_body = substitute_slots(light, {k: lits[k] for k in kept_slots})
            if light_body is None:
                return {"ok": False, "why": "a free argument of the form is not found in the light form"}
            free = {k: lits[k] for k in kept_slots}
        # the placeholders of the free slots in the block: the Lean/spec names, else the literal, else a dot
        slotnames = []
        for d in spec.get("declarations", []):
            nt = d.get("notation") or {}
            if nt.get("macro") == name:
                slotnames = [tex_of_name(s) for s in nt.get("slots", [])]
        place = {}
        for k in free:
            v = free[k] or (slotnames[k - 1] if len(slotnames) >= k else None)
            place[k] = v if v and re.fullmatch(r"[A-Za-z]+|\\[A-Za-z]+( ?_\d)?|[A-Za-z]_\d", v) else r"\cdot"
        if any(int(x) > n for x in re.findall(r"#(\d)", light_body)):
            return {"ok": False, "why": "the light form uses more slots than the macro has"}
        out.append({"ok": True, "macro": name, "n": n, "lit": lit, "light_body": light_body, "free": place,
                    "kind": kind, "template": template})
    return {"ok": True, "cands": out}


# ---------------------------------------------------------------------------------------------- scopes
def level_class(level: str) -> str:
    lv = (level or "").lower()
    if lv.startswith("statement"):
        return "statement"
    return "other"


def load_scopes(L: Layout) -> dict:
    return json.loads(L.light_scopes.read_text(encoding="utf-8")) if L.light_scopes.exists() else {}


def ranges_for(conv: dict, note: str, scan: dict, scopes: dict) -> tuple[list[tuple[int, int]] | None, str]:
    """The ranges (lo, hi) of the position code section*1000+theorem in which the convention is in force in the
    note, and a description; None when the scope is a statement and cannot be followed mechanically."""
    spec = (scopes.get(conv["id"]) or {}).get(note) or (scopes.get(conv["id"]) or {}).get("*")
    if spec is None:
        if level_class(conv["level"]) == "statement":
            return None, "the scope is a statement or a proof (not followed mechanically; no light form is printed)"
        return [(0, 999999)], "whole"
    if spec == "none":
        return [], "none"
    if spec == "statement":
        return None, "the scope is a statement or a proof (not followed mechanically; no light form is printed)"
    if spec.get("all"):
        return [(0, 999999)], "whole"
    if "from" in spec:
        s, t = (int(x) for x in spec["from"].split("."))
        return [(s * 1000 + t, 999999)], "from %d.%d" % (s, t)
    if "sections" in spec:
        rs = []
        for s in spec["sections"]:
            rs.append((s * 1000, s * 1000 + 999))
        return rs, "sections %s" % spec["sections"]
    if "sections_range" in spec:
        a, b = spec["sections_range"]
        return [(a * 1000, b * 1000 + 999)], "sections %d-%d" % (a, b)
    return [(0, 999999)], "whole"


def scope_phrase(conv: dict, how: str, ranges, scan: dict) -> str:
    chap = conv["id"].split(".")[0]
    chapter_level = (conv["level"] or "").lower().startswith("chapter") or (conv["level"] or "").lower().startswith("unit")
    if how == "whole":
        return ("Throughout Chapter %s, and so in the whole of this note" % chap) if (conv["level"] or "").lower().startswith("chapter") \
            else "Throughout this note"
    if how.startswith("from"):
        s, t = (int(x) for x in how.split()[1].split("."))
        kind = env_name(scan, s, t) or "the item"
        who = "In this note, from %s %d.%d on" % (kind, s, t) if env_name(scan, s, t) else "In this note, from item %d.%d on" % (s, t)
        return who
    secs = sorted({r[0] // 1000 for r in ranges})
    if len(secs) == 1:
        return "In Section %d" % secs[0]
    if secs == list(range(secs[0], secs[-1] + 1)):
        return "In Sections %d to %d" % (secs[0], secs[-1])
    return "In Sections " + ", ".join(str(x) for x in secs[:-1]) + " and %d" % secs[-1]


# ---------------------------------------------------------------------------------------------- the layer
def conv_key(cid: str) -> str:
    return cid


def build_for_note(L: Layout, slug: str, T: dict, scopes: dict, ctext: dict, policy: dict | None = None) -> dict:
    """Everything the light build needs for one note: layer text, block text and the facts for the report."""
    policy = policy or {}
    scan = scan_note(L, slug)
    spec = json.loads((L.notes / slug / "spec.json").read_text(encoding="utf-8"))
    info = {"slug": slug, "conventions": [], "forms": [], "inactive": []}
    alts: dict[str, list] = {}
    blocks = []
    serial = 0
    for conv in T["conventions"]:
        if slug not in conv["notes"]:
            continue
        ranges, how = ranges_for(conv, slug, scan, scopes)
        if how == "none":
            continue
        cinfo = {"id": conv["id"], "level": conv["level"], "kind": conv["kind"], "scope": how, "forms_active": 0,
                 "stated": False}
        entries = []
        if conv["kind"] == "meaning_only":
            cinfo["stated"] = True
            info["conventions"].append(cinfo)
            blocks.append((conv, how, ranges, entries))
            continue
        for lf in conv["light_forms"]:
            rec = {"conv": conv["id"], "full": lf["full"], "light": lf["light"], "status": lf["status"],
                   "removed_note": removed_for(lf, slug), "dropped": lf.get("dropped")}
            withheld = set(lf.get("withheld_notes") or [])
            if slug not in (lf.get("notes") or conv["notes"]):
                continue
            if lf["status"] not in ACTIVE:
                rec["why"] = "status: " + lf["status"]
                info["inactive"].append(rec)
                continue
            full_reason = written_in_full(policy, lf)
            if full_reason:
                rec["why"] = "decision (owner): " + full_reason
                info["inactive"].append(rec)
                continue
            if slug in withheld:
                rec["why"] = "withheld in this note (decision or default)"
                info["inactive"].append(rec)
                continue
            if ranges is None:
                rec["why"] = how
                info["inactive"].append(rec)
                continue
            mt = match_form(conv, lf, slug, scan, spec, (ctext.get(conv["id"]) or {}).get("args"))
            if isinstance(mt, dict) and not mt.get("ok"):
                rec["why"] = mt["why"]
                info["inactive"].append(rec)
                continue
            if lf["status"] != "licensed" and mt["cands"][0]["kind"] not in ("body", "literal"):
                rec["why"] = "licensed only after the rename, and the note's macro does not have the table's full form yet"
                info["inactive"].append(rec)
                continue
            for ci, cand in enumerate(mt["cands"]):
                nm = cand["macro"]
                serial += 1
                key = "%s/%d" % (conv["id"], serial)
                a = {"key": key, "conv": conv["id"], "macro": nm, "n": cand["n"], "lit": cand["lit"],
                     "body": cand["light_body"], "free": cand["free"], "ranges": ranges, "full": lf["full"],
                     "light": lf["light"], "kind": cand["kind"], "uses": scan["uses"].get(nm, 0)}
                alts.setdefault(nm, []).append(a)
                info["forms"].append({k: a[k] for k in ("key", "conv", "macro", "kind", "uses", "full", "light")}
                                     | {"dropped_slots": len(cand["lit"]), "removed_note": removed_for(lf, slug),
                                        "alias": ci > 0, "static_uses": static_count(scan, a)})
                entries.append(a)
            cinfo["forms_active"] += 1
        cinfo["stated"] = bool(entries)
        info["conventions"].append(cinfo)
        if entries:
            blocks.append((conv, how, ranges, entries))
    # two light forms of one macro for the same full form with different short forms, in force together (as V.1 and
    # V.2 for E(P, mu): the first drops P, the second mu), are a conflict of the table: where both are in force
    # neither is printed (the symbol stays in full there)
    for nm, lst in list(alts.items()):
        newl = []
        for a in lst:
            ranges = a["ranges"]
            lost = []
            for b in lst:
                if b is a or b["conv"] == a["conv"] or b["full"] != a["full"] or b["body"] == a["body"] or norm(b["light"]) == norm(a["light"]):
                    continue
                inter = [(max(x0, y0), min(x1, y1)) for x0, x1 in a["ranges"] for y0, y1 in b["ranges"] if max(x0, y0) <= min(x1, y1)]
                if inter:
                    # the more specific convention wins: the one that fixes more slots, else the narrower scope; with
                    # no difference neither is printed where both are in force
                    sa, sb = specificity(a), specificity(b)
                    if sa > sb:
                        info.setdefault("conflicts", []).append({"key": a["key"], "conv": a["conv"], "full": a["full"], "with": [b["conv"]], "resolved": "wins: " + a["conv"]})
                        continue
                    lost.append((b["conv"], inter))
                    ranges = subtract(ranges, inter)
                    if sb > sa:
                        info.setdefault("conflicts", []).append({"key": a["key"], "conv": a["conv"], "full": a["full"], "with": [b["conv"]], "resolved": "loses to " + b["conv"]})
                        lost.pop()
                    else:
                        info.setdefault("conflicts", []).append({"key": a["key"], "conv": a["conv"], "full": a["full"], "with": [b["conv"]], "resolved": "neither printed"})
            a = dict(a, ranges=ranges)
            if not ranges:
                info["inactive"].append({"conv": a["conv"], "full": a["full"], "light": a["light"], "status": "licensed",
                                         "why": "conflict: a more specific (or equally specific) convention in force gives this symbol another short form",
                                         "removed_note": None})
                info["forms"] = [f for f in info["forms"] if f["key"] != a["key"]]
                continue
            newl.append(a)
        # a repeated form (the same short form from two conventions): the first one is printed
        keep = []
        for a in newl:
            if any(b["lit"] == a["lit"] and b["body"] == a["body"] for b in keep):
                info["forms"] = [f for f in info["forms"] if f["key"] != a["key"]]
                continue
            keep.append(a)
        if keep:
            alts[nm] = keep
        else:
            del alts[nm]

    # ---- the rules: a convention that says "every symbol defined as a function of the fixed object is written without
    # it" is expanded over the macros of the note: the light form drops the slot from the macro's template, where that is
    # unambiguous (drop_slot); the others stay in full and are counted by reason
    skipped = Counter()
    for conv in T["conventions"]:
        spec_r = (ctext.get(conv["id"]) or {}).get("rule")
        if not spec_r or slug not in conv["notes"] or conv["kind"] != "drops_arguments":
            continue
        ranges, how = ranges_for(conv, slug, scan, scopes)
        if not ranges:
            continue
        listed_light = {re.sub(r"\s+", "", lf["light"]) for lf in conv["light_forms"]}
        forbid = {norm(x) for x in spec_r.get("forbid_bodies", [])}
        cand = []
        for nm, m in scan["macros"].items():
            if m["n"] < 1 or nm in alts:
                continue
            for kslot in range(1, m["n"] + 1):
                if "#%d" % kslot not in m["body"]:
                    continue
                for L in spec_r["literals"]:
                    a = {"key": "", "conv": conv["id"], "macro": nm, "n": m["n"], "lit": {kslot: L}, "ranges": ranges}
                    st = static_count(scan, a)
                    if not st:
                        continue
                    nb = drop_slot(m["body"], kslot)
                    if norm(m["body"]) in forbid:
                        skipped["kept in full by a decision of the owner (E(D), w_D(tau))"] += st
                        continue
                    if nb is None:
                        skipped["the notation's structure does not make the short form unambiguous"] += st
                        continue
                    flat = re.sub(r"\s+", "", nb)
                    if re.fullmatch(r"(\\[A-Za-z]+|[A-Za-z])(\{[A-Za-z]\})?", flat) and flat not in listed_light:
                        skipped["a bare letter that the table does not license (it may be a local letter)"] += st
                        continue
                    a.update(body=nb, full=m["body"], light=nb, kind="rule", uses=scan["uses"].get(nm, 0), static=st,
                             free={j: r"\cdot" for j in range(1, m["n"] + 1) if j != kslot}, rule=True)
                    cand.append(a)
        # two different notations that would get the same short form are ambiguous: neither is abbreviated
        byform = {}
        for a in cand:
            byform.setdefault(re.sub(r"#\d", "#", re.sub(r"\s+", "", a["body"])), []).append(a)
        explicit = {re.sub(r"#\d", "#", re.sub(r"\s+", "", a["body"])) for v in alts.values() for a in v}
        keep = []
        for key_, grp in byform.items():
            if len({norm(g["full"]) for g in grp}) > 1 or key_ in explicit:
                for g in grp:
                    skipped["two notations would get the same short form"] += g["static"]
                continue
            keep += grp
        for a in keep:
            serial += 1
            a["key"] = "%s/r%d" % (conv["id"], serial)
            alts.setdefault(a["macro"], []).append(a)
            info["forms"].append({"key": a["key"], "conv": a["conv"], "macro": a["macro"], "kind": "rule", "uses": a["uses"],
                                  "full": a["full"], "light": a["light"], "dropped_slots": 1, "removed_note": None,
                                  "alias": False, "static_uses": a["static"], "rule": True})
            for bl in blocks:
                if bl[0]["id"] == conv["id"]:
                    bl[3].append(a)
                    break
            else:
                blocks.append((conv, how, ranges, [a]))
        info["rule_made"] = info.get("rule_made", 0) + len(keep)
        if keep:
            for ci in info["conventions"]:
                if ci["id"] == conv["id"]:
                    ci["stated"] = True
                    break
    info["rule_skipped"] = dict(skipped)
    alive = {a["key"]: a for v in alts.values() for a in v}
    blocks = [(c, h, r, [alive[e["key"]] for e in en if e["key"] in alive]) for c, h, r, en in blocks]
    blocks = [b for b in blocks if b[0]["kind"] == "meaning_only" or b[3]]
    info["layer"], info["block"] = layer_text(slug, scan, alts, blocks, ctext, scopes)
    info["alts"] = {k: v for k, v in alts.items()}
    info["ranges"] = {c["id"]: ranges_for(c, slug, scan, scopes)[0] for c in T["conventions"] if slug in c["notes"]}
    return info


def lit_args(a: dict, with_free: bool = True) -> str:
    out = []
    for k in range(1, a["n"] + 1):
        out.append("{%s}" % (a["lit"][k] if k in a["lit"] else a["free"].get(k, r"\cdot")))
    return "".join(out)


def short_form(a: dict) -> str:
    body = a["body"]
    for k in range(1, a["n"] + 1):
        val = a["lit"].get(k) or a["free"].get(k, r"\cdot")
        body = body.replace("#%d" % k, "{%s}" % val)
    return body


def full_form(a: dict) -> str:
    return "\\csname lt@o@%s\\endcsname%s" % (a["macro"], lit_args(a))


_ROMAN = {r: i + 1 for i, r in enumerate(["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV",
                                         "XV", "XVI", "XVII", "XVIII", "XIX", "XX"])}


def _conv_order(cid: str):
    ch, _, num = cid.partition(".")
    m = re.match(r"(\d+)(.*)", num)
    return (_ROMAN.get(ch, 9), int(m.group(1)) if m else 0, m.group(2) if m else "")


def layer_text(slug: str, scan: dict, alts: dict, blocks: list, ctext: dict, scopes: dict) -> tuple[str, str]:
    L = ["% generated by reading_light.py for the light edition of the note " + slug + "; do not edit",
         "\\makeatletter",
         "\\newwrite\\lt@log\\immediate\\openout\\lt@log=\\jobname.lightlog",
         "\\ExplSyntaxOn",
         "\\cs_new_eq:NN \\ltIfEq \\tl_if_eq:nnTF",
         "\\cs_new:Npn \\lt_pos: { \\int_eval:n { \\value{section}*1000 + \\value{theorem} } }",
         "\\cs_new:Npn \\ltScope #1 { \\use:c { ltscope@ #1 } }",
         "\\ExplSyntaxOff",
         # a record of a light form printed (L) and of a full form that an override passed through (F)
         "\\newcommand{\\ltLog}[3]{\\begingroup\\edef\\lt@x{\\noexpand\\write\\lt@log{L|#1|#2|\\the\\value{section}|\\the\\value{theorem}|\\noexpand\\thepage|\\detokenize{#3}}}\\lt@x\\endgroup}",
         "\\newcommand{\\ltLogF}[1]{\\begingroup\\edef\\lt@x{\\noexpand\\write\\lt@log{F|#1|\\the\\value{section}|\\the\\value{theorem}|\\noexpand\\thepage}}\\lt@x\\endgroup}",
         # (written when the page is shipped out: a symbol in a branch of \mathchoice that is not set is not counted)
         "\\newif\\iflt@in",
         "\\newcommand{\\ltPrint}[3]{{\\lt@intrue\\ltLog{#1}{#2}{#3}\\hyperlink{lc:#1}{\\ensuremath{#3}}}}",
         "\\newcommand{\\ltNote}[1]{\\immediate\\write\\lt@log{#1}}"]
    for cid, ranges in sorted((a["key"], a["ranges"]) for v in alts.values() for a in v):
        expr = " || ".join("( \\int_compare_p:nNn { \\lt_pos: } > { %d } && \\int_compare_p:nNn { \\lt_pos: } < { %d } )"
                           % (lo - 1, hi + 1) for lo, hi in ranges)
        L += ["\\ExplSyntaxOn",
              "\\cs_new:cpn { ltscope@%s } #1#2 { \\bool_if:nTF { %s } {#1} {#2} }" % (cid, expr),
              "\\ExplSyntaxOff"]
    # the light forms must only use commands that the note defines: a guard at load time
    for nm, lst in sorted(alts.items()):
        for a in lst:
            need = " ".join("\\" + c for c in cs_names(a["body"]))
            if need:
                L.append("\\@tfor\\lt@c:=%s\\do{\\expandafter\\ifdefined\\lt@c\\else\\expandafter\\gdef\\csname lt@bad@%s\\endcsname{}"
                         "\\immediate\\write\\lt@log{B|%s|\\expandafter\\string\\lt@c}\\fi}" % (need, a["key"], a["key"]))
    for nm, lst in sorted(alts.items()):
        n = lst[0]["n"]
        params = "".join("#%d" % k for k in range(1, n + 1))
        passed = "".join("{#%d}" % k for k in range(1, n + 1))
        L.append("\\expandafter\\let\\csname lt@o@%s\\expandafter\\endcsname\\csname %s\\endcsname" % (nm, nm))
        for i, a in enumerate(lst):
            nxt = ("\\csname lt@a@%s@%s\\endcsname%s" % (nm, chr(98 + i), passed)) if i + 1 < len(lst) else \
                  ("\\ltLogF{%s}\\csname lt@o@%s\\endcsname%s" % (nm, nm, passed))
            inner = "\\ltPrint{%s}{%s}{%s}" % (a["conv"], a["key"], a["body"])
            for k in sorted(a["lit"], reverse=True):
                inner = "\\ltIfEq{#%d}{%s}{%s}{%s}" % (k, a["lit"][k], inner, nxt)
            L.append("\\expandafter\\def\\csname lt@a@%s@%s\\endcsname%s{\\ifcsname lt@bad@%s\\endcsname %s\\else "
                     "\\iflt@in %s\\else \\ltScope{%s}{%s}{%s}\\fi\\fi}" % (nm, chr(97 + i), params, a["key"], nxt, nxt,
                                                                           a["key"], inner, nxt))
        L.append("\\expandafter\\def\\csname %s\\endcsname%s{\\csname lt@a@%s@a\\endcsname%s}" % (nm, params, nm, passed))
    L.append("\\makeatother")
    # ---- the block
    B = []
    head = ("{\\sffamily\\bfseries\\fontsize{7.2}{9}\\selectfont\\color{leancol}"
            "\\addfontfeatures{LetterSpace=8}CONVENTIONS OF THIS EDITION}\\par\\smallskip\n")
    blocks = sorted(blocks, key=lambda b: _conv_order(b[0]["id"]))
    items = []
    for conv, how, ranges, entries in blocks:
        ct = ctext.get(conv["id"], {})
        phrase = (ct.get("scope", {}) or {}).get(slug) if isinstance(ct.get("scope"), dict) else None
        phrase = phrase or scope_phrase(conv, how, ranges, scan)
        parts = ["\\hypertarget{lc:%s}{\\textbf{Convention %s.}} %s%s" % (conv["id"], conv["id"], phrase,
                                                                    (", " + ct["fixed"]) if ct.get("fixed") else "")]
        if not ct.get("fixed"):
            parts[0] += " (the statement of this convention is missing)"
        if entries:
            seen = set()
            pairs = []
            rule_pairs = []
            for a in entries:
                sf = (short_form(a), full_form(a))
                if sf in seen:
                    continue
                seen.add(sf)
                (rule_pairs if a.get("rule") else pairs).append(("$%s$ for $%s$" % sf, a.get("static", 0)))
            texts = [t for t, _ in pairs]
            parts.append("We write " + "; ".join(texts) + "." if texts else "")
            if rule_pairs:
                rule_pairs.sort(key=lambda x: -x[1])
                shown = [t for t, _ in rule_pairs[:30]]
                more = len(rule_pairs) - len(shown)
                parts.append((ct.get("rule_text") or "Every other symbol of this note that is defined as a function of the fixed object "
                              "is written without it, where its notation makes that unambiguous.")
                             + " For instance " + "; ".join(shown) + (", and %d more of the same kind" % more if more else "") + ".")
        if ct.get("exceptions"):
            parts.append(ct["exceptions"])
        if entries and not ct.get("exceptions"):
            parts.append("Whenever a symbol of this list is attached to another object, it keeps its full form.")
        items.append(" ".join(parts))
    intro = ("This edition abbreviates a symbol only where a convention below says so. Each abbreviation is a link to "
             "the convention that introduces it; elsewhere every argument is written.")
    if not items:
        B.append("\\statement{inksoft}{\\fontsize{9.4}{12.6}\\selectfont %sIn this note the light edition abbreviates no symbol: "
                 "every argument is written, as in the full edition.}" % head)
    else:
        B.append("\\statement{inksoft}{\\fontsize{9.4}{12.6}\\selectfont %s%s\\par\\smallskip\n%s}" % (
            head, intro, "\n\\par\\smallskip\n".join(items)))
    return "\n".join(L) + "\n", "\n".join(B) + "\n"
