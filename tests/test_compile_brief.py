"""Tests for the compiler and the deterministic verifier.

These cover the parts that have a correct answer by construction: the brief is a
pure function of the registries, a malformed registry fails before any output is
produced, and the verifier re-derives the signals instead of trusting them.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "example"))

import compile_brief as cb  # noqa: E402
import controls  # noqa: E402


@pytest.fixture(scope="module")
def bundle() -> dict:
    return cb._load()


# --- The compiler is a function -------------------------------------------


def test_brief_is_a_pure_function_of_the_registries(bundle):
    """Same inputs, same bytes. This is what makes week-to-week diffs mean something."""
    first = cb.compile_brief("north_coast_coffee", "US", bundle)
    second = cb.compile_brief("north_coast_coffee", "US", bundle)
    assert first == second


def test_brief_carries_the_entity_and_the_market(bundle):
    text = cb.compile_brief("north_coast_coffee", "US", bundle)
    assert bundle["entities"]["north_coast_coffee"]["display_name"] in text
    assert "US" in text


def test_every_brief_declares_the_evidence_hierarchy(bundle):
    """The ranking of conflicting signals is decided in the brief, not improvised."""
    marker = "## Evidence hierarchy"
    for key, entity in bundle["entities"].items():
        for market in entity["markets"]:
            assert marker in cb.compile_brief(key, market, bundle)


def test_compile_all_produces_one_brief_per_entity_and_market(bundle):
    expected = sum(len(e["markets"]) for e in bundle["entities"].values())
    assert len(cb.compile_all()) == expected


# --- A malformed registry fails at compile time ----------------------------


def test_unknown_entity_fails_before_any_output(bundle):
    with pytest.raises(KeyError):
        cb.compile_brief("entity_that_does_not_exist", "US", bundle)


def test_registry_missing_a_section_fails_at_compile_time(bundle):
    broken = dict(bundle)
    broken.pop("markets")
    with pytest.raises(KeyError):
        cb.compile_brief("north_coast_coffee", "US", broken)


def test_entity_stripped_of_its_record_fails_at_compile_time(bundle):
    broken = {k: (dict(v) if isinstance(v, dict) else v) for k, v in bundle.items()}
    broken["entities"] = dict(broken["entities"])
    broken["entities"]["north_coast_coffee"] = {}
    with pytest.raises(KeyError):
        cb.compile_brief("north_coast_coffee", "US", broken)


# --- The verifier re-derives instead of trusting ---------------------------


def _ctx(bundle, key: str, market: str) -> dict:
    return {
        "domains": bundle["domains"].get(key, {}).get("domains", []),
        "never": bundle["domains"].get("never_evidence", []),
        "locators": bundle["locators"].get(key, []),
        "names": bundle["names"].get(key, {}),
        "rules": bundle["markets"].get(market, {}),
    }


def test_verifier_blocks_a_review_that_is_missing_required_signals(bundle):
    ctx = _ctx(bundle, "north_coast_coffee", "US")
    review = controls.Review(record_id="r-1", verdict="accept", reasoning="looks right", signals={})
    problems = controls.verify(review, {"website": None, "observed_name": "x"}, ctx)
    assert problems
    assert any("missing required signals" in p for p in problems)


def test_verifier_blocks_a_verdict_outside_the_closed_set(bundle):
    ctx = _ctx(bundle, "north_coast_coffee", "US")
    review = controls.Review(record_id="r-2", verdict="probably fine", reasoning="", signals={})
    assert controls.verify(review, {"website": None, "observed_name": "x"}, ctx)


def test_sampling_audit_passes_an_empty_batch_and_returns_a_concordance():
    concordance, ok = controls.sampling_audit([], reviewer=None)
    assert ok is True
    assert concordance == 1.0


def test_sampling_audit_threshold_is_a_comparison_not_a_round_number():
    """The gate is `concordance >= threshold`, so the threshold is an argument."""
    import inspect

    sig = inspect.signature(controls.sampling_audit)
    assert "threshold" in sig.parameters
    assert sig.parameters["threshold"].default == 0.95
