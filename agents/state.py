"""Shared state schema for the deviation-review LangGraph workflow.

Kept free of any langgraph import so node/router/tool unit tests do not need
langgraph installed to construct a state dict.
"""
from __future__ import annotations

from typing import Any, TypedDict


class ReviewState(TypedDict):
    """State threaded through every node in the deviation-review graph.

    `limits` is injected at runtime from the workflow YAML `limits` block so
    that router/node functions (which receive only `state`) can read
    `confidence_threshold` and `max_clarify_attempts` without closures.
    """

    clause: str
    context: str
    extraction: dict[str, Any]
    ambiguity: dict[str, Any]
    validation: dict[str, Any]
    draft: dict[str, Any]
    qa: dict[str, Any]
    clarify_attempts: int
    status: str
    trace: list[str]
    limits: dict[str, Any]


def initial_state(clause: str, context: str, limits: dict[str, Any]) -> ReviewState:
    """Build a fresh state dict for one workflow run."""
    return {
        "clause": clause,
        "context": context or "",
        "extraction": {},
        "ambiguity": {},
        "validation": {},
        "draft": {},
        "qa": {},
        "clarify_attempts": 0,
        "status": "",
        "trace": [],
        "limits": dict(limits),
    }
