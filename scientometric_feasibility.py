"""
Phase 3 feasibility spike: can ~84 SR/MA reviews support a CiteSpace-style
document co-citation analysis (DCA)?

Pulls each review's reference list from OpenAlex, builds a co-citation network,
runs Louvain clustering, and reports the network's size/quality against the
Li et al. (2025) DGBLL benchmark (205 articles -> 464 nodes, 1568 links,
modularity 0.804, 7 clusters with >=20 members).

Reproducible: matched OpenAlex data is cached to data/feasibility_openalex.json
so reruns don't re-hit the API.
"""
import json, time, os, re, urllib.parse
from difflib import SequenceMatcher
from collections import Counter, defaultdict
from itertools import combinations

import requests
import openpyxl
import networkx as nx
import community as community_louvain

SUBSET_XLSX = "/Users/joshuapaiz/Downloads/2025-07-16 SubsetData (Cleaned-up).xlsx"
SHEET = "SR_MA_Combined"
CACHE = "data/feasibility_openalex.json"
MAILTO = "joshua.paiz@gmail.com"
OPENALEX = "https://api.openalex.org/works"


def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()


def load_reviews():
    wb = openpyxl.load_workbook(SUBSET_XLSX, read_only=True, data_only=True)
    ws = wb[SHEET]
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h else h for h in next(rows)]
    ci = {name: header.index(name) for name in
          ["Column1.id", "Column1.title", "Column1.publicationdateyear"]}
    out = []
    for r in rows:
        rid = r[ci["Column1.id"]]
        title = r[ci["Column1.title"]]
        if rid and title:
            out.append({"id": str(rid).strip(), "title": str(title).strip(),
                        "year": r[ci["Column1.publicationdateyear"]]})
    # de-dup on ERIC id
    seen, uniq = set(), []
    for x in out:
        if x["id"] not in seen:
            seen.add(x["id"]); uniq.append(x)
    return uniq


def match_openalex(rev):
    """Find a review in OpenAlex by title (+year), validate by title similarity."""
    params = {
        "search": rev["title"],
        "per-page": 5,
        "select": "id,display_name,publication_year,referenced_works",
        "mailto": MAILTO,
    }
    if rev.get("year"):
        try:
            params["filter"] = f"publication_year:{int(rev['year'])}"
        except (ValueError, TypeError):
            pass
    try:
        resp = requests.get(OPENALEX, params=params, timeout=30)
        resp.raise_for_status()
        results = resp.json().get("results", [])
    except Exception as e:
        return {"matched": False, "error": repr(e)}
    target = norm(rev["title"])
    best, best_score = None, 0.0
    for cand in results:
        score = SequenceMatcher(None, target, norm(cand.get("display_name"))).ratio()
        if score > best_score:
            best, best_score = cand, score
    if best and best_score >= 0.75:
        return {"matched": True, "score": round(best_score, 3),
                "openalex_id": best["id"],
                "refs": best.get("referenced_works", []) or []}
    return {"matched": False, "score": round(best_score, 3)}


def gather():
    if os.path.exists(CACHE):
        print(f"Loading cached OpenAlex matches from {CACHE}")
        return json.load(open(CACHE))
    reviews = load_reviews()
    print(f"Loaded {len(reviews)} unique reviews from '{SHEET}'. Querying OpenAlex...")
    for i, rev in enumerate(reviews, 1):
        rev.update(match_openalex(rev))
        flag = "OK " if rev.get("matched") else "MISS"
        print(f"  [{i:>2}/{len(reviews)}] {flag} score={rev.get('score')} "
              f"refs={len(rev.get('refs', []))}  {rev['title'][:55]}")
        time.sleep(0.2)
    os.makedirs("data", exist_ok=True)
    json.dump(reviews, open(CACHE, "w"))
    return reviews


def analyze(reviews):
    matched = [r for r in reviews if r.get("matched")]
    with_refs = [r for r in matched if r.get("refs")]
    print("\n" + "=" * 64)
    print("RETRIEVAL / COVERAGE")
    print("=" * 64)
    print(f"Reviews (input):                 {len(reviews)}")
    print(f"Matched in OpenAlex (>=0.75):    {len(matched)}")
    print(f"Matched WITH reference lists:    {len(with_refs)}")
    if with_refs:
        sizes = [len(r['refs']) for r in with_refs]
        print(f"Reference-list size: min={min(sizes)} median={sorted(sizes)[len(sizes)//2]} "
              f"max={max(sizes)} total={sum(sizes)}")

    # citation frequency of each reference across the review corpus
    ref_freq = Counter()
    for r in with_refs:
        for ref in set(r["refs"]):
            ref_freq[ref] += 1
    freq_dist = Counter(ref_freq.values())
    print(f"\nUnique cited references:         {len(ref_freq)}")
    print("Cited-by-N-reviews distribution: ", end="")
    print({k: freq_dist[k] for k in sorted(freq_dist)})
    cocitable = {ref for ref, n in ref_freq.items() if n >= 2}
    print(f"References co-citable (cited by >=2 reviews): {len(cocitable)}")

    # build co-citation network (weight = # reviews co-citing the pair)
    pair_w = Counter()
    for r in with_refs:
        refs = sorted(set(r["refs"]))
        for a, b in combinations(refs, 2):
            pair_w[(a, b)] += 1

    for thresh in (1, 2, 3):
        edges = [(a, b, w) for (a, b), w in pair_w.items() if w >= thresh]
        G = nx.Graph()
        G.add_weighted_edges_from(edges)
        print("\n" + "-" * 64)
        print(f"CO-CITATION NETWORK  (edge weight >= {thresh})")
        print("-" * 64)
        if G.number_of_nodes() == 0:
            print("  empty network at this threshold")
            continue
        print(f"  nodes (co-cited refs): {G.number_of_nodes()}")
        print(f"  links:                 {G.number_of_edges()}")
        comps = sorted(nx.connected_components(G), key=len, reverse=True)
        print(f"  connected components:  {len(comps)} (largest = {len(comps[0])} nodes)")
        try:
            part = community_louvain.best_partition(G, weight="weight", random_state=42)
            mod = community_louvain.modularity(part, G, weight="weight")
            csizes = Counter(part.values())
            print(f"  Louvain modularity:    {mod:.3f}")
            print(f"  clusters:              {len(csizes)}  "
                  f"(>=5 members: {sum(1 for s in csizes.values() if s>=5)}, "
                  f">=10: {sum(1 for s in csizes.values() if s>=10)}, "
                  f">=20: {sum(1 for s in csizes.values() if s>=20)})")
        except Exception as e:
            print("  clustering failed:", repr(e))

    print("\n" + "=" * 64)
    print("BENCHMARK  Li et al. (2025): 205 citing articles ->")
    print("  464 nodes, 1568 links, modularity 0.804, 7 clusters (>=20 members)")
    print("=" * 64)


if __name__ == "__main__":
    analyze(gather())
