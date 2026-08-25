"""Scientometric engine (Phase 3) — a code-based rebuild of the CiteSpace
document co-citation workflow used in Li et al. (2025), in pure Python.

Pipeline:
    cocitation  -> co-citation graph from the normalized reference edge map
    clustering  -> Louvain communities + modularity + silhouette
    labeling    -> LLR cluster labels from cited-work titles
    timeline    -> cluster-lifespan timeline (Figure 5 equivalent)
    burst       -> Kleinberg citation-burst detection (Table 2 equivalent)

`run.py` orchestrates them and reports against the Li et al. benchmark.
"""
