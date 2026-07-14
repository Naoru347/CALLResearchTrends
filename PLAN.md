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

**▶ Resume here (last worked 2026-07-14):** Phase 1 retrieval is **feature-complete and run over the full census** — `schema.py` (0.4), `sources/openalex.py` (1.1), `sources/crossref.py` (1.2), `sources/eric.py` (1.3), `retrieval/merge.py` (1.4), `retrieval/match_gold.py` (1.5), `retrieval/coverage_report.py` (**1.9**), and `retrieval/build_corpus.py` (**1.7**) are **done and validated** against the live APIs. **1.5 resolves 64/64**; **1.9 recovers 1,298/1,301 (99.8%)**; **1.7 corpus = 2,540 articles spanning 2012–2025** (`data/corpus_2012-2025.json`). (0.1 partial: `requirements.txt` written, venv not yet created — rapidfuzz 3.9.7 IS in system python3. 0.2 partial: `data/population_2012-2023.csv` in repo; source xlsx in `~/Downloads`. 0.3 gold set done & sent.)

**Next task → 1.8 ToC/curation of the corpus:** the 1.7 corpus is a *complete but raw* ISSN pull (2,124 for 2012–2023 vs 1,301 curated) — ~300 rows are front-matter/book-reviews. Build `retrieval/validate_toc.py` to (a) state the coverage number vs journal ToCs and (b) filter the superset to research articles (title-rule pass now, LLM screen in 4.7). Answers the reverse-of-1.9 question and gives RQ1 its clean counts. *Acceptance: a coverage % + a research-only article set.* (**1.6** references is also open and independent.)

**Carry-forward gotchas (don't rediscover these):** (a) CALICO must use **e-ISSN `2056-9017`** in Crossref but its **print ISSN `0742-7778`** in ERIC (each returns 0 under the other's ISSN); (b) **LL&T deposits no reference metadata in any source**, and **ERIC only indexes LL&T for 2011–2013** (dropped after) + has a **CALICO 2015–2018 gap** → ERIC is a weak/zero source for LL&T and mid-decade CALICO; plan to PDF-backfill the ~23 LL&T/CALICO review reference lists for the co-citation layer; (c) **affiliations come from OpenAlex** (Crossref ~none, ERIC none); (d) **online-first vs issue-year drift is large and one-directional** — sources index by online-first date, in CALL up to **3 years before** the coded issue year (a gold-2022 review can index 2019; ERIC's issue-year vs OA/Crossref's online-first year is the same drift). Any gold↔source, ERIC↔source, or ToC↔source join must use a year window, not exact-year — `match_gold.py` uses −3/+1, `merge.py` uses ±3 in its fuzzy fallback. Smoke-test any adapter standalone: `python3 sources/{openalex,crossref,eric}.py`; matcher: `python3 retrieval/match_gold.py`.

---

## Key facts (so we don't re-derive them)
- Gold standard = **64** manually coded SR/MA studies in `SR_MA_Combined` (NOT 84 — the extra rows are a glossary + per-year count table + topics list; the sheet's own tally cell reads "Total: 64"). **Now cleaned + de-duplicated** → `data/gold_reviews.csv` (pipeline) and `data/SR_MA_Gold_2012-2023.xlsx` (shared with Kasumi). Breakdown: by journal CALL 29 / CALICO 12 / ReCALL 12 / LL&T 11; by origin 40 ERIC (`EJ`) + 24 manual adds (`KJ`); span 2012–2023.
- The coded sheet has **0 duplicate IDs**; the duplicates Kasumi saw live in the separate `Duplicate MA_SR IDs` scratch tab (candidate pool, not the gold set) — reconciliation documented in the shared xlsx.
- **Keyword-recall finding** (her terms: review/systematic/scoping/synthesis/meta-analysis/meta analysis/scientometric): recovers **47/64 on titles only, 63/64 on title+abstract+subject**; one review (`EJ1250381` "CALL Research: Where Are We Now?") has no review-type term anywhere → justifies searching full-text fields + an LLM screen, not title keywords. Seed list should also add: bibliometric, meta-synthesis, state-of-the-art, research review, research trends, literature review, umbrella/mapping review.
- **Coverage framing (two numbers, not one):** *article-level* recovery via ERIC+OpenAlex+Crossref merged on DOI is realistically near-100% (well-indexed journals); *reference-list completeness* (needed for co-citation) is the binding constraint, varies by source, and gets **reported as a metric** rather than assumed.
- **Corpus-superset finding (2026-07-14, `build_corpus.py`, 1.7):** the raw multi-source ISSN pull over 2012–2025 = **2,540 articles**, and its 2012–2023 slice (**2,124**) is far above the curated 1,301 population. Two reasons, both to handle downstream, not bugs: (a) **ISSN retrieval returns the whole journal** — ~185 title-obvious front-matter/book-reviews ("Editorial Board", "Corrigendum", "Erratum", "In memoriam") + 67 no-title records + short-title items ≈ 300 non-research rows the curated set excludes → the population is *curated*, the corpus is *complete*; curate it via 1.8 / the Phase 4.7 LLM screen. (b) **corpus `year` = online-first year, not issue year** (the drift), so 2013 is inflated (256) and mid-years deflated — issue-year counts for RQ1 need a separate issue-year field, not the corpus year. Provenance is healthy: 2,350/2,540 carry OpenAlex+Crossref agreement; only 15 Crossref-only + 77 ERIC-only tails.
- **Coverage-validation result (2026-07-14, `coverage_report.py`, 1.9):** article-level recovery over the full 1,301-article population (2012–2023) = **1,298/1,301 (99.8%) merged**; per source **OpenAlex 99.5% / Crossref 98.6% / ERIC 67.9%** — ERIC's shortfall is entirely the LL&T gap (7% on LL&T vs ~99% CALL/ReCALL), which OA/CR triangulation closes. **The population is 951 `EJ` + 350 `KJ`, and both origins recover ~100% (EJ 949/951, KJ 349/350)** → the manual additions are overwhelmingly independently confirmable. The **3 misses are real, not pipeline bugs**: EJ1051673 & EJ1051718 (LL&T 2015 teacher-ed special issue) exist in OpenAlex but with **no ISSN/journal link** (one only as a PDXScholar repo copy), so ISSN-filtered retrieval can't reach them; **KJ097** (CALICO 2017, "Gaming as an English Language Learning Resource…") is absent from every source → a manual-coding entry to verify (a same-topic 2017 article by the same author sits in a different journal). Confirms **STRONG=90 is the right title threshold** — EJ1051673's best fuzzy hit was 88 to a *different* article, so a lower bar would false-match.
- **Merge/dedup finding (2026-06-29, `retrieval/merge.py`):** dedup on normalized DOI is clean — CALL 2013 merged to **54 unique DOIs, 0 duplicates**, fuzzy fallback not even needed (both sources had DOIs). BUT article *counts* differ by source: Crossref returned **54** CALL-2013 articles vs OpenAlex's **35** — all 35 OpenAlex records matched a Crossref twin, and the 19 Crossref-only records are genuine research articles (not front-matter). → The earlier "OpenAlex article recovery 100%" probe measured OpenAlex against *itself*, not ground truth; **OpenAlex under-indexes article counts even where its references are complete.** Reinforces that multi-source merge (not OpenAlex alone) is required, and that 1.9 must report recovery per source. Merge prefers OpenAlex fields (affiliations/country/concepts) but takes references from the single highest-priority source that has them — **never concatenates OpenAlex W-ids with Crossref ref-DOIs** (different id-spaces).
- **OpenAlex coverage probe (2026-06-24, `sources/openalex.py`):** article + DOI recovery 100% across all four journals; but *reference* completeness varies sharply — CALL ~100% (median 62 refs) incl. 2013, ReCALL ~95%, CALICO 2018 only 18%, **LL&T 2023 0%** (and only 34% with affiliations). → LL&T (and older CALICO) is the coverage risk; **Crossref triangulation (1.2/1.6) is required, not optional**, and the LL&T affiliation gap will also hit Phase 3B.
- **Crossref triangulation diagnostic (2026-06-24, `sources/crossref.py`):**
  - *References:* CALL 100% / ReCALL 85% in Crossref too; **CALICO ~0 ref-DOIs and LL&T deposits NO references (Crossref `references-count`=0 for all, 0 in OpenAlex)** → LL&T is a **true reference gap**, not a source artifact — no API recovers it.
  - *Affiliations:* OpenAlex is the better source (Crossref ≈0% for ReCALL/LL&T) → **Phase 3B affiliation work leans on OpenAlex.**
  - *ISSN gotcha:* CALICO must be queried in Crossref via **e-ISSN `2056-9017`** (print `0742-7778` → 0 hits). OpenAlex matches either.
  - **Implication:** ~23/64 reviews (11 LL&T + 12 CALICO) sit in weak-/no-reference journals → for the co-citation layer, **backfill those reviews' reference lists from PDFs** (small N), don't expect APIs to provide them.
- **Window = census, not an arbitrary 14 years:** 2012 = first SR/MA appearance in the four journals; 2025 = most recent complete year. Frame as "full coverage from inception to present" in methods.
- **CALL full-text access lost (Kasumi):** non-blocking — the pipeline runs on metadata + references (OpenAlex/Crossref), not full text; full text only matters for manual coding verification (cover via ILL / Josh's access).
- Full population so far = `2026-04-15 AllData.xlsx` (in `~/Downloads`; ground-truth cols extracted to repo-relative `data/population_2012-2023.csv`), **1,301 articles, 2012–2023**, 4 journals (System already dropped), **951 ERIC `EJ` + 350 manual `KJ`**. **2024 + 2025 still to be retrieved (task 1.7).**
- Coding schema (12 fields): CALL Subfield, Environment, Target Language, Sample Size, Primary Data, Collection Period, Collection Period (Years), Collection Pool, Research Types, Methodology, Key Findings, Research Foci.
- Scientometric benchmark — Li et al. (2025) DGBLL: 205 articles → 464 nodes, 1,568 links, modularity 0.804, 7 clusters (≥20 members).
- LLM coding runs **locally, free** on Josh's RTX 4070 (12 GB): Qwen2.5-14B-Instruct via Ollama, structured JSON outputs, temp 0 + pinned digest for reproducibility.

## Open decisions
- [x] ~~Confirm **4 journals, 2012–2025** scope~~ — **confirmed by Kasumi** (CALL, ReCALL, CALICO, LL&T, through 2025).
- [x] ~~Final **de-duplicated 64-review list**~~ — **done & sent** (`SR_MA_Gold_2012-2023.xlsx`).
- [ ] **Coding definitions** from Kasumi for the 12 fields (glossary rows are a start). *Offered: draft a starter rubric from data + glossary for her to correct if she's slow.*
- [ ] Co-citation corpus: **reviews-only vs full population** (recommendation: do both — population for the map, reviews as the focal layer).
- [ ] **Coverage emphasis:** treat retrieval completeness as the credibility foundation (Josh's lean) vs elevate it to a central focus of the paper — **pending Kasumi**.
- [ ] **Gender analysis:** confirm it stays an *exploratory* layer (name-based inference, documented error rates, manual check of focal authors) given weak accuracy on romanized East Asian names.

## Done so far
- [x] Repo + dataset review; mapped emails → required functionality.
- [x] LLM hosting decision (local Qwen2.5-14B on RTX 4070).
- [x] Phase 3 feasibility spike — `scientometric_feasibility.py` — **co-citation is feasible**; bottleneck is ID resolution + reference completeness, not corpus size.
- [x] Preliminary co-citation map — `make_citation_network.py` → `data/cocitation_network_preliminary.png`.
- [x] Found gold-set count error (n=64) + glossary contamination.
- [x] **Scope confirmed with Kasumi** (4 journals, 2012–2025).
- [x] **Cleaned + de-duplicated the 64 gold reviews** → `data/gold_reviews.csv` + `data/SR_MA_Gold_2012-2023.xlsx` (with reconciliation sheet; sent to Kasumi).
- [x] **Keyword-recall check** of Kasumi's terms vs the 64 (47/64 title-only, 63/64 title+abstract+subject).

---

## Session log
- **2026-07-14 (session 7):** Built `retrieval/build_corpus.py` (**1.7**) — merges OA+CR+ERIC over the full census 2012–2025 into the canonical corpus every later phase reads → `data/corpus_2012-2025.json` (2,540 Records; gitignored/reproducible) + `corpus_summary_2012-2025.csv`. Reuses 1.9's disk cache, so only 2025 was fetched live. Banked the **corpus-superset finding** (2,124 for 2012–2023 vs 1,301 curated → ISSN retrieval includes ~300 front-matter/reviews; corpus year = online-first, not issue year). Committed. **Stopped at: 1.8 (ToC/screen to curate the superset → research-only) / 1.6 (references).**
- **2026-07-14 (session 6):** Built `retrieval/coverage_report.py` (**1.9**) — the coverage-validation deliverable. Extracted the ground-truth population to repo-relative `data/population_2012-2023.csv` (**1,301 articles = 951 ERIC `EJ` + 350 manual `KJ`**, not a pure-ERIC list as earlier notes implied). Ran multi-source retrieval (OA+CR+ERIC, source-years widened to 2009–2024 for the drift window, cached under `data/cache/coverage/`) and matched every population article with match_gold's scorer+window. **Result: merged recovery 1,298/1,301 = 99.8%** (OpenAlex 99.5% / Crossref 98.6% / ERIC 67.9% alone). **By origin the manual adds validate: EJ 949/951, KJ 349/350.** The 3 misses are all genuine (verified against OpenAlex directly): 2 LL&T-2015 teacher-ed-special-issue articles that exist in OpenAlex but carry **no journal/ISSN link** (one only as a PDXScholar repo copy) so ISSN-filtered retrieval can't reach them, + **KJ097** (CALICO 2017) not in any source → flagged for Kasumi (probable title/journal mis-attribution). STRONG=90 confirmed correct: EJ1051673's best fuzzy hit was 88 to a *different* article — a threshold of 82 would have false-matched it. Deliverable: `data/Coverage_Validation_2012-2023.xlsx` (Summary / By Year / Not Recovered) + `coverage_articles`/`coverage_summary` CSVs. **Stopped at: 1.7 (extend to 2024–2025) / 1.8 (ToC reverse-coverage).**
- **2026-07-07 (session 5):** Built `sources/eric.py` (1.3) — the ERIC refactor into the unified schema (ISSN+year query, start/rows pagination). Added `subject[]` to `schema.py` (ERIC descriptors; PLAN 0.4 always listed it but 0.4's schema had omitted it) and taught `merge.py` to reconcile it. Live-validated: 100% abstract/subject/author on 4 probe journal-years. Found ERIC coverage gaps — **LL&T only 2011–2013, CALICO 2015–2018 gap, CALICO under print ISSN** — banked as gotchas. Hit (and fixed) the drift bug in `merge.py`'s fuzzy fallback: DOI-less ERIC rows (issue-year) were stranding as duplicates of their online-first twins → added `FUZZY_YEAR_WINDOW=3`; CALL-2013 3-way merge went 99→89 records, standalone ERIC 14→4, 0 spurious collisions. Kept old `ericAPIinterface.py` (Searches.py depends on it). **Stopped at: 1.9 (coverage-validation deliverable for Kasumi).**
- **2026-07-07 (session 4):** Built `retrieval/match_gold.py` (1.5) — resolves the 64 gold reviews to the merged OpenAlex+Crossref set. First pass 47/64 (73%) exposed the **online-first vs issue-year drift** (a gold-2022 review indexes 2019 — verified on the Turan flipped-classroom review); fixed with an asymmetric −3/+1 year window. Two more misses were **source titles dropping the ": A Systematic Review" subtitle** → fixed by scoring on max(token_sort, token_set). Final **64/64 (100%), 0 collisions, all ≥95** → `data/gold_matches.csv`, which also **back-fills a DOI onto every gold review** (feeds 1.6). rapidfuzz 3.9.7 confirmed present in system python3. **Stopped at: 1.9 (coverage-validation deliverable for Kasumi).**
- **2026-06-29 (session 3):** Built `retrieval/merge.py` (1.4) — DOI-normalize + dedup across sources, priority-based field reconciliation (openalex > crossref > eric), fuzzy title+year fallback for DOI-less records (rapidfuzz, stdlib `difflib` fallback until venv lands). Smoke-tested on CALL 2013: 54 unique DOIs, 0 dups; banked the OpenAlex article-count under-recovery finding (35 vs 54). Uncommented rapidfuzz in `requirements.txt`. **Stopped at: 1.5 (gold-review DOI matcher).**
- **2026-06-24 (session 2):** Confirmed scope + n=64 with Kasumi; shipped the cleaned/de-duplicated gold set (`data/SR_MA_Gold_2012-2023.xlsx`); built `schema.py` (0.4), `sources/openalex.py` (1.1), `sources/crossref.py` (1.2); ran live coverage probes → **LL&T reference gap** + **CALICO e-ISSN** findings (see Key facts). Committed on branch `phase1/openalex-adapter`. **Stopped at: 1.4 (`retrieval/merge.py`).**
- **2026-06-12 (session 1):** Repo/data review; scope mapping; LLM hosting decision (local Qwen2.5-14B); Phase 3 feasibility spike + preliminary co-citation map; found the n=64 gold-set count error.

---

## Phase 0 — Foundations & data hygiene
- [ ] **0.1** `requirements.txt` + venv with pinned versions (requests, openpyxl, pandas, networkx, python-louvain, matplotlib, scikit-learn, spacy, sentence-transformers/bertopic, rapidfuzz, instructor/outlines). *Done when a fresh `pip install -r requirements.txt` reproduces the env.* — **`requirements.txt` written; venv still to create.**
- [ ] **0.2** Bring canonical inputs into the repo under `data/raw/` (the two xlsx + Li PDF) or document their paths. *Done when scripts read from repo-relative paths.*
- [x] **0.3** Clean `SR_MA_Combined` → `data/gold_reviews.csv` (+ shareable `data/SR_MA_Gold_2012-2023.xlsx`): dropped glossary/count/topics rows, verified 64 unique IDs (0 dups), kept 12 coded fields + id/title/author/source/year, documented reconciliation vs the scratch tab. **Done.**
- [x] **0.4** Define the **unified record schema** in a small `schema.py` / docstring. Core: id, doi, title, year, source, abstract, subject, references[], cited_by_count. **Now also structured `authorships[]`** = {display_name, position, institution(s) {name, ROR}, country_code} — required for the affiliation/country/R-status/gender analyses (Phase 3B). **Done — `schema.py` (stdlib dataclasses), consumed by `sources/openalex.py`. Added `subject[]` (2026-07-07, PLAN-0.4-core, populated by ERIC — drives the keyword-recall screen).**
- [ ] **0.5** Update `Searches.py` ISSN list to the 4 journals (drop System's two ISSNs). *Done when only 4 ISSNs remain.*

## Phase 1 — Multi-source retrieval & coverage  *(critical path — feasibility showed everything downstream depends on this)*
- [x] **1.1** `sources/openalex.py`: query works by ISSN + year → unified records incl. `referenced_works` + `cited_by_count` + authorships (institution/ROR/country). Cursor-paginated, polite pool. **Done — validated on 5 journal-years; coverage probe banked above.**
- [x] **1.2** `sources/crossref.py`: query by ISSN + year → unified records incl. `references` (DOI-bearing) + affiliations/ROR where deposited. Cursor-paginated, polite pool. **Done — validated; triangulation diagnostic banked above; CALICO uses e-ISSN 2056-9017.**
- [x] **1.3** Refactor `ericAPIinterface.py` → `sources/eric.py` emitting the unified schema. **Done — queries by ISSN+year, maps to `schema.Record`; uniquely populates `subject[]` (ERIC descriptors, added to schema) + abstracts; no DOI/refs/citations/affiliations (joins via merge's fuzzy fallback).** Validated: 100% abstract/subject/author on 4 probe journal-years; 3-way merge folds ERIC in (16/20 CALL-2013 ERIC rows merged after the drift fix, 4 genuine ERIC-only). Old `ericAPIinterface.py` kept — still used by `Searches.py` for the legacy keyword harvest.
- [x] **1.4** `retrieval/merge.py`: normalize DOIs, dedupe across sources on DOI, fuzzy title+year fallback for DOI-less records. **Done — CALL 2013 merged to 54 unique DOIs, 0 duplicates; priority-based field reconciliation; rapidfuzz with stdlib fallback. Surfaced OpenAlex article-count under-recovery (see Key facts). Updated for 1.3: fuzzy fallback now allows ±3-yr drift (`FUZZY_YEAR_WINDOW`) so DOI-less ERIC records merge with their online-first-dated twins instead of duplicating; reconciles the new `subject[]`.**
- [x] **1.5** **DOI-based matcher** for the 64 gold reviews (`retrieval/match_gold.py`, replaces the spike's crude title match). **Done — 64/64 (100%) resolve → `data/gold_matches.csv`** (source id + back-filled DOI + provenance per row). DOI-first then fuzzy title over an asymmetric drift window (−3/+1 yr), scored on max(token_sort, token_set) to absorb dropped subtitles; 0 collisions, all matches ≥95.
- [ ] **1.6** `retrieval/references.py`: fill reference lists per article from OpenAlex + Crossref (+ OpenCitations if needed); report coverage. **Note:** LL&T deposits no references and CALICO ~none → for the co-citation layer, **backfill the ~23 LL&T/CALICO review reference lists from PDFs** (small N). *Done when reference coverage for the 64 reviews is materially > the spike's 16/64.*
- [x] **1.7** Extend retrieval to **2024 (complete) + 2025** across all sources. **Done — `retrieval/build_corpus.py` merges all 3 sources over 2012–2025 → `data/corpus_2012-2025.json` (full Records; gitignored, reproducible) + `data/corpus_summary_2012-2025.csv`. 2,540 articles, 2012–2025; 2,453/2,540 with DOI, 1,556 with references, 1,746 with affiliations.** NB the raw ISSN pull is a *superset* of the curated 1,301 population (2012–2023 slice = 2,124) — see the corpus-superset finding.
- [ ] **1.8** `retrieval/validate_toc.py`: compare merged set to journal tables of contents → coverage %. *Done when we can state the coverage number (the "~100%?" answer) → addresses RQ1 counts.*
- [x] **1.9** **Coverage-validation test (Kasumi deliverable):** run multi-source retrieval over **2012–2023** and compare against (a) the known ~1,301-article population and (b) the 64 gold reviews; report article-level recovery % and **list any manual `KJ` additions not independently recovered** (validates her manual additions). **Done — `retrieval/coverage_report.py` → merged recovery 1,298/1,301 (99.8%); per-source OA 99.5% / CR 98.6% / ERIC 67.9%; by origin EJ 949/951, KJ 349/350. 3 genuine misses (2 unlinked LL&T-2015 records + KJ097 to verify). Deliverable `data/Coverage_Validation_2012-2023.xlsx`.**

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

## Phase 3B — Author, affiliation & collaboration analysis  *(NEW — per Kasumi's RQs; scope addition)*
- [ ] **3B.1** Author/affiliation enrichment: attach `institution(s)`, ROR, and `country_code` to every authorship from the Phase 1 OpenAlex data. *Done when reviews (and population) carry per-author affiliation + country.*
- [ ] **3B.2** **R-status:** crosswalk US institutions → Carnegie classification (R1/R2/etc.) via ROR/name join to the Carnegie/IPEDS list. *Done when US-affiliated authors get a Carnegie tier; non-US flagged as out-of-scope (Carnegie is US-only).*
- [ ] **3B.3** **Author gender (exploratory):** name-based inference (genderize.io / Namsor) with **reported error rates** + manual verification of focal authors; document the romanized-East-Asian-name limitation. *Done when we have a gendered author table + an accuracy/coverage note.*
- [ ] **3B.4** **Collaboration network:** co-authorship graph (nodes = authors / institutions / countries) → centrality + components. *Done when a co-authorship network renders.*
- [ ] **3B.5** **Citation-pattern analysis by attribute:** citations vs country / affiliation / R-status / gender (cross-tabs + simple models). *Done when we can answer Kasumi's hypotheses with caveats.*

## Phase 4 — Automated coding & validation (local LLM)
- [ ] **4.1** Stand up Ollama + Qwen2.5-14B-Instruct, OpenAI-compatible endpoint; pin model digest. *Done when a test prompt returns valid JSON locally.*
- [ ] **4.2** Pydantic schema mirroring the 12 coding fields + rubric prompt (use Kasumi's definitions; if slow, draft a starter rubric from the data + her glossary rows for her to correct). *Done when schema validates against a few gold rows.*
- [ ] **4.3** Few-shot exemplars drawn from the 64 gold rows. *Done when exemplars are curated and versioned.*
- [ ] **4.4** `coding/classify.py`: categorical classification (Subfield, Research Type, Methodology, Environment) → structured JSON. *Done when it codes all 64 reviews.*
- [ ] **4.5** `coding/extract.py`: NER/regex for Target Language, Collection Period/Span, Sample Size, Collection Pool. *Done when it extracts these for the 64.*
- [ ] **4.6** `coding/reliability.py`: Cohen's κ (automated vs manual), per field. *Done when we have a κ table — validates Kasumi's analysis.*
- [ ] **4.7** Binary SR/MA **screen over the full population** → candidate reviews; validate recall against the 64. **Search full-text fields + LLM judgment, not title keywords** (title-only keywords recover just 47/64; one review has no review-type term at all). *Done when the screen recovers the known 64 + surfaces new candidates.*
- [ ] **4.8** Key Findings: summarization draft + human-in-the-loop checklist (not auto-validated). *Done when drafts exist for review.*

## Phase 5 — Synthesis & write-up support
- [ ] **5.1** Map outputs to Kasumi's RQs (counts; clusters/gaps; 2022-type spikes; methods used; how reviews inform one another) **+ new author/equity RQs from Phase 3B (country, R-status, gender citation patterns).** *Confirm the final RQ list with Kasumi.*
- [ ] **5.2** Final figures + tables (co-citation map, timeline, burst table, κ table, counts).
- [ ] **5.3** Draft methods + limitations text (algorithm citations: Blondel 2008 Louvain, Kleinberg 2003 burst, LLR labeling). **Limitations to cover:** reference-completeness coverage %, Carnegie R-status = US-only, name-based gender error rates (esp. East Asian names), and the census-window justification (2012 inception → 2025).

---

## Milestones (2–7 hrs/week pacing)
- **M1 — late summer / early fall 2026:** Phases 0–1 → expanded, validated dataset through 2025 + review counts (RQ1) + **the 2012–2023 coverage-validation deliverable for Kasumi (1.9).**
- **M2 — Oct 2026:** Phase 2 + Phase 3 feasibility re-run.
- **M3 — Nov–Dec 2026:** Phase 3 full (clusters, timeline, bursts).
- **M4 — Dec 2026 – Jan 2027:** Phase 4 (coding + reliability; can overlap M3) **+ Phase 3B (author/affiliation/gender/collaboration).**
- **M5 — early 2027:** Phase 5 (synthesis, figures, methods text) → manuscript-ready.
- ⚠️ **Bandwidth flag:** Phase 3B is a *new* analysis stream (Kasumi's affiliation/R-status/gender asks). At 2–7 hrs/wk it likely pushes M4–M5 ~3–4 weeks later, or we descope gender to a quick exploratory pass. Decide with Kasumi.

## Proposed module layout (target)
```
sources/      eric.py  openalex.py  crossref.py
retrieval/    merge.py  references.py  validate_toc.py  coverage_report.py
scientometrics/ cocitation.py  clustering.py  labeling.py  timeline.py  burst.py
bibliometrics/  affiliations.py  carnegie.py  gender.py  collaboration.py
coding/       classify.py  extract.py  reliability.py
data/         raw/  gold_reviews.csv  (caches, figures)
```
Existing foundation to reuse/refactor: `ericAPIinterface.py`, `Searches.py`, `CombineData.py`,
the BERTopic notebooks (lexical trend complement), `scientometric_feasibility.py`, `make_citation_network.py`.
