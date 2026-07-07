"""ERIC source adapter (PLAN task 1.3).

Refactor of the old `ericAPIinterface.py` (pandas-oriented, free-text search)
into the unified `schema.Record` shape used by `sources/openalex.py` and
`sources/crossref.py`, queried the same way — by journal ISSN + publication year.

ERIC is the third triangulation source and the *origin* of 40 of the 64 gold
reviews (the `EJ…` ids). What it uniquely brings:

  * **`subject`** — ERIC's controlled descriptors (Thesaurus terms). These drive
    the keyword-recall screen (title+abstract+subject recovers 63/64 vs 47/64 on
    titles alone), so this adapter is what populates `Record.subject`.
  * **abstracts** (`description`) with good coverage.

What it does NOT have: reference lists, citation counts, author affiliations, or
DOIs — so `references`/`cited_by_count`/`authorships[].institutions` are empty
and records join to the merged set via merge.py's fuzzy title+year fallback
(ERIC records carry no DOI to key on).

**ERIC ISSN gotchas (verified live 2026-07-07):**
  * CALICO is indexed under its **print** ISSN `0742-7778` (the e-ISSN Crossref
    needs, `2056-9017`, returns 0 in ERIC) — the mirror image of the Crossref
    gotcha.
  * Coverage is patchy by journal-year: **LL&T is only in ERIC for 2011–2013**
    (dropped after), and CALICO has a **2015–2018 gap**. ERIC recovers few/no
    articles for those spans — a real coverage limit to report in 1.9, not a bug.

No API key required.

Run directly for a coverage smoke test:
    python3 sources/eric.py
"""
from __future__ import annotations

import os
import sys
import time
from typing import Iterator, List

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from schema import Authorship, Record  # noqa: E402

API = "https://api.ies.ed.gov/eric/"

# Fields to pull back (ERIC returns everything otherwise — keep it lean).
FIELDS = ",".join([
    "id", "title", "author", "source", "publicationdateyear",
    "issn", "subject", "description",
])

# In-scope journals by the ISSN **ERIC recognizes** (note CALICO = print ISSN,
# unlike the Crossref adapter which needs the e-ISSN).
JOURNALS = {
    "Computer Assisted Language Learning": "0958-8221",
    "ReCALL": "0958-3440",
    "CALICO Journal": "0742-7778",   # print ISSN; ERIC returns 0 for e-ISSN 2056-9017
    "Language Learning & Technology": "1094-3501",
}


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def _get(params: dict, max_retries: int = 3) -> dict:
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


def fetch_works(issn: str, year: int, rows: int = 200,
                sleep: float = 0.2) -> Iterator[dict]:
    """Yield raw ERIC doc dicts for one journal-year (start/rows-paginated).

    ERIC wants the ISSN as `ISSN-<num>`; results live under `response.docs`.
    """
    search = f'issn:"ISSN-{issn}" AND publicationdateyear:{year}'
    start = 0
    while True:
        resp = _get({
            "search": search,
            "fields": FIELDS,
            "rows": rows,
            "start": start,
            "format": "json",
        }).get("response", {})
        docs = resp.get("docs", [])
        for doc in docs:
            yield doc
        start += rows
        if start >= resp.get("numFound", 0) or not docs:
            break
        time.sleep(sleep)


# --------------------------------------------------------------------------- #
# Mapping → unified schema
# --------------------------------------------------------------------------- #
def _as_list(v):
    """ERIC fields are sometimes a scalar, sometimes a list."""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _bare_issn(issn):
    """['ISSN-0958-8221'] → '0958-8221'."""
    vals = _as_list(issn)
    if not vals:
        return None
    return vals[0].replace("ISSN-", "").strip() or None


def map_work(doc: dict) -> Record:
    authors = _as_list(doc.get("author"))
    n = len(authors)
    authorships = [
        Authorship(
            display_name=name or None,
            position="first" if i == 0 else ("last" if i == n - 1 else "middle"),
            institutions=[],  # ERIC carries no affiliation data
        )
        for i, name in enumerate(authors)
    ]
    return Record(
        id=doc.get("id"),
        doi=None,                       # ERIC exposes no DOI → fuzzy-joins in merge
        title=doc.get("title"),
        abstract=doc.get("description"),
        year=doc.get("publicationdateyear"),
        journal=doc.get("source"),
        issn=_bare_issn(doc.get("issn")),
        authorships=authorships,
        references=[],                  # ERIC has none
        cited_by_count=None,            # ERIC has none
        concepts=[],
        subject=_as_list(doc.get("subject")),
        source="eric",
        raw_id=doc.get("id"),
    )


def get_records(issn: str, year: int, **kw) -> List[Record]:
    return [map_work(d) for d in fetch_works(issn, year, **kw)]


# --------------------------------------------------------------------------- #
# Coverage smoke test
# --------------------------------------------------------------------------- #
def coverage(records: List[Record]) -> dict:
    n = len(records)
    return {
        "n": n,
        "with_abstract": sum(1 for r in records if r.abstract),
        "with_subject": sum(1 for r in records if r.subject),
        "with_author": sum(1 for r in records if r.authorships),
    }


def _pct(part, whole):
    return f"{(100 * part / whole):.0f}%" if whole else "—"


if __name__ == "__main__":
    # Journal-years chosen to sit inside ERIC's real coverage (LL&T only 2011–13).
    probes = [
        ("Computer Assisted Language Learning", 2013),
        ("ReCALL", 2018),
        ("CALICO Journal", 2013),
        ("Language Learning & Technology", 2013),
    ]
    hdr = f"{'journal-year':38s} {'n':>4} {'abstr':>7} {'subj':>7} {'auth':>7}"
    print(hdr)
    print("-" * len(hdr))
    for name, year in probes:
        c = coverage(get_records(JOURNALS[name], year))
        print(f"{name[:30] + ' ' + str(year):38s} {c['n']:>4} "
              f"{_pct(c['with_abstract'], c['n']):>7} "
              f"{_pct(c['with_subject'], c['n']):>7} "
              f"{_pct(c['with_author'], c['n']):>7}")
