"""US Carnegie R-status crosswalk (PLAN task 3B.2)  —  needs an external input.

Attach a Carnegie research-activity tier (R1 / R2 / R3 / other) to every **US**
institution in the authorship table, so citation/collaboration patterns can be
cut by research-intensity. Carnegie classifies **US institutions only**, so
non-US affiliations are flagged `out-of-scope` (not "missing") — the honest
framing the write-up needs.

**Blocked on one input** (documented, not silently skipped): a crosswalk file at
`data/raw/carnegie_classification.csv` mapping an institution to its Basic
Carnegie class. The public source is the Carnegie Classification / IPEDS
institution list (a free download). Expected columns (case-insensitive, extra
columns ignored):

    name           institution name (e.g. "University of Toledo")
    basic          Carnegie Basic class label or code
    ror (optional) ROR id — the reliable join key when present

The join prefers ROR (exact) and falls back to a normalized-name match against
the OpenAlex institution names already in `data/authorships.csv`. R-tier is
derived from the Basic label: any class containing "R1"/"very high" → R1,
"R2"/"high research" → R2, "doctoral" → R3, else "other".

This module runs today in **status mode**: it reports how many US institutions
would need a tier and whether the crosswalk is present. Drop the file in and it
emits `data/institution_carnegie.csv`, which `citation_patterns.py` auto-joins.

Run:
    python3 bibliometrics/carnegie.py
"""
from __future__ import annotations

import csv
import os
import re
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bibliometrics.affiliations import flatten, load_research  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
CROSSWALK = os.path.join(DATA, "raw", "carnegie_classification.csv")
OUT = os.path.join(DATA, "institution_carnegie.csv")


# --------------------------------------------------------------------------- #
def _norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def tier_from_basic(basic: str) -> str:
    """Map a Carnegie 'Basic' label/code to a coarse R-tier."""
    b = (basic or "").lower()
    if "r1" in b or "very high research" in b:
        return "R1"
    if "r2" in b or ("high research" in b and "very" not in b):
        return "R2"
    if "doctoral" in b or "r3" in b:
        return "R3"
    return "other"


def load_crosswalk(path: str = CROSSWALK) -> Tuple[Dict[str, str], Dict[str, str]]:
    """(by_ror, by_norm_name) -> R-tier. Empty dicts if the file is absent."""
    by_ror: Dict[str, str] = {}
    by_name: Dict[str, str] = {}
    if not os.path.exists(path):
        return by_ror, by_name
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = {c.lower(): c for c in (reader.fieldnames or [])}
        name_c = cols.get("name")
        basic_c = cols.get("basic")
        ror_c = cols.get("ror")
        for row in reader:
            tier = tier_from_basic(row.get(basic_c, "") if basic_c else "")
            if ror_c and row.get(ror_c):
                by_ror[row[ror_c].strip()] = tier
            if name_c and row.get(name_c):
                by_name[_norm_name(row[name_c])] = tier
    return by_ror, by_name


# --------------------------------------------------------------------------- #
def us_institutions() -> Dict[str, dict]:
    """US institution node -> {name, ror, articles} from the research corpus."""
    rows = flatten(load_research())
    insts: Dict[str, dict] = defaultdict(lambda: {"name": None, "ror": None,
                                                  "articles": set()})
    for r in rows:
        if r.country != "US" or not (r.ror or r.institution):
            continue
        node = r.ror or _norm_name(r.institution)
        rec = insts[node]
        rec["name"] = rec["name"] or r.institution
        rec["ror"] = rec["ror"] or r.ror
        rec["articles"].add(r.article_id)
    return insts


def run() -> None:
    insts = us_institutions()
    by_ror, by_name = load_crosswalk()
    have_file = bool(by_ror or by_name)

    print("\n" + "=" * 66)
    print("CARNEGIE R-STATUS CROSSWALK (3B.2)")
    print("=" * 66)
    print(f"  US institutions in corpus : {len(insts)}")
    print(f"  crosswalk file            : "
          f"{'FOUND' if have_file else 'MISSING'}  ({CROSSWALK})")

    if not have_file:
        print("\n  STATUS: BLOCKED — provide the Carnegie/IPEDS crosswalk to proceed.")
        print("  Expected columns: name, basic, [ror]. Then re-run; this emits")
        print(f"  {os.path.basename(OUT)}, which citation_patterns.py auto-joins.")
        print("  (Carnegie classifies US institutions only; non-US authors are")
        print("   reported as out-of-scope, not missing.)")
        return

    matched = 0
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["institution", "ror", "articles", "carnegie_tier", "match"])
        for node, rec in sorted(insts.items(),
                                key=lambda kv: -len(kv[1]["articles"])):
            tier, how = None, "unmatched"
            if rec["ror"] and rec["ror"] in by_ror:
                tier, how = by_ror[rec["ror"]], "ror"
            elif rec["name"] and _norm_name(rec["name"]) in by_name:
                tier, how = by_name[_norm_name(rec["name"])], "name"
            if tier:
                matched += 1
            w.writerow([rec["name"], rec["ror"] or "", len(rec["articles"]),
                        tier or "", how])
    print(f"  matched to a tier         : {matched}/{len(insts)}")
    print(f"\nWrote {OUT}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    run()
