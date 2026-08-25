"""OpenAlex source adapter (PLAN task 1.1).

Query works by journal ISSN + publication year, cursor-paginate the full result
set, and map each work into the unified `schema.Record` — including authorships
(institution + ROR + country_code), `referenced_works`, and `cited_by_count`.
This one adapter feeds Phase 1 (retrieval), Phase 2 (references) and Phase 3B
(affiliations) at once.

No API key required: we use the OpenAlex "polite pool" via `mailto`.

Run directly for a coverage smoke test:
    python3 sources/openalex.py
"""
from __future__ import annotations

import os
import sys
import time
from typing import Dict, Iterator, List

import requests

# Allow `python3 sources/openalex.py` to import the repo-root schema module.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from schema import Authorship, Concept, Institution, Record  # noqa: E402

API = "https://api.openalex.org/works"
MAILTO = "joshua.paiz@gmail.com"

# Trim the payload to the fields we map (keeps responses small + fast).
SELECT = ",".join([
    "id", "doi", "title", "display_name", "publication_year",
    "abstract_inverted_index", "authorships", "referenced_works",
    "cited_by_count", "concepts", "primary_location", "type",
])

# The four in-scope journals (System dropped — PLAN task 0.5). Print ISSN is
# enough; OpenAlex matches any ISSN registered to the source.
JOURNALS: Dict[str, str] = {
    "Computer Assisted Language Learning": "0958-8221",
    "ReCALL": "0958-3440",
    "CALICO Journal": "0742-7778",
    "Language Learning & Technology": "1094-3501",
}


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def _get(params: dict, max_retries: int = 3) -> dict:
    """GET with basic backoff on transient errors / rate limits."""
    for attempt in range(max_retries):
        try:
            r = requests.get(API, params=params, timeout=60)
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
                per_page: int = 200, sleep: float = 0.2) -> Iterator[dict]:
    """Yield raw OpenAlex work dicts for one journal-year (cursor-paginated)."""
    cursor = "*"
    while cursor:
        data = _get({
            "filter": f"primary_location.source.issn:{issn},publication_year:{year}",
            "select": SELECT,
            "per-page": per_page,
            "cursor": cursor,
            "mailto": mailto,
        })
        for work in data.get("results", []):
            yield work
        cursor = data.get("meta", {}).get("next_cursor")
        time.sleep(sleep)


# --------------------------------------------------------------------------- #
# Mapping → unified schema
# --------------------------------------------------------------------------- #
def _bare_doi(doi):
    if not doi:
        return None
    return doi.replace("https://doi.org/", "").strip().lower() or None


def _short_id(oid):
    if not oid:
        return None
    return oid.rsplit("/", 1)[-1]


def reconstruct_abstract(inv):
    """OpenAlex stores abstracts as an inverted index {word: [positions]}."""
    if not inv:
        return None
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    if not pos:
        return None
    return " ".join(pos[i] for i in sorted(pos))


def map_work(w: dict) -> Record:
    src = (w.get("primary_location") or {}).get("source") or {}
    authorships = []
    for a in w.get("authorships", []):
        insts = [
            Institution(name=i.get("display_name"), ror=i.get("ror"),
                        country_code=i.get("country_code"))
            for i in a.get("institutions", [])
        ]
        authorships.append(Authorship(
            display_name=(a.get("author") or {}).get("display_name"),
            position=a.get("author_position"),
            institutions=insts,
        ))
    concepts = [Concept(name=c.get("display_name"), score=c.get("score"))
                for c in w.get("concepts", [])]
    return Record(
        id=_short_id(w.get("id")),
        doi=_bare_doi(w.get("doi")),
        title=w.get("title") or w.get("display_name"),
        abstract=reconstruct_abstract(w.get("abstract_inverted_index")),
        year=w.get("publication_year"),
        journal=src.get("display_name"),
        issn=src.get("issn_l"),
        type=w.get("type"),
        authorships=authorships,
        references=[_short_id(r) for r in (w.get("referenced_works") or [])],
        cited_by_count=w.get("cited_by_count"),
        concepts=concepts,
        source="openalex",
        raw_id=w.get("id"),
    )


def get_records(issn: str, year: int, **kw) -> List[Record]:
    """Convenience: all unified records for one journal-year."""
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
        "with_refs": len(ref_counts),
        "median_refs": median_refs,
        "with_affil": sum(1 for r in records if r.has_affiliation),
        "with_country": sum(1 for r in records if r.countries),
    }


def _pct(part, whole):
    return f"{(100 * part / whole):.0f}%" if whole else "—"


if __name__ == "__main__":
    # A few journal-years that test recent vs. older reference deposition.
    probes = [
        ("Computer Assisted Language Learning", 2023),
        ("ReCALL", 2023),
        ("CALICO Journal", 2018),
        ("Language Learning & Technology", 2023),
        ("Computer Assisted Language Learning", 2013),
    ]
    hdr = f"{'journal-year':38s} {'n':>4} {'DOI':>6} {'refs':>6} {'medR':>5} {'affil':>7} {'cntry':>7}"
    print(hdr)
    print("-" * len(hdr))
    for name, year in probes:
        recs = get_records(JOURNALS[name], year)
        c = coverage(recs)
        label = f"{name[:30]} {year}"
        print(f"{label:38s} {c['n']:>4} "
              f"{_pct(c['with_doi'], c['n']):>6} "
              f"{_pct(c['with_refs'], c['n']):>6} "
              f"{c['median_refs']:>5} "
              f"{_pct(c['with_affil'], c['n']):>7} "
              f"{_pct(c['with_country'], c['n']):>7}")
