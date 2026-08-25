"""Cross-source merge & dedup (PLAN task 1.4).

Take the unified `schema.Record` lists emitted by the source adapters
(`sources/openalex.py`, `sources/crossref.py`, later `sources/eric.py`) and fold
them into ONE record per real-world article:

  1. group on a normalized DOI (the reliable key);
  2. for records that carry no DOI, fall back to a fuzzy title + same-year match
     against the already-merged pool.

When several sources describe the same article their fields are reconciled by a
fixed source priority (openalex > crossref > eric) with gap-filling: the
higher-priority source wins each field, and a missing field is back-filled from
the next source that has it. Two banked findings drive that ordering:

  * **Affiliations / country come from OpenAlex** (Crossref deposits ~none), so
    OpenAlex authorships are preferred.
  * **References live in different id-spaces** — OpenAlex `references` are
    OpenAlex work-ids (W…), Crossref `references` are DOIs. They are NOT
    interchangeable, so we never concatenate them: we take the reference list
    from the single highest-priority source that has one (OpenAlex first, since
    the Phase-3 co-citation engine works in OpenAlex id-space). The merged
    record's `source` string records the provenance, e.g. "openalex+crossref".

Run directly for a dedup smoke test on one journal-year:
    python3 retrieval/merge.py
"""
from __future__ import annotations

import copy
import os
import re
import sys
from collections import defaultdict
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from schema import Record  # noqa: E402

# rapidfuzz is the intended dependency (fast C-backed ratio); fall back to the
# stdlib so the merge runs before the venv is provisioned (PLAN task 0.1).
try:
    from rapidfuzz import fuzz

    def _title_ratio(a: str, b: str) -> float:
        return fuzz.token_sort_ratio(a, b)
except ImportError:  # pragma: no cover - exercised only without rapidfuzz
    from difflib import SequenceMatcher

    def _title_ratio(a: str, b: str) -> float:
        # token_sort_ratio ~= order-insensitive; mimic by sorting tokens first.
        a = " ".join(sorted(a.split()))
        b = " ".join(sorted(b.split()))
        return 100.0 * SequenceMatcher(None, a, b).ratio()


# Lower number = preferred source when reconciling fields.
SOURCE_PRIORITY = {"openalex": 0, "crossref": 1, "eric": 2}

# DOI-less records (chiefly ERIC) join via the fuzzy fallback. ERIC is coded by
# issue year while OpenAlex/Crossref index by the earlier online-first year, so a
# strict same-year match strands ~half of ERIC's records as duplicate standalones
# (verified: 10/14 unmerged CALL-2013 ERIC rows were exact-title twins one year
# off). Allow this much drift; the strict title threshold remains the real guard.
FUZZY_YEAR_WINDOW = 3

# Fields back-filled from a lower-priority source only when the winner's is empty.
_SCALAR_FIELDS = ("doi", "title", "abstract", "year", "journal", "issn",
                  "type", "cited_by_count")


# --------------------------------------------------------------------------- #
# Normalization
# --------------------------------------------------------------------------- #
_DOI_PREFIXES = (
    "https://doi.org/", "http://doi.org/",
    "https://dx.doi.org/", "http://dx.doi.org/",
    "doi:",
)


def normalize_doi(doi: Optional[str]) -> Optional[str]:
    """Bare, lowercased DOI (no resolver prefix) or None.

    The adapters already emit fairly clean DOIs; this is the belt-and-suspenders
    pass so the grouping key is identical no matter which adapter produced it.
    """
    if not doi:
        return None
    d = doi.strip().lower()
    for prefix in _DOI_PREFIXES:
        if d.startswith(prefix):
            d = d[len(prefix):]
            break
    return d or None


def _norm_title(title: Optional[str]) -> str:
    """Collapse to lowercase alphanumeric tokens for fuzzy comparison."""
    if not title:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def _priority(rec: Record) -> int:
    # A merged record's source is "openalex+crossref"; rank by its first source.
    first = (rec.source or "").split("+")[0]
    return SOURCE_PRIORITY.get(first, 99)


# --------------------------------------------------------------------------- #
# Combine
# --------------------------------------------------------------------------- #
def _combine(records: List[Record]) -> Record:
    """Fold same-article records into one (priority winner + gap-fill)."""
    ordered = sorted(records, key=_priority)
    merged = copy.deepcopy(ordered[0])
    for other in ordered[1:]:
        for f in _SCALAR_FIELDS:
            if not getattr(merged, f) and getattr(other, f):
                setattr(merged, f, getattr(other, f))
        # List fields: take from priority winner; back-fill only if winner empty.
        # References are NOT merged across id-spaces — see module docstring.
        if not merged.authorships and other.authorships:
            merged.authorships = copy.deepcopy(other.authorships)
        if not merged.references and other.references:
            merged.references = list(other.references)
        if not merged.concepts and other.concepts:
            merged.concepts = copy.deepcopy(other.concepts)
        # Subject descriptors come from ERIC (openalex/crossref leave them empty).
        if not merged.subject and other.subject:
            merged.subject = list(other.subject)
    merged.doi = normalize_doi(merged.doi)
    # Provenance, de-duplicated and in priority order.
    seen = []
    for r in ordered:
        for s in (r.source or "").split("+"):
            if s and s not in seen:
                seen.append(s)
    merged.source = "+".join(seen)
    return merged


def _best_fuzzy_match(rec: Record, pool: List[Record],
                      threshold: float) -> Optional[Record]:
    """Best same-year title match for a DOI-less record, or None."""
    t = _norm_title(rec.title)
    if not t:
        return None
    best, best_score = None, threshold
    for cand in pool:
        if rec.year and cand.year and \
                abs(rec.year - cand.year) > FUZZY_YEAR_WINDOW:
            continue
        score = _title_ratio(t, _norm_title(cand.title))
        if score >= best_score:
            best, best_score = cand, score
    return best


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def merge(*record_lists: List[Record], title_threshold: float = 90.0) -> List[Record]:
    """Merge & dedup records from one or more sources into one-per-article.

    DOI-bearing records group on the normalized DOI; DOI-less records are
    fuzzy-matched (title + same year) against the merged pool, and appended
    as standalone records when nothing clears `title_threshold`.
    """
    all_records = [r for lst in record_lists for r in lst]

    by_doi: dict = defaultdict(list)
    no_doi: List[Record] = []
    for r in all_records:
        d = normalize_doi(r.doi)
        (by_doi[d].append(r) if d else no_doi.append(r))

    merged: List[Record] = [_combine(recs) for recs in by_doi.values()]

    # Sequentially fold DOI-less records in; matching against the growing pool
    # also lets two DOI-less records of the same article collapse together.
    for r in no_doi:
        match = _best_fuzzy_match(r, merged, title_threshold)
        if match is not None:
            merged[merged.index(match)] = _combine([match, r])
        else:
            merged.append(_combine([r]))
    return merged


# --------------------------------------------------------------------------- #
# Dedup smoke test
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from sources import crossref, openalex

    # CALL 2013: clean DOIs + references in both sources — a good dedup probe.
    name, year = "Computer Assisted Language Learning", 2013
    oa = openalex.get_records(openalex.JOURNALS[name], year)
    cr = crossref.get_records(crossref.JOURNALS[name], year)
    merged = merge(oa, cr)

    prov: dict = defaultdict(int)
    for r in merged:
        prov[r.source] += 1

    overlap = len(oa) + len(cr) - len(merged)
    print(f"{name} {year}")
    print(f"  OpenAlex records : {len(oa)}")
    print(f"  Crossref records : {len(cr)}")
    print(f"  Merged records   : {len(merged)}")
    print(f"  Matched in both  : {overlap}")
    print(f"  with DOI         : {sum(1 for r in merged if r.doi)}/{len(merged)}")
    print(f"  with references  : {sum(1 for r in merged if r.references)}/{len(merged)}")
    print("  provenance:")
    for src, n in sorted(prov.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"    {src:24s} {n:>4}")
