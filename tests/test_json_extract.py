import pytest

from workflow_recorder.json_extract import extract_json_object


def test_extract_plain_json() -> None:
    out = extract_json_object('{"a": 1, "b": "x"}')
    assert out == {"a": 1, "b": "x"}


def test_extract_fenced_json() -> None:
    text = 'Here:\n```json\n{"ok": true}\n```\n'
    out = extract_json_object(text)
    assert out == {"ok": True}


def test_extract_embedded_object() -> None:
    text = 'noise before {"x": 2} noise after'
    out = extract_json_object(text)
    assert out == {"x": 2}


def test_rejects_non_object_json() -> None:
    assert extract_json_object("[1, 2, 3]") is None


def test_rejects_garbage() -> None:
    assert extract_json_object("not json at all") is None


def test_negative_assertion_documented() -> None:
    """Guardrail: this must fail if extract_json_object incorrectly accepts arrays."""
    with pytest.raises(AssertionError):
        assert extract_json_object("[1]") == {"items": [1]}
