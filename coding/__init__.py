"""Automated coding & validation (Phase 4).

    fields       -> the 12 coding fields + which are categorical vs free-text
    reliability  -> Cohen's kappa, automated vs manual, per field        [4.6]
    screen       -> non-LLM high-recall SR/MA prefilter over the corpus  [4.7 prefilter]

The categorical classification / NER extraction / summarization steps (4.4/4.5/
4.8) run against a LOCAL LLM (Ollama + Qwen2.5-14B on Josh's RTX 4070) and are
not part of this offline module set; `reliability` and `screen` need neither the
GPU nor Kasumi's final rubric, so they are built and runnable now.
"""
