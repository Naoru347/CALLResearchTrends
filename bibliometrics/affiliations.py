"""Author / affiliation enrichment (PLAN task 3B.1).

Flatten the curated research corpus's OpenAlex `authorships[]` into a tidy
**authorship table** — one row per (article, author, institution) — carrying the
institution name, ROR id, and ISO country code that every later Phase-3B
analysis reads (Carnegie R-status, gender, collaboration, citation patterns).

Two grains are emitted:
  * `data/authorships.csv` — the long table (article × author × institution);
  * per-article and per-author rollups used by the reporting helpers.

The corpus already carries affiliations for ~75% of research articles (OpenAlex;
Crossref/ERIC deposit almost none — banked finding). Coverage is **reported, not
assumed**: the console summary states affiliation/country completeness by journal
so the write-up can caveat LL&T's thinner affiliation data.

A tiny editorial-author denylist ("Staff LLT", …) keeps journal front-matter
bylines out of the author analyses.

Run:
    python3 bibliometrics/affiliations.py
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict
from typing import Dict, Iterable, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
CORPUS_RESEARCH = os.path.join(DATA, "corpus_research_2012-2025.json")
OUT_AUTHORSHIPS = os.path.join(DATA, "authorships.csv")

# Non-person bylines OpenAlex/ERIC attach to editorial matter — excluded from
# the author-level analyses (they are not researchers).
EDITORIAL_AUTHORS = {"staff llt", "staff", "editor", "editors", "the editors",
                     "editorial board", "anonymous"}


def is_person(name: Optional[str]) -> bool:
    return bool(name) and name.strip().lower() not in EDITORIAL_AUTHORS


# --------------------------------------------------------------------------- #
# Load + flatten
# --------------------------------------------------------------------------- #
def load_research() -> List[dict]:
    with open(CORPUS_RESEARCH, encoding="utf-8") as fh:
        return json.load(fh)


class AuthorRow:
    __slots__ = ("article_id", "doi", "journal", "year", "author", "position",
                 "institution", "ror", "country", "cited_by")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))


def flatten(records: Iterable[dict], persons_only: bool = True) -> List[AuthorRow]:
    """One row per (article, author, institution). Authors with no institution
    still get a row (institution/ror/country = None) so author-level counts are
    complete even when affiliation is missing."""
    rows: List[AuthorRow] = []
    for r in records:
        base = dict(article_id=r.get("id"), doi=r.get("doi"),
                    journal=r.get("journal"), year=r.get("year"),
                    cited_by=r.get("cited_by_count"))
        for a in r.get("authorships") or []:
            name = a.get("display_name")
            if persons_only and not is_person(name):
                continue
            insts = a.get("institutions") or []
            if not insts:
                rows.append(AuthorRow(author=name, position=a.get("position"),
                                      institution=None, ror=None, country=None,
                                      **base))
            for inst in insts:
                rows.append(AuthorRow(
                    author=name, position=a.get("position"),
                    institution=inst.get("name"), ror=inst.get("ror"),
                    country=inst.get("country_code"), **base))
    return rows


# --------------------------------------------------------------------------- #
# Rollups
# --------------------------------------------------------------------------- #
def author_index(rows: List[AuthorRow]) -> Dict[str, dict]:
    """Per author: article count, journals, countries, institutions, citations."""
    idx: Dict[str, dict] = defaultdict(lambda: {
        "articles": set(), "journals": set(), "countries": set(),
        "institutions": set(), "citations": 0})
    for r in rows:
        if not r.author:
            continue
        a = idx[r.author]
        a["articles"].add(r.article_id)
        if r.journal:
            a["journals"].add(r.journal)
        if r.country:
            a["countries"].add(r.country)
        if r.institution:
            a["institutions"].add(r.institution)
    # citations counted once per article
    seen = defaultdict(set)
    for r in rows:
        if r.author and r.article_id not in seen[r.author]:
            seen[r.author].add(r.article_id)
            idx[r.author]["citations"] += (r.cited_by or 0)
    return idx


def country_index(rows: List[AuthorRow]) -> Dict[str, set]:
    """Per country: set of article ids with at least one author there."""
    idx: Dict[str, set] = defaultdict(set)
    for r in rows:
        if r.country:
            idx[r.country].add(r.article_id)
    return idx


# --------------------------------------------------------------------------- #
# Output + report
# --------------------------------------------------------------------------- #
def write_authorships(rows: List[AuthorRow], path: str = OUT_AUTHORSHIPS) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["article_id", "doi", "journal", "year", "author",
                    "position", "institution", "ror", "country", "cited_by"])
        for r in rows:
            w.writerow([r.article_id, r.doi or "", r.journal, r.year, r.author,
                        r.position or "", r.institution or "", r.ror or "",
                        r.country or "", r.cited_by if r.cited_by is not None else ""])


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "—"


def report(records: List[dict], rows: List[AuthorRow]) -> None:
    print("\n" + "=" * 66)
    print("AUTHOR / AFFILIATION ENRICHMENT (3B.1)")
    print("=" * 66)
    n = len(records)
    with_aff = sum(1 for r in records
                   if any(a.get("institutions") for a in r.get("authorships") or []))
    with_ctry = sum(1 for r in records
                    if any(i.get("country_code")
                           for a in r.get("authorships") or []
                           for i in a.get("institutions") or []))
    print(f"  research articles          : {n}")
    print(f"  with >=1 affiliation        : {with_aff}  ({_pct(with_aff, n)})")
    print(f"  with >=1 country code       : {with_ctry}  ({_pct(with_ctry, n)})")

    print("\n  affiliation coverage by journal:")
    by_j: Dict[str, List[dict]] = defaultdict(list)
    for r in records:
        by_j[r.get("journal") or "?"].append(r)
    for j in sorted(by_j):
        recs = by_j[j]
        aff = sum(1 for r in recs
                  if any(a.get("institutions") for a in r.get("authorships") or []))
        print(f"    {j[:34]:34s} {aff:>4}/{len(recs):<4} ({_pct(aff, len(recs))})")

    ai = author_index(rows)
    ci = country_index(rows)
    print(f"\n  distinct researchers        : {len(ai)}")
    print(f"  distinct author countries   : {len(ci)}")
    print("  most prolific authors (articles | citations):")
    for name, a in sorted(ai.items(),
                          key=lambda kv: (-len(kv[1]['articles']), -kv[1]['citations']))[:8]:
        print(f"    {name[:30]:30s} {len(a['articles']):>3} | {a['citations']:>5}  "
              f"[{', '.join(sorted(a['countries'])) or '—'}]")
    print("  top author countries (articles):")
    for c, arts in sorted(ci.items(), key=lambda kv: -len(kv[1]))[:10]:
        print(f"    {c}  {len(arts):>4}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    records = load_research()
    rows = flatten(records)
    write_authorships(rows)
    report(records, rows)
    print(f"\nWrote {OUT_AUTHORSHIPS}  ({len(rows)} authorship rows)")
