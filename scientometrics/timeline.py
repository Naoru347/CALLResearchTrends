"""Cluster-lifespan timeline (PLAN task 3.6) — the CiteSpace Figure 5 equivalent.

CiteSpace's timeline view lays each co-citation cluster on its own horizontal
track and places its member references along the x-axis by **publication year**,
sizing each node by how often it was co-cited. Reading down the tracks shows
which research fronts are old vs. emerging and how long each stayed active — the
"lifespan" of the field's themes.

This renders that view with matplotlib from the clustering + node-metadata the
rest of the engine already produced: one track per cluster (ordered by median
year so the youngest fronts sit at the top), node x = cited-work year, node size
∝ co-citation frequency, and the LLR label printed at the right margin. A faint
bar marks each cluster's active span (first→last member year).

Run:
    python3 scientometrics/timeline.py   # -> data/figures/timeline_reviews.png
"""
from __future__ import annotations

import os
import statistics
import sys
from typing import Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FIG_DIR = os.path.join(os.path.dirname(__file__), os.pardir, "data", "figures")


def render(members: Dict[int, List[str]],
           node_meta: Dict[str, dict],
           node_freq: Dict[str, int],
           labels: Dict[int, List[Tuple[str, float]]],
           silhouette: Optional[Dict[int, float]] = None,
           min_size: int = 5,
           title: str = "CALL review co-citation — cluster timeline",
           path: Optional[str] = None) -> str:
    """Render the timeline and return the written path."""
    from scientometrics.labeling import label_string

    # Keep sizeable clusters; order tracks by median member year (young at top).
    tracks = []
    for cid, nodes in members.items():
        yrs = [node_meta.get(n, {}).get("year") for n in nodes]
        yrs = [y for y in yrs if y]
        if len(nodes) < min_size or not yrs:
            continue
        tracks.append((cid, nodes, yrs, statistics.median(yrs)))
    tracks.sort(key=lambda t: t[3])

    if not tracks:
        raise ValueError("no clusters large enough to plot")

    all_years = [y for _, _, yrs, _ in tracks for y in yrs]
    y_min, y_max = min(all_years), max(all_years)

    fig, ax = plt.subplots(figsize=(13, 0.9 * len(tracks) + 2))
    cmap = plt.get_cmap("tab10")

    for row, (cid, nodes, yrs, _med) in enumerate(tracks):
        color = cmap(row % 10)
        # active-span bar
        ax.plot([min(yrs), max(yrs)], [row, row], color=color, alpha=0.25,
                lw=6, solid_capstyle="round", zorder=1)
        # nodes at their publication year (jittered vertically for legibility)
        freqs = [node_freq.get(n, 1) for n in nodes]
        fmax = max(freqs) or 1
        # aggregate identical years so overlapping nodes sum visually
        by_year: Dict[int, int] = {}
        for n in nodes:
            y = node_meta.get(n, {}).get("year")
            if y:
                by_year[y] = by_year.get(y, 0) + node_freq.get(n, 1)
        for y, f in by_year.items():
            ax.scatter(y, row, s=20 + 220 * (f / (fmax * 3)),
                       color=color, alpha=0.7, edgecolors="white",
                       linewidths=0.5, zorder=2)
        # label at the right margin
        lab = label_string(labels.get(cid, []))
        sil = f"  S={silhouette.get(cid, 0):.2f}" if silhouette else ""
        ax.text(y_max + 0.4, row, f"#{cid} {lab}{sil}",
                va="center", ha="left", fontsize=9, color=color)

    ax.set_yticks(range(len(tracks)))
    ax.set_yticklabels([f"n={len(nodes)}" for _, nodes, _, _ in tracks],
                       fontsize=8)
    ax.set_xlim(y_min - 1, y_max + 1)
    ax.set_ylim(-1, len(tracks))
    ax.set_xlabel("cited-work publication year")
    ax.set_title(title, fontsize=12, pad=12)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.margins(x=0.02)
    # room on the right for labels
    fig.subplots_adjust(right=0.62, left=0.06)

    os.makedirs(FIG_DIR, exist_ok=True)
    path = path or os.path.join(FIG_DIR, "timeline_reviews.png")
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from scientometrics import clustering, cocitation, enrich, labeling

    ref_map = cocitation.load_reference_map()
    citing = cocitation.citing_documents("reviews", ref_map)
    G = cocitation.giant_component(
        cocitation.build(citing, min_citations=2, min_cocitation=2))
    res = clustering.analyze(G)
    members = clustering.cluster_members(res["partition"])
    meta = enrich.resolve(list(G.nodes()))
    labels = labeling.label_clusters(members, meta)
    freq = {n: G.nodes[n].get("freq", 1) for n in G.nodes()}

    out = render(members, meta, freq, labels,
                 silhouette=res["silhouette_by_cluster"])
    print(f"wrote {out}")
