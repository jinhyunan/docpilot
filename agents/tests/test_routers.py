from agents.routers import (
    assess_ambiguity,
    ambiguity_route,
    qa_route,
    validation_route,
)
from agents.state import initial_state

LIMITS = {"confidence_threshold": 0.6, "max_clarify_attempts": 2}


def _state(**overrides):
    state = initial_state("clause", "", LIMITS)
    state.update(overrides)
    return state


def test_assess_ambiguity_flags_low_confidence_candidate():
    extraction = {
        "is_candidate": True,
        "deviation_type": "x",
        "standard_ref": "ASME B31.3",
        "key_params": {"a": "b"},
        "confidence": 0.3,
        "ambiguity_reasons": [],
    }
    result = assess_ambiguity(extraction, 0.6)
    assert result["is_ambiguous"] is True
    assert result["low_confidence"] is True


def test_assess_ambiguity_flags_missing_required_field():
    extraction = {
        "is_candidate": True,
        "deviation_type": "",
        "standard_ref": "ASME B31.3",
        "key_params": {"a": "b"},
        "confidence": 0.95,
        "ambiguity_reasons": [],
    }
    result = assess_ambiguity(extraction, 0.6)
    assert result["is_ambiguous"] is True
    assert "deviation_type" in result["missing_fields"]


def test_assess_ambiguity_clear_for_non_candidate_low_confidence():
    extraction = {
        "is_candidate": False,
        "deviation_type": "",
        "standard_ref": "",
        "key_params": {},
        "confidence": 0.1,
        "ambiguity_reasons": [],
    }
    result = assess_ambiguity(extraction, 0.6)
    assert result["is_ambiguous"] is False


def test_ambiguity_route_to_validate_when_clear():
    state = _state(ambiguity={"is_ambiguous": False}, clarify_attempts=0)
    assert ambiguity_route(state) == "validate"


def test_ambiguity_route_to_clarify_when_ambiguous_under_limit():
    state = _state(ambiguity={"is_ambiguous": True}, clarify_attempts=0)
    assert ambiguity_route(state) == "clarify"


def test_ambiguity_route_to_flag_when_limit_reached():
    state = _state(ambiguity={"is_ambiguous": True}, clarify_attempts=2)
    assert ambiguity_route(state) == "flag_output"


def test_validation_route_to_draft_when_ok():
    state = _state(validation={"ok": True, "issues": []})
    assert validation_route(state) == "draft"


def test_validation_route_to_flag_when_failed():
    state = _state(validation={"ok": False, "issues": ["bad"]})
    assert validation_route(state) == "flag_output"


def test_qa_route_to_output_when_ok():
    state = _state(qa={"ok": True, "issues": []})
    assert qa_route(state) == "output"


def test_qa_route_to_flag_when_failed():
    state = _state(qa={"ok": False, "issues": ["bad"]})
    assert qa_route(state) == "flag_output"
