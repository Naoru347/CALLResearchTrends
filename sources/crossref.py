"""Crossref source adapter (PLAN task 1.2).

Query works by journal ISSN + publication year via the Crossref REST API and map
each into the unified `schema.Record`. Crossref is the triangulation partner for
OpenAlex: where OpenAlex returns no reference list (notably LL&T), Crossref may
carry publisher-deposited references — that's exactly what the coverage probe
flagged as the binding constraint.

No API key required; pass `mailto` for the Crossref "polite pool".

Run directly for a coverage smoke test:
    python3 sources/crossref.py
"""
from __future__ import annotations

import os
import sys
import time
from typing import Iterator, List

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from schema import Authorship, Institution, Record  # noqa: E402

API = "https://api.crossref.org/works"
MAILTO = "joshua.paiz@gmail.com"
HEADERS = {"User-Agent": f"CALLResearchTrends/0.1 (mailto:{MAILTO})"}

# Same four in-scope journals as the OpenAlex adapter (ISSNs cross-checked).
JOURNALS = {
    "Computer Assisted Language Learning": "0958-8221",
    "ReCALL": "0958-3440",
    "CALICO Journal": "2056-9017",   # e-ISSN; Crossref returns 0 for print ISSN 0742-7778
    "Language Learning & Technology": "1094-3501",
}


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def _get(params: dict, max_retries: int = 3) -> dict:
    for attempt in range(max_retries):
        try:
            r = requests.get(API, params=params, headers=HEADERS, timeout=60)
            if r.status_code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == max_retries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    return {}


def fetch_works(issn: str, year: int, mailto: str = MAILTO,
                rows: int = 200, sleep: float = 0.2) -> Iterator[dict]:
    """Yield raw Crossref work dicts for one journal-year (cursor-paginated).

    NB: no `select` — we need the full `reference` array, which select omits.
    """
    cursor = "*"
    while cursor:
        data = _get({
            "filter": (f"issn:{issn},"
                       f"from-pub-date:{year}-01-01,"
                       f"until-pub-date:{year}-12-31"),
            "rows": rows,
            "cursor": cursor,
            "mailto": mailto,
        })
        msg = data.get("message", {})
        items = msg.get("items", [])
        if not items:
            break
        for item in items:
            yield item
        cursor = msg.get("next-cursor")
        time.sleep(sleep)


# --------------------------------------------------------------------------- #
# Mapping → unified schema
# --------------------------------------------------------------------------- #
def _first(lst):
    return lst[0] if isinstance(lst, list) and lst else None


def _year(item):
    for key in ("issued", "published", "published-print", "published-online"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            return parts[0][0]
    return None


def _institutions(affiliations):
    out = []
    for aff in affiliations or []:
        rors = [x.get("id") for x in (aff.get("id") or [])
                if x.get("id-type") == "ROR"]
        out.append(Institution(name=aff.get("name"),
                               ror=rors[0] if rors else None,
                               country_code=None))  # Crossref has no country
    return out


def _ref_dois(references):
    """DOIs of cited works, where Crossref carries them (many refs are
    unstructured and have no DOI — that gap is itself a coverage signal)."""
    return [r["DOI"].strip().lower() for r in (references or []) if r.get("DOI")]


def map_work(item: dict) -> Record:
    authors = item.get("author") or []
    n = len(authors)
    authorships = []
    for i, a in enumerate(authors):
        name = " ".join(p for p in [a.get("given"), a.get("family")] if p) \
            or a.get("name")
        position = "first" if i == 0 else ("last" if i == n - 1 else "middle")
        authorships.append(Authorship(
            display_name=name or None,
            position=position,
            institutions=_institutions(a.get("affiliation")),
        ))
    doi = (item.get("DOI") or "").strip().lower() or None
    return Record(
        id=doi,
        doi=doi,
        title=_first(item.get("title")),
        abstract=item.get("abstract"),  # JATS-tagged when present; cleaned later
        year=_year(item),
        journal=_first(item.get("container-title")),
        issn=_first(item.get("ISSN")),
        type=item.get("type"),          # e.g. "journal-article", "book-review"
        authorships=authorships,
        references=_ref_dois(item.get("reference")),
        cited_by_count=item.get("is-referenced-by-count"),
        concepts=[],  # Crossref has no concept tagging
        source="crossref",
        raw_id=item.get("DOI"),
    )


def get_records(issn: str, year: int, **kw) -> List[Record]:
    return [map_work(w) for w in fetch_works(issn, year, **kw)]


# --------------------------------------------------------------------------- #
# Coverage smoke test
# --------------------------------------------------------------------------- #
def coverage(records: List[Record]) -> dict:
    n = len(records)
    ref_counts = [r.n_references for r in records if r.references]
    median_refs = sorted(ref_counts)[len(ref_counts) // 2] if ref_counts else 0
    return {
        "n": n,
        "with_doi": sum(1 for r in records if r.doi),
        "with_ref_dois": len(ref_counts),
        "median_refs": median_refs,
        "with_affil": sum(1 for r in records if r.has_affiliation),
    }


def _pct(part, whole):
    return f"{(100 * part / whole):.0f}%" if whole else "—"


if __name__ == "__main__":
    probes = [
        ("Language Learning & Technology", 2023),
        ("CALICO Journal", 2018),
        ("ReCALL", 2023),
        ("Computer Assisted Language Learning", 2023),
    ]
    hdr = f"{'journal-year':38s} {'n':>4} {'DOI':>6} {'refDOIs':>8} {'medR':>5} {'affil':>7}"
    print(hdr)
    print("-" * len(hdr))
    for name, year in probes:
        c = coverage(get_records(JOURNALS[name], year))
        print(f"{name[:30] + ' ' + str(year):38s} {c['n']:>4} "
              f"{_pct(c['with_doi'], c['n']):>6} "
              f"{_pct(c['with_ref_dois'], c['n']):>8} "
              f"{c['median_refs']:>5} "
              f"{_pct(c['with_affil'], c['n']):>7}")
