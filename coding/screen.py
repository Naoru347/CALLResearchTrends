"""High-recall SR/MA prefilter over the full corpus (PLAN task 4.7, non-LLM part).

Task 4.7 screens the whole research corpus for systematic reviews / meta-analyses
to surface review candidates beyond the manually-found 64. The plan's design:
**search full-text-ish fields + LLM judgment, not title keywords** (title-only
keywords recover just 47/64; one gold review has no review-type term anywhere).

This module is the **prefilter** in that design — the cheap, offline, high-recall
first stage that narrows the corpus to a candidate pool the local LLM (4.4-style
Qwen call) then judges precisely. It flags a record when a review-type term
appears in **title + abstract + subject** (the banked finding: that field union
recovers 63/64). Recall against the known 64 is reported so we can see the
prefilter loses (almost) none before the LLM stage — a miss here can never be
recovered later, so the bar is recall, not precision.

Outputs `data/screen_candidates.csv` (the pool for the LLM screen) and prints
recall + the gold reviews the prefilter would miss (to eyeball before trusting).

Run:
    python3 coding/screen.py
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from typing import Dict, List, Optional, Set

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
CORPUS_RESEARCH = os.path.join(DATA, "corpus_research_2012-2025.json")
GOLD_MATCHES = os.path.join(DATA, "gold_matches.csv")
OUT = os.path.join(DATA, "screen_candidates.csv")

# Seed review-type terms — Kasumi's set plus the additions the keyword-recall
# check recommended (bibliometric, meta-synthesis, state-of-the-art, research
# review/trends, literature/umbrella/mapping review). Matched as word-boundary
# regex over the title+abstract+subject union.
SEED_TERMS = [
    r"systematic review", r"scoping review", r"literature review",
    r"research review", r"umbrella review", r"mapping review",
    r"meta[\-\s]?analysis", r"meta[\-\s]?synthesis", r"research synthesis",
    r"\bsynthesis\b", r"scientometric", r"bibliometric",
    r"state[\-\s]of[\-\s]the[\-\s]art", r"research trends", r"\breview of\b",
    r"\bsystematic\b", r"\bscoping\b",
]
_TERM_RE = re.compile("|".join(SEED_TERMS), re.I)


def _searchtext(rec: dict) -> str:
    parts = [rec.get("title") or "", rec.get("abstract") or ""]
    parts += rec.get("subject") or []
    return " ".join(parts)


def is_candidate(rec: dict) -> bool:
    return bool(_TERM_RE.search(_searchtext(rec)))


# --------------------------------------------------------------------------- #
def load_research() -> List[dict]:
    with open(CORPUS_RESEARCH, encoding="utf-8") as fh:
        return json.load(fh)


def gold_keys() -> Set[str]:
    keys: Set[str] = set()
    with open(GOLD_MATCHES, newline="", encoding="utf-8") as fh:
        for g in csv.DictReader(fh):
            if g.get("source_id", "").startswith("W"):
                keys.add(g["source_id"])
            if g.get("doi"):
                keys.add((g["doi"] or "").lower())
    return keys


def _rec_keys(rec: dict) -> Set[str]:
    ks = set()
    if rec.get("id"):
        ks.add(rec["id"])
    if rec.get("doi"):
        ks.add(rec["doi"].lower())
    return ks


# --------------------------------------------------------------------------- #
def run() -> None:
    research = load_research()
    gold = gold_keys()
    candidates = [r for r in research if is_candidate(r)]

    # recall against the 64 gold reviews
    gold_recs = [r for r in research if _rec_keys(r) & gold]
    gold_hit = [r for r in gold_recs if is_candidate(r)]
    gold_miss = [r for r in gold_recs if not is_candidate(r)]

    print("\n" + "=" * 68)
    print("SR/MA PREFILTER (4.7 non-LLM stage) — title+abstract+subject terms")
    print("=" * 68)
    print(f"  research corpus            : {len(research)}")
    print(f"  flagged as candidates      : {len(candidates)} "
          f"({100*len(candidates)/len(research):.0f}%)")
    print(f"  gold reviews located here  : {len(gold_recs)}/64")
    print(f"  RECALL on gold reviews     : {len(gold_hit)}/{len(gold_recs)} "
          f"({100*len(gold_hit)/max(len(gold_recs),1):.0f}%)")
    net_new = len(candidates) - len(gold_hit)
    print(f"  new candidates (non-gold)  : ~{net_new}  -> the LLM screen judges these")

    if gold_miss:
        print(f"\n  gold reviews the prefilter MISSES ({len(gold_miss)}) — "
              f"why the LLM stage (not keywords alone) is required:")
        for r in gold_miss:
            print(f"    {(r.get('title') or '')[:70]}")

    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "doi", "journal", "year", "is_gold", "title"])
        for r in sorted(candidates, key=lambda x: (x.get("journal") or "",
                                                   x.get("year") or 0)):
            w.writerow([r.get("id"), r.get("doi") or "", r.get("journal"),
                        r.get("year"), int(bool(_rec_keys(r) & gold)),
                        r.get("title") or ""])
    print(f"\nWrote {OUT}  ({len(candidates)} candidates for the LLM screen)")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    run()
