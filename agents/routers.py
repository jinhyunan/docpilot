"""Named conditional-edge decision functions for the deviation-review graph.

langgraph routers receive only `state` and return a label string; they MUST
NOT mutate state. Runtime limits are read from `state["limits"]`.
"""
from __future__ import annotations

from typing import Any

# Extraction fields that a candidate deviation must fill to be considered clear.
REQUIRED_EXTRACTION_FIELDS = ("deviation_type", "standard_ref", "key_params")

_EMPTY_VALUES = (None, "", [], {})


def assess_ambiguity(extraction: dict[str, Any], confidence_threshold: float) -> dict[str, Any]:
    """Decide whether an extraction is ambiguous and why.

    Ambiguous when: model listed ambiguity_reasons, OR a candidate is missing a
    required field, OR a candidate's confidence is below the threshold. A
    non-candidate (compliant) clause is never ambiguous on confidence alone.
    """
    reasons = list(extraction.get("ambiguity_reasons") or [])
    is_candidate = bool(extraction.get("is_candidate"))

    missing_fields: list[str] = []
    if is_candidate:
        for field in REQUIRED_EXTRACTION_FIELDS:
            if extraction.get(field) in _EMPTY_VALUES:
                missing_fields.append(field)

    low_confidence = is_candidate and float(extraction.get("confidence", 0.0) or 0.0) < confidence_threshold
    is_ambiguous = bool(reasons) or bool(missing_fields) or low_confidence

    return {
        "is_ambiguous": is_ambiguous,
        "reasons": reasons,
        "missing_fields": missing_fields,
        "low_confidence": low_confidence,
    }


def ambiguity_route(state: dict[str, Any]) -> str:
    """extract/clarify → clarify (retry) | validate (clear) | flag_output (exhausted)."""
    if not state["ambiguity"].get("is_ambiguous"):
        return "validate"
    if state.get("clarify_attempts", 0) >= state["limits"]["max_clarify_attempts"]:
        return "flag_output"
    return "clarify"


def validation_route(state: dict[str, Any]) -> str:
    """validate → draft (passed) | flag_output (failed; status already set)."""
    return "draft" if state["validation"].get("ok") else "flag_output"


def qa_route(state: dict[str, Any]) -> str:
    """qa_gate → output (passed) | flag_output (malformed; status already set)."""
    return "output" if state["qa"].get("ok") else "flag_output"


ROUTERS = {
    "ambiguity_route": ambiguity_route,
    "validation_route": validation_route,
    "qa_route": qa_route,
}
