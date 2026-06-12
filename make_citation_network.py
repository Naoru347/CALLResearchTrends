"""
Render a CiteSpace-style document co-citation map from the feasibility pull.

Uses the cached OpenAlex data (data/feasibility_openalex.json). Nodes are
co-cited references (kept if co-cited by >=2 reviews), sized by how many
reviews cite them, colored by Louvain cluster. Hub references are labeled
by author+year (fetched from OpenAlex).

PRELIMINARY: built from only the 16 reviews that returned reference lists in
the spike. Not the final analysis -- a proof the structure exists.
"""
import json, time, re
from collections import Counter
from itertools import combinations

import requests
import networkx as nx
import community as community_louvain
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.cm as cm

CACHE = "data/feasibility_openalex.json"
OUT = "data/cocitation_network_preliminary.png"
MAILTO = "joshua.paiz@gmail.com"
MIN_COCITE = 2          # edge kept if pair co-cited by >= this many reviews
LABEL_TOP = 14          # label this many highest-frequency hub references

reviews = json.load(open(CACHE))
with_refs = [r for r in reviews if r.get("matched") and r.get("refs")]
print(f"Reviews with reference lists: {len(with_refs)}")

# reference citation frequency across the review corpus
ref_freq = Counter()
for r in with_refs:
    for ref in set(r["refs"]):
        ref_freq[ref] += 1

# weighted co-citation edges
pair_w = Counter()
for r in with_refs:
    for a, b in combinations(sorted(set(r["refs"])), 2):
        pair_w[(a, b)] += 1

G = nx.Graph()
G.add_weighted_edges_from((a, b, w) for (a, b), w in pair_w.items() if w >= MIN_COCITE)
# keep the largest connected component for legibility
giant = max(nx.connected_components(G), key=len)
G = G.subgraph(giant).copy()
print(f"Network: {G.number_of_nodes()} nodes, {G.number_of_edges()} links")

part = community_louvain.best_partition(G, weight="weight", random_state=42)
mod = community_louvain.modularity(part, G, weight="weight")
ncomm = len(set(part.values()))
print(f"Louvain: modularity={mod:.3f}, clusters={ncomm}")


def short_id(url):
    return re.sub(r".*/", "", url)


def fetch_label(ref_url):
    try:
        wid = short_id(ref_url)
        r = requests.get(f"https://api.openalex.org/works/{wid}",
                         params={"select": "display_name,publication_year,authorships",
                                 "mailto": MAILTO}, timeout=20)
        d = r.json()
        auths = d.get("authorships") or []
        if auths:
            name = auths[0]["author"]["display_name"].split()[-1]
        else:
            name = (d.get("display_name") or "?")[:18]
        yr = d.get("publication_year") or ""
        return f"{name} {yr}".strip()
    except Exception:
        return ""


# label the highest-frequency hubs present in the network
hubs = sorted(G.nodes(), key=lambda n: ref_freq[n], reverse=True)[:LABEL_TOP]
print("Fetching labels for top hubs...")
labels = {}
for n in hubs:
    labels[n] = fetch_label(n)
    time.sleep(0.15)

# ---- draw ----
pos = nx.spring_layout(G, weight="weight", k=0.9, iterations=400, seed=42)
cmap = cm.get_cmap("tab20", ncomm)
node_colors = [cmap(part[n]) for n in G.nodes()]
node_sizes = [60 + ref_freq[n] * 150 for n in G.nodes()]
edge_widths = [0.15 + 0.25 * (G[u][v]["weight"] - 1) for u, v in G.edges()]

fig, ax = plt.subplots(figsize=(16, 12))
nx.draw_networkx_edges(G, pos, width=edge_widths, edge_color="#999999", alpha=0.18, ax=ax)
nx.draw_networkx_nodes(G, pos, node_color=node_colors, node_size=node_sizes,
                       linewidths=0.5, edgecolors="white", ax=ax)
for n, lab in labels.items():
    if lab:
        x, y = pos[n]
        ax.text(x, y + 0.035, lab, fontsize=8.5, fontweight="bold", ha="center", va="bottom",
                bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="#cccccc", alpha=0.85))

ax.set_title("Co-citation network of CALL systematic reviews & meta-analyses (PRELIMINARY)\n"
             f"{len(with_refs)} reviews with reference data — references co-cited ≥{MIN_COCITE}× — "
             f"{G.number_of_nodes()} nodes, {G.number_of_edges()} links, "
             f"modularity {mod:.2f}, {ncomm} clusters",
             fontsize=13)
ax.text(0.01, 0.01,
        "Node size ∝ # reviews citing the reference   |   color = Louvain cluster   |   "
        "edge thickness ∝ co-citation strength\nFrom feasibility pull (OpenAlex); not the final analysis.",
        transform=ax.transAxes, fontsize=8, color="#555555", va="bottom")
ax.axis("off")
plt.tight_layout()
plt.savefig(OUT, dpi=150, bbox_inches="tight")
print(f"Saved {OUT}")
