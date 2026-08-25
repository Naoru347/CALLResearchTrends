"""Coverage-validation report (PLAN task 1.9 — Kasumi deliverable).

Run the automated multi-source retrieval (OpenAlex + Crossref + ERIC → merge)
over 2012–2023 and measure how much of what we *already know exists* it
independently recovers, against two ground truths:

  (a) the **1,301-article population** in `data/population_2012-2023.csv`
      (the first-pass harvest: 951 ERIC `EJ` rows + 350 manual `KJ` additions);
  (b) the **64 gold SR/MA reviews** (already resolved 64/64 by
      `retrieval/match_gold.py` → `data/gold_matches.csv`).

The point of the exercise is twofold:

  * **Article-level recovery %** — can the pipeline stand on its own as the
    retrieval engine for the study? Reported overall, per journal, per year, and
    **per source** (a source that recovers 100% on CALL but 0% on LL&T is the
    thing 1.9 must surface, not hide behind an average).
  * **Validating the manual additions** — the 350 `KJ` rows were added by hand.
    Every `KJ` an independent API also recovers is a `KJ` we trust more; every
    `KJ` that *no* source recovers is either a genuinely hard-to-index article
    (fine, but flag it) or a data-entry issue to check. So we list the
    non-recovered `KJ` explicitly.

Matching mirrors `match_gold.py`: population rows carry no DOI, so an article is
"recovered" by a pool when a fuzzy title match clears `STRONG` within the
online-first drift window (a coded/issue-year row indexes up to 3 yr earlier in
OpenAlex/Crossref — see the banked drift finding). Source records are therefore
fetched across a widened year span (`SOURCE_YEARS`) so an early-indexed twin is
visible, and every (source, journal, year) pull is cached under
`data/cache/coverage/` so re-runs are cheap.

Run:
    python3 retrieval/coverage_report.py
Writes a per-article table + a summary table to `data/`, and prints the report.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict
from dataclasses import asdict
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schema import Authorship, Concept, Institution, Record  # noqa: E402
from retrieval.merge import _norm_title, merge, FUZZY_YEAR_WINDOW  # noqa: E402
from sources import crossref, eric, openalex  # noqa: E402

# Reuse the gold matcher's scorer (max token_sort/token_set — absorbs dropped
# subtitles) and its asymmetric drift window so recovery is measured on exactly
# the same terms as the gold-review resolution.
from retrieval.match_gold import (  # noqa: E402
    _gold_ratio,
    DRIFT_BACK,
    DRIFT_FWD,
    STRONG,
    WEAK,
)

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
POP_CSV = os.path.join(DATA, "population_2012-2023.csv")
CACHE_DIR = os.path.join(DATA, "cache", "coverage")
OUT_ARTICLES = os.path.join(DATA, "coverage_articles_2012-2023.csv")
OUT_SUMMARY = os.path.join(DATA, "coverage_summary_2012-2023.csv")

# The population spans 2012–2023 (coded/issue years). Sources index by
# online-first date, up to DRIFT_BACK years earlier and DRIFT_FWD later, so pull
# source records across the widened span or an early-indexed twin is invisible
# and shows as a false miss.
POP_YEARS = range(2012, 2024)
SOURCE_YEARS = range(min(POP_YEARS) - DRIFT_BACK, max(POP_YEARS) + DRIFT_FWD + 1)

SOURCES = {"openalex": openalex, "crossref": crossref, "eric": eric}


# --------------------------------------------------------------------------- #
# Cached retrieval  (each (source, journal, year) pulled once)
# --------------------------------------------------------------------------- #
def _slug(journal: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in journal.lower()).strip("-")


def _record_from_dict(d: dict) -> Record:
    """Rebuild a Record (with its nested dataclasses) from cached JSON."""
    auths = [
        Authorship(
            display_name=a.get("display_name"),
            position=a.get("position"),
            institutions=[Institution(**i) for i in a.get("institutions", [])],
        )
        for a in d.get("authorships", [])
    ]
    concepts = [Concept(**c) for c in d.get("concepts", [])]
    return Record(
        id=d.get("id"), doi=d.get("doi"), title=d.get("title"),
        abstract=d.get("abstract"), year=d.get("year"), journal=d.get("journal"),
        issn=d.get("issn"), type=d.get("type"),
        authorships=auths, references=d.get("references", []),
        cited_by_count=d.get("cited_by_count"), concepts=concepts,
        subject=d.get("subject", []), source=d.get("source", ""),
        raw_id=d.get("raw_id"),
    )


def cached_get_records(source: str, journal: str, year: int) -> List[Record]:
    """`<module>.get_records(issn, year)` for a journal, memoized to disk."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, f"{source}_{_slug(journal)}_{year}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return [_record_from_dict(d) for d in json.load(fh)]
    module = SOURCES[source]
    issn = module.JOURNALS.get(journal)
    records = module.get_records(issn, year) if issn else []
    with open(path, "w", encoding="utf-8") as fh:
        json.dump([asdict(r) for r in records], fh)
    return records


def build_pools(journals: List[str]) -> Dict[str, Dict[str, List[Record]]]:
    """Per journal: raw per-source record lists + the merged multi-source list.

    Returns {journal: {"openalex": [...], "crossref": [...], "eric": [...],
                       "merged": [...]}}, each spanning SOURCE_YEARS.
    """
    pools: Dict[str, Dict[str, List[Record]]] = {}
    for journal in journals:
        per_source: Dict[str, List[Record]] = {}
        for source in SOURCES:
            recs: List[Record] = []
            for year in SOURCE_YEARS:
                recs += cached_get_records(source, journal, year)
            per_source[source] = recs
            print(f"  {journal[:28]:30s} {source:9s} {len(recs):>4} records",
                  file=sys.stderr)
        per_source["merged"] = merge(per_source["openalex"],
                                     per_source["crossref"],
                                     per_source["eric"])
        pools[journal] = per_source
    return pools


# --------------------------------------------------------------------------- #
# Population
# --------------------------------------------------------------------------- #
class Article:
    __slots__ = ("id", "origin", "journal", "year", "title")

    def __init__(self, row: Dict[str, str]):
        self.id = row["id"].strip()
        self.origin = row["origin"].strip()          # "EJ" | "KJ"
        self.journal = row["journal"].strip()
        self.year = int(row["year"])
        self.title = row["title"].strip()


def load_population(path: str = POP_CSV) -> List[Article]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [Article(r) for r in csv.DictReader(fh)]


# --------------------------------------------------------------------------- #
# Matching  (same scorer + drift window as match_gold)
# --------------------------------------------------------------------------- #
def best_match(art: Article, pool: List[Record]) -> Tuple[Optional[Record], float]:
    """Best drift-window title match for a population article in a pool."""
    at = _norm_title(art.title)
    if not at:
        return None, 0.0
    best, best_score = None, 0.0
    for r in pool:
        if art.year and r.year and not (
                art.year - DRIFT_BACK <= r.year <= art.year + DRIFT_FWD):
            continue
        score = _gold_ratio(at, _norm_title(r.title))
        if score > best_score:
            best, best_score = r, score
    return best, best_score


class Row:
    """One population article's recovery verdict across sources."""

    __slots__ = ("art", "scores", "matched")

    def __init__(self, art: Article):
        self.art = art
        self.scores: Dict[str, float] = {}     # source -> best score
        self.matched: Dict[str, Optional[Record]] = {}

    def recovered_by(self, source: str, thr: float = STRONG) -> bool:
        return self.scores.get(source, 0.0) >= thr

    @property
    def recovered(self) -> bool:               # by the merged multi-source set
        return self.recovered_by("merged")


def analyze(pop: List[Article],
            pools: Dict[str, Dict[str, List[Record]]]) -> List[Row]:
    rows = []
    for art in pop:
        row = Row(art)
        for source in ("openalex", "crossref", "eric", "merged"):
            rec, score = best_match(art, pools[art.journal][source])
            row.scores[source] = score
            row.matched[source] = rec
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #
def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "—"


def _rate(rows: List[Row], source: str, thr: float = STRONG) -> Tuple[int, int]:
    return sum(1 for r in rows if r.recovered_by(source, thr)), len(rows)


def report(rows: List[Row]) -> None:
    n = len(rows)
    print(f"\n{'=' * 70}")
    print(f"COVERAGE-VALIDATION REPORT — 2012–2023  ({n} population articles)")
    print("=" * 70)

    # -- overall, per source ------------------------------------------------- #
    print("\nArticle-level recovery (title match >= "
          f"{STRONG:.0f} within -{DRIFT_BACK}/+{DRIFT_FWD}yr drift):")
    print(f"  {'source':12s} {'recovered':>12s}   rate")
    for source in ("openalex", "crossref", "eric", "merged"):
        got, tot = _rate(rows, source)
        tag = "  <- multi-source" if source == "merged" else ""
        print(f"  {source:12s} {got:>6}/{tot:<5} {_pct(got, tot):>6}{tag}")

    # -- per journal (merged) ----------------------------------------------- #
    print("\nMerged recovery by journal:")
    by_j: Dict[str, List[Row]] = defaultdict(list)
    for r in rows:
        by_j[r.art.journal].append(r)
    print(f"  {'journal':34s} {'OA':>5} {'CR':>5} {'ERIC':>5} {'MERGED':>7}")
    for j in sorted(by_j):
        jr = by_j[j]
        cells = " ".join(f"{_pct(*_rate(jr, s)):>5}"
                         for s in ("openalex", "crossref", "eric"))
        g, t = _rate(jr, "merged")
        print(f"  {j[:34]:34s} {cells} {_pct(g, t):>7}  ({g}/{t})")

    # -- per year (merged) --------------------------------------------------- #
    print("\nMerged recovery by year:")
    by_y: Dict[int, List[Row]] = defaultdict(list)
    for r in rows:
        by_y[r.art.year].append(r)
    for y in sorted(by_y):
        g, t = _rate(by_y[y], "merged")
        print(f"  {y}  {_pct(g, t):>5}  ({g}/{t})")

    # -- by origin: EJ (ERIC) vs KJ (manual adds) --------------------------- #
    print("\nRecovery by origin (validates the manual KJ additions):")
    for origin in ("EJ", "KJ"):
        sub = [r for r in rows if r.art.origin == origin]
        g, t = _rate(sub, "merged")
        label = "ERIC harvest" if origin == "EJ" else "manual adds"
        print(f"  {origin} ({label:12s}) merged {_pct(g, t):>5}  ({g}/{t})")

    # -- the deliverable's headline list: KJ not independently recovered ---- #
    kj_miss = [r for r in rows
               if r.art.origin == "KJ" and not r.recovered]
    print(f"\nManual (KJ) additions NOT independently recovered by any source: "
          f"{len(kj_miss)}")
    for r in sorted(kj_miss, key=lambda x: (x.art.journal, x.art.year)):
        oa, cr, er = (r.scores["openalex"], r.scores["crossref"], r.scores["eric"])
        print(f"  {r.art.id:8s} {r.art.journal[:24]:26s} {r.art.year} "
              f"(best OA/CR/ERIC = {oa:.0f}/{cr:.0f}/{er:.0f})")
        print(f"      {r.art.title[:76]}")


# --------------------------------------------------------------------------- #
# Output tables
# --------------------------------------------------------------------------- #
def write_articles(rows: List[Row], path: str = OUT_ARTICLES) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "origin", "journal", "year",
                    "recovered_merged", "score_merged",
                    "score_openalex", "score_crossref", "score_eric",
                    "matched_doi", "matched_source", "title"])
        for r in rows:
            m = r.matched["merged"]
            w.writerow([
                r.art.id, r.art.origin, r.art.journal, r.art.year,
                int(r.recovered), f"{r.scores['merged']:.1f}",
                f"{r.scores['openalex']:.1f}", f"{r.scores['crossref']:.1f}",
                f"{r.scores['eric']:.1f}",
                (m.doi if m else "") or "", (m.source if m else "") or "",
                r.art.title,
            ])


def write_summary(rows: List[Row], path: str = OUT_SUMMARY) -> None:
    """A tidy long-format summary table (group, subgroup, source, n, recovered, %)."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["group", "subgroup", "source", "recovered", "n", "pct"])

        def emit(group: str, subgroup: str, sub: List[Row]) -> None:
            for source in ("openalex", "crossref", "eric", "merged"):
                g, t = _rate(sub, source)
                w.writerow([group, subgroup, source, g, t,
                            f"{100 * g / t:.1f}" if t else ""])

        emit("overall", "all", rows)
        for j in sorted({r.art.journal for r in rows}):
            emit("journal", j, [r for r in rows if r.art.journal == j])
        for y in sorted({r.art.year for r in rows}):
            emit("year", str(y), [r for r in rows if r.art.year == y])
        for o in ("EJ", "KJ"):
            emit("origin", o, [r for r in rows if r.art.origin == o])


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    pop = load_population()
    journals = sorted({a.journal for a in pop})
    print(f"Population: {len(pop)} articles, {len(journals)} journals, "
          f"source years {SOURCE_YEARS.start}–{SOURCE_YEARS.stop - 1}",
          file=sys.stderr)
    print("Building merged source pools (cached under data/cache/coverage/) ...",
          file=sys.stderr)
    pools = build_pools(journals)
    rows = analyze(pop, pools)
    write_articles(rows)
    write_summary(rows)
    report(rows)
    print(f"\nWrote {OUT_ARTICLES}\n      {OUT_SUMMARY}")
