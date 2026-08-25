"""Co-authorship / collaboration networks (PLAN task 3B.4).

Build collaboration graphs at three grains from the authorship table and report
their structure — the "who works with whom" layer of Kasumi's RQs:

  * **author**      — nodes = researchers, edge = co-authored ≥1 article
                      (weight = # shared articles);
  * **institution** — nodes = institutions (by ROR when present, else name);
  * **country**     — nodes = countries, edges = cross-country collaborations.

For each grain we report size, components, density, mean degree, and the top
nodes by **degree** and **betweenness centrality** (the connectors/brokers).
Single-author papers contribute a node but no edge (so isolate counts are
meaningful). The country graph's edge weights quantify international
co-authorship — the headline equity signal.

Exports:
  * `data/collab_authors.graphml` / `collab_institutions.graphml`
    / `collab_countries.graphml` — for Gephi/VOSviewer;
  * `data/collaboration_summary.csv` — the per-grain metrics table.

Run:
    python3 bibliometrics/collaboration.py
"""
from __future__ import annotations

import csv
import os
import sys
from collections import defaultdict
from itertools import combinations
from typing import Dict, List, Optional, Tuple

import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bibliometrics.affiliations import (AuthorRow, flatten, load_research,  # noqa: E402
                                        is_person)

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
OUT_SUMMARY = os.path.join(DATA, "collaboration_summary.csv")
GRAPHML = {g: os.path.join(DATA, f"collab_{g}.graphml")
           for g in ("authors", "institutions", "countries")}


# --------------------------------------------------------------------------- #
# Per-article attribute sets
# --------------------------------------------------------------------------- #
def _by_article(rows: List[AuthorRow]) -> Dict[str, dict]:
    """Collect each article's author / institution / country sets."""
    arts: Dict[str, dict] = defaultdict(
        lambda: {"authors": set(), "institutions": set(), "countries": set()})
    for r in rows:
        if not r.article_id:
            continue
        a = arts[r.article_id]
        if r.author and is_person(r.author):
            a["authors"].add(r.author)
        if r.ror or r.institution:
            a["institutions"].add(r.ror or r.institution)
        if r.country:
            a["countries"].add(r.country)
    return arts


# --------------------------------------------------------------------------- #
# Graph builders
# --------------------------------------------------------------------------- #
def build_graph(arts: Dict[str, dict], key: str,
                label_map: Optional[Dict[str, str]] = None) -> nx.Graph:
    """Co-occurrence graph over an article-attribute set ('authors' etc.).

    ``label_map`` (node id -> human label) sets a readable ``label`` attribute —
    used for institution nodes, which are keyed by ROR id."""
    node_articles: Dict[str, int] = defaultdict(int)
    pair_w: Dict[Tuple[str, str], int] = defaultdict(int)
    for a in arts.values():
        members = sorted(a[key])
        for m in members:
            node_articles[m] += 1
        for x, y in combinations(members, 2):
            pair_w[(x, y)] += 1
    G = nx.Graph()
    for node, n in sorted(node_articles.items()):
        G.add_node(node, articles=n,
                   label=(label_map or {}).get(node, str(node)))
    for (x, y), w in sorted(pair_w.items()):
        G.add_edge(x, y, weight=w)
    return G


def institution_labels(rows: List[AuthorRow]) -> Dict[str, str]:
    """node id (ROR or name) -> a display name for institution nodes."""
    labels: Dict[str, str] = {}
    for r in rows:
        node = r.ror or r.institution
        if node and r.institution and node not in labels:
            labels[node] = r.institution
    return labels


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def metrics(G: nx.Graph) -> dict:
    n = G.number_of_nodes()
    if n == 0:
        return {"nodes": 0, "edges": 0, "components": 0, "largest_cc": 0,
                "isolates": 0, "density": 0.0, "mean_degree": 0.0}
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    degrees = [d for _, d in G.degree()]
    return {
        "nodes": n,
        "edges": G.number_of_edges(),
        "components": len(comps),
        "largest_cc": len(comps[0]),
        "isolates": sum(1 for d in degrees if d == 0),
        "density": nx.density(G),
        "mean_degree": sum(degrees) / n,
    }


def top_central(G: nx.Graph, k: int = 8) -> Tuple[list, list]:
    """(top by weighted degree, top by betweenness)."""
    if G.number_of_edges() == 0:
        return [], []
    wdeg = sorted(G.degree(weight="weight"), key=lambda kv: -kv[1])[:k]
    # betweenness can be costly on the big author graph — sample sources.
    n = G.number_of_nodes()
    kss = min(n, 400) if n > 400 else None
    btw = nx.betweenness_centrality(G, weight="weight", normalized=True,
                                    k=kss, seed=42)
    top_btw = sorted(btw.items(), key=lambda kv: -kv[1])[:k]
    return wdeg, top_btw


# --------------------------------------------------------------------------- #
# Report + export
# --------------------------------------------------------------------------- #
def run() -> None:
    rows = flatten(load_research())
    arts = _by_article(rows)

    inst_labels = institution_labels(rows)
    grains = {"authors": "authors", "institutions": "institutions",
              "countries": "countries"}
    summary_rows = []
    print("\n" + "=" * 66)
    print("COLLABORATION NETWORKS (3B.4)")
    print("=" * 66)
    for grain, key in grains.items():
        G = build_graph(arts, key,
                        label_map=inst_labels if grain == "institutions" else None)
        m = metrics(G)
        nx.write_graphml(G, GRAPHML[grain])
        summary_rows.append((grain, m))
        print(f"\n[{grain}]  {m['nodes']} nodes, {m['edges']} edges, "
              f"{m['components']} components (largest {m['largest_cc']}), "
              f"{m['isolates']} isolates")
        print(f"   density {m['density']:.4f}, mean degree {m['mean_degree']:.2f}")
        wdeg, btw = top_central(G)
        if wdeg:
            print("   top by co-authorship volume:")
            for node, d in wdeg[:6]:
                label = inst_labels.get(node, str(node)) if grain == "institutions" else str(node)
                print(f"     {label[:36]:36s} deg={d}")
        if grain == "countries" and btw:
            print("   top broker countries (betweenness):")
            for node, b in btw[:6]:
                print(f"     {node}  {b:.3f}")

    # -- international collaboration headline (country graph) -- #
    Gc = build_graph(arts, "countries")
    intl = sum(1 for a in arts.values() if len(a["countries"]) > 1)
    single = sum(1 for a in arts.values() if len(a["countries"]) == 1)
    print(f"\n  international co-authorship: {intl} articles span >1 country "
          f"({100*intl/max(intl+single,1):.0f}% of country-attributed articles)")
    if Gc.number_of_edges():
        strongest = sorted(Gc.edges(data=True),
                           key=lambda e: -e[2]["weight"])[:6]
        print("  strongest country ties:")
        for x, y, d in strongest:
            print(f"     {x}–{y}  {d['weight']}")

    with open(OUT_SUMMARY, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["grain", "nodes", "edges", "components", "largest_cc",
                    "isolates", "density", "mean_degree"])
        for grain, m in summary_rows:
            w.writerow([grain, m["nodes"], m["edges"], m["components"],
                        m["largest_cc"], m["isolates"],
                        f"{m['density']:.5f}", f"{m['mean_degree']:.3f}"])
    print(f"\nWrote {OUT_SUMMARY}")
    for p in GRAPHML.values():
        print(f"      {p}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    run()
