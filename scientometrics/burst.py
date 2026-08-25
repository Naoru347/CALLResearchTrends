"""Kleinberg burst detection (PLAN task 3.7) — the CiteSpace "citation burst" table.

A reference shows a **citation burst** when, for some interval, the citing
documents cite it at a rate well above its baseline — the signature of a paper
that briefly became a focal point of the field. CiteSpace detects these with
Kleinberg's (2003) burst algorithm; this is a pure-Python rebuild of its
two-state batched form.

Model (Kleinberg 2003, §4, "enumerating bursts"):
  * Per time unit t (here a year) we observe d_t "target" events (citing docs in
    year t that cite reference R) out of r_t total events (all citing docs in
    year t).
  * Two states: q0 emits targets at the baseline rate p0 = Σd / Σr; q1 emits at
    an elevated rate p1 = min(1, p0·s), s>1 the burst scaling.
  * Emission cost in state i at t: −ln( p_i^{d_t} (1−p_i)^{r_t−d_t} ) (the
    binomial coefficient is state-independent and cancels).
  * Moving up a state costs γ·ln(n) (n = number of time units); moving down is
    free. A Viterbi pass finds the min-cost state sequence; a burst is a maximal
    run in q1. Its **strength** (= CiteSpace's burst weight) is the emission-cost
    saving of q1 over q0 summed across the burst.

Reported as a table of (reference, begin, end, strength) sorted by strength —
the Table 2 equivalent. Runs over any citing corpus (default: the full research
population, which has enough per-year citing volume for stable bursts; the
reviews-only set is sparser).

Run:
    python3 scientometrics/burst.py
"""
from __future__ import annotations

import math
import os
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --------------------------------------------------------------------------- #
# Kleinberg two-state automaton (batched)
# --------------------------------------------------------------------------- #
def _emission_cost(d: int, r: int, p: float) -> float:
    """−ln P(d targets of r at rate p), binomial coefficient dropped."""
    p = min(max(p, 1e-9), 1 - 1e-9)
    return -(d * math.log(p) + (r - d) * math.log(1 - p))


def detect(d: List[int], r: List[int], s: float = 2.0, gamma: float = 1.0
           ) -> List[Tuple[int, int, float]]:
    """Bursts in a batched sequence as [(begin_idx, end_idx, strength), …].

    ``d[t]`` targets out of ``r[t]`` total at time t. Two states (baseline vs
    burst). Indices are into the input sequence; the caller maps them to years.
    """
    n = len(d)
    if n == 0 or sum(r) == 0:
        return []
    p0 = sum(d) / sum(r)
    p1 = min(1 - 1e-9, p0 * s)
    if p1 <= p0:
        return []

    tau = gamma * math.log(max(n, 2))          # cost of moving up a state
    # Viterbi over 2 states.
    INF = float("inf")
    cost = [[0.0, 0.0] for _ in range(n)]      # cost[t][state]
    back = [[0, 0] for _ in range(n)]
    for state, p in ((0, p0), (1, p1)):
        cost[0][state] = _emission_cost(d[0], r[0], p) + (tau if state == 1 else 0)
    for t in range(1, n):
        for state, p in ((0, p0), (1, p1)):
            emit = _emission_cost(d[t], r[t], p)
            best_prev, best_c = 0, INF
            for prev in (0, 1):
                trans = tau if state > prev else 0.0   # up costs, down is free
                c = cost[t - 1][prev] + trans + emit
                if c < best_c:
                    best_prev, best_c = prev, c
            cost[t][state] = best_c
            back[t][state] = best_prev

    # Backtrace the min-cost final state.
    states = [0] * n
    states[-1] = 0 if cost[-1][0] <= cost[-1][1] else 1
    for t in range(n - 1, 0, -1):
        states[t - 1] = back[t][states[t]]

    # Extract maximal q1 runs; strength = emission-cost saving of q1 over q0.
    bursts: List[Tuple[int, int, float]] = []
    t = 0
    while t < n:
        if states[t] == 1:
            begin = t
            while t < n and states[t] == 1:
                t += 1
            end = t - 1
            strength = sum(_emission_cost(d[u], r[u], p0)
                           - _emission_cost(d[u], r[u], p1)
                           for u in range(begin, end + 1))
            bursts.append((begin, end, strength))
        else:
            t += 1
    return bursts


# --------------------------------------------------------------------------- #
# Apply to reference citation bursts over the citing corpus
# --------------------------------------------------------------------------- #
def reference_bursts(citing_years: Dict[str, int],
                     citing_refs: Dict[str, List[str]],
                     node_ids: Optional[List[str]] = None,
                     min_citations: int = 5,
                     s: float = 2.0, gamma: float = 1.0
                     ) -> List[dict]:
    """Citation bursts for each cited reference.

    ``citing_years`` maps a citing document key -> its publication year;
    ``citing_refs`` maps the same key -> its reference list. For each reference,
    build the per-year (targets d, total r) series and run the automaton.
    """
    years = sorted({y for y in citing_years.values() if y})
    if not years:
        return []
    idx = {y: i for i, y in enumerate(years)}
    totals = [0] * len(years)
    for key, y in citing_years.items():
        if y in idx and key in citing_refs:
            totals[idx[y]] += 1

    # targets per reference per year
    per_ref: Dict[str, List[int]] = defaultdict(lambda: [0] * len(years))
    ref_total: Dict[str, int] = defaultdict(int)
    allow = set(node_ids) if node_ids is not None else None
    for key, y in citing_years.items():
        if y not in idx:
            continue
        for ref in set(citing_refs.get(key, [])):
            if allow is not None and ref not in allow:
                continue
            per_ref[ref][idx[y]] += 1
            ref_total[ref] += 1

    results: List[dict] = []
    for ref, d in per_ref.items():
        if ref_total[ref] < min_citations:
            continue
        for begin, end, strength in detect(d, totals, s=s, gamma=gamma):
            results.append({
                "ref": ref,
                "begin": years[begin],
                "end": years[end],
                "strength": round(strength, 2),
                "total_citations": ref_total[ref],
            })
    results.sort(key=lambda r: -r["strength"])
    return results


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from scientometrics import cocitation, enrich

    ref_map = cocitation.load_reference_map()
    citing = cocitation.citing_documents("population", ref_map)

    # citing-doc publication years from the research corpus
    import json
    research = json.load(open(cocitation.CORPUS_RESEARCH, encoding="utf-8"))
    years = {}
    for r in research:
        years[cocitation._record_key(r)] = r.get("year")
    citing_years = {k: years.get(k) for k in citing if years.get(k)}

    bursts = reference_bursts(citing_years, citing, min_citations=8)
    print(f"Detected {len(bursts)} reference citation bursts "
          f"(population citing set, {len(citing_years)} docs)\n")
    top = bursts[:20]
    meta = enrich.resolve([b["ref"] for b in top])
    hdr = f"{'strength':>8}  {'begin':>5}  {'end':>5}  {'cites':>5}  reference"
    print(hdr)
    print("-" * len(hdr))
    for b in top:
        m = meta.get(b["ref"], {})
        who = m.get("first_author") or b["ref"]
        yr = m.get("year")
        title = (m.get("title") or "")[:48]
        print(f"{b['strength']:>8.1f}  {b['begin']:>5}  {b['end']:>5}  "
              f"{b['total_citations']:>5}  {who} ({yr}) — {title}")
