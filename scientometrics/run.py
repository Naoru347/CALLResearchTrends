"""Scientometric engine orchestrator (PLAN tasks 3.1 + 3.5).

Runs the whole Phase-3 pipeline on a chosen citing corpus and produces the
publishable artifacts:

  * **3.1 feasibility re-run** — network size + modularity + silhouette on the
    improved (55-review) data, printed against the Li et al. (2025) benchmark, so
    we have an honest "is the map well-formed?" read (the spike had only 16
    reviews and a marginal network).
  * **3.5 co-citation map (Figure 4 equivalent)** — a force-directed layout with
    nodes colored by cluster and sized by co-citation frequency, the top
    references labeled, and **pivot/betweenness nodes** (the works that bridge
    clusters — CiteSpace's purple-ring landmarks) highlighted. Betweenness
    centrality is computed and exported.
  * **3.6 timeline** — delegated to `timeline.render`.
  * Exports: `cluster_summary.csv` (id, size, span, silhouette, LLR label, top
    references), `cocitation_nodes.csv` (per-node freq/betweenness/cluster/meta),
    and `cocitation.graphml` (the graph itself, for Gephi/VOSviewer).

Run:
    python3 scientometrics/run.py                 # reviews corpus (default)
    python3 scientometrics/run.py population       # full research population
"""
from __future__ import annotations

import csv
import os
import sys
from typing import Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scientometrics import burst, clustering, cocitation, enrich, labeling, timeline

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
FIG_DIR = os.path.join(DATA, "figures")
OUT_CLUSTERS = os.path.join(DATA, "cluster_summary.csv")
OUT_NODES = os.path.join(DATA, "cocitation_nodes.csv")
OUT_GRAPHML = os.path.join(DATA, "cocitation.graphml")
OUT_BURSTS = os.path.join(DATA, "citation_bursts.csv")


# --------------------------------------------------------------------------- #
# Map rendering (Figure 4 equivalent)
# --------------------------------------------------------------------------- #
def render_map(G: nx.Graph, partition: Dict[str, int],
               meta: Dict[str, dict], betweenness: Dict[str, float],
               labels: Dict[int, list], node_freq: Dict[str, int],
               title: str, path: str) -> str:
    pos = nx.spring_layout(G, weight="weight", seed=42, k=None, iterations=80)
    cmap = plt.get_cmap("tab10")
    fig, ax = plt.subplots(figsize=(14, 11))

    # edges (thin, faint)
    nx.draw_networkx_edges(G, pos, ax=ax, alpha=0.06, width=0.4,
                           edge_color="#888888")

    # nodes colored by cluster, sized by freq
    nodes = list(G.nodes())
    fmax = max(node_freq.values()) or 1
    node_colors = [cmap(partition[n] % 10) for n in nodes]
    node_sizes = [30 + 500 * (node_freq.get(n, 1) / fmax) for n in nodes]
    nx.draw_networkx_nodes(G, pos, nodelist=nodes, ax=ax,
                           node_color=node_colors, node_size=node_sizes,
                           alpha=0.85, linewidths=0.3, edgecolors="white")

    # pivot nodes: high betweenness = works bridging research fronts
    pivots = sorted(betweenness, key=betweenness.get, reverse=True)[:12]
    nx.draw_networkx_nodes(G, pos, nodelist=pivots, ax=ax, node_size=
                           [30 + 500 * (node_freq.get(n, 1) / fmax) for n in pivots],
                           node_color="none", edgecolors="#4b0082", linewidths=2.0)

    # label the most-cited node per cluster + the pivots
    to_label = set(pivots)
    by_cluster: Dict[int, list] = {}
    for n in nodes:
        by_cluster.setdefault(partition[n], []).append(n)
    for cid, members in by_cluster.items():
        top = max(members, key=lambda n: node_freq.get(n, 0))
        to_label.add(top)
    for n in to_label:
        m = meta.get(n, {})
        name = m.get("first_author") or n
        yr = m.get("year")
        tag = f"{name} {yr}" if yr else name
        ax.text(pos[n][0], pos[n][1] + 0.015, tag, fontsize=7,
                ha="center", va="bottom", color="#222222", zorder=5)

    # cluster-label legend
    handles = []
    for cid in sorted(by_cluster):
        lab = labeling.label_string(labels.get(cid, []))
        handles.append(plt.Line2D([0], [0], marker="o", linestyle="",
                                  markerfacecolor=cmap(cid % 10),
                                  markeredgecolor="white", markersize=9,
                                  label=f"#{cid} {lab} (n={len(by_cluster[cid])})"))
    handles.append(plt.Line2D([0], [0], marker="o", linestyle="",
                              markerfacecolor="none", markeredgecolor="#4b0082",
                              markersize=10, markeredgewidth=2,
                              label="pivot (high betweenness)"))
    ax.legend(handles=handles, loc="lower left", fontsize=8, frameon=False,
              bbox_to_anchor=(0, -0.02))

    ax.set_title(title, fontsize=13)
    ax.axis("off")
    os.makedirs(FIG_DIR, exist_ok=True)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- #
# Exports
# --------------------------------------------------------------------------- #
def export_cluster_summary(G, res, members, meta, labels, betweenness, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["cluster", "size", "silhouette", "year_min", "year_max",
                    "median_year", "llr_label", "top_references"])
        for cid, size in res["sizes"].most_common():
            nodes = members[cid]
            yrs = sorted(y for y in (meta.get(n, {}).get("year") for n in nodes) if y)
            if size < 5 or not yrs:
                continue
            import statistics
            top = sorted(nodes, key=lambda n: G.nodes[n].get("freq", 0),
                         reverse=True)[:3]
            top_str = " | ".join(
                f"{(meta.get(n, {}).get('first_author') or n)} "
                f"{meta.get(n, {}).get('year') or ''} "
                f"({G.nodes[n].get('freq', 0)})" for n in top)
            w.writerow([cid, size,
                        f"{res['silhouette_by_cluster'].get(cid, 0):.3f}",
                        yrs[0], yrs[-1], int(statistics.median(yrs)),
                        labeling.label_string(labels.get(cid, [])), top_str])


def export_nodes(G, partition, meta, betweenness, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["node_id", "cluster", "freq", "betweenness", "year",
                    "first_author", "title", "doi"])
        for n in sorted(G.nodes(), key=lambda x: -G.nodes[x].get("freq", 0)):
            m = meta.get(n, {})
            w.writerow([n, partition[n], G.nodes[n].get("freq", 0),
                        f"{betweenness.get(n, 0):.5f}", m.get("year") or "",
                        m.get("first_author") or "", m.get("title") or "",
                        m.get("doi") or ""])


def export_bursts(citing, node_ids, meta, partition, labels, path,
                  min_citations=5):
    """Kleinberg citation bursts for the network's references (Table 2).

    Citing-document publication years come from the full corpus (covers every
    citing key). Restricting to ``node_ids`` keeps the burst table aligned with
    the references drawn on the map.
    """
    import json
    corpus = json.load(open(cocitation.CORPUS_FULL, encoding="utf-8"))
    years = {cocitation._record_key(r): r.get("year") for r in corpus}
    citing_years = {k: years.get(k) for k in citing if years.get(k)}
    bursts = burst.reference_bursts(citing_years, citing, node_ids=node_ids,
                                    min_citations=min_citations)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ref", "cluster", "cluster_label", "first_author", "year",
                    "burst_begin", "burst_end", "strength", "total_citations",
                    "title"])
        for b in bursts:
            n = b["ref"]
            m = meta.get(n, {})
            cid = partition.get(n)
            w.writerow([n, cid,
                        labeling.label_string(labels.get(cid, [])) if cid is not None else "",
                        m.get("first_author") or "", m.get("year") or "",
                        b["begin"], b["end"], b["strength"],
                        b["total_citations"], m.get("title") or ""])
    return bursts


def export_graphml(G, partition, meta, betweenness, path):
    H = G.copy()
    for n in H.nodes():
        m = meta.get(n, {})
        H.nodes[n]["cluster"] = partition[n]
        H.nodes[n]["freq"] = int(H.nodes[n].get("freq", 0))
        H.nodes[n]["betweenness"] = float(betweenness.get(n, 0))
        H.nodes[n]["year"] = m.get("year") or 0
        H.nodes[n]["label"] = (m.get("first_author") or n)
        H.nodes[n]["title"] = m.get("title") or ""
    nx.write_graphml(H, path)


# --------------------------------------------------------------------------- #
def run(corpus: str = "reviews", min_citations: int = 2,
        min_cocitation: int = 2) -> None:
    ref_map = cocitation.load_reference_map()
    citing = cocitation.citing_documents(corpus, ref_map)
    G_full = cocitation.build(citing, min_citations=min_citations,
                              min_cocitation=min_cocitation)
    G = cocitation.giant_component(G_full)

    res = clustering.analyze(G)
    members = clustering.cluster_members(res["partition"])
    meta = enrich.resolve(list(G.nodes()))
    labels = labeling.label_clusters(members, meta)
    betweenness = nx.betweenness_centrality(G, weight="weight", normalized=True)
    node_freq = {n: G.nodes[n].get("freq", 1) for n in G.nodes()}

    # ---- 3.1 feasibility read ---- #
    s = cocitation.summary(G)
    print("\n" + "=" * 70)
    print(f"SCIENTOMETRIC ENGINE — corpus={corpus}  "
          f"(min_cit>={min_citations}, min_coc>={min_cocitation})")
    print("=" * 70)
    print(f"  citing documents : {len(citing)}")
    print(f"  network          : {s['nodes']} nodes, {s['links']} links "
          f"(giant component of {G_full.number_of_nodes()})")
    print(f"  modularity Q     : {res['modularity']:.3f}")
    print(f"  silhouette S     : {res['silhouette']:.3f} (mean)")
    print(f"  clusters         : {res['n_clusters']} "
          f"(>=5: {res['n_ge5']}, >=10: {res['n_ge10']}, >=20: {res['n_ge20']})")
    print(f"  benchmark        : {cocitation.BENCHMARK}")

    print("\n  clusters (LLR-labeled):")
    for cid, size in res["sizes"].most_common():
        if size < 5:
            continue
        yrs = [meta.get(n, {}).get("year") for n in members[cid]]
        yrs = [y for y in yrs if y]
        span = f"{min(yrs)}-{max(yrs)}" if yrs else "?"
        print(f"    #{cid:<2} n={size:<3} S={res['silhouette_by_cluster'].get(cid,0):.2f} "
              f"{span:>10}  {labeling.label_string(labels.get(cid, []))}")

    # ---- pivots ---- #
    print("\n  pivot references (highest betweenness — bridge research fronts):")
    for n in sorted(betweenness, key=betweenness.get, reverse=True)[:6]:
        m = meta.get(n, {})
        print(f"    b={betweenness[n]:.3f}  {m.get('first_author') or n} "
              f"({m.get('year')}) — {(m.get('title') or '')[:50]}")

    # ---- figures ---- #
    tag = corpus
    map_path = os.path.join(FIG_DIR, f"cocitation_map_{tag}.png")
    render_map(G, res["partition"], meta, betweenness, labels, node_freq,
               title=f"CALL {corpus} co-citation map "
                     f"(Q={res['modularity']:.3f}, "
                     f"{s['nodes']} refs, {res['n_clusters']} clusters)",
               path=map_path)
    tl_path = timeline.render(members, meta, node_freq, labels,
                              silhouette=res["silhouette_by_cluster"],
                              title=f"CALL {corpus} co-citation — cluster timeline",
                              path=os.path.join(FIG_DIR, f"timeline_{tag}.png"))

    # ---- exports ---- #
    export_cluster_summary(G, res, members, meta, labels, betweenness, OUT_CLUSTERS)
    export_nodes(G, res["partition"], meta, betweenness, OUT_NODES)
    export_graphml(G, res["partition"], meta, betweenness, OUT_GRAPHML)
    bursts = export_bursts(citing, set(G.nodes()), meta, res["partition"],
                           labels, OUT_BURSTS)

    print(f"\n  citation bursts (Kleinberg): {len(bursts)} references burst; "
          f"top by strength:")
    for b in bursts[:6]:
        m = meta.get(b["ref"], {})
        print(f"    +{b['strength']:>5.1f}  {b['begin']}–{b['end']}  "
              f"{m.get('first_author') or b['ref']} ({m.get('year')})")

    print(f"\n  wrote figures:\n    {map_path}\n    {tl_path}")
    print(f"  wrote tables:\n    {OUT_CLUSTERS}\n    {OUT_NODES}"
          f"\n    {OUT_BURSTS}\n    {OUT_GRAPHML}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    corpus = sys.argv[1] if len(sys.argv) > 1 else "reviews"
    run(corpus)
