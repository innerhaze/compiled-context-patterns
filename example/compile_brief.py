"""Compile the brief a reviewer reads, from the database and the registries.

The point of this file is that nobody writes a prompt. For a given entity and
market, the brief is assembled from what is already known: the entity record,
the canonical names, the verified domains with their match rules, the locator
shapes, and the rules of that market. The evidence hierarchy is written into the
brief as text, so the ranking of conflicting signals is a decision taken here
rather than one the model improvises.

The output is a build artifact. It goes in a directory, it is diffable against
the brief from last week, and after a run you can open the exact brief a given
verdict came from.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

HERE = Path(__file__).parent
REGISTRIES = HERE / "registries"
DATA = HERE / "data"


def _load() -> dict:
    return {
        "entities": json.loads((DATA / "entities.json").read_text(encoding="utf-8")),
        "names": yaml.safe_load((REGISTRIES / "canonical_names.yaml").read_text(encoding="utf-8")),
        "domains": yaml.safe_load((REGISTRIES / "verified_domains.yaml").read_text(encoding="utf-8")),
        "locators": yaml.safe_load((REGISTRIES / "locator_patterns.yaml").read_text(encoding="utf-8")),
        "markets": yaml.safe_load((REGISTRIES / "market_rules.yaml").read_text(encoding="utf-8")),
    }


# The hierarchy is the reason this file exists. It is prose on purpose: the
# reviewer reads it, and so does the next person who wonders why a record with a
# wrong-looking name was accepted.
EVIDENCE_HIERARCHY = """\
## Evidence hierarchy

Rank the signals in this order. A higher rank settles the question; do not let a
lower one overturn it.

1. **Verified domain.** The record's website matches a domain in this brief under
   that domain's stated match rule. This overrides name-based suspicion. A record
   whose name looks like an unrelated business is still this entity when the
   website is on a verified domain.
2. **Store-locator shape.** The website matches one of the locator patterns.
   Strong, not conclusive: a pattern can be imitated, and one of them is marked
   medium because the locator also lists locations that never opened.
3. **Canonical name.** The observed name matches one of the canonical forms for
   this entity, in any of the scripts listed.
4. **Address plausibility under the market rules**, below.

Hosts listed as never evidence contribute nothing at any rank, even when they
contain a verified domain as a substring or a query parameter.

When two signals of the same rank disagree, return `uncertain` and say which two.
Do not average them."""


REVIEW_CONSTRAINTS = """\
## How to review

- One candidate at a time. Do not pattern-match across the batch. If two records
  in this batch look alike, that is not evidence about either of them.
- Every signal you report must be derivable from the fields shown for that
  candidate. If a signal cannot be determined from what is here, mark it false
  and say why in the reasoning.
- The reasoning must mention every signal you used, one clause per signal.
- Never invent a signal outside the schema. Never return a value outside its range.
- Return the structured object only. No prose, no markdown, no commentary."""


RESPONSE_SCHEMA = """\
## Response schema

```json
{
  "record_id": "<string, copied from the candidate>",
  "verdict": "accept | reject | uncertain",
  "signals": {
    "verified_domain_match": true | false,
    "locator_pattern_match": true | false,
    "canonical_name_match": true | false,
    "address_valid_for_market": true | false,
    "name_similarity": 0.0
  },
  "reasoning": "<one clause per signal used>"
}
```"""


def compile_brief(entity_key: str, market: str, bundle: dict | None = None) -> str:
    """Return the full brief for one entity in one market."""
    b = bundle or _load()
    entity = b["entities"][entity_key]
    names = b["names"].get(entity_key, {})
    domains = b["domains"].get(entity_key, {}).get("domains", [])
    never = b["domains"].get("never_evidence", [])
    locators = b["locators"].get(entity_key, [])
    rules = b["markets"].get(market, {})

    out: list[str] = []
    out.append(f"# Review brief: {entity['display_name']} in {market}")
    out.append("")
    out.append(
        "Compiled from the entity record and the registries. Do not edit by hand: "
        "edit the registry that produced the line and recompile."
    )
    out.append("")

    out.append("## Entity")
    out.append("")
    out.append(f"- Category: `{entity['primary_category']}`")
    out.append(f"- Home market: {entity['home_market']}")
    out.append(f"- Markets: {', '.join(entity['markets'])}")
    out.append(f"- Records on file in {market}: {entity['record_counts'].get(market, 0)}")
    corp = entity["corporate"]
    out.append(f"- Parent: {corp['parent'] or 'none'}")
    out.append(f"- Sibling banners: {', '.join(corp['sibling_banners']) or 'none'}")
    out.append(f"- Format variants: {', '.join(corp['format_variants'])}")
    out.append("")

    out.append("## Canonical names")
    out.append("")
    out.append("These are the forms the entity publishes about itself. A form that is")
    out.append("not listed is not evidence, however plausible a transliteration looks.")
    out.append("")
    for script, forms in names.items():
        out.append(f"- **{script}**: " + ", ".join(f"`{f}`" for f in forms))
    out.append("")

    out.append("## Verified domains")
    out.append("")
    out.append("Each domain carries the comparison to perform. Apply the stated rule,")
    out.append("not a substring test.")
    out.append("")
    for d in domains:
        rule = {
            "registrable_domain": "host equals this, or is a subdomain of it",
            "exact_host": "host equals this exactly, subdomains do not count",
        }.get(d["match"], d["match"])
        out.append(f"- `{d['value']}` — {rule}")
    out.append("")
    out.append("**Never evidence**, at any rank:")
    out.append("")
    for n in never:
        out.append(f"- `{n['value']}` — {n['reason']}")
    out.append("")

    out.append("## Store-locator shapes")
    out.append("")
    if locators:
        for loc in locators:
            out.append(f"- `{loc['pattern']}` (confidence: {loc['confidence']})")
    else:
        out.append("- none on file for this entity")
    out.append("")

    out.append(f"## Market rules: {market}")
    out.append("")
    if rules:
        out.append(f"- Address precision expected: `{rules['address_precision']}`")
        out.append(f"- Unit number required: `{rules['unit_number_required']}`")
        out.append(
            "- Name languages expected: "
            + ", ".join(f"`{x}`" for x in rules["name_language_expected"])
        )
        if rules.get("notes"):
            out.append(f"- Note: {rules['notes']}")
    else:
        out.append(f"- No rules on file for {market}. Treat address checks as undeterminable.")
    out.append("")

    out.append(EVIDENCE_HIERARCHY)
    out.append("")
    out.append(REVIEW_CONSTRAINTS)
    out.append("")
    out.append(RESPONSE_SCHEMA)
    out.append("")
    return "\n".join(out)


def compile_all(out_dir: Path | None = None) -> dict[tuple[str, str], str]:
    """Compile one brief per entity and market. Returns {(entity, market): text}."""
    b = _load()
    briefs: dict[tuple[str, str], str] = {}
    for key, entity in b["entities"].items():
        for market in entity["markets"]:
            briefs[(key, market)] = compile_brief(key, market, b)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        for (key, market), text in briefs.items():
            (out_dir / f"{key}__{market}.md").write_text(text, encoding="utf-8")
    return briefs


if __name__ == "__main__":
    out = HERE / "_briefs"
    briefs = compile_all(out)
    print(f"Compiled {len(briefs)} briefs into {out.relative_to(HERE.parent)}/\n")
    for (key, market), text in sorted(briefs.items()):
        print(f"  {key}__{market}.md  {len(text):>6,} chars")
    print(
        "\nOpen one. The brief is the artifact: it is what the reviewer sees, and it is"
        "\nwhat you re-read when you want to know why a verdict came out the way it did."
    )
