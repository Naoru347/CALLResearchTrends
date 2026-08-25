"""Unified record schema (PLAN task 0.4).

One normalized shape for an article regardless of source (OpenAlex, Crossref,
ERIC). Plain stdlib dataclasses — no third-party dep — so every phase can import
it freely. The `authorships[]` structure (institution + ROR + country_code) is
what Phase 3B (affiliation / R-status / collaboration) reads; `references` and
`cited_by_count` feed Phases 2–3 (co-citation).

Swap to pydantic later only where validation earns its keep (Phase 4 LLM I/O).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Optional


@dataclass
class Institution:
    name: Optional[str] = None
    ror: Optional[str] = None            # ROR id, e.g. https://ror.org/05dxps055
    country_code: Optional[str] = None   # ISO-3166 alpha-2, e.g. "US"


@dataclass
class Authorship:
    display_name: Optional[str] = None
    position: Optional[str] = None       # "first" | "middle" | "last"
    institutions: List[Institution] = field(default_factory=list)


@dataclass
class Concept:
    name: Optional[str] = None
    score: Optional[float] = None


@dataclass
class Record:
    id: Optional[str] = None             # canonical short id, e.g. "W2includes"
    doi: Optional[str] = None            # bare, lowercased (no https://doi.org/)
    title: Optional[str] = None
    abstract: Optional[str] = None
    year: Optional[int] = None
    journal: Optional[str] = None
    issn: Optional[str] = None           # linking ISSN (issn_l) where available
    type: Optional[str] = None           # OpenAlex/Crossref work type: "article",
    #    "review", "paratext" (front/back matter), "editorial", "erratum", …
    #    — drives the research-vs-front-matter curation in validate_toc (1.8).
    authorships: List[Authorship] = field(default_factory=list)
    references: List[str] = field(default_factory=list)  # cited work ids
    cited_by_count: Optional[int] = None
    concepts: List[Concept] = field(default_factory=list)
    subject: List[str] = field(default_factory=list)  # controlled descriptors (ERIC)
    source: str = "openalex"             # which adapter produced this record
    raw_id: Optional[str] = None         # full source url/id, for traceability

    # --- small conveniences used by coverage/feasibility reporting ---
    @property
    def n_authors(self) -> int:
        return len(self.authorships)

    @property
    def n_references(self) -> int:
        return len(self.references)

    @property
    def has_affiliation(self) -> bool:
        return any(a.institutions for a in self.authorships)

    @property
    def countries(self) -> List[str]:
        return [i.country_code for a in self.authorships
                for i in a.institutions if i.country_code]

    def to_dict(self) -> dict:
        return asdict(self)
