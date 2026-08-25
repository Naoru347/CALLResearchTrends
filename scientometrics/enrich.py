"""Resolve co-citation node ids -> bibliographic metadata (OpenAlex), cached.

The co-citation nodes are *cited references* — OpenAlex work-ids (`W…`) that are
mostly outside our four-journal corpus (they are the intellectual base the CALL
reviews draw on). To label clusters (3.4), place references on a timeline (3.6),
and detect bursts (3.7) we need each node's **title, publication year, and first
author**. This module batch-resolves the surviving node ids (only the few
hundred that clear the co-citation thresholds — cheap) via the OpenAlex works
API and memoizes them to `data/cache/nodes/`.

Bare-DOI nodes (`doi:…`, the handful OpenAlex couldn't map to a W-id) are
resolved by DOI instead; anything unresolved keeps an empty record so callers can
degrade gracefully.
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Dict, Iterable, List

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
CACHE_DIR = os.path.join(DATA, "cache", "nodes")
OPENALEX = "https://api.openalex.org/works"
MAILTO = "joshua.paiz@gmail.com"
SELECT = "id,doi,display_name,title,publication_year,authorships"


def _cache_path() -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, "node_meta.json")


def _load() -> Dict[str, dict]:
    path = _cache_path()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def _save(cache: Dict[str, dict]) -> None:
    with open(_cache_path(), "w", encoding="utf-8") as fh:
        json.dump(cache, fh)


def _first_author(w: dict) -> str:
    auths = w.get("authorships", [])
    for a in auths:
        if a.get("author_position") == "first":
            return (a.get("author") or {}).get("display_name") or ""
    if auths:  # no explicit "first" flag — take the leading authorship
        return (auths[0].get("author") or {}).get("display_name") or ""
    return ""


def _meta_from_work(w: dict) -> dict:
    return {
        "title": w.get("title") or w.get("display_name") or "",
        "year": w.get("publication_year"),
        "first_author": _first_author(w),
        "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower() or None,
    }


def _fetch_batch(filt: str) -> List[dict]:
    try:
        r = requests.get(OPENALEX, params={
            "filter": filt, "select": SELECT, "per-page": 50, "mailto": MAILTO,
        }, timeout=60)
        r.raise_for_status()
        return r.json().get("results", [])
    except requests.RequestException:
        return []


def resolve(node_ids: Iterable[str]) -> Dict[str, dict]:
    """{node_id: {title, year, first_author, doi}} for co-citation nodes."""
    cache = _load()
    wanted = list(dict.fromkeys(node_ids))
    missing = [n for n in wanted if n not in cache]

    w_ids = [n for n in missing if n.startswith("W")]
    doi_ids = [n[4:] for n in missing if n.startswith("doi:")]

    for i in range(0, len(w_ids), 50):
        batch = w_ids[i:i + 50]
        got = {w["id"].rsplit("/", 1)[-1]: _meta_from_work(w)
               for w in _fetch_batch("openalex_id:" + "|".join(batch))}
        for n in batch:
            cache[n] = got.get(n, {"title": "", "year": None,
                                   "first_author": "", "doi": None})
        time.sleep(0.2)

    for i in range(0, len(doi_ids), 50):
        batch = doi_ids[i:i + 50]
        got = {}
        for w in _fetch_batch("doi:" + "|".join(batch)):
            m = _meta_from_work(w)
            if m["doi"]:
                got[m["doi"]] = m
        for d in batch:
            cache[f"doi:{d}"] = got.get(d, {"title": "", "year": None,
                                            "first_author": "", "doi": d})
        time.sleep(0.2)

    _save(cache)
    return {n: cache[n] for n in wanted if n in cache}


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from scientometrics import cocitation

    ref_map = cocitation.load_reference_map()
    citing = cocitation.citing_documents("reviews", ref_map)
    G = cocitation.build(citing, min_citations=2, min_cocitation=2)
    meta = resolve(list(G.nodes()))
    resolved = sum(1 for m in meta.values() if m.get("title"))
    print(f"resolved {resolved}/{len(meta)} node metadata records")
    yrs = [m["year"] for m in meta.values() if m.get("year")]
    if yrs:
        print(f"cited-work years: {min(yrs)}–{max(yrs)}")
    for n, m in list(meta.items())[:5]:
        print(f"  {n}: ({m['year']}) {m['first_author']} — {m['title'][:60]}")
