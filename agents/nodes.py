"""Graph node implementations.

LLM nodes (extract/clarify/draft) have signature (state, *, node_cfg) where
node_cfg carries the YAML-declared system/prompt/model/temperature; graph_builder
binds node_cfg with functools.partial. Tool nodes (validate/qa_gate/
flag_ambiguous/output) have signature (state). Every node returns a partial
state-update dict and always returns the full accumulated `trace`.
"""
from __future__ import annotations

import json
from typing import Any

from agents import llm
from agents.routers import assess_ambiguity
from agents.tools import qa_check, validate_extraction


def render(template: str, mapping: dict[str, Any]) -> str:
    """Fill <<token>> placeholders. Avoids str.format (JSON braces are safe)."""
    out = template
    for key, value in mapping.items():
        out = out.replace(f"<<{key}>>", str(value))
    return out


def _normalize_extraction(raw: dict[str, Any]) -> dict[str, Any]:
    """Coerce a model reply into the fixed extraction schema with safe defaults."""
    return {
        "is_candidate": bool(raw.get("is_candidate", False)),
        "deviation_type": raw.get("deviation_type", "") or "",
        "standard_ref": raw.get("standard_ref", "") or "",
        "key_params": raw.get("key_params", {}) or {},
        "confidence": float(raw.get("confidence", 0.0) or 0.0),
        "ambiguity_reasons": list(raw.get("ambiguity_reasons") or []),
    }


def _normalize_draft(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "proposed_deviation": str(raw.get("proposed_deviation", "") or ""),
        "reason_for_deviation": str(raw.get("reason_for_deviation", "") or ""),
        "revised_wording": str(raw.get("revised_wording", "") or ""),
    }


def extract(state: dict[str, Any], *, node_cfg: dict[str, Any]) -> dict[str, Any]:
    user = render(node_cfg["prompt"], {"clause": state["clause"], "context": state.get("context", "")})
    raw = llm.call_llm_json(
        node_cfg["system"], user, model=node_cfg["model"], temperature=node_cfg["temperature"]
    )
    extraction = _normalize_extraction(raw)
    ambiguity = assess_ambiguity(extraction, state["limits"]["confidence_threshold"])
    trace = state["trace"] + [
        f"extract: candidate={extraction['is_candidate']} confidence={extraction['confidence']:.2f}"
    ]
    return {"extraction": extraction, "ambiguity": ambiguity, "trace": trace}


def clarify(state: dict[str, Any], *, node_cfg: dict[str, Any]) -> dict[str, Any]:
    ambiguity = state["ambiguity"]
    reasons = "; ".join(ambiguity.get("reasons", []) + ambiguity.get("missing_fields", [])) or "unspecified"
    user = render(
        node_cfg["prompt"],
        {
            "clause": state["clause"],
            "context": state.get("context", ""),
            "reasons": reasons,
            "prev_extraction": json.dumps(state["extraction"], ensure_ascii=False),
        },
    )
    raw = llm.call_llm_json(
        node_cfg["system"], user, model=node_cfg["model"], temperature=node_cfg["temperature"]
    )
    extraction = _normalize_extraction(raw)
    attempts = state.get("clarify_attempts", 0) + 1
    new_ambiguity = assess_ambiguity(extraction, state["limits"]["confidence_threshold"])
    trace = state["trace"] + [
        f"clarify(attempt={attempts}): confidence={extraction['confidence']:.2f} "
        f"ambiguous={new_ambiguity['is_ambiguous']}"
    ]
    return {
        "extraction": extraction,
        "ambiguity": new_ambiguity,
        "clarify_attempts": attempts,
        "trace": trace,
    }


def validate(state: dict[str, Any]) -> dict[str, Any]:
    result = validate_extraction(state["extraction"])
    update: dict[str, Any] = {
        "validation": result,
        "trace": state["trace"] + [f"validate: ok={result['ok']} issues={result['issues']}"],
    }
    if not result["ok"]:
        update["status"] = "validation_failed"
    return update


def draft(state: dict[str, Any], *, node_cfg: dict[str, Any]) -> dict[str, Any]:
    user = render(
        node_cfg["prompt"],
        {"clause": state["clause"], "extraction": json.dumps(state["extraction"], ensure_ascii=False)},
    )
    raw = llm.call_llm_json(
        node_cfg["system"], user, model=node_cfg["model"], temperature=node_cfg["temperature"]
    )
    result = _normalize_draft(raw)
    return {"draft": result, "trace": state["trace"] + ["draft: produced deviation draft"]}


def qa_gate(state: dict[str, Any]) -> dict[str, Any]:
    result = qa_check(state["draft"])
    update: dict[str, Any] = {
        "qa": result,
        "trace": state["trace"] + [f"qa_gate: ok={result['ok']} issues={result['issues']}"],
    }
    if not result["ok"]:
        update["status"] = "draft_invalid"
    return update


def flag_ambiguous(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "needs_human_review",
        "trace": state["trace"] + ["flag_ambiguous: clarify attempts exhausted -> needs_human_review"],
    }


def output(state: dict[str, Any]) -> dict[str, Any]:
    status = state.get("status") or "completed"
    return {"status": status, "trace": state["trace"] + [f"output: status={status}"]}


NODE_FUNCTIONS = {
    "extract": extract,
    "clarify": clarify,
    "draft": draft,
    "validate": validate,
    "qa_gate": qa_gate,
    "flag_ambiguous": flag_ambiguous,
    "output": output,
}
