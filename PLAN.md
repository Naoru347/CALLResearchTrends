# CALL Review-of-Reviews — Project Plan

Working roadmap for the systematic review of systematic reviews & meta-analyses (SR/MA)
in CALL, with Kasumi Yamazaki (U. Toledo). Built to be worked in short sessions
(~2–7 hrs/week, mornings/weekends) using Claude Code as coding assistant.

**Scope:** 4 journals — CALL, ReCALL, CALICO Journal, Language Learning & Technology — 2012–2025.
**Goal:** integrative review of all SR/MA published in those journals + a reproducible,
code-based scientometric analysis (the Li et al. 2025 CiteSpace study, rebuilt in Python).

## How to use this file
- Each `- [ ]` is sized for roughly one work session. Check it off when its acceptance criterion is met.
- Point Claude at the **next unchecked task** and its acceptance criterion; that's the session's brief.
- `Next action` below always names the immediate step.

**Next action:** Phase 0 — create `requirements.txt` + venv (0.1), then clean the gold review set (0.3).

---

## Key facts (so we don't re-derive them)
- Gold standard = **64** manually coded SR/MA studies in `SR_MA_Combined` (NOT 84 — the extra ~20 rows are a glossary + per-year count table; clean before use).
- Full population so far = `2026-04-15 AllData.xlsx`, **1,301 articles, 2012–2024 (2024 partial)**, 4 journals (System already dropped).
- Coding schema (12 fields): CALL Subfield, Environment, Target Language, Sample Size, Primary Data, Collection Period, Collection Period (Years), Collection Pool, Research Types, Methodology, Key Findings, Research Foci.
- Scientometric benchmark — Li et al. (2025) DGBLL: 205 articles → 464 nodes, 1,568 links, modularity 0.804, 7 clusters (≥20 members).
- LLM coding runs **locally, free** on Josh's RTX 4070 (12 GB): Qwen2.5-14B-Instruct via Ollama, structured JSON outputs, temp 0 + pinned digest for reproducibility.

## Open decisions (pending Kasumi)
- [ ] Final **de-duplicated 64-review list** + her **coding definitions** (the glossary rows are a start).
- [ ] Confirm **4 journals, 2012–2025** scope.
- [ ] Co-citation corpus: **reviews-only vs full population** (recommendation: do both — population for the map, reviews as the focal layer).

## Done so far
- [x] Repo + dataset review; mapped emails → required functionality.
- [x] LLM hosting decision (local Qwen2.5-14B on RTX 4070).
- [x] Phase 3 feasibility spike — `scientometric_feasibility.py` — **co-citation is feasible**; bottleneck is ID resolution + reference completeness, not corpus size.
- [x] Preliminary co-citation map — `make_citation_network.py` → `data/cocitation_network_preliminary.png`.
- [x] Found gold-set count error (n=64) + glossary contamination.

---

## Phase 0 — Foundations & data hygiene
- [ ] **0.1** `requirements.txt` + venv with pinned versions (requests, openpyxl, pandas, networkx, python-louvain, matplotlib, scikit-learn, spacy, sentence-transformers/bertopic, rapidfuzz, instructor/outlines). *Done when a fresh `pip install -r requirements.txt` reproduces the env.*
- [ ] **0.2** Bring canonical inputs into the repo under `data/raw/` (the two xlsx + Li PDF) or document their paths. *Done when scripts read from repo-relative paths.*
- [ ] **0.3** Clean `SR_MA_Combined` → `data/gold_reviews.csv`: drop the 20 glossary/count rows, resolve `Duplicate MA_SR IDs`, keep the 12 coded fields + id/title/source/year. *Done when the file has exactly the unique real reviews (~64) and no glossary rows.*
- [ ] **0.4** Define the **unified record schema** (id, doi, title, authors[], year, source, abstract, subject, references[], cited_by_count) in a small `schema.py` / docstring. *Done when documented and used by Phase 1 adapters.*
- [ ] **0.5** Update `Searches.py` ISSN list to the 4 journals (drop System's two ISSNs). *Done when only 4 ISSNs remain.*

## Phase 1 — Multi-source retrieval & coverage  *(critical path — feasibility showed everything downstream depends on this)*
- [ ] **1.1** `sources/openalex.py`: query works by ISSN + year → unified records incl. `referenced_works` + `cited_by_count`. *Done when it returns clean records for one journal-year.*
- [ ] **1.2** `sources/crossref.py`: query by ISSN + year → unified records incl. `references` where deposited. *Done when one journal-year returns records.*
- [ ] **1.3** Refactor `ericAPIinterface.py` → `sources/eric.py` emitting the unified schema. *Done when ERIC output matches the schema.*
- [ ] **1.4** `retrieval/merge.py`: normalize DOIs, dedupe across sources on DOI, fuzzy title+year fallback for DOI-less records. *Done when merging the 3 sources for one year yields no obvious duplicates.*
- [ ] **1.5** **DOI-based matcher** for the 64 gold reviews (replaces the spike's crude title match). *Done when ≥90% of the 64 resolve to OpenAlex/Crossref IDs.*
- [ ] **1.6** `retrieval/references.py`: fill reference lists per article from OpenAlex + Crossref (+ OpenCitations if needed); report coverage. *Done when reference coverage for the 64 reviews is materially > the spike's 16/64.*
- [ ] **1.7** Extend retrieval to **2024 (complete) + 2025** across all sources. *Done when the merged dataset spans 2012–2025.*
- [ ] **1.8** `retrieval/validate_toc.py`: compare merged set to journal tables of contents → coverage %. *Done when we can state the coverage number (the "~100%?" answer) → addresses RQ1 counts.*

## Phase 2 — Citation enrichment (full population)
- [ ] **2.1** Pull references + citation counts for the **entire** retrieved population (not just reviews), cached locally. *Done when the population has reference/citation fields for the population-level co-citation map.*

## Phase 3 — Scientometric engine (rebuild Li et al. in Python)
- [ ] **3.1** Re-run `scientometric_feasibility.py` on the improved data; record new node/link/modularity vs benchmark. *Done when we have an updated, honest feasibility read.*
- [ ] **3.2** `scientometrics/cocitation.py`: co-citation matrix builder, parameterized corpus (reviews-only | full population). *Done when it produces a weighted graph from either corpus.*
- [ ] **3.3** `scientometrics/clustering.py`: Louvain/Leiden + modularity + silhouette. *Done when it reports both metrics and cluster membership.*
- [ ] **3.4** `scientometrics/labeling.py`: LLR cluster labels (spaCy noun phrases + log-likelihood ratio) — replicate CiteSpace labeling. *Done when each cluster gets a distinctive label.*
- [ ] **3.5** Network export + betweenness/pivot detection; finalize the **Figure 4 equivalent**. *Done when a publishable co-citation map renders.*
- [ ] **3.6** `scientometrics/timeline.py`: cluster-lifespan timeline — **Figure 5 equivalent**. *Done when the timeline renders.*
- [ ] **3.7** `scientometrics/burst.py`: Kleinberg burst detection — **Table 2 equivalent**; apply to the 2022 spike. *Done when we get a burst table with begin/end/strength.*
- [ ] **3.8** *(stretch)* keyword co-occurrence + author co-citation networks.

## Phase 4 — Automated coding & validation (local LLM)
- [ ] **4.1** Stand up Ollama + Qwen2.5-14B-Instruct, OpenAI-compatible endpoint; pin model digest. *Done when a test prompt returns valid JSON locally.*
- [ ] **4.2** Pydantic schema mirroring the 12 coding fields + rubric prompt (use Kasumi's definitions). *Done when schema validates against a few gold rows.*
- [ ] **4.3** Few-shot exemplars drawn from the 64 gold rows. *Done when exemplars are curated and versioned.*
- [ ] **4.4** `coding/classify.py`: categorical classification (Subfield, Research Type, Methodology, Environment) → structured JSON. *Done when it codes all 64 reviews.*
- [ ] **4.5** `coding/extract.py`: NER/regex for Target Language, Collection Period/Span, Sample Size, Collection Pool. *Done when it extracts these for the 64.*
- [ ] **4.6** `coding/reliability.py`: Cohen's κ (automated vs manual), per field. *Done when we have a κ table — validates Kasumi's analysis.*
- [ ] **4.7** Binary SR/MA **screen over the full population** → candidate reviews; validate recall against the 64. *Done when the screen recovers the known 64 + surfaces new candidates.*
- [ ] **4.8** Key Findings: summarization draft + human-in-the-loop checklist (not auto-validated). *Done when drafts exist for review.*

## Phase 5 — Synthesis & write-up support
- [ ] **5.1** Map outputs to Kasumi's 5 RQs (counts; clusters/gaps; 2022-type spikes; methods used; how reviews inform one another).
- [ ] **5.2** Final figures + tables (co-citation map, timeline, burst table, κ table, counts).
- [ ] **5.3** Draft methods + limitations text (algorithm citations: Blondel 2008 Louvain, Kleinberg 2003 burst, LLR labeling).

---

## Milestones (2–7 hrs/week pacing)
- **M1 — late summer / early fall 2026:** Phases 0–1 → expanded, validated dataset through 2025 + review counts (RQ1).
- **M2 — Oct 2026:** Phase 2 + Phase 3 feasibility re-run.
- **M3 — Nov–Dec 2026:** Phase 3 full (clusters, timeline, bursts).
- **M4 — Dec 2026 – Jan 2027:** Phase 4 (coding + reliability; can overlap M3).
- **M5 — early 2027:** Phase 5 (synthesis, figures, methods text) → manuscript-ready.

## Proposed module layout (target)
```
sources/      eric.py  openalex.py  crossref.py
retrieval/    merge.py  references.py  validate_toc.py
scientometrics/ cocitation.py  clustering.py  labeling.py  timeline.py  burst.py
coding/       classify.py  extract.py  reliability.py
data/         raw/  gold_reviews.csv  (caches, figures)
```
Existing foundation to reuse/refactor: `ericAPIinterface.py`, `Searches.py`, `CombineData.py`,
the BERTopic notebooks (lexical trend complement), `scientometric_feasibility.py`, `make_citation_network.py`.
