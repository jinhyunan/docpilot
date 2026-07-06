import pytest

from agents.llm import LLMJSONError, extract_json


def test_extract_json_plain_object():
    assert extract_json('{"a": 1, "b": "x"}') == {"a": 1, "b": "x"}


def test_extract_json_strips_json_fence():
    text = "```json\n{\"is_candidate\": true, \"confidence\": 0.9}\n```"
    assert extract_json(text) == {"is_candidate": True, "confidence": 0.9}


def test_extract_json_strips_bare_fence():
    text = "```\n{\"ok\": true}\n```"
    assert extract_json(text) == {"ok": True}


def test_extract_json_recovers_from_surrounding_prose():
    text = 'Sure, here is the result:\n{"deviation_type": "material"}\nHope that helps!'
    assert extract_json(text) == {"deviation_type": "material"}


def test_extract_json_raises_on_garbage():
    with pytest.raises(LLMJSONError):
        extract_json("no json here at all")


def test_extract_json_raises_on_empty():
    with pytest.raises(LLMJSONError):
        extract_json("   ")


def test_extract_json_raises_on_non_object():
    with pytest.raises(LLMJSONError):
        extract_json("[1, 2, 3]")
