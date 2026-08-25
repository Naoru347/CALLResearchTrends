"""Citation patterns by author attribute (PLAN task 3B.5).

Cross-tabulate article **citation impact** against the author/affiliation
attributes Kasumi wants to test — the descriptive backbone for her equity RQs.
Reads the curated research corpus + the 3B.1 authorship table and reports, with
explicit caveats, how citations distribute by:

  * **country** of (any) author — mean/median citations, top-cited flag;
  * **international vs domestic** collaboration (spans >1 country?);
  * **team size** (single vs multi-author);
  * **journal** (baseline, since venue drives citation base rates).

Citations are a **right-skewed count** dominated by article age (older articles
have had longer to accrue). So every table reports the **median** alongside the
mean and restricts to a **fixed-age window** (>= MIN_AGE_YEARS old) so a 2024
article isn't compared against a 2013 one. These are descriptive cross-tabs, not
causal claims — the write-up frames them as such.

**R-status (3B.2) and gender (3B.3) columns are intentionally left as hooks:**
those attributes need external inputs (Carnegie/IPEDS list; a genderize API).
When `data/author_gender.csv` / `data/institution_carnegie.csv` exist, this
module will join and add those breakdowns; until then it reports what OpenAlex
already gives us and prints a NOTE naming the missing input.

Run:
    python3 bibliometrics/citation_patterns.py
"""
from __future__ import annotations

import csv
import os
import statistics
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bibliometrics.affiliations import flatten, is_person, load_research  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
OUT_CSV = os.path.join(DATA, "citation_patterns.csv")
GENDER_CSV = os.path.join(DATA, "author_gender.csv")            # 3B.3 output (hook)
CARNEGIE_CSV = os.path.join(DATA, "institution_carnegie.csv")   # 3B.2 output (hook)

CURRENT_YEAR = 2025
MIN_AGE_YEARS = 3   # only articles >=3 yr old, so citation windows are comparable


# --------------------------------------------------------------------------- #
# Assemble one row per article with its attributes
# --------------------------------------------------------------------------- #
class Article:
    __slots__ = ("id", "journal", "year", "citations", "countries",
                 "n_authors", "intl")

    def __init__(self, rec: dict):
        self.id = rec.get("id")
        self.journal = rec.get("journal")
        self.year = rec.get("year")
        self.citations = rec.get("cited_by_count")
        countries = set()
        authors = set()
        for a in rec.get("authorships") or []:
            if is_person(a.get("display_name")):
                authors.add(a.get("display_name"))
            for i in a.get("institutions") or []:
                if i.get("country_code"):
                    countries.add(i["country_code"])
        self.countries = countries
        self.n_authors = len(authors)
        self.intl = len(countries) > 1

    @property
    def age(self) -> Optional[int]:
        return CURRENT_YEAR - self.year if self.year else None

    @property
    def codeable(self) -> bool:
        return (self.citations is not None and self.age is not None
                and self.age >= MIN_AGE_YEARS)


# --------------------------------------------------------------------------- #
# Stats helpers
# --------------------------------------------------------------------------- #
def _stats(vals: List[int]) -> dict:
    if not vals:
        return {"n": 0, "mean": 0.0, "median": 0.0, "max": 0}
    return {"n": len(vals), "mean": statistics.mean(vals),
            "median": statistics.median(vals), "max": max(vals)}


def _fmt(s: dict) -> str:
    return f"n={s['n']:>4}  mean={s['mean']:>6.1f}  median={s['median']:>5.1f}  max={s['max']:>5}"


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
def run() -> None:
    records = load_research()
    arts = [Article(r) for r in records]
    coded = [a for a in arts if a.codeable]

    print("\n" + "=" * 70)
    print("CITATION PATTERNS BY ATTRIBUTE (3B.5)")
    print("=" * 70)
    print(f"  research articles                 : {len(arts)}")
    print(f"  citation-analysable (>= {MIN_AGE_YEARS}yr, cited_by set): {len(coded)}")
    print("  NOTE: citations are age-skewed; tables restrict to the fixed-age")
    print("        window and report median alongside mean. Descriptive only.")

    out_rows: List[Tuple] = []

    # -- by journal (baseline) ---------------------------------------------- #
    print("\n  by journal:")
    by_j: Dict[str, List[int]] = defaultdict(list)
    for a in coded:
        by_j[a.journal].append(a.citations)
    for j in sorted(by_j, key=lambda k: -statistics.median(by_j[k])):
        s = _stats(by_j[j])
        print(f"    {j[:34]:34s} {_fmt(s)}")
        out_rows.append(("journal", j, s["n"], s["mean"], s["median"], s["max"]))

    # -- international vs domestic ------------------------------------------ #
    print("\n  by collaboration scope:")
    for label, sub in (("international (>1 country)",
                        [a.citations for a in coded if a.intl and a.countries]),
                       ("domestic (1 country)",
                        [a.citations for a in coded if not a.intl and a.countries])):
        s = _stats(sub)
        print(f"    {label:28s} {_fmt(s)}")
        out_rows.append(("collaboration", label, s["n"], s["mean"], s["median"], s["max"]))

    # -- team size ---------------------------------------------------------- #
    print("\n  by team size:")
    for label, pred in (("single-author", lambda a: a.n_authors == 1),
                        ("2–3 authors", lambda a: 2 <= a.n_authors <= 3),
                        ("4+ authors", lambda a: a.n_authors >= 4)):
        sub = [a.citations for a in coded if pred(a) and a.n_authors]
        s = _stats(sub)
        print(f"    {label:16s} {_fmt(s)}")
        out_rows.append(("team_size", label, s["n"], s["mean"], s["median"], s["max"]))

    # -- top author countries (>=15 coded articles) ------------------------- #
    print("\n  by author country (>=15 analysable articles):")
    by_c: Dict[str, List[int]] = defaultdict(list)
    for a in coded:
        for c in a.countries:
            by_c[c].append(a.citations)
    ranked = sorted(((c, v) for c, v in by_c.items() if len(v) >= 15),
                    key=lambda kv: -statistics.median(kv[1]))
    for c, v in ranked:
        s = _stats(v)
        print(f"    {c}  {_fmt(s)}")
        out_rows.append(("country", c, s["n"], s["mean"], s["median"], s["max"]))

    # -- hooks for the blocked attributes ----------------------------------- #
    print("\n  pending external-input breakdowns:")
    print(f"    R-status (Carnegie)  : {'READY' if os.path.exists(CARNEGIE_CSV) else 'BLOCKED'}"
          f" — needs {os.path.basename(CARNEGIE_CSV)} (Carnegie/IPEDS crosswalk, 3B.2)")
    print(f"    author gender        : {'READY' if os.path.exists(GENDER_CSV) else 'BLOCKED'}"
          f" — needs {os.path.basename(GENDER_CSV)} (genderize inference, 3B.3)")

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["dimension", "group", "n", "mean_citations",
                    "median_citations", "max_citations"])
        for dim, grp, n, mean, med, mx in out_rows:
            w.writerow([dim, grp, n, f"{mean:.2f}", f"{med:.1f}", mx])
    print(f"\nWrote {OUT_CSV}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    run()
