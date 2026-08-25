"""The 12 coding fields + their type (Phase 4 shared definition).

Kasumi's coded sheet (`data/gold_reviews.csv`) carries 12 analytic fields. For
reliability scoring they split into two kinds:

  * **categorical** — a bounded label set; Cohen's kappa is meaningful.
  * **free-text / open** — narrative or open-ended (Key Findings, Research Foci,
    Sample Size as written); kappa on raw strings is meaningless, so these are
    reported as exact/normalized-match rates or left to human review, not kappa.

This is the single place that classification (4.4), extraction (4.5) and
reliability (4.6) agree on field names/types, so they never drift apart. The
final label vocabularies come from Kasumi's rubric (open decision); until then
`CATEGORICAL` lists the fields that will be kappa-scored.
"""
from __future__ import annotations

# Column names exactly as they appear in data/gold_reviews.csv.
ALL_FIELDS = [
    "CALL Subfield", "Environment", "Target Language", "Sample Size",
    "Primary Data", "Collection Period", "Collection Period (Years)",
    "Collection Pool", "Research Types", "Methodology", "Key Findings",
    "Research Foci",
]

# Bounded-label fields -> Cohen's kappa applies.
CATEGORICAL = [
    "CALL Subfield", "Environment", "Primary Data", "Research Types",
    "Methodology", "Collection Pool",
]

# Open/narrative fields -> report match rate or leave to human review, not kappa.
FREE_TEXT = [
    "Target Language", "Sample Size", "Collection Period",
    "Collection Period (Years)", "Key Findings", "Research Foci",
]

ID_FIELD = "ID"
