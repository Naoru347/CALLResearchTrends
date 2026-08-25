"""Author, affiliation & collaboration analysis (Phase 3B) — Kasumi's equity RQs.

    affiliations      -> per-authorship table (institution / ROR / country)  [3B.1]
    carnegie          -> US Carnegie R-status crosswalk (needs the IPEDS list) [3B.2]
    gender            -> name-based author gender (needs a genderize API)      [3B.3]
    collaboration     -> co-authorship networks (author/institution/country)   [3B.4]
    citation_patterns -> citations vs country / R-status / gender              [3B.5]

All read the OpenAlex-sourced `authorships[]` already in the curated research
corpus; 3B.2 and 3B.3 additionally need an external input (documented in-module).
"""
