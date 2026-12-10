"""The three modes a model gets used in, and the control that fits each one.

Mode A, reviewer: many candidates, one standard. The model returns signals in a
fixed shape and a deterministic verifier re-derives them from the fields. A
second model is not the control here, because both models read the same evidence
and agreeing proves nothing.

Mode B, selector: the code scores a shortlist first, the model picks from it, and
the verdict set is closed with an escape to a human.

Mode C, researcher: the model goes and finds something that is not in the data.
Here a second model does count, because it goes and looks for itself. It works
blind, and a field is only accepted when both arrived at it independently.

Nothing here calls an API. `StubReviewer` stands in for the model so the example
runs offline, and one of its answers is deliberately wrong so you can watch the
verifier catch it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

# --------------------------------------------------------------------------
# The deterministic side: what the code can establish without asking anything.
# --------------------------------------------------------------------------


def host_of(url: str | None) -> str | None:
    if not url:
        return None
    return (urlsplit(url).hostname or "").lower() or None


def matches_domain(url: str | None, value: str, rule: str) -> bool:
    """Apply one domain's stated match rule. Substring tests are the bug this avoids."""
    host = host_of(url)
    if host is None:
        return False
    value = value.lower()
    if rule == "exact_host":
        return host == value
    if rule == "registrable_domain":
        return host == value or host.endswith("." + value)
    raise ValueError(f"unknown match rule: {rule!r}")


def verified_domain_match(url: str | None, domains: list[dict], never: list[dict]) -> bool:
    host = host_of(url)
    if host is None:
        return False
    for n in never:
        if host == n["value"].lower() or host.endswith("." + n["value"].lower()):
            return False
    return any(matches_domain(url, d["value"], d["match"]) for d in domains)


def locator_match(url: str | None, patterns: list[dict]) -> tuple[bool, str | None]:
    """A locator pattern matches when the host and the fixed path prefix both line up."""
    host = host_of(url)
    if host is None:
        return False, None
    for p in patterns:
        pat_host, _, pat_path = p["pattern"].partition("/")
        pat_host = pat_host.lower()
        if not (host == pat_host or host.endswith("." + pat_host)):
            continue
        prefix = pat_path.split("{", 1)[0].strip("/")
        path = urlsplit(url).path.strip("/")
        if not prefix or path.startswith(prefix):
            return True, p["confidence"]
    return False, None


def canonical_name_match(observed: str, names: dict[str, list[str]]) -> bool:
    obs = observed.strip().casefold()
    return any(form.strip().casefold() == obs for forms in names.values() for form in forms)


def address_valid_for_market(unit_number: str | None, rules: dict) -> bool | None:
    """None means undeterminable, which the brief says to report as false and explain."""
    if not rules:
        return None
    if rules.get("unit_number_required"):
        return bool(unit_number)
    return True


# --------------------------------------------------------------------------
# Mode A: reviewer, then deterministic verifier, then a sampling audit.
# --------------------------------------------------------------------------


@dataclass
class Review:
    record_id: str
    verdict: str
    signals: dict
    reasoning: str


class StubReviewer:
    """Stands in for the model. Reads the same inputs a real reviewer would.

    `sloppy_on` makes it return a wrong answer for the given record ids, the way a
    real reviewer does: not a wild hallucination, a defensible-looking slip. Here
    it treats a host that merely contains a verified domain as a match, which is
    exactly the substring bug the match rules exist to prevent.
    """

    def __init__(self, sloppy_on: set[str] | None = None):
        self.sloppy_on = sloppy_on or set()

    def review(self, candidate: dict, ctx: dict) -> Review:
        url = candidate["website"]
        sloppy = candidate["record_id"] in self.sloppy_on

        if sloppy:
            host = host_of(url) or ""
            domain_ok = any(d["value"].lower() in host for d in ctx["domains"])
        else:
            domain_ok = verified_domain_match(url, ctx["domains"], ctx["never"])

        loc_ok, _ = locator_match(url, ctx["locators"])
        name_ok = canonical_name_match(candidate["observed_name"], ctx["names"])
        addr = address_valid_for_market(candidate["unit_number"], ctx["rules"])

        signals = {
            "verified_domain_match": domain_ok,
            "locator_pattern_match": loc_ok,
            "canonical_name_match": name_ok,
            # The brief says an undeterminable signal is reported false and explained.
            "address_valid_for_market": bool(addr),
            "name_similarity": 1.0 if name_ok else 0.35,
        }

        clauses = []
        if domain_ok:
            clauses.append("website is on a verified domain, which outranks the name")
        else:
            clauses.append("website is not on a verified domain")
        clauses.append("locator pattern " + ("matched" if loc_ok else "did not match"))
        clauses.append("canonical name " + ("matched" if name_ok else "did not match"))
        if addr is None:
            clauses.append("address could not be judged, no rules on file for this market")
        else:
            clauses.append("address " + ("satisfies" if addr else "fails") + " the market rules")

        if domain_ok or loc_ok:
            verdict = "accept"
        elif name_ok and signals["address_valid_for_market"]:
            verdict = "uncertain"
        else:
            verdict = "reject"

        return Review(candidate["record_id"], verdict, signals, "; ".join(clauses))


REQUIRED_SIGNALS = (
    "verified_domain_match",
    "locator_pattern_match",
    "canonical_name_match",
    "address_valid_for_market",
    "name_similarity",
)

SIGNAL_CLAUSE_HINTS = {
    "verified_domain_match": "domain",
    "locator_pattern_match": "locator",
    "canonical_name_match": "name",
    "address_valid_for_market": "address",
}


def verify(review: Review, candidate: dict, ctx: dict) -> list[str]:
    """Re-derive the decision from the fields. Returns the reasons to block, if any.

    This is the layer that is not a model. It does not ask whether the verdict is
    reasonable; it recomputes the signals and compares.
    """
    problems: list[str] = []

    missing = [s for s in REQUIRED_SIGNALS if s not in review.signals]
    if missing:
        problems.append(f"missing required signals: {', '.join(missing)}")
        return problems

    sim = review.signals["name_similarity"]
    if not isinstance(sim, (int, float)) or not 0.0 <= float(sim) <= 1.0:
        problems.append(f"name_similarity out of range: {sim!r}")

    truth = {
        "verified_domain_match": verified_domain_match(
            candidate["website"], ctx["domains"], ctx["never"]
        ),
        "locator_pattern_match": locator_match(candidate["website"], ctx["locators"])[0],
        "canonical_name_match": canonical_name_match(candidate["observed_name"], ctx["names"]),
    }
    for key, expected in truth.items():
        if bool(review.signals[key]) != expected:
            problems.append(
                f"{key}: reviewer said {bool(review.signals[key])}, re-derived {expected}"
            )

    lowered = review.reasoning.lower()
    for sig, hint in SIGNAL_CLAUSE_HINTS.items():
        if hint not in lowered:
            problems.append(f"reasoning does not mention {sig}")

    if review.verdict == "accept" and not (
        review.signals["verified_domain_match"] or review.signals["locator_pattern_match"]
    ):
        problems.append("accepted without a domain or locator signal")

    if review.verdict not in {"accept", "reject", "uncertain"}:
        problems.append(f"verdict outside the closed set: {review.verdict!r}")

    return problems


def sampling_audit(
    batch: list[tuple[Review, dict, dict]],
    reviewer: "StubReviewer",
    fraction: float = 0.10,
    threshold: float = 0.95,
) -> tuple[float, bool]:
    """Re-review a slice cold and compare verdicts. Below the threshold the batch falls.

    Deterministic sampling on purpose: an audit you cannot reproduce cannot be
    used to argue about a specific batch later.
    """
    if not batch:
        return 1.0, True
    step = max(1, int(round(1 / fraction)))
    sample = batch[::step]
    agree = 0
    for review, candidate, ctx in sample:
        again = reviewer.review(candidate, ctx)
        agree += int(again.verdict == review.verdict)
    concordance = agree / len(sample)
    return concordance, concordance >= threshold


# --------------------------------------------------------------------------
# Mode B: the code scores, the model picks from a shortlist, the set is closed.
# --------------------------------------------------------------------------


@dataclass
class ScoredCandidate:
    key: str
    score: float
    reasons: list[str] = field(default_factory=list)


def score_identity_candidates(target: dict, candidates: dict[str, dict]) -> list[ScoredCandidate]:
    """Deterministic multi-factor score. The model never sees unscored options."""
    out: list[ScoredCandidate] = []
    for key, cand in candidates.items():
        score, reasons = 0.0, []
        if cand["primary_category"] == target["category"]:
            score += 0.35
            reasons.append("category matches")
        if target["market"] in cand["markets"]:
            share = cand["record_counts"].get(target["market"], 0) / max(
                1, sum(cand["record_counts"].values())
            )
            score += 0.35 * share
            reasons.append(f"{share:.0%} of its records are in the target market")
        else:
            reasons.append("no presence in the target market")
        if target["name"].casefold() in cand["display_name"].casefold():
            score += 0.20
            reasons.append("name is contained in the display name")
        if cand["home_market"] != target["market"] and cand["home_market"] != target.get("origin"):
            score -= 0.10
            reasons.append("regional-marker penalty, home market differs")
        out.append(ScoredCandidate(key, round(score, 3), reasons))
    return sorted(out, key=lambda c: c.score, reverse=True)


VERDICTS = ("confirmed", "combined", "create_new", "ambiguous")


def select_identity(shortlist: list[ScoredCandidate], margin: float = 0.15) -> tuple[str, list[str], str]:
    """Stands in for the model choosing from the scored shortlist.

    The verdict set is closed and `ambiguous` routes to a person. Picking the
    option with the most records is not available: the score already weighed that,
    and the brief forbids using raw size as a tiebreak.
    """
    if not shortlist:
        return "create_new", [], "no candidate on file"
    top = shortlist[0]
    if top.score <= 0:
        return "create_new", [], "no candidate scored above zero"
    if len(shortlist) > 1 and (top.score - shortlist[1].score) < margin:
        return (
            "ambiguous",
            [top.key, shortlist[1].key],
            f"top two within {margin} of each other, a person decides",
        )
    return "confirmed", [top.key], "; ".join(top.reasons)


# --------------------------------------------------------------------------
# Mode C: two researchers, the second blind, agreement field by field.
# --------------------------------------------------------------------------

CRITICAL_FIELDS = ("primary_category", "website", "markets")
NON_CRITICAL_FIELDS = ("format_variants", "sibling_banners")


@dataclass
class ResearchResult:
    fields: dict
    sources: dict


def merge_research(primary: ResearchResult, critic: ResearchResult) -> dict:
    """Blocked is the default. Not verifying weighs the same as contradicting.

    The critic never sees the primary's plan or transcript, so agreement here is
    corroboration rather than a second opinion on the same evidence.
    """
    decisions = {}
    for fieldname, value in primary.fields.items():
        if fieldname in NON_CRITICAL_FIELDS:
            decisions[fieldname] = {
                "status": "APPROVED",
                "value": value,
                "why": "not a critical field, written without corroboration",
            }
            continue
        if fieldname not in critic.fields:
            decisions[fieldname] = {
                "status": "BLOCKED",
                "value": None,
                "why": "critic could not verify it; not verifying blocks the same as contradicting",
            }
        elif critic.fields[fieldname] != value:
            decisions[fieldname] = {
                "status": "BLOCKED",
                "value": None,
                "why": f"critic found {critic.fields[fieldname]!r}, primary found {value!r}",
            }
        else:
            decisions[fieldname] = {
                "status": "APPROVED",
                "value": value,
                "why": "both arrived at it independently",
            }
    for fieldname in CRITICAL_FIELDS:
        decisions.setdefault(
            fieldname,
            {"status": "BLOCKED", "value": None, "why": "primary did not report this field"},
        )
    return decisions
