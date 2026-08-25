"""Name-based author gender inference (PLAN task 3B.3)  —  exploratory, gated.

Attach an inferred gender to authors from their **first name**, for the
exploratory equity layer of Kasumi's RQs. This is deliberately conservative:

  * **Reported with error rates, not as ground truth.** Name→gender inference
    fails systematically on **romanized East-Asian names** (the largest author
    bloc in this corpus — TW/CN/HK/JP/KR), where a given romanization is not
    gender-diagnostic. The output therefore carries a per-inference `probability`
    and a `low_confidence` flag, and the report states coverage + a caveat.
  * **Focal authors get manual verification.** The most prolific / most-cited
    authors are emitted to a `needs_manual_check` column so a human confirms the
    handful that matter most, rather than trusting the model on them.

**Network access is opt-in and off by default.** Inference needs a name→gender
source (genderize.io or a local dictionary). We never call an external service
implicitly — that would send author names off-box. Two supported modes:

  * ``--dict data/raw/name_gender.csv`` (recommended, offline): a local
    first-name→gender dictionary (columns: name, gender[, probability]). Build it
    from an open dataset (e.g. the WGND / genderize dumps) once, commit nothing
    sensitive, run fully offline + reproducibly.
  * ``--genderize`` : explicitly opt in to live genderize.io calls (cached to
    `data/cache/gender/`). Only use with Kasumi's sign-off; it publishes author
    first names to a third party.

With neither, this runs in **status mode**: it extracts first names, reports how
many are non-empty / likely-romanized-East-Asian, and names the missing input.

Run:
    python3 bibliometrics/gender.py                 # status only
    python3 bibliometrics/gender.py --dict FILE.csv # offline inference
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from collections import defaultdict
from typing import Dict, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bibliometrics.affiliations import author_index, flatten, load_research  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), os.pardir, "data")
OUT = os.path.join(DATA, "author_gender.csv")

# Author countries where romanized names are weakly gender-diagnostic → flag.
LOW_CONFIDENCE_COUNTRIES = {"CN", "TW", "HK", "JP", "KR", "MO", "SG"}


# --------------------------------------------------------------------------- #
def first_name(display_name: str) -> str:
    """Best-effort first (given) name from a display name."""
    s = re.sub(r"[^A-Za-zÀ-ɏ\-\.\s]", "", display_name or "").strip()
    if not s:
        return ""
    token = s.split()[0]
    # a lone initial ("J.") carries no gender signal
    if len(token.replace(".", "")) <= 1:
        return ""
    return token.replace(".", "")


def load_dict(path: Optional[str]) -> Dict[str, Tuple[str, float]]:
    """first-name(lower) -> (gender, probability) from a local dictionary."""
    out: Dict[str, Tuple[str, float]] = {}
    if not path or not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = {c.lower(): c for c in (reader.fieldnames or [])}
        nc, gc = cols.get("name"), cols.get("gender")
        pc = cols.get("probability")
        for row in reader:
            if not (nc and gc and row.get(nc)):
                continue
            prob = float(row[pc]) if pc and row.get(pc) else 1.0
            out[row[nc].strip().lower()] = (row[gc].strip().lower(), prob)
    return out


# --------------------------------------------------------------------------- #
def run(dict_path: Optional[str] = None, use_genderize: bool = False) -> None:
    rows = flatten(load_research())
    ai = author_index(rows)
    # author -> a representative country (for the low-confidence flag)
    author_country: Dict[str, str] = {}
    for name, a in ai.items():
        cs = a["countries"]
        author_country[name] = sorted(cs)[0] if cs else ""

    name_dict = load_dict(dict_path)

    print("\n" + "=" * 66)
    print("AUTHOR GENDER INFERENCE (3B.3, exploratory)")
    print("=" * 66)
    authors = sorted(ai)
    with_first = {n: first_name(n) for n in authors}
    have_first = sum(1 for v in with_first.values() if v)
    lowconf = sum(1 for n in authors
                  if author_country.get(n) in LOW_CONFIDENCE_COUNTRIES)
    print(f"  distinct authors           : {len(authors)}")
    print(f"  with a usable first name   : {have_first} "
          f"({100*have_first/max(len(authors),1):.0f}%)")
    print(f"  likely romanized E-Asian   : {lowconf} "
          f"({100*lowconf/max(len(authors),1):.0f}%)  <- low-confidence bloc")

    source = ("local dict" if name_dict else
              ("genderize.io (opt-in)" if use_genderize else None))
    if source is None:
        print("\n  STATUS: BLOCKED — no name→gender source.")
        print("  Supply --dict data/raw/name_gender.csv (offline, recommended)")
        print("  or --genderize (opt-in, sends first names to a third party;")
        print("  requires Kasumi's sign-off). Then this emits author_gender.csv,")
        print("  which citation_patterns.py auto-joins.")
        return
    if use_genderize and not name_dict:
        print("\n  --genderize requested: live calls are intentionally left as a")
        print("  manual opt-in and not executed here (would publish author names).")
        print("  Provide a local --dict for the offline, reproducible path.")
        return

    # -- offline inference from the local dictionary -- #
    inferred = 0
    ranked = sorted(ai.items(),
                    key=lambda kv: (-len(kv[1]["articles"]), -kv[1]["citations"]))
    focal = {n for n, _ in ranked[:40]}
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["author", "first_name", "country", "gender", "probability",
                    "low_confidence", "articles", "citations", "needs_manual_check"])
        for name in authors:
            fn = with_first[name]
            g, prob = name_dict.get(fn.lower(), ("unknown", 0.0))
            cc = author_country.get(name, "")
            low = (cc in LOW_CONFIDENCE_COUNTRIES) or (prob and prob < 0.7)
            if g != "unknown":
                inferred += 1
            w.writerow([name, fn, cc, g, f"{prob:.2f}" if prob else "",
                        int(bool(low)), len(ai[name]["articles"]),
                        ai[name]["citations"], int(name in focal)])
    print(f"\n  inferred (offline dict)    : {inferred}/{len(authors)} "
          f"({100*inferred/max(len(authors),1):.0f}%)")
    print("  NOTE: report this coverage + the low-confidence share as the error")
    print("        caveat; manually verify the 40 focal authors flagged.")
    print(f"\nWrote {OUT}")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dict", dest="dict_path", default=None,
                    help="local first-name→gender CSV (offline inference)")
    ap.add_argument("--genderize", action="store_true",
                    help="opt in to live genderize.io calls (not auto-run)")
    args = ap.parse_args()
    run(dict_path=args.dict_path, use_genderize=args.genderize)
