"""Deterministic, LLM-free validation tools (tools over tokens).

These are pure functions over plain dicts so they can be unit-tested in
isolation and reused by the graph's `validate` and `qa_gate` nodes.
"""
from __future__ import annotations

import math
from typing import Any

# Illustrative set of governing standard bodies for the demo domain.
STANDARD_BODIES = frozenset({"ASME", "ASTM", "API", "ISO", "EN", "ANSI"})

_DRAFT_FIELDS = ("proposed_deviation", "reason_for_deviation", "revised_wording")


def validate_extraction(extraction: dict[str, Any]) -> dict[str, Any]:
    """Check completeness and sanity of an extracted deviation record.

    A non-candidate (compliant) clause has nothing to validate and passes.
    """
    issues: list[str] = []

    if not extraction.get("is_candidate"):
        return {"ok": True, "issues": issues}

    # standard_ref: non-empty and first token is a known standard body.
    standard_ref = extraction.get("standard_ref") or ""
    if not isinstance(standard_ref, str) or not standard_ref.strip():
        issues.append("standard_ref is empty")
    else:
        body = standard_ref.strip().split()[0].upper()
        if body not in STANDARD_BODIES:
            issues.append(f"standard_ref body '{body}' is not a recognized standard")

    # key_params: non-empty dict, no empty values, numerics finite and >= 0.
    key_params = extraction.get("key_params")
    if not isinstance(key_params, dict) or not key_params:
        issues.append("key_params is incomplete (empty)")
    else:
        for name, value in key_params.items():
            if value is None or (isinstance(value, str) and not value.strip()):
                issues.append(f"key_params['{name}'] is empty")
            elif isinstance(value, bool):
                continue
            elif isinstance(value, (int, float)):
                if not math.isfinite(value) or value < 0:
                    issues.append(f"key_params['{name}'] numeric value out of range")

    return {"ok": not issues, "issues": issues}


def qa_check(draft: dict[str, Any]) -> dict[str, Any]:
    """Check that a deviation draft has three non-empty string fields."""
    issues: list[str] = []
    for field in _DRAFT_FIELDS:
        value = draft.get(field)
        if not isinstance(value, str) or not value.strip():
            issues.append(f"{field} is missing or empty")
    return {"ok": not issues, "issues": issues}
