"""Document co-citation network builder (PLAN task 3.2).

Two documents are *co-cited* when a third document cites both. The classic
CiteSpace map is a network whose **nodes are cited references** and whose
**edge weight between two references = the number of citing documents that cite
both**. Frequently co-cited references cluster into the field's intellectual
base; that base is what Phases 3.3–3.7 label, time-line, and burst-detect.

Input is the normalized reference edge map from `retrieval/references.py`
(`data/references_2012-2025.json`: {citing_key: [cited W-id, …]}), so the
co-citation space is the single OpenAlex-W id-space that module produced.

The citing corpus is **parameterized** (PLAN 3.2):

  * ``reviews``    — only the 64 gold SR/MA reviews (the focal layer);
  * ``population`` — the curated research corpus (`corpus_research_*.json`);
  * ``all``        — every corpus record that carries references.

Two pruning knobs mirror CiteSpace:

  * ``min_citations`` — a reference must be cited by at least this many citing
    documents to become a node (CiteSpace's citation threshold / "g-index"
    surrogate). Drops the long tail of once-cited references.
  * ``min_cocitation`` — an edge must have at least this co-citation weight to be
    drawn. Removes incidental single-document co-citations.

Run directly to print network sizes for both corpora vs the Li et al. benchmark:
    python3 scientometrics/cocitation.py
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from itertools import combinations
from typing import Dict, Iterable, List, Optional, Set, Tuple

import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
REF_MAP = os.path.join(DATA, "references_2012-2025.json")
CORPUS_RESEARCH = os.path.join(DATA, "corpus_research_2012-2025.json")
CORPUS_FULL = os.path.join(DATA, "corpus_2012-2025.json")
GOLD_MATCHES = os.path.join(DATA, "gold_matches.csv")


# --------------------------------------------------------------------------- #
# Load the citing corpus + its reference lists
# --------------------------------------------------------------------------- #
def _record_key(rec: dict) -> str:
    """Mirror of references.record_key — the key the edge map is stored under."""
    rid = rec.get("id")
    if rid and str(rid).startswith("W"):
        return rid
    if rec.get("doi"):
        return f"doi:{rec['doi'].lower()}"
    return f"title:{(rec.get('title') or '')[:80].lower()}"


def load_reference_map() -> Dict[str, List[str]]:
    with open(REF_MAP, encoding="utf-8") as fh:
        return json.load(fh)


def _gold_keys() -> Set[str]:
    """The record keys of the 64 gold reviews (resolved W-id, else doi:)."""
    import csv
    keys: Set[str] = set()
    with open(GOLD_MATCHES, newline="", encoding="utf-8") as fh:
        for g in csv.DictReader(fh):
            if g.get("source_id", "").startswith("W"):
                keys.add(g["source_id"])
            elif g.get("doi"):
                keys.add(f"doi:{g['doi'].lower()}")
    return keys


def citing_documents(corpus: str, ref_map: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """{citing_key: reference list} for the chosen citing corpus.

    ``corpus`` ∈ {"reviews", "population", "all"}. Restricting the *citing* set
    changes which co-citations exist; the cited (node) universe is whatever those
    citing documents reference.
    """
    if corpus == "all":
        return dict(ref_map)
    if corpus == "reviews":
        keys = _gold_keys()
        return {k: ref_map[k] for k in keys if k in ref_map}
    if corpus == "population":
        with open(CORPUS_RESEARCH, encoding="utf-8") as fh:
            research = json.load(fh)
        keys = {_record_key(r) for r in research}
        return {k: v for k, v in ref_map.items() if k in keys}
    raise ValueError(f"unknown corpus {corpus!r}")


# --------------------------------------------------------------------------- #
# Build the co-citation graph
# --------------------------------------------------------------------------- #
def citation_frequency(citing: Dict[str, List[str]]) -> Counter:
    """How many citing documents cite each reference (dedup per document)."""
    freq: Counter = Counter()
    for refs in citing.values():
        for ref in set(refs):
            freq[ref] += 1
    return freq


def build(citing: Dict[str, List[str]],
          min_citations: int = 2,
          min_cocitation: int = 1) -> nx.Graph:
    """Weighted co-citation graph for a citing corpus.

    Node attributes: ``freq`` (citing-document count). Edge attribute:
    ``weight`` (number of citing documents co-citing the pair).
    """
    freq = citation_frequency(citing)
    keep = {ref for ref, n in freq.items() if n >= min_citations}

    pair_w: Counter = Counter()
    node_years: Dict[str, list] = defaultdict(list)  # filled later by enrichment
    for refs in citing.values():
        kept = sorted(r for r in set(refs) if r in keep)
        for a, b in combinations(kept, 2):
            pair_w[(a, b)] += 1

    # Insert nodes/edges in a fixed (sorted) order. networkx preserves insertion
    # order, and python-louvain iterates that order, so a deterministic order is
    # what makes the whole downstream partition reproducible run-to-run (Python
    # randomizes str hashing, so iterating the `keep`/`pair_w` collections raw
    # would give a different — though similar — clustering each process).
    G = nx.Graph()
    for ref in sorted(keep):
        G.add_node(ref, freq=freq[ref])
    for (a, b) in sorted(k for k, w in pair_w.items() if w >= min_cocitation):
        G.add_edge(a, b, weight=pair_w[(a, b)])
    # Drop now-isolated nodes (kept by citation count but never co-cited above
    # the edge threshold) so the map is the connected co-citation structure.
    G.remove_nodes_from(list(nx.isolates(G)))
    return G


def giant_component(G: nx.Graph) -> nx.Graph:
    """The largest connected component (CiteSpace analyses the main network)."""
    if G.number_of_nodes() == 0:
        return G
    nodes = max(nx.connected_components(G), key=len)
    return G.subgraph(nodes).copy()


def summary(G: nx.Graph) -> dict:
    if G.number_of_nodes() == 0:
        return {"nodes": 0, "links": 0, "components": 0, "largest_cc": 0,
                "density": 0.0}
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    return {
        "nodes": G.number_of_nodes(),
        "links": G.number_of_edges(),
        "components": len(comps),
        "largest_cc": len(comps[0]),
        "density": nx.density(G),
    }


BENCHMARK = ("Li et al. (2025) DGBLL: 205 citing articles -> "
             "464 nodes, 1568 links, modularity 0.804, 7 clusters (>=20)")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    ref_map = load_reference_map()
    print(f"reference edge map: {len(ref_map)} citing documents with refs\n")
    for corpus in ("reviews", "population"):
        citing = citing_documents(corpus, ref_map)
        print(f"=== corpus = {corpus}  ({len(citing)} citing docs) ===")
        for mc in (2, 3):
            for me in (1, 2):
                G = build(citing, min_citations=mc, min_cocitation=me)
                s = summary(G)
                print(f"  min_cit>={mc} min_coc>={me}: "
                      f"{s['nodes']:>4} nodes  {s['links']:>6} links  "
                      f"{s['components']:>3} comps  (largest {s['largest_cc']})")
        print()
    print("benchmark:", BENCHMARK)
