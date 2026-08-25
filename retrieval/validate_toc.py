"""Curate the corpus to research articles & state coverage (PLAN task 1.8).

Task 1.7 built a *complete but raw* ISSN pull (`data/corpus_2012-2025.json`,
2,540 records). Task 1.8 turns that into the number RQ1 needs — how many
*research articles* each journal published, and how well the pipeline covers the
journals' output — by doing two things:

  1. **Curate** each record → research vs front-matter, primarily on the
     OpenAlex/Crossref work `type` (`article`/`review` = research; `paratext`,
     `editorial`, `erratum`, `book-chapter` = front/back matter), with a *narrow*
     title rule for the residue publishers mistype as `article` ("Statement of
     retraction", "Reviewers for …", "Editorial Board"). The title rule is
     deliberately narrow: a broad "review" rule would delete the systematic /
     scoping / scientometric **reviews that are the study's whole point**.
       → writes `data/corpus_research_2012-2025.{json,csv}`.

  2. **State coverage** by reconciling the curated 2012–2023 research set against
     the hand-built 1,301-article population (the only article-level ground truth
     we have; no official journal ToC files exist). Every population article is
     recovered (1.9: 99.8%), so coverage of *known* articles ≈ 100%; the news is
     the other direction — the pipeline surfaces **net-new** research the manual
     ERIC harvest missed, concentrated in CALICO & LL&T where ERIC under-indexes.

**Honest caveats (report, don't hide):** (a) corpus `year` = online-first year,
so the 2012–2023 slice includes items whose issue is 2024+ (drift); (b) `type`
is imperfect — some net-new are still publisher-mistyped editorials/notices. Both
are finalized by the Phase 4.7 LLM screen; 1.8's net-new list is *candidates*.

The `is_research()` / `classify()` helpers are the reusable curation gate for
Phase 3 (co-citation corpus) and Phase 4.7 (the screen's non-LLM prefilter).

Run:
    python3 retrieval/validate_toc.py
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from retrieval.match_gold import _gold_ratio, STRONG  # noqa: E402
from retrieval.merge import _norm_title  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
CORPUS_JSON = os.path.join(DATA, "corpus_2012-2025.json")
POP_CSV = os.path.join(DATA, "population_2012-2023.csv")
OUT_JSON = os.path.join(DATA, "corpus_research_2012-2025.json")
OUT_CSV = os.path.join(DATA, "corpus_research_2012-2025.csv")
OUT_COVERAGE = os.path.join(DATA, "toc_coverage_2012-2025.csv")
OUT_NETNEW = os.path.join(DATA, "netnew_candidates_2012-2023.csv")

POP_SPAN = range(2012, 2024)   # the population's issue-year span (ground truth)

# --------------------------------------------------------------------------- #
# Curation gate  (reused by Phase 3 corpus + Phase 4.7 prefilter)
# --------------------------------------------------------------------------- #
# Work types that are never a codeable research article.
NON_RESEARCH_TYPES = {
    "paratext", "editorial", "erratum", "letter", "book-review", "book-chapter",
    "peer-review", "grant", "reference-entry", "dataset", "other",
    "component", "report",
}
# Work types we accept as research (article-like). `review` MUST stay in — the
# gold set is 21/64 `review`-typed. Unknown/None types (ERIC-only rows, an actual
# research index) are accepted by default and only dropped by the title rule.
RESEARCH_TYPES = {"article", "review", "journal-article", "preprint",
                  "proceedings-article"}

# NARROW front-matter titles — only strings that never head a real article, to
# catch items publishers mistype as `article`. Tuned against the observed net-new
# residue; intentionally excludes bare "review"/"book review of" so real reviews
# survive. Verified not to hit any of the 64 gold reviews.
_FRONTMATTER_TITLE = re.compile(
    r"\b("
    r"editorial board|editorial\s*$|guest editorial|from the editor|"
    r"statement of (retraction|removal|withdrawal)|"
    r"(notice|note) of (retraction|removal)|retraction note|"
    r"corrigend|erratum|errata|"
    r"reviewers? for|list of reviewers|acknowledge?ment.{0,20}review|"
    r"call for (papers|proposals|abstracts)|"
    r"front ?matter|back ?matter|table of contents|"
    r"in memoriam|obituary|issue information|masthead|"
    r"thank you to (our )?reviewers"
    r")",
    re.I,
)


def is_frontmatter(title: Optional[str], work_type: Optional[str]) -> bool:
    """True if a record is front/back matter rather than a research article."""
    if not title or not title.strip():
        return True                          # untitled → not a codeable article
    if _FRONTMATTER_TITLE.search(title):
        return True
    if work_type in NON_RESEARCH_TYPES:
        return True
    return False


def is_research(record: dict) -> bool:
    return not is_frontmatter(record.get("title"), record.get("type"))


# --------------------------------------------------------------------------- #
# Population reconciliation  (reverse of 1.9: which research is NOT in the 1,301)
# --------------------------------------------------------------------------- #
# corpus year = online-first (earlier); population year = issue year (up to 3 yr
# later, occasionally 1 earlier). So for a corpus record year Yc, a population
# twin's issue year sits in [Yc-1, Yc+3] — the mirror of match_gold's window.
POP_BACK, POP_FWD = 1, 3


def load_population(path: str = POP_CSV) -> Dict[str, List[dict]]:
    by_journal: Dict[str, List[dict]] = defaultdict(list)
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            by_journal[row["journal"].strip()].append(row)
    return by_journal


def in_population(rec: dict, pop_by_journal: Dict[str, List[dict]]) -> Tuple[bool, float]:
    yc = rec.get("year")
    at = _norm_title(rec.get("title"))
    if not at:
        return False, 0.0
    best = 0.0
    for p in pop_by_journal.get(rec.get("journal"), []):
        yp = int(p["year"])
        if yc and not (yc - POP_BACK <= yp <= yc + POP_FWD):
            continue
        score = _gold_ratio(at, _norm_title(p["title"]))
        if score > best:
            best = score
    return best >= STRONG, best


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "—"


def run() -> None:
    corpus = json.load(open(CORPUS_JSON, encoding="utf-8"))
    research = [r for r in corpus if is_research(r)]
    frontmatter = [r for r in corpus if not is_research(r)]

    # -- write the curated research corpus -- #
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(research, fh)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "doi", "journal", "year", "type", "source",
                    "n_authors", "n_references", "cited_by_count", "title"])
        for r in research:
            w.writerow([r.get("id"), r.get("doi") or "", r.get("journal"),
                        r.get("year"), r.get("type") or "", r.get("source"),
                        len(r.get("authorships") or []),
                        len(r.get("references") or []),
                        r.get("cited_by_count") if r.get("cited_by_count") is not None else "",
                        r.get("title") or ""])

    # -- reconcile the 2012–2023 slice against the population -- #
    pop = load_population()
    pop_n = sum(len(v) for v in pop.values())
    slice_ = [r for r in research if r.get("year") in POP_SPAN]
    matched, netnew = [], []
    for r in slice_:
        ok, _ = in_population(r, pop)
        (matched if ok else netnew).append(r)

    # ---- console report ---- #
    yrs = [r["year"] for r in research if r.get("year")]
    print("\n" + "=" * 68)
    print(f"CORPUS CURATION & COVERAGE — {min(yrs)}–{max(yrs)}")
    print("=" * 68)
    print(f"\nRaw corpus            : {len(corpus)}")
    print(f"  research articles   : {len(research)}")
    print(f"  front / back matter : {len(frontmatter)}  "
          f"({_pct(len(frontmatter), len(corpus))})")

    print("\nResearch articles by journal-year:")
    cells: Dict[str, Dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for r in research:
        if r.get("year"):
            cells[r["journal"]][r["year"]] += 1
    all_years = sorted({y for j in cells.values() for y in j})
    print(f"  {'journal':32s} " + " ".join(f"{y%100:>3}" for y in all_years) + "   tot")
    for j in sorted(cells):
        row = cells[j]
        print(f"  {j[:32]:32s} " +
              " ".join(f"{row.get(y, 0):>3}" for y in all_years) +
              f"   {sum(row.values()):>4}")

    print(f"\nCoverage vs the {pop_n}-article population (2012–2023):")
    print(f"  research 2012–2023        : {len(slice_)}")
    print(f"  recovered in population    : {len(matched)}")
    print(f"  NET-NEW (missed by manual) : {len(netnew)}   "
          f"<- candidates for the 4.7 screen")
    print("  net-new by journal:")
    nn_j: Dict[str, int] = defaultdict(int)
    for r in netnew:
        nn_j[r["journal"]] += 1
    for j in sorted(nn_j, key=lambda k: -nn_j[k]):
        print(f"    {j[:34]:36s} {nn_j[j]:>4}")

    # ---- coverage table (per journal-year, 2012–2023) ---- #
    with open(OUT_COVERAGE, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["journal", "year", "research", "in_population",
                    "net_new", "population"])
        pop_cnt: Dict[Tuple[str, int], int] = defaultdict(int)
        for j, rows in pop.items():
            for p in rows:
                pop_cnt[(j, int(p["year"]))] += 1
        m_cnt: Dict[Tuple[str, int], int] = defaultdict(int)
        n_cnt: Dict[Tuple[str, int], int] = defaultdict(int)
        for r in matched:
            m_cnt[(r["journal"], r["year"])] += 1
        for r in netnew:
            n_cnt[(r["journal"], r["year"])] += 1
        for j in sorted(cells):
            for y in POP_SPAN:
                res = cells[j].get(y, 0)
                if not res and not pop_cnt.get((j, y)):
                    continue
                w.writerow([j, y, res, m_cnt.get((j, y), 0),
                            n_cnt.get((j, y), 0), pop_cnt.get((j, y), 0)])

    # ---- net-new candidates (for eyeball / the 4.7 screen) ---- #
    with open(OUT_NETNEW, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "doi", "journal", "year", "type", "source", "title"])
        for r in sorted(netnew, key=lambda x: (x["journal"], x["year"])):
            w.writerow([r.get("id"), r.get("doi") or "", r["journal"], r["year"],
                        r.get("type") or "", r.get("source"), r.get("title") or ""])

    print(f"\nWrote {OUT_JSON}\n      {OUT_CSV}\n      {OUT_COVERAGE}"
          f"\n      {OUT_NETNEW}")


if __name__ == "__main__":
    run()
