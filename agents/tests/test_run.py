from pathlib import Path

import agents.run as run

SAMPLE = str(Path(__file__).resolve().parents[1] / "samples" / "clear_deviation.json")

_FINAL_STATE = {
    "clause": "c",
    "context": "",
    "extraction": {"is_candidate": True, "standard_ref": "ASME B31.3"},
    "ambiguity": {"is_ambiguous": False},
    "validation": {"ok": True, "issues": []},
    "draft": {
        "proposed_deviation": "Use 316L",
        "reason_for_deviation": "Corrosion resistance",
        "revised_wording": "Material shall be 316L.",
    },
    "qa": {"ok": True, "issues": []},
    "clarify_attempts": 0,
    "status": "completed",
    "trace": ["extract: candidate=True", "output: status=completed"],
    "limits": {"confidence_threshold": 0.6, "max_clarify_attempts": 2},
}


class _FakeApp:
    def __init__(self):
        self.invoke_count = 0

    def invoke(self, state):
        self.invoke_count += 1
        return dict(_FINAL_STATE)


def _patch(monkeypatch):
    fake = _FakeApp()
    monkeypatch.setattr(run, "build_graph", lambda path: fake)
    monkeypatch.setattr(
        run, "load_workflow", lambda path: {"limits": {"confidence_threshold": 0.6, "max_clarify_attempts": 2}}
    )
    return fake


def test_format_result_contains_trace_and_status():
    text = run.format_result("sample.json", dict(_FINAL_STATE))
    assert "output: status=completed" in text
    assert "completed" in text
    assert "proposed_deviation" in text


def test_main_single_input(monkeypatch, capsys):
    fake = _patch(monkeypatch)
    rc = run.main(["--workflow", "deviation_review", "--input", SAMPLE])
    out = capsys.readouterr().out
    assert rc == 0
    assert fake.invoke_count == 1
    assert "completed" in out


def test_main_all_samples_runs_four(monkeypatch, capsys):
    fake = _patch(monkeypatch)
    rc = run.main(["--all-samples"])
    capsys.readouterr()
    assert rc == 0
    assert fake.invoke_count == 4


def test_main_requires_input_or_all_samples(monkeypatch):
    _patch(monkeypatch)
    try:
        run.main([])
    except SystemExit as exc:
        assert exc.code != 0
    else:
        raise AssertionError("expected argparse to exit")
