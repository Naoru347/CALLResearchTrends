"""Co-citation clustering: Louvain + modularity + silhouette (PLAN task 3.3).

CiteSpace partitions the co-citation network into clusters (the field's research
fronts / thematic groups) and reports two quality metrics:

  * **Modularity Q** (Newman) — how cleanly the network divides into clusters;
    CiteSpace uses this as the "well-structured?" gauge. We cluster with the
    Louvain algorithm (Blondel et al. 2008), which is what CiteSpace offers.
  * **Silhouette S** — cluster homogeneity, per cluster and mean. CiteSpace
    derives it from the *co-citation profiles* of references: two references are
    similar when they are co-cited with the same other references. We build that
    similarity as the cosine between rows of the weighted adjacency matrix,
    convert to a distance (1 − cosine), and compute the standard silhouette
    (Rousseeuw 1987) over it. Uses ``sklearn.silhouette_samples`` when present,
    else an equivalent pure-numpy implementation (no hard dependency, matching
    the repo's rapidfuzz-else-difflib pattern).

A cluster with S ≥ 0.7 is highly homogeneous, ≥ 0.5 reasonable — the same
reading CiteSpace papers report.

Run directly to cluster the reviews-only co-citation network:
    python3 scientometrics/clustering.py
"""
from __future__ import annotations

import os
import sys
from collections import Counter
from typing import Dict, List, Tuple

import networkx as nx
import numpy as np

try:
    import community as community_louvain  # python-louvain
except ImportError:  # pragma: no cover
    community_louvain = None

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --------------------------------------------------------------------------- #
# Partition
# --------------------------------------------------------------------------- #
def louvain(G: nx.Graph, seed: int = 42) -> Dict[str, int]:
    """Node -> cluster id, via Louvain modularity maximization (deterministic
    given ``seed``). Falls back to networkx's greedy modularity if python-louvain
    is unavailable."""
    if G.number_of_edges() == 0:
        return {n: i for i, n in enumerate(G.nodes())}
    if community_louvain is not None:
        return community_louvain.best_partition(G, weight="weight",
                                                random_state=seed)
    from networkx.algorithms.community import greedy_modularity_communities
    comms = greedy_modularity_communities(G, weight="weight")
    return {n: cid for cid, com in enumerate(comms) for n in com}


def modularity(G: nx.Graph, partition: Dict[str, int]) -> float:
    if G.number_of_edges() == 0:
        return 0.0
    if community_louvain is not None:
        return community_louvain.modularity(partition, G, weight="weight")
    from networkx.algorithms.community import modularity as nx_mod
    groups: Dict[int, set] = {}
    for n, c in partition.items():
        groups.setdefault(c, set()).add(n)
    return nx_mod(G, groups.values(), weight="weight")


# --------------------------------------------------------------------------- #
# Silhouette from co-citation profiles
# --------------------------------------------------------------------------- #
def _cosine_distance_matrix(G: nx.Graph, nodes: List[str]) -> np.ndarray:
    """1 − cosine similarity between nodes' weighted co-citation profiles."""
    A = nx.to_numpy_array(G, nodelist=nodes, weight="weight")
    norms = np.linalg.norm(A, axis=1)
    norms[norms == 0] = 1.0
    An = A / norms[:, None]
    sim = An @ An.T
    np.clip(sim, -1.0, 1.0, out=sim)
    dist = 1.0 - sim
    np.fill_diagonal(dist, 0.0)
    return dist


def _silhouette_samples_np(dist: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """Pure-numpy silhouette per sample from a precomputed distance matrix."""
    n = len(labels)
    sil = np.zeros(n)
    uniq = np.unique(labels)
    for i in range(n):
        same = labels == labels[i]
        same[i] = False
        a = dist[i, same].mean() if same.any() else 0.0
        b = np.inf
        for c in uniq:
            if c == labels[i]:
                continue
            mask = labels == c
            if mask.any():
                b = min(b, dist[i, mask].mean())
        if b == np.inf:
            sil[i] = 0.0
        else:
            sil[i] = 0.0 if max(a, b) == 0 else (b - a) / max(a, b)
    return sil


def silhouette(G: nx.Graph, partition: Dict[str, int]
               ) -> Tuple[float, Dict[int, float]]:
    """(mean silhouette, {cluster: mean silhouette}) over co-citation profiles.

    Singleton clusters get silhouette 0 (undefined a-term) by convention.
    """
    nodes = list(G.nodes())
    if len(nodes) < 2 or len(set(partition.values())) < 2:
        return 0.0, {}
    labels = np.array([partition[n] for n in nodes])
    dist = _cosine_distance_matrix(G, nodes)
    try:
        from sklearn.metrics import silhouette_samples
        sample_sil = silhouette_samples(dist, labels, metric="precomputed")
    except Exception:
        sample_sil = _silhouette_samples_np(dist, labels)
    per_cluster: Dict[int, float] = {}
    for c in set(labels):
        per_cluster[int(c)] = float(sample_sil[labels == c].mean())
    return float(sample_sil.mean()), per_cluster


# --------------------------------------------------------------------------- #
# Convenience
# --------------------------------------------------------------------------- #
def cluster_sizes(partition: Dict[str, int]) -> Counter:
    return Counter(partition.values())


def cluster_members(partition: Dict[str, int]) -> Dict[int, List[str]]:
    out: Dict[int, List[str]] = {}
    for n, c in partition.items():
        out.setdefault(c, []).append(n)
    return out


def analyze(G: nx.Graph, seed: int = 42) -> dict:
    """Full clustering read for a co-citation graph."""
    part = louvain(G, seed=seed)
    Q = modularity(G, part)
    S, per_cluster = silhouette(G, part)
    sizes = cluster_sizes(part)
    return {
        "partition": part,
        "modularity": Q,
        "silhouette": S,
        "silhouette_by_cluster": per_cluster,
        "n_clusters": len(sizes),
        "sizes": sizes,
        "n_ge5": sum(1 for s in sizes.values() if s >= 5),
        "n_ge10": sum(1 for s in sizes.values() if s >= 10),
        "n_ge20": sum(1 for s in sizes.values() if s >= 20),
    }


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from scientometrics import cocitation

    ref_map = cocitation.load_reference_map()
    citing = cocitation.citing_documents("reviews", ref_map)
    G = cocitation.giant_component(
        cocitation.build(citing, min_citations=2, min_cocitation=2))
    print(f"reviews co-citation giant component: "
          f"{G.number_of_nodes()} nodes, {G.number_of_edges()} links")
    res = analyze(G)
    print(f"  modularity Q : {res['modularity']:.3f}")
    print(f"  silhouette S : {res['silhouette']:.3f}")
    print(f"  clusters     : {res['n_clusters']} "
          f"(>=5: {res['n_ge5']}, >=10: {res['n_ge10']}, >=20: {res['n_ge20']})")
    print("  largest clusters (size, mean silhouette):")
    for cid, size in res["sizes"].most_common(10):
        print(f"    cluster {cid:>2}: {size:>3} nodes  "
              f"S={res['silhouette_by_cluster'].get(cid, 0):.3f}")
    print(f"\n  benchmark: {cocitation.BENCHMARK}")
