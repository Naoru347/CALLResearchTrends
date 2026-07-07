"""Match the 64 gold reviews to the merged source set (PLAN task 1.5).

Resolve every manually-coded review in `data/gold_reviews.csv` to a retrieved
source record so downstream phases can attach references / citations / authorships
to the gold set. Strategy mirrors `retrieval/merge.py`:

  1. **DOI first** — if a gold row carries a DOI, group on the normalized DOI
     (`merge.normalize_doi`). The current gold CSV has no DOI column, so this
     path is dormant but kept so an enriched gold set matches for free.
  2. **Fuzzy title + year-window fallback** — for the DOI-less rows (all 64
     today, 40 ERIC `EJ` + 24 manual `KJ`), fuzzy-match the title against the
     merged OpenAlex+Crossref pool, reusing `merge`'s tokenizer and ratio so
     scoring is identical to the dedup step.

     The gold set is coded by **issue year**, but OpenAlex/Crossref index
     `publication_year` by the **online-first date** — in CALL up to 3 years
     earlier (verified: several gold-2022 reviews index 2019). So candidates are
     drawn from an asymmetric drift window (`DRIFT_BACK`/`DRIFT_FWD`), not the
     exact year, or the true record is invisible. Titles are scored on the better
     of token_sort and token_set so a source that dropped the ": A Systematic
     Review" subtitle still matches.

Source records are fetched per journal across the year span that appears in the
gold set (widened by the drift window) and merged with `merge.merge()` before
matching, so a gold review resolves to ONE deduped record (with its
OpenAlex/Crossref provenance).

Acceptance (PLAN 1.5): >=90% of the 64 resolve to a source id.

Run:
    python3 retrieval/match_gold.py
Writes `data/gold_matches.csv` and prints a resolution report.
"""
from __future__ import annotations

import csv
import os
import sys
from collections import defaultdict
from typing import Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schema import Record  # noqa: E402
from retrieval.merge import (  # noqa: E402
    _norm_title,
    _title_ratio,
    merge,
    normalize_doi,
)
from sources import crossref, openalex  # noqa: E402

# Score on the better of token_sort and token_set: token_sort is order-insensitive
# but punishes length mismatch; token_set scores 100 when one title is a subset of
# the other, which is exactly the "source dropped the ': A Systematic Review'
# subtitle" case (verified on KJ291/KJ292). Fall back to merge's token_sort-only
# ratio if rapidfuzz is absent (subtitle-drop rows then need an eyeball).
try:
    from rapidfuzz import fuzz

    def _gold_ratio(a: str, b: str) -> float:
        return max(fuzz.token_sort_ratio(a, b), fuzz.token_set_ratio(a, b))
except ImportError:  # pragma: no cover
    _gold_ratio = _title_ratio

GOLD_CSV = os.path.join(os.path.dirname(__file__), os.pardir, "data", "gold_reviews.csv")
OUT_CSV = os.path.join(os.path.dirname(__file__), os.pardir, "data", "gold_matches.csv")

# A title clearing this scores as a confident, no-review-needed match; the band
# below it is surfaced for a human eyeball. Below the low bar we call it a miss.
STRONG = 90.0
WEAK = 82.0

# Online-first vs issue-year drift is one-directional and large in CALL: sources
# index the article by its online-first date, up to 3 years BEFORE the coded issue
# year (verified: several gold-2022 reviews index 2019). Indexing lag the other way
# is small. So the candidate window is asymmetric — reach 3 years back, 1 forward.
DRIFT_BACK = 3
DRIFT_FWD = 1


# --------------------------------------------------------------------------- #
# Gold loading
# --------------------------------------------------------------------------- #
class Gold:
    """One gold review, as read from the coded CSV."""

    __slots__ = ("id", "title", "journal", "year", "doi")

    def __init__(self, row: Dict[str, str]):
        self.id = (row.get("ID") or "").strip()
        self.title = (row.get("Title") or "").strip()
        self.journal = (row.get("Journal") or "").strip()
        year = (row.get("Year") or "").strip()
        self.year = int(year) if year.isdigit() else None
        # Dormant today (no DOI column) but honored if the gold set gains one.
        self.doi = normalize_doi(row.get("DOI"))


def load_gold(path: str = GOLD_CSV) -> List[Gold]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [Gold(row) for row in csv.DictReader(fh)]


# --------------------------------------------------------------------------- #
# Source retrieval (one merged pool per journal-year in the gold set)
# --------------------------------------------------------------------------- #
def _needed_years(golds: List[Gold], journal: str) -> List[int]:
    """Gold years for a journal, widened by the online-first drift window."""
    years = set()
    for g in golds:
        if g.journal == journal and g.year:
            years.update(range(g.year - DRIFT_BACK, g.year + DRIFT_FWD + 1))
    return sorted(years)


def _fetch_pool(journal: str, years: List[int]) -> List[Record]:
    """Merged OpenAlex+Crossref records for a journal across several years."""
    oa_issn = openalex.JOURNALS.get(journal)
    cr_issn = crossref.JOURNALS.get(journal)
    oa: List[Record] = []
    cr: List[Record] = []
    for y in years:
        if oa_issn:
            oa += openalex.get_records(oa_issn, y)
        if cr_issn:
            cr += crossref.get_records(cr_issn, y)
    return merge(oa, cr)


def build_pools(golds: List[Gold]) -> Dict[str, List[Record]]:
    """Fetch one merged pool per journal, spanning the widened gold year span."""
    journals = sorted({g.journal for g in golds if g.journal})
    pools: Dict[str, List[Record]] = {}
    for journal in journals:
        pools[journal] = _fetch_pool(journal, _needed_years(golds, journal))
    return pools


# --------------------------------------------------------------------------- #
# Matching
# --------------------------------------------------------------------------- #
class Match:
    __slots__ = ("gold", "record", "score", "how")

    def __init__(self, gold: Gold, record: Optional[Record], score: float, how: str):
        self.gold = gold
        self.record = record
        self.score = score
        self.how = how  # "doi" | "title" | "none"

    @property
    def resolved(self) -> bool:
        return self.record is not None and self.score >= WEAK

    @property
    def source_id(self) -> str:
        return (self.record.id or "") if self.record else ""


def _match_one(g: Gold, pool: List[Record]) -> Match:
    # 1) DOI path (dormant until the gold set carries DOIs).
    if g.doi:
        for r in pool:
            if normalize_doi(r.doi) == g.doi:
                return Match(g, r, 100.0, "doi")
    # 2) Fuzzy title within the online-first drift window.
    gt = _norm_title(g.title)
    best, best_score = None, 0.0
    if gt:
        for r in pool:
            if g.year and r.year and not (
                    g.year - DRIFT_BACK <= r.year <= g.year + DRIFT_FWD):
                continue
            score = _gold_ratio(gt, _norm_title(r.title))
            if score > best_score:
                best, best_score = r, score
    if best is not None and best_score >= WEAK:
        return Match(g, best, best_score, "title")
    # Keep the near-miss (best candidate + its score) for the report.
    return Match(g, best, best_score, "none")


def match_gold(golds: List[Gold],
               pools: Dict[str, List[Record]]) -> List[Match]:
    matches = []
    for g in golds:
        pool = pools.get(g.journal, [])
        matches.append(_match_one(g, pool))
    return matches


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def write_csv(matches: List[Match], path: str = OUT_CSV) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["gold_id", "resolved", "how", "score", "source_id", "doi",
                    "provenance", "gold_title", "matched_title"])
        for m in matches:
            r = m.record
            w.writerow([
                m.gold.id, int(m.resolved), m.how, f"{m.score:.1f}",
                m.source_id, (r.doi if r else "") or "",
                (r.source if r else "") or "",
                m.gold.title, (r.title if r else "") or "",
            ])


def report(matches: List[Match]) -> None:
    n = len(matches)
    resolved = [m for m in matches if m.resolved]
    strong = [m for m in resolved if m.score >= STRONG]
    weak = [m for m in resolved if m.score < STRONG]
    unmatched = [m for m in matches if not m.resolved]

    print(f"Gold reviews          : {n}")
    print(f"Resolved (>= {WEAK:.0f})     : {len(resolved)}/{n} "
          f"({100 * len(resolved) / n:.0f}%)  "
          f"{'PASS' if len(resolved) / n >= 0.90 else 'BELOW 90%'}")
    print(f"  strong (>= {STRONG:.0f})    : {len(strong)}")
    print(f"  weak  [{WEAK:.0f}, {STRONG:.0f}) : {len(weak)}  (eyeball these)")
    print(f"  via DOI / via title : "
          f"{sum(1 for m in resolved if m.how == 'doi')} / "
          f"{sum(1 for m in resolved if m.how == 'title')}")

    if weak:
        print("\nWeak matches (review):")
        for m in sorted(weak, key=lambda x: x.score):
            print(f"  {m.gold.id}  {m.score:5.1f}  {m.gold.journal} {m.gold.year}")
            print(f"      gold : {m.gold.title[:78]}")
            print(f"      src  : {(m.record.title or '')[:78]}")

    if unmatched:
        print(f"\nUnmatched ({len(unmatched)}) — best near-miss shown:")
        for m in sorted(unmatched, key=lambda x: -x.score):
            kj = " [KJ-manual]" if m.gold.id.startswith("KJ") else ""
            print(f"  {m.gold.id}  best={m.score:5.1f}  "
                  f"{m.gold.journal} {m.gold.year}{kj}")
            print(f"      gold : {m.gold.title[:78]}")
            if m.record:
                print(f"      near : {(m.record.title or '')[:78]}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    golds = load_gold()
    print(f"Fetching merged source pools for "
          f"{len({g.journal for g in golds})} journals "
          f"(drift window -{DRIFT_BACK}/+{DRIFT_FWD} yr) ...")
    pools = build_pools(golds)
    matches = match_gold(golds, pools)
    write_csv(matches)
    report(matches)
    print(f"\nWrote {OUT_CSV}")
