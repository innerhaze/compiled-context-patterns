# Compiled context patterns

Design notes on what happens *before* a language model answers: how the brief it reads gets built, how the ranking of conflicting evidence gets decided, and how to pick a control that fits the job it is doing. Written up from field experience on a data-quality pipeline where an agent ran the process end to end and the model's own judgment came to 480 lines out of 43,731.

[`llm-verification-patterns`](https://github.com/innerhaze/llm-verification-patterns) covers the other half: what you do with a verdict once you have one. These notes are the half before the call. Read together they are one write path.

![Design of the compiled-context approach](diagram.svg)

## The problem

A prompt is usually treated as a string someone writes. That holds until the thing being judged has names in four writing systems, two verified domains with different matching rules, a store-locator URL shape, and a market whose addresses do not carry unit numbers. Written by hand, that brief is different every run, and nobody can say afterwards what a given verdict was actually shown.

The failure that costs real money is narrower than that, though. It is what happens when two signals disagree. A record's name looks like an unrelated local business, and its website is on the entity's verified domain. Which one wins?

If the brief does not say, three things happen in sequence. The model picks, differently on different runs. The operator cannot tell whether a rejection was a judgment call or a slip. And the person who writes the next version of the prompt makes the opposite choice without knowing they changed anything.

That ordering is a policy decision. It should be made once, by a person, and written where the model and the next engineer both read it.

## The brief is compiled, not written

For each entity and market, the pipeline assembles the brief from sources that already exist:

| Part | Comes from | Why it is there |
|---|---|---|
| Entity dossier | the database | category, markets, record counts, parent and sibling banners |
| Canonical names | a registry, one list per writing system | only forms the entity publishes about itself; an unused transliteration widens the match without adding evidence |
| Verified domains | a registry, each with its match rule | the rule matters as much as the domain |
| Store-locator shapes | a registry, with a confidence | strong heuristic, never conclusive |
| Market rules | a registry, per country | the same evidence means different things in different places |

Nobody types these. Change a registry line and every brief that depends on it changes on the next compile. In the production system this came from, the largest brief ran to about 400 KB, mostly canonical names across scripts and domain rules.

Three properties follow from treating the brief as a build artifact rather than a string:

**It is versionable.** The brief from last week diffs against this week's, so a change in behaviour has a visible cause.

**It is inspectable after the fact.** When a verdict is questioned months later, you open the exact brief it came from instead of reconstructing what the prompt probably said.

**It is testable.** The compiler is a function. It has unit tests, and a malformed registry fails at compile time rather than halfway through a batch.

The registries themselves are covered in [`domain-rules-as-config`](https://github.com/innerhaze/domain-rules-as-config). The short version: every line arrived because a review was wrong once, and the line carries the incident that produced it, so nobody deletes it later while tidying up.

## The evidence hierarchy is declared, not inferred

This is the part worth copying into any domain.

The brief states the ranking in prose, in the brief itself:

1. **Verified domain.** Overrides name-based suspicion. A record whose name looks like an unrelated business is still this entity when its website is on a verified domain under that domain's stated match rule.
2. **Store-locator shape.** Strong, not conclusive. A pattern can be imitated, and one locator in the example also lists franchises that never opened, so it is marked medium.
3. **Canonical name**, in any listed script.
4. **Address plausibility** under the market rules.

Plus a rule for ties: when two signals of the same rank disagree, return `uncertain` and name the two. Do not average them.

And a rule for hosts that are never evidence at any rank: aggregators that echo the official URL inside a query string, link-in-bio hosts where anyone can publish any link. Those are listed by name, with the date they first caused a wrong accept.

The match rule is the detail people skip. "The website contains the brand domain" is not a rule. An aggregator URL contains it. A CDN proxy prefixes it. The registry says `registrable_domain` or `exact_host` for each entry and the code applies exactly that, which is the difference between a reviewer that can be fooled by a string and one that cannot.

## What travels with the brief

Two blocks ride along with every compiled brief, because a constraint that lives in a separate document is a constraint that drifts:

**How to review.** One candidate at a time; pattern-matching across the batch is prohibited outright, because that is the shortcut that turns a careful reviewer into a fast guesser. Every signal must be derivable from the fields shown. A signal that cannot be determined is reported false with the reason, never guessed. The reasoning cites every signal used, one clause per signal. Structured object only.

**The response schema.** Fixed shape, closed verdict set, ranges stated. The shape is fixed so the layer underneath can read it without ambiguity, which is what makes a deterministic verifier possible at all.

## Invocation discipline

One module knows which provider is on the other end. The core accepts any function that takes text and returns text. Four decisions live in that module:

**Temperature zero.** The same brief gives the same answer. Without it, a sampling audit cannot distinguish real disagreement from the model's own variance, and the audit stops meaning anything.

**Cache the dossier.** The entity brief is marked cacheable, so the calls in a batch do not pay for it again.

**Telemetry per call.** Input and output tokens, cache reads, latency, model. The cost of a run is auditable afterwards instead of being a line on an invoice.

**Retry with backoff, and a low response cap.** A network failure is not a judgment failure, and the structured answer is small.

The default is the cheap model in the family. That is the point: with a compiled brief, a declared hierarchy and a real verifier, the system does not need the largest model. It needs the harness.

## Three jobs, three controls

There is no single rule for "using an LLM". There are different jobs, and the control has to match what a mistake costs.

| The model is doing | The control that fits | Why |
|---|---|---|
| Judging many cases against one standard | deterministic verifier that re-derives the signals, plus a cold audit of a sample | a second model reads the same evidence, so agreement proves nothing |
| Choosing among options | code scores the candidates first; the model picks from a shortlist; the verdict set is closed, with an escape to a person | the score bounds the space and the closed set prevents a creative answer |
| Finding a fact that is not in the data | two agents, the second working blind, agreement field by field, blocked by default | here a second opinion is worth something, because it brings its own evidence |

Two details in the third row carry most of its value. **Blocked is the default**: a critic that simply could not verify a field blocks the write exactly as a critic that contradicted it, because a system that writes when it does not know is a system that writes when it is wrong. And **the control is proportional**: only critical fields go through the critic. Convenience flags and fields populated from a canonical source are written without one. Putting the control everywhere is how it gets switched off.

## When a second model counts

The two halves look contradictory until you say the rule out loud.

In the reviewer, a second model is explicitly rejected as the verifier. In the researcher, a second agent is required. The difference is not the model, it is the evidence:

> The rule is not "never two models". A second model only counts when it brings its own evidence. In the reviewer, both read the same fields, so agreeing tells you they share a bias. In the researcher, the second one goes and looks for itself, so agreeing is corroboration.

Which is why the critic works blind. It receives the task, not the first agent's transcript and not its plan. The moment it sees the first answer, it is reading the same evidence again and the corroboration is gone.

## What this costs

Honest accounting, because the pattern is not free:

- A compiler to build and maintain, plus tests for it.
- Registries that have to be curated, which is ongoing work by someone who knows the domain.
- Larger prompts, and therefore more input tokens. Caching takes most of that back within a batch; it does not take all of it.
- Two research calls instead of one wherever the critic applies.

It pays when verdicts write to something shared, when the same judgment recurs often enough to be worth freezing, and when somebody will ask months later why a specific record went the way it did. It does not pay for a one-off classification where a wrong answer is cheap to spot and cheap to fix.

## Limits of the approach

**A compiled brief is only as good as its registries.** The example includes a real location that gets rejected because a format-variant suffix is missing from the canonical names. That is a gap in the registry, not in the reviewer. Compiling makes such gaps visible and reproducible; it does not close them.

**The hierarchy is a human judgment and it can be wrong.** Ranking the verified domain first is right for this domain because domains are hard to fake there. Somewhere with widespread domain squatting, that ordering would be a vulnerability.

**The deterministic verifier can only check what is derivable from the fields.** It catches an invented signal, a wrong re-derivation, a reasoning that skipped a signal, a value out of range. It cannot catch a judgment that is defensible, consistent and wrong about the world. That is what the cold audit and the human queue exist for.

**None of this makes the model reliable per record.** It bounds what an unreliable verdict can do.

## The example

`example/` runs offline, no API key, no network. It stands in for the model so the shape of the thing is visible without a provider.

```bash
pip install -r requirements.txt
cd example
python run.py
```

It does four things:

1. **Compiles the briefs** from the registries and the entity records into `example/_briefs/`. Open one. That file is the artifact this repo is about.
2. **Runs the reviewer and the verifier** over seven candidates built around real failure shapes: a record whose name looks wrong but whose domain is verified, an aggregator echoing the official URL, a CDN proxy that prefixes a verified host, a locator match of medium confidence, a market that requires a unit number. The stub reviewer is deliberately sloppy on one of them, in the way a real one is sloppy: it treats a host that merely *contains* a verified domain as a match. Watch the verifier block it.
3. **Runs the selector** over a scored shortlist and shows the closed verdict set, including `ambiguous` routing to a person.
4. **Runs the two-agent research merge**, where one field is blocked because the blind critic never found it.

The synthetic data is small on purpose. The complexity worth showing here is not volume, it is the shape of the brief and where each control sits.

## Related

- [`llm-verification-patterns`](https://github.com/innerhaze/llm-verification-patterns) — the three-layer contract that runs after the verdict
- [`domain-rules-as-config`](https://github.com/innerhaze/domain-rules-as-config) — the registries, and rules that carry their originating incident
- [`safe-mutation-patterns`](https://github.com/innerhaze/safe-mutation-patterns) — what the approved write is allowed to touch
- [`data-validation-architecture`](https://github.com/innerhaze/data-validation-architecture) — the validation stack in front of a client delivery
- [`operator-driven-pipelines`](https://github.com/innerhaze/operator-driven-pipelines) — two stages, no mid-run questions, a punch list at the end
