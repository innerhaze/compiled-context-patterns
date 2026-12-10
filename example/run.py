"""Run the whole thing. No API key, no network.

    python run.py

What to look at, in order:

1. The compiled briefs in `_briefs/`. That is the artifact. Open one.
2. Mode A, where the deterministic verifier blocks a verdict that looked fine.
3. Mode B, where the model only ever picks from a scored shortlist.
4. Mode C, where a field is blocked because the blind critic could not confirm it.
"""

from __future__ import annotations

import json
from pathlib import Path

import compile_brief as cb
import controls as C

HERE = Path(__file__).parent


def rule(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def context_for(entity_key: str, market: str, bundle: dict) -> dict:
    return {
        "names": bundle["names"].get(entity_key, {}),
        "domains": bundle["domains"].get(entity_key, {}).get("domains", []),
        "never": bundle["domains"].get("never_evidence", []),
        "locators": bundle["locators"].get(entity_key, []),
        "rules": bundle["markets"].get(market, {}),
    }


def main() -> None:
    bundle = cb._load()
    candidates = json.loads((HERE / "data" / "candidates.json").read_text(encoding="utf-8"))

    # ---------------------------------------------------------------- briefs
    rule("The brief is compiled, not written")
    out_dir = HERE / "_briefs"
    briefs = cb.compile_all(out_dir)
    for (key, market), text in sorted(briefs.items()):
        print(f"  {key}__{market}.md   {len(text):>6,} chars")
    print(
        f"\n  Written to {out_dir.name}/. Nobody typed these. Change a registry line"
        "\n  and recompile, and every brief that depends on it changes with it."
    )

    # ---------------------------------------------------------------- mode A
    rule("Mode A  ·  reviewer, then a verifier that is not a model")
    # The reviewer is sloppy on r-1004: it treats a host that merely contains a
    # verified domain as a match. That is the substring bug the rules exist for.
    reviewer = C.StubReviewer(sloppy_on={"r-1004"})
    batch, blocked = [], []

    for cand in candidates:
        ctx = context_for(cand["entity"], cand["market"], bundle)
        review = reviewer.review(cand, ctx)
        problems = C.verify(review, cand, ctx)
        batch.append((review, cand, ctx))
        status = "PASS " if not problems else "BLOCK"
        print(f"\n  [{status}] {cand['record_id']}  verdict={review.verdict}")
        print(f"          {cand['note']}")
        if problems:
            blocked.append(cand["record_id"])
            for p in problems:
                print(f"          -> {p}")

    print(
        f"\n  {len(blocked)} of {len(batch)} blocked before anything was written: "
        f"{', '.join(blocked) or 'none'}."
    )
    print("  The verifier did not judge whether the verdict was reasonable.")
    print("  It recomputed the signals from the fields and compared.")

    clean = [b for b in batch if b[0].record_id not in blocked]
    concordance, passed = C.sampling_audit(clean, C.StubReviewer())
    print(f"\n  Sampling audit on the rest: concordance {concordance:.0%} -> "
          f"{'batch stands' if passed else 'BATCH FALLS, goes to manual review'}")

    # ---------------------------------------------------------------- mode B
    rule("Mode B  ·  the code scores first, the model picks from the shortlist")
    target = {"name": "Verde", "category": "grocery", "market": "BR", "origin": "BR"}
    scored = C.score_identity_candidates(target, bundle["entities"])
    for s in scored:
        print(f"  {s.score:>6.3f}  {s.key}")
        for r in s.reasons:
            print(f"          {r}")
    verdict, chosen, why = C.select_identity(scored)
    print(f"\n  verdict={verdict}  chosen={chosen or '-'}")
    print(f"  {why}")
    print(f"\n  The verdict set is closed: {', '.join(C.VERDICTS)}.")
    print("  'ambiguous' is a first-class outcome, not a failure to answer.")

    # ---------------------------------------------------------------- mode C
    rule("Mode C  ·  two researchers, the second blind, agreement field by field")
    primary = C.ResearchResult(
        fields={
            "primary_category": "bakery",
            "website": "harbourbakehouse.example",
            "markets": ["US", "GR"],
            "format_variants": ["full_store", "cafe"],
        },
        sources={"website": ["official_brand_domain"], "markets": ["official_brand_domain"]},
    )
    # The critic researched on its own. It agrees on two fields, disagrees on one,
    # and never found the third.
    critic = C.ResearchResult(
        fields={
            "primary_category": "bakery",
            "website": "harbourbakehouse.example",
            # markets: not found at all
        },
        sources={"primary_category": ["official_brand_domain"]},
    )
    decisions = C.merge_research(primary, critic)
    for fieldname, d in decisions.items():
        print(f"  [{d['status']:<8}] {fieldname}")
        print(f"              {d['why']}")
    approved = sum(1 for d in decisions.values() if d["status"] == "APPROVED")
    print(f"\n  {approved} of {len(decisions)} fields written. The rest stay as they were.")
    print("  A second model counts here because it went and looked for itself.")


if __name__ == "__main__":
    main()
