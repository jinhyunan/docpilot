from agents.tools import qa_check, validate_extraction


def _candidate(**overrides):
    base = {
        "is_candidate": True,
        "deviation_type": "material_substitution",
        "standard_ref": "ASME B31.3",
        "key_params": {"specified": "304 SS", "proposed": "316L", "pressure_bar": 150},
        "confidence": 0.9,
        "ambiguity_reasons": [],
    }
    base.update(overrides)
    return base


def test_validate_passes_for_valid_candidate():
    result = validate_extraction(_candidate())
    assert result == {"ok": True, "issues": []}


def test_validate_passes_for_compliant_non_candidate():
    result = validate_extraction({"is_candidate": False, "key_params": {}, "standard_ref": ""})
    assert result["ok"] is True
    assert result["issues"] == []


def test_validate_fails_on_unknown_standard_body():
    result = validate_extraction(_candidate(standard_ref="JIS G3101"))
    assert result["ok"] is False
    assert any("standard_ref" in issue for issue in result["issues"])


def test_validate_fails_on_empty_standard_ref():
    result = validate_extraction(_candidate(standard_ref=""))
    assert result["ok"] is False
    assert any("standard_ref" in issue for issue in result["issues"])


def test_validate_fails_on_empty_key_params():
    result = validate_extraction(_candidate(key_params={}))
    assert result["ok"] is False
    assert any("key_params" in issue for issue in result["issues"])


def test_validate_fails_on_empty_key_param_value():
    result = validate_extraction(_candidate(key_params={"specified": ""}))
    assert result["ok"] is False
    assert any("specified" in issue for issue in result["issues"])


def test_validate_fails_on_negative_numeric_value():
    result = validate_extraction(_candidate(key_params={"pressure_bar": -5}))
    assert result["ok"] is False
    assert any("pressure_bar" in issue for issue in result["issues"])


def test_qa_passes_when_all_fields_present():
    draft = {
        "proposed_deviation": "Use 316L instead of 304 SS",
        "reason_for_deviation": "Higher corrosion resistance",
        "revised_wording": "Material shall be 316L stainless steel.",
    }
    assert qa_check(draft) == {"ok": True, "issues": []}


def test_qa_fails_when_field_empty():
    draft = {
        "proposed_deviation": "Use 316L",
        "reason_for_deviation": "   ",
        "revised_wording": "Material shall be 316L.",
    }
    result = qa_check(draft)
    assert result["ok"] is False
    assert any("reason_for_deviation" in issue for issue in result["issues"])


def test_qa_fails_when_field_missing():
    result = qa_check({"proposed_deviation": "x", "reason_for_deviation": "y"})
    assert result["ok"] is False
    assert any("revised_wording" in issue for issue in result["issues"])
