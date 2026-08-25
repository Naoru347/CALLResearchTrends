"""Build the canonical merged corpus for the full census window (PLAN task 1.7).

Phase 1's adapters + `merge.py` already resolve any journal-year into one deduped
record per article; task 1.7 is to actually *run* that over the whole census —
**2012–2025** (2012 = first SR/MA appearance, 2025 = most recent complete year) —
across all three sources and persist the result as the one dataset every later
phase reads:

  * Phase 2.1 attaches references / citation counts to *this* corpus;
  * Phase 3.x builds the co-citation map from it;
  * Phase 3B reads its `authorships[]` for affiliation / country / gender.

Retrieval reuses `coverage_report.cached_get_records`, so the 2012–2024 pulls
already on disk from task 1.9 are free and only 2025 is fetched live. Records are
merged **per journal across the whole window** (DOI grouping is globally safe;
the DOI-less ERIC fuzzy fallback is year-windowed so it can't collide across
distant years) → `merge.merge()`'s source-priority reconciliation applies.

Outputs:
  * `data/corpus_2012-2025.json`  — full merged Records (authorships + references),
    the machine-readable corpus for Phases 2–3B (gitignored: large + reproducible);
  * `data/corpus_summary_2012-2025.csv` — per journal-year counts + field-coverage,
    the human-readable "the dataset now spans 2012–2025" evidence.

Run:
    python3 retrieval/build_corpus.py
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict
from dataclasses import asdict
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schema import Record  # noqa: E402
from retrieval.merge import merge  # noqa: E402
from retrieval.coverage_report import cached_get_records, SOURCES  # noqa: E402
from sources import openalex  # noqa: E402  (JOURNALS is the canonical journal set)

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
OUT_JSON = os.path.join(DATA, "corpus_2012-2025.json")
OUT_SUMMARY = os.path.join(DATA, "corpus_summary_2012-2025.csv")

# The full census: 2012 (first SR/MA) → 2025 (most recent complete year).
CORPUS_YEARS = range(2012, 2026)
JOURNALS = list(openalex.JOURNALS)


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #
def fetch_journal(journal: str) -> Dict[str, List[Record]]:
    """Cached per-source record lists for one journal across CORPUS_YEARS."""
    per_source: Dict[str, List[Record]] = {}
    for source in SOURCES:
        recs: List[Record] = []
        for year in CORPUS_YEARS:
            recs += cached_get_records(source, journal, year)
        per_source[source] = recs
        print(f"  {journal[:28]:30s} {source:9s} {len(recs):>4}", file=sys.stderr)
    return per_source


def build() -> List[Record]:
    corpus: List[Record] = []
    for journal in JOURNALS:
        per_source = fetch_journal(journal)
        merged = merge(per_source["openalex"], per_source["crossref"],
                       per_source["eric"])
        # Keep only in-window years (drift can pull an out-of-census twin in).
        merged = [r for r in merged
                  if r.year is None or r.year in CORPUS_YEARS]
        # Stamp the canonical journal name (source display names vary slightly);
        # we know it because retrieval is per-journal.
        for r in merged:
            r.journal = journal
        corpus.extend(merged)
        print(f"  {journal[:28]:30s} merged   {len(merged):>4}", file=sys.stderr)
    return corpus


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def write_json(corpus: List[Record], path: str = OUT_JSON) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump([asdict(r) for r in corpus], fh)


def write_summary(corpus: List[Record], path: str = OUT_SUMMARY) -> None:
    """Per journal-year: counts + field coverage (the 'spans 2012–2025' evidence)."""
    cells: Dict[tuple, List[Record]] = defaultdict(list)
    for r in corpus:
        cells[(r.journal or "?", r.year)].append(r)

    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["journal", "year", "articles", "with_doi", "with_refs",
                    "with_affil", "with_citations"])
        for (journal, year) in sorted(cells, key=lambda k: (k[0], k[1] or 0)):
            recs = cells[(journal, year)]
            w.writerow([
                journal, year, len(recs),
                sum(1 for r in recs if r.doi),
                sum(1 for r in recs if r.references),
                sum(1 for r in recs if r.has_affiliation),
                sum(1 for r in recs if r.cited_by_count is not None),
            ])


def report(corpus: List[Record]) -> None:
    years = [r.year for r in corpus if r.year]
    by_journal: Dict[str, int] = defaultdict(int)
    by_year: Dict[int, int] = defaultdict(int)
    for r in corpus:
        by_journal[r.journal or "?"] += 1
        if r.year:
            by_year[r.year] += 1
    print(f"\n{'=' * 60}")
    print(f"MERGED CORPUS  —  {len(corpus)} articles, "
          f"{min(years)}–{max(years)}")
    print("=" * 60)
    print("\nby journal:")
    for j in sorted(by_journal):
        print(f"  {j:36s} {by_journal[j]:>5}")
    print("\nby year:")
    for y in sorted(by_year):
        print(f"  {y}  {by_year[y]:>4}")
    n = len(corpus)
    print("\nfield coverage:")
    print(f"  with DOI        {sum(1 for r in corpus if r.doi):>5}/{n}")
    print(f"  with references {sum(1 for r in corpus if r.references):>5}/{n}")
    print(f"  with affiliation{sum(1 for r in corpus if r.has_affiliation):>5}/{n}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    print(f"Building merged corpus {CORPUS_YEARS.start}–{CORPUS_YEARS.stop - 1} "
          f"(2012–2024 cached from 1.9; fetching 2025) ...", file=sys.stderr)
    corpus = build()
    write_json(corpus)
    write_summary(corpus)
    report(corpus)
    print(f"\nWrote {OUT_JSON}\n      {OUT_SUMMARY}")
