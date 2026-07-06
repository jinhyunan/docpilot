import agents.nodes as nodes
from agents import llm
from agents.state import initial_state

LIMITS = {"confidence_threshold": 0.6, "max_clarify_attempts": 2}
EXTRACT_CFG = {"system": "sys", "prompt": "<<clause>> <<context>>", "model": "m", "temperature": 0.1}
CLARIFY_CFG = {
    "system": "sys",
    "prompt": "<<clause>> <<reasons>> <<prev_extraction>>",
    "model": "m",
    "temperature": 0.0,
}
DRAFT_CFG = {"system": "sys", "prompt": "<<clause>> <<extraction>>", "model": "m", "temperature": 0.2}


def test_render_replaces_tokens():
    assert nodes.render("<<a>>-<<b>>", {"a": "1", "b": "2"}) == "1-2"


def test_extract_updates_state_and_trace(monkeypatch):
    monkeypatch.setattr(
        llm,
        "call_llm_json",
        lambda system, user, **kw: {
            "is_candidate": True,
            "deviation_type": "material_substitution",
            "standard_ref": "ASME B31.3",
            "key_params": {"specified": "304 SS"},
            "confidence": 0.9,
            "ambiguity_reasons": [],
        },
    )
    state = initial_state("Vendor proposes 316L", "", LIMITS)
    out = nodes.extract(state, node_cfg=EXTRACT_CFG)
    assert out["extraction"]["is_candidate"] is True
    assert out["ambiguity"]["is_ambiguous"] is False
    assert any("extract" in line for line in out["trace"])


def test_extract_normalizes_missing_keys(monkeypatch):
    monkeypatch.setattr(llm, "call_llm_json", lambda system, user, **kw: {"is_candidate": True})
    state = initial_state("clause", "", LIMITS)
    out = nodes.extract(state, node_cfg=EXTRACT_CFG)
    assert out["extraction"]["key_params"] == {}
    assert out["extraction"]["confidence"] == 0.0
    assert out["ambiguity"]["is_ambiguous"] is True  # missing required fields


def test_clarify_increments_attempts_and_reassesses(monkeypatch):
    monkeypatch.setattr(
        llm,
        "call_llm_json",
        lambda system, user, **kw: {
            "is_candidate": True,
            "deviation_type": "material_substitution",
            "standard_ref": "ASME B31.3",
            "key_params": {"specified": "304 SS", "proposed": "316L"},
            "confidence": 0.92,
            "ambiguity_reasons": [],
        },
    )
    state = initial_state("clause", "", LIMITS)
    state["extraction"] = {"is_candidate": True}
    state["ambiguity"] = {"is_ambiguous": True, "reasons": ["grade unclear"], "missing_fields": []}
    out = nodes.clarify(state, node_cfg=CLARIFY_CFG)
    assert out["clarify_attempts"] == 1
    assert out["ambiguity"]["is_ambiguous"] is False
    assert any("clarify" in line for line in out["trace"])


def test_validate_sets_status_on_failure(monkeypatch):
    state = initial_state("clause", "", LIMITS)
    state["extraction"] = {
        "is_candidate": True,
        "standard_ref": "JIS G3101",
        "key_params": {"a": "b"},
    }
    out = nodes.validate(state)
    assert out["validation"]["ok"] is False
    assert out["status"] == "validation_failed"


def test_validate_no_status_on_pass():
    state = initial_state("clause", "", LIMITS)
    state["extraction"] = {
        "is_candidate": True,
        "standard_ref": "ASME B31.3",
        "key_params": {"a": "b"},
    }
    out = nodes.validate(state)
    assert out["validation"]["ok"] is True
    assert "status" not in out


def test_draft_produces_three_fields(monkeypatch):
    monkeypatch.setattr(
        llm,
        "call_llm_json",
        lambda system, user, **kw: {
            "proposed_deviation": "Use 316L",
            "reason_for_deviation": "Corrosion resistance",
            "revised_wording": "Material shall be 316L.",
        },
    )
    state = initial_state("clause", "", LIMITS)
    state["extraction"] = {"is_candidate": True}
    out = nodes.draft(state, node_cfg=DRAFT_CFG)
    assert out["draft"]["proposed_deviation"] == "Use 316L"
    assert any("draft" in line for line in out["trace"])


def test_qa_gate_sets_status_on_malformed_draft():
    state = initial_state("clause", "", LIMITS)
    state["draft"] = {"proposed_deviation": "x", "reason_for_deviation": "", "revised_wording": "y"}
    out = nodes.qa_gate(state)
    assert out["qa"]["ok"] is False
    assert out["status"] == "draft_invalid"


def test_flag_ambiguous_sets_needs_human_review():
    state = initial_state("clause", "", LIMITS)
    out = nodes.flag_ambiguous(state)
    assert out["status"] == "needs_human_review"


def test_output_defaults_status_to_completed():
    state = initial_state("clause", "", LIMITS)
    out = nodes.output(state)
    assert out["status"] == "completed"


def test_output_preserves_existing_flag_status():
    state = initial_state("clause", "", LIMITS)
    state["status"] = "validation_failed"
    out = nodes.output(state)
    assert out["status"] == "validation_failed"
