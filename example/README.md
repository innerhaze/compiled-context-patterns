# Runnable example

Offline. No API key, no network.

```bash
pip install -r ../requirements.txt
python run.py
```

## What is here

| File | What it is |
|---|---|
| `compile_brief.py` | builds the brief from the entity record and the registries |
| `controls.py` | the three modes, the deterministic verifier, the sampling audit, the blind critic |
| `run.py` | runs all of it and prints what happened |
| `registries/` | canonical names, verified domains with match rules, locator shapes, market rules |
| `data/` | synthetic entities and the candidates to judge |
| `_briefs/` | generated on the first run, not committed |

## What to look at

**Open a compiled brief first.** `_briefs/north_coast_coffee__JP.md` is the shortest useful one. Nobody typed it. Every line traces back to a registry entry or a database field, and the evidence hierarchy sits in the middle of it as prose.

**Then watch `r-1004` get blocked.** The stub reviewer is sloppy on that one record in the way a real reviewer is sloppy: it treats a host that merely contains a verified domain as a match, which is exactly what the `exact_host` rule exists to prevent. The verifier re-derives the signal from the fields and refuses the verdict. It never asks whether the answer looked reasonable.

**Then change something.** Add a canonical name to `registries/canonical_names.yaml` and re-run: the brief changes, and so does the verdict that depended on it. That is the whole argument for compiling rather than writing.

## The candidates

Each one is a failure shape that cost something once:

| Record | Shape |
|---|---|
| `r-1001` | name looks like an unrelated business, domain is verified — the hierarchy decides |
| `r-1002` | exact name match, but the only website is an aggregator echoing the official URL |
| `r-1003` | third-party ordering host, accepted only because the rule is `exact_host` and it matches |
| `r-1004` | a CDN proxy that prefixes the verified host — the substring trap |
| `r-1005` | reversed word order is canonical here; locator is medium confidence |
| `r-1006` | a real location that rejects because the registry is missing a format-variant name |
| `r-1007` | plausible name, link-in-bio host that is never evidence |
