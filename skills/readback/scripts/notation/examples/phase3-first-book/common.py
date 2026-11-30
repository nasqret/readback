"""Shared loaders for the phase-3 letter table. Standard library only. Reads, never writes outside phase3/."""
import json, re, hashlib, collections, os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # .../ws
NOT = ROOT / "book" / "notation"
P2 = NOT / "phase2"
P3 = NOT / "phase3"

def jl(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

DAG = jl(NOT / "dag.json")
NODES = DAG["nodes"]
DOCS = DAG["docs"]
DOC = {d["doc"]: d for d in DOCS}
POS = {d["pos"]: d for d in DOCS}
CH_OF = {d["doc"]: d["chapter"] for d in DOCS}
UNIT_OF = {d["doc"]: d["unit"] for d in DOCS}
PRO = {k: jl(P2 / (k + ".json")) for k in ["I-IV", "V", "VI", "VII", "VIII"]}
CONS = jl(P2 / "CONSOLIDATED.json")
VIOL = jl(NOT / "violations.json")
CHAPTERS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]
CH_TITLE = {c["id"]: c["title"] for c in DAG["chapters"]}

# abbreviations of the notes of I-IV and VI
ABBR_IV = {"FT": "final-theorems", "4S": "four-statements", "MI": "main-inequality", "OS": "one-sided-bound",
           "CM": "cm-field", "AD": "admissible-data", "HT": "heights"}
ABBR_VI = {n["abbr"]: n["slug"] for n in PRO["VI"]["notes"]}

LEAN = {}
for k, v in NODES.items():
    if v["type"] == "definition" and v.get("origin") == "lean":
        LEAN[v["lean"]["name"]] = v

def lean_arity(name):
    v = LEAN.get(name)
    if not v:
        return None
    return len(v["lean"]["explicit"])

def lean_explicit(name):
    v = LEAN.get(name)
    return [e["name"] for e in v["lean"]["explicit"]] if v else None

# letters per note: canonical strings
LETTERS = collections.defaultdict(dict)       # doc -> canon -> node
for k, v in NODES.items():
    if v["type"] == "letter":
        sc = v["scope"]
        key = sc["doc"] if sc["kind"] == "note" else sc["kind"] + ":" + str(sc.get("doc") or sc.get("chapter") or "")
        LETTERS[key][v["canon"]] = v

def norm_glyph(s):
    """Normalise a TeX letter to a comparable string: drop spaces, \\mathbf x -> \\mathbf{x}."""
    s = s.strip()
    s = re.sub(r"\\(mathbf|mathsf|mathfrak|mathcal|mathbb|boldsymbol|mathrm|mathit|mathtt)\s+([A-Za-z])", r"\\\1{\2}", s)
    s = re.sub(r"\s+", "", s)
    return s

def split_glyph(s):
    """(style, base, decoration) of a TeX letter such as \\mathsf{d}'_j -> ('sf','d',"'_j")."""
    s = norm_glyph(s)
    m = re.match(r"\\(mathbf|mathsf|mathfrak|mathcal|mathbb|boldsymbol|mathrm|mathit)\{([^{}]+)\}(.*)$", s)
    st = {"mathbf": "bf", "mathsf": "sf", "mathfrak": "fr", "mathcal": "cal", "mathbb": "bb", "boldsymbol": "bs",
          "mathrm": "rm", "mathit": "it"}
    if m:
        return st[m.group(1)], m.group(2), m.group(3)
    m = re.match(r"(\\[A-Za-z]+|[A-Za-z])(.*)$", s)
    if m:
        return "pl", m.group(1), m.group(2)
    return "?", s, ""

def glyph_class(s):
    st, b, _ = split_glyph(s)
    return st + ":" + b
