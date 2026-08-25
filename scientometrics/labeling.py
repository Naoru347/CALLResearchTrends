"""LLR cluster labeling (PLAN task 3.4) — replicate CiteSpace's cluster labels.

CiteSpace names each co-citation cluster with the term that is most
*distinctive* to it, ranked by the **log-likelihood ratio (LLR)** of the term
appearing inside the cluster versus the rest of the network (Dunning 1993). We
draw candidate terms from the **titles of the cited references** in each cluster
(the intellectual base's own words) — unigrams + bigrams, minus stopwords — and
score each term's LLR over a 2×2 contingency of documents (cited works) with/
without the term, inside/outside the cluster. The top-LLR terms become the label.

No spaCy: candidate terms are lowercase alphanumeric n-grams filtered by a
stopword list and a domain-junk list ("study", "effect", "research", …) so the
labels are topical, not boilerplate. This mirrors CiteSpace's "title terms, LLR"
labeling option, the one Li et al. (2025) used.

Run directly to label the reviews-only co-citation clusters:
    python3 scientometrics/labeling.py
"""
from __future__ import annotations

import math
import os
import re
import sys
from collections import Counter, defaultdict
from typing import Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Generic English + academic-boilerplate stopwords: excluded from candidate
# terms so labels carry topical signal, not "a study of the effects of …".
STOPWORDS = set("""
a an the of to in on for and or as at by with from into about over under this that
these those is are was were be been being it its their our your his her they them we
he she you i not no nor so than then there here which who whom whose what when where
why how all any both each few more most other some such only own same too very can
will just also using use used via per vs versus toward towards within without between
among across after before during while up down out off again further once
study studies research effect effects effectiveness approach approaches analysis
review meta systematic scoping paper article new role case cases based evidence
results result findings method methods methodology data model models framework
context contexts factor factors development perspective perspectives issue issues
""".split())

_WORD = re.compile(r"[a-z][a-z0-9\-]+")


def _tokens(title: str) -> List[str]:
    return [w for w in _WORD.findall((title or "").lower())
            if w not in STOPWORDS and len(w) > 2]


def _terms(title: str) -> List[str]:
    """Candidate unigrams + bigrams from a title (stopwords already dropped)."""
    toks = _tokens(title)
    grams = list(toks)
    grams += [f"{a} {b}" for a, b in zip(toks, toks[1:])]
    return grams


def _llr(k1: int, n1: int, k2: int, n2: int) -> float:
    """Dunning log-likelihood ratio (G²) for a term.

    k1/n1 = term docs / total docs inside cluster; k2/n2 = outside cluster.
    Signed so terms *over*-represented inside the cluster score positive.
    """
    def _ln(x: float) -> float:
        return math.log(x) if x > 0 else 0.0

    N = n1 + n2
    k = k1 + k2
    if k == 0 or N == 0:
        return 0.0
    # expected counts under independence
    e1 = n1 * k / N
    e2 = n2 * k / N
    g2 = 2.0 * (k1 * _ln(k1 / e1 if e1 else 0) +
                k2 * _ln(k2 / e2 if e2 else 0))
    # sign: positive when the term is enriched inside the cluster
    return g2 if (n1 and k1 / n1 >= k2 / max(n2, 1)) else -g2


def label_clusters(members: Dict[int, List[str]],
                   node_meta: Dict[str, dict],
                   top_k: int = 4,
                   min_size: int = 5) -> Dict[int, List[Tuple[str, float]]]:
    """{cluster: [(term, LLR), …]} — the top-LLR title terms per cluster."""
    # Per-cluster document term sets (a "document" is one cited work's title).
    doc_terms: Dict[int, List[set]] = defaultdict(list)
    for cid, nodes in members.items():
        for n in nodes:
            title = (node_meta.get(n) or {}).get("title") or ""
            terms = set(_terms(title))
            if terms:
                doc_terms[cid].append(terms)

    # Global document frequency of each term (over all cited works).
    global_df: Counter = Counter()
    total_docs = 0
    for cid, docs in doc_terms.items():
        for d in docs:
            total_docs += 1
            for t in d:
                global_df[t] += 1

    labels: Dict[int, List[Tuple[str, float]]] = {}
    for cid, docs in doc_terms.items():
        if len(docs) < min_size:
            continue
        n1 = len(docs)
        n2 = total_docs - n1
        in_df: Counter = Counter()
        for d in docs:
            for t in d:
                in_df[t] += 1
        scored = []
        for t, k1 in in_df.items():
            if global_df[t] < 2:            # ignore hapax terms
                continue
            k2 = global_df[t] - k1
            score = _llr(k1, n1, k2, n2)
            if score > 0:
                scored.append((t, round(score, 2)))
        scored.sort(key=lambda kv: -kv[1])
        labels[cid] = scored[:top_k]
    return labels


def label_string(terms: List[Tuple[str, float]]) -> str:
    return "; ".join(t for t, _ in terms) if terms else "(unlabeled)"


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    from scientometrics import clustering, cocitation, enrich

    ref_map = cocitation.load_reference_map()
    citing = cocitation.citing_documents("reviews", ref_map)
    G = cocitation.giant_component(
        cocitation.build(citing, min_citations=2, min_cocitation=2))
    res = clustering.analyze(G)
    meta = enrich.resolve(list(G.nodes()))
    members = clustering.cluster_members(res["partition"])
    labels = label_clusters(members, meta)

    print(f"Reviews co-citation clusters ({G.number_of_nodes()} nodes, "
          f"Q={res['modularity']:.3f}):\n")
    for cid, size in res["sizes"].most_common():
        yrs = [meta.get(n, {}).get("year") for n in members[cid]]
        yrs = [y for y in yrs if y]
        span = f"{min(yrs)}–{max(yrs)}" if yrs else "?"
        print(f"  cluster {cid:>2} | n={size:>3} | S="
              f"{res['silhouette_by_cluster'].get(cid, 0):.2f} | {span}")
        print(f"     {label_string(labels.get(cid, []))}")
