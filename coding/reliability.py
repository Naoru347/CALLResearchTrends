"""Inter-rater reliability: Cohen's kappa, automated vs manual (PLAN task 4.6).

Validates the automated coding against Kasumi's manual codes — the deliverable
that lets the paper claim the LLM pipeline reproduces expert coding. Given two
coded sheets keyed on `ID` (the manual gold + the LLM output), it computes, per
categorical field:

  * observed agreement (p_o),
  * chance agreement (p_e),
  * **Cohen's kappa** κ = (p_o − p_e) / (1 − p_e),
  * n items compared,

and, for the free-text fields, a normalized exact-match rate (kappa on open
strings is not meaningful). Values are compared after light normalization
(lowercase, collapse whitespace/punctuation, sort multi-label cells split on
`;`/`,`) so "Quantitative; Qualitative" and "qualitative, quantitative" agree.

Pure stdlib — no GPU, no rubric, no third-party dep — so it runs the moment an
automated-codes CSV exists. Landis & Koch bands are printed for reading κ
(<0 poor, 0–.2 slight, .2–.4 fair, .4–.6 moderate, .6–.8 substantial, >.8
almost perfect).

Run:
    python3 coding/reliability.py MANUAL.csv AUTOMATED.csv
    python3 coding/reliability.py          # self-consistency demo on the gold set
"""
from __future__ import annotations

import csv
import os
import re
import sys
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from coding.fields import CATEGORICAL, FREE_TEXT, ID_FIELD  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
GOLD = os.path.join(DATA, "gold_reviews.csv")


# --------------------------------------------------------------------------- #
# Normalization
# --------------------------------------------------------------------------- #
def norm_cell(value: Optional[str], multilabel: bool = True) -> str:
    """Canonicalize a coded cell for comparison.

    Multi-label cells (split on ';' or ',') are sorted so order doesn't matter.
    """
    if value is None:
        return ""
    s = re.sub(r"\s+", " ", str(value).strip().lower())
    s = re.sub(r"[^a-z0-9;,\- ]", "", s)
    if multilabel and re.search(r"[;,]", s):
        parts = [p.strip() for p in re.split(r"[;,]", s) if p.strip()]
        return "; ".join(sorted(parts))
    return s


# --------------------------------------------------------------------------- #
# Cohen's kappa
# --------------------------------------------------------------------------- #
def cohen_kappa(pairs: List[Tuple[str, str]]) -> Tuple[float, float, float, int]:
    """(kappa, p_o, p_e, n) for a list of (rater_a_label, rater_b_label)."""
    pairs = [(a, b) for a, b in pairs if a != "" or b != ""]
    n = len(pairs)
    if n == 0:
        return float("nan"), 0.0, 0.0, 0
    agree = sum(1 for a, b in pairs if a == b)
    p_o = agree / n
    a_counts = Counter(a for a, _ in pairs)
    b_counts = Counter(b for _, b in pairs)
    p_e = sum((a_counts[c] / n) * (b_counts[c] / n)
              for c in set(a_counts) | set(b_counts))
    kappa = 1.0 if p_e == 1.0 else (p_o - p_e) / (1 - p_e)
    return kappa, p_o, p_e, n


def _band(k: float) -> str:
    if k != k:            # NaN
        return "—"
    if k < 0:
        return "poor"
    if k < 0.2:
        return "slight"
    if k < 0.4:
        return "fair"
    if k < 0.6:
        return "moderate"
    if k < 0.8:
        return "substantial"
    return "almost perfect"


# --------------------------------------------------------------------------- #
# Load + align
# --------------------------------------------------------------------------- #
def load_coded(path: str) -> Dict[str, dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return {row[ID_FIELD].strip(): row for row in csv.DictReader(fh)
                if row.get(ID_FIELD)}


def compare(manual: Dict[str, dict], auto: Dict[str, dict]) -> Dict[str, dict]:
    """Per-field agreement over the shared ids."""
    ids = sorted(set(manual) & set(auto))
    out: Dict[str, dict] = {}
    for field in CATEGORICAL:
        pairs = [(norm_cell(manual[i].get(field)), norm_cell(auto[i].get(field)))
                 for i in ids]
        k, po, pe, n = cohen_kappa(pairs)
        out[field] = {"type": "categorical", "kappa": k, "p_o": po,
                      "p_e": pe, "n": n}
    for field in FREE_TEXT:
        vals = [(norm_cell(manual[i].get(field)), norm_cell(auto[i].get(field)))
                for i in ids]
        vals = [(a, b) for a, b in vals if a != "" or b != ""]
        n = len(vals)
        match = sum(1 for a, b in vals if a == b) / n if n else float("nan")
        out[field] = {"type": "free_text", "match_rate": match, "n": n}
    out["_shared_ids"] = {"n": len(ids)}
    return out


# --------------------------------------------------------------------------- #
def report(result: Dict[str, dict]) -> None:
    print("\n" + "=" * 70)
    print("INTER-RATER RELIABILITY — automated vs manual (4.6)")
    print("=" * 70)
    print(f"  items compared (shared IDs): {result['_shared_ids']['n']}")
    print("\n  categorical fields — Cohen's kappa:")
    print(f"    {'field':26s} {'n':>4} {'p_o':>6} {'p_e':>6} {'kappa':>7}  band")
    for f in CATEGORICAL:
        r = result[f]
        k = r["kappa"]
        print(f"    {f:26s} {r['n']:>4} {r['p_o']:>6.2f} {r['p_e']:>6.2f} "
              f"{k:>7.3f}  {_band(k)}")
    print("\n  free-text fields — normalized exact-match rate (not kappa):")
    for f in FREE_TEXT:
        r = result[f]
        mr = r["match_rate"]
        mrs = f"{mr:.2f}" if mr == mr else "—"
        print(f"    {f:26s} {r['n']:>4}   match={mrs}")


def write_csv(result: Dict[str, dict], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["field", "type", "n", "p_o", "p_e", "kappa",
                    "match_rate", "band"])
        for f in CATEGORICAL:
            r = result[f]
            w.writerow([f, "categorical", r["n"], f"{r['p_o']:.3f}",
                        f"{r['p_e']:.3f}", f"{r['kappa']:.3f}", "",
                        _band(r["kappa"])])
        for f in FREE_TEXT:
            r = result[f]
            mr = r["match_rate"]
            w.writerow([f, "free_text", r["n"], "", "", "",
                        f"{mr:.3f}" if mr == mr else "", ""])


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    if len(sys.argv) >= 3:
        manual = load_coded(sys.argv[1])
        auto = load_coded(sys.argv[2])
        result = compare(manual, auto)
        report(result)
        out = os.path.join(DATA, "reliability_kappa.csv")
        write_csv(result, out)
        print(f"\nWrote {out}")
    else:
        # Self-consistency demo: gold vs a copy with 15% of categorical cells
        # perturbed, so kappa lands below 1 and the machinery is visible before
        # any LLM output exists.
        import copy
        import random
        random.seed(42)
        gold = load_coded(GOLD)
        auto = copy.deepcopy(gold)
        pool: Dict[str, List[str]] = defaultdict(list)
        for row in gold.values():
            for f in CATEGORICAL:
                if row.get(f):
                    pool[f].append(row[f])
        for row in auto.values():
            for f in CATEGORICAL:
                if pool[f] and random.random() < 0.15:
                    row[f] = random.choice(pool[f])
        print("DEMO: gold vs a 15%-perturbed copy (no LLM output yet).")
        print("Usage for real runs: python3 coding/reliability.py MANUAL.csv AUTO.csv")
        report(compare(gold, auto))
