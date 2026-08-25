"""Reference-completeness enrichment & coverage (PLAN tasks 1.6 + 2.1).

The merged corpus (`data/corpus_2012-2025.json`, built by `build_corpus.py`)
already carries a `references` list per record, taken by `merge.py` from the
single highest-priority source that deposited one. This module does the two
things that reference list still needs before Phase 3 can co-cite on it:

  1. **Report reference-completeness coverage** — the *binding constraint* for
     the whole scientometric layer (feasibility banked it, not corpus size).
     Reported overall, per journal, per year, and — the 1.6 headline — for the
     **64 gold reviews** specifically, so we can state plainly how far past the
     spike's 16/64 we are and which reviews still need a manual reference list.

  2. **Normalize the reference id-space.** `merge.py` deliberately never mixes
     id-spaces: a record's references are *either* OpenAlex work-ids (`W…`, the
     bulk) *or* Crossref DOIs (the handful of Crossref-only-ref records), never
     both. Co-citation needs ONE space or a work cited as `W123` by one review
     and as a DOI by another never registers as co-cited. We canonicalize to
     **OpenAlex W-id space** (the majority, and OpenAlex de-duplicates works
     well): DOI-space reference lists are resolved DOI→W via a cached OpenAlex
     lookup; any DOI that doesn't resolve is kept as `doi:<doi>` so it still
     co-cites with an identical DOI elsewhere. The result is one edge list
     (citing record → canonical cited ids) that Phase 3 reads directly.

**LL&T / CALICO gap (don't re-litigate):** LL&T deposits no references in any
source and older CALICO ~none. OpenCitations/COCI is built *from* Crossref
reference deposits, so it recovers nothing Crossref lacks — it cannot close this
gap. The answer (per the plan) is a small manual PDF backfill of those reviews'
reference lists; this module emits that worklist rather than pretending an API
fills it.

Outputs:
  * `data/references_2012-2025.json` — {record_key: [canonical cited ids]} for the
    whole corpus (Phase 2.1 substrate + the Phase 3 co-citation input);
  * `data/reference_coverage.csv` — per journal-year completeness (records, with
    refs, median refs, resolvable-to-W %);
  * `data/reference_backfill_reviews.csv` — the gold reviews with no reference
    list, for manual PDF entry (the LL&T/CALICO residue).

Run:
    python3 retrieval/references.py
"""
from __future__ import annotations

import csv
import json
import os
import statistics
import sys
import time
from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
CORPUS_JSON = os.path.join(DATA, "corpus_2012-2025.json")
GOLD_MATCHES = os.path.join(DATA, "gold_matches.csv")
CACHE_DIR = os.path.join(DATA, "cache", "refs")

OUT_REFS = os.path.join(DATA, "references_2012-2025.json")
OUT_COVERAGE = os.path.join(DATA, "reference_coverage.csv")
OUT_BACKFILL = os.path.join(DATA, "reference_backfill_reviews.csv")

OPENALEX = "https://api.openalex.org/works"
MAILTO = "joshua.paiz@gmail.com"


# --------------------------------------------------------------------------- #
# Canonical record key & reference id-space
# --------------------------------------------------------------------------- #
def record_key(rec: dict) -> str:
    """Stable canonical id for a corpus record: OpenAlex W-id if it has one
    (co-citation space), else its DOI, else a title-derived last resort."""
    rid = rec.get("id")
    if rid and str(rid).startswith("W"):
        return rid
    if rec.get("doi"):
        return f"doi:{rec['doi'].lower()}"
    return f"title:{(rec.get('title') or '')[:80].lower()}"


def _ref_space(refs: List[str]) -> str:
    """Which id-space a record's reference list is in (they're homogeneous)."""
    if not refs:
        return "none"
    s = str(refs[0])
    if s.startswith("W"):
        return "openalex"
    return "doi"


# --------------------------------------------------------------------------- #
# DOI -> OpenAlex W-id resolution (cached), so DOI-space refs join the W-space
# --------------------------------------------------------------------------- #
def _norm_doi(doi: str) -> str:
    d = doi.strip().lower()
    for p in ("https://doi.org/", "http://doi.org/", "doi:"):
        if d.startswith(p):
            d = d[len(p):]
    return d


def _load_doi_cache() -> Dict[str, Optional[str]]:
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, "doi_to_wid.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def _save_doi_cache(cache: Dict[str, Optional[str]]) -> None:
    path = os.path.join(CACHE_DIR, "doi_to_wid.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)


def resolve_dois_to_wids(dois: Iterable[str],
                         cache: Dict[str, Optional[str]]) -> Dict[str, Optional[str]]:
    """Batch-resolve DOIs to OpenAlex W-ids (50 per request), memoized to disk.

    Unknown DOIs map to None (kept in the cache so we don't re-ask). Only the
    Crossref-only-ref records hit this path, so the volume is tiny.
    """
    want = sorted({_norm_doi(d) for d in dois if d})
    missing = [d for d in want if d not in cache]
    for i in range(0, len(missing), 50):
        batch = missing[i:i + 50]
        filt = "doi:" + "|".join(batch)
        try:
            r = requests.get(OPENALEX, params={
                "filter": filt, "select": "id,doi",
                "per-page": 50, "mailto": MAILTO,
            }, timeout=60)
            r.raise_for_status()
            found = {}
            for w in r.json().get("results", []):
                d = _norm_doi(w.get("doi") or "")
                wid = (w.get("id") or "").rsplit("/", 1)[-1] or None
                if d:
                    found[d] = wid
            for d in batch:
                cache[d] = found.get(d)  # None if OpenAlex doesn't know it
        except requests.RequestException:
            for d in batch:
                cache.setdefault(d, None)
        time.sleep(0.2)
    _save_doi_cache(cache)
    return cache


def canonical_refs(rec: dict, doi_cache: Dict[str, Optional[str]]) -> List[str]:
    """A record's reference list mapped into canonical (W-id-preferred) space."""
    refs = rec.get("references") or []
    if _ref_space(refs) == "openalex":
        return list(refs)
    out = []
    for d in refs:
        w = doi_cache.get(_norm_doi(d))
        out.append(w if w else f"doi:{_norm_doi(d)}")
    return out


# --------------------------------------------------------------------------- #
# Load corpus + gold reviews
# --------------------------------------------------------------------------- #
def load_corpus() -> List[dict]:
    with open(CORPUS_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def gold_review_keys(corpus: List[dict]) -> Dict[str, dict]:
    """Map each resolved gold review to its corpus record (by W-id then DOI)."""
    by_oaid = {r["id"]: r for r in corpus if r.get("id")}
    by_doi = {r["doi"].lower(): r for r in corpus if r.get("doi")}
    out: Dict[str, dict] = {}
    with open(GOLD_MATCHES, newline="", encoding="utf-8") as fh:
        for g in csv.DictReader(fh):
            rec = by_oaid.get(g["source_id"]) or by_doi.get((g["doi"] or "").lower())
            if rec is not None:
                out[g["gold_id"]] = rec
    return out


# --------------------------------------------------------------------------- #
# Coverage reporting
# --------------------------------------------------------------------------- #
def _completeness(records: List[dict]) -> dict:
    counts = [len(r.get("references") or []) for r in records]
    with_refs = [c for c in counts if c]
    return {
        "n": len(records),
        "with_refs": len(with_refs),
        "median": int(statistics.median(with_refs)) if with_refs else 0,
        "total_refs": sum(with_refs),
    }


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "—"


def report(corpus: List[dict], gold: Dict[str, dict],
           doi_cache: Dict[str, Optional[str]]) -> None:
    print("\n" + "=" * 70)
    print("REFERENCE-COMPLETENESS COVERAGE  (2012–2025 corpus)")
    print("=" * 70)

    # -- id-space census ---------------------------------------------------- #
    spaces = defaultdict(int)
    for r in corpus:
        spaces[_ref_space(r.get("references") or [])] += 1
    print(f"\nReference id-space across {len(corpus)} records: "
          f"OpenAlex(W) {spaces['openalex']} / DOI {spaces['doi']} / "
          f"none {spaces['none']}")

    # -- overall + per journal ---------------------------------------------- #
    by_j: Dict[str, List[dict]] = defaultdict(list)
    for r in corpus:
        by_j[r.get("journal") or "?"].append(r)
    print("\nCompleteness by journal (whole corpus):")
    print(f"  {'journal':36s} {'n':>5} {'w/refs':>8} {'rate':>6} {'medR':>5}")
    allc = _completeness(corpus)
    for j in sorted(by_j):
        c = _completeness(by_j[j])
        print(f"  {j[:36]:36s} {c['n']:>5} {c['with_refs']:>8} "
              f"{_pct(c['with_refs'], c['n']):>6} {c['median']:>5}")
    print(f"  {'ALL':36s} {allc['n']:>5} {allc['with_refs']:>8} "
          f"{_pct(allc['with_refs'], allc['n']):>6} {allc['median']:>5}")

    # -- the 1.6 headline: the 64 gold reviews ------------------------------ #
    print("\n" + "-" * 70)
    print("THE 64 GOLD REVIEWS (PLAN 1.6 acceptance — spike baseline was 16/64):")
    review_recs = list(gold.values())
    rc = _completeness(review_recs)
    print(f"  resolved to a corpus record : {len(gold)}/64")
    print(f"  WITH a reference list        : {rc['with_refs']}/{len(gold)}  "
          f"(median {rc['median']} refs)   <-- vs 16/64 spike")
    rev_by_j: Dict[str, List[dict]] = defaultdict(list)
    for rec in review_recs:
        rev_by_j[rec.get("journal") or "?"].append(rec)
    print("  by journal:")
    for j in sorted(rev_by_j):
        c = _completeness(rev_by_j[j])
        print(f"    {j[:34]:34s} {c['with_refs']:>2}/{c['n']:<2} with refs")

    # -- the backfill worklist ---------------------------------------------- #
    backfill = [(gid, rec) for gid, rec in gold.items()
                if not (rec.get("references") or [])]
    print(f"\n  reviews needing a manual PDF reference list: {len(backfill)} "
          f"(LL&T/CALICO — no API deposits them)")


# --------------------------------------------------------------------------- #
# Outputs
# --------------------------------------------------------------------------- #
def write_reference_map(corpus: List[dict],
                        doi_cache: Dict[str, Optional[str]]) -> Tuple[int, int]:
    """Write {record_key: [canonical cited ids]} for every record with refs."""
    ref_map: Dict[str, List[str]] = {}
    resolvable = unresolvable = 0
    for r in corpus:
        refs = r.get("references") or []
        if not refs:
            continue
        canon = canonical_refs(r, doi_cache)
        ref_map[record_key(r)] = canon
        for c in canon:
            if str(c).startswith("doi:"):
                unresolvable += 1
            else:
                resolvable += 1
    with open(OUT_REFS, "w", encoding="utf-8") as fh:
        json.dump(ref_map, fh)
    return resolvable, unresolvable


def write_coverage(corpus: List[dict]) -> None:
    cells: Dict[Tuple[str, int], List[dict]] = defaultdict(list)
    for r in corpus:
        cells[(r.get("journal") or "?", r.get("year"))].append(r)
    with open(OUT_COVERAGE, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["journal", "year", "records", "with_refs", "rate_pct",
                    "median_refs", "total_refs"])
        for (j, y) in sorted(cells, key=lambda k: (k[0], k[1] or 0)):
            c = _completeness(cells[(j, y)])
            w.writerow([j, y, c["n"], c["with_refs"],
                        f"{100 * c['with_refs'] / c['n']:.0f}" if c["n"] else "",
                        c["median"], c["total_refs"]])


def write_backfill(gold: Dict[str, dict]) -> None:
    with open(OUT_BACKFILL, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["gold_id", "journal", "year", "doi", "title"])
        for gid, rec in sorted(gold.items(),
                               key=lambda kv: (kv[1].get("journal") or "",
                                               kv[1].get("year") or 0)):
            if rec.get("references"):
                continue
            w.writerow([gid, rec.get("journal"), rec.get("year"),
                        rec.get("doi") or "", rec.get("title") or ""])


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    corpus = load_corpus()
    gold = gold_review_keys(corpus)

    # Resolve the (few) DOI-space reference lists into W-space so co-citation is
    # single-space. Only Crossref-only-ref records contribute DOIs here.
    doi_refs = [d for r in corpus
                if _ref_space(r.get("references") or []) == "doi"
                for d in (r.get("references") or [])]
    doi_cache = _load_doi_cache()
    if doi_refs:
        print(f"Resolving {len(set(doi_refs))} DOI-space reference DOIs "
              f"→ OpenAlex W-ids (cached) ...", file=sys.stderr)
        doi_cache = resolve_dois_to_wids(doi_refs, doi_cache)

    resolvable, unresolvable = write_reference_map(corpus, doi_cache)
    write_coverage(corpus)
    write_backfill(gold)
    report(corpus, gold, doi_cache)

    total = resolvable + unresolvable
    print(f"\nCanonical reference edges: {total} "
          f"({_pct(resolvable, total)} in OpenAlex W-space, "
          f"{unresolvable} kept as bare DOIs)")
    print(f"\nWrote {OUT_REFS}\n      {OUT_COVERAGE}\n      {OUT_BACKFILL}")
