from pathlib import Path

import agents.nodes as nodes
from agents import llm
from agents.graph_builder import EXPECTED_NODES, build_graph, load_workflow
from agents.state import initial_state

YAML_PATH = str(Path(__file__).resolve().parents[1] / "workflows" / "deviation_review.yaml")


def test_load_workflow_has_expected_shape():
    wf = load_workflow(YAML_PATH)
    assert wf["entry"] == "extract"
    assert wf["limits"]["max_clarify_attempts"] == 2
    node_names = {n["name"] for n in wf["nodes"]}
    assert node_names == EXPECTED_NODES


def test_build_graph_compiles_expected_nodes():
    app = build_graph(YAML_PATH)
    graph_nodes = set(app.get_graph().nodes.keys())
    assert EXPECTED_NODES <= graph_nodes


def _fake_call_llm_json(system, user, **kw):
    # extract call: return an ambiguous candidate to force the clarify branch.
    if "material_substitution" in user:  # only the draft/clarify echoes prior JSON
        pass
    if "re-analysing" in system:  # clarify node
        return {
            "is_candidate": True,
            "deviation_type": "material_substitution",
            "standard_ref": "ASME B31.3",
            "key_params": {"specified": "304 SS", "proposed": "316L"},
            "confidence": 0.93,
            "ambiguity_reasons": [],
        }
    if "draft a formal" in system:  # draft node
        return {
            "proposed_deviation": "Use 316L in lieu of 304 SS",
            "reason_for_deviation": "Improved corrosion resistance",
            "revised_wording": "Piping material shall be 316L stainless steel.",
        }
    # extract node (ambiguous)
    return {
        "is_candidate": True,
        "deviation_type": "",
        "standard_ref": "",
        "key_params": {},
        "confidence": 0.3,
        "ambiguity_reasons": ["material grade not stated"],
    }


def test_full_run_drives_clarify_branch_to_completed(monkeypatch):
    monkeypatch.setattr(llm, "call_llm_json", _fake_call_llm_json)
    app = build_graph(YAML_PATH)
    wf = load_workflow(YAML_PATH)
    state = initial_state("Vendor proposes an alternative material.", "", wf["limits"])
    result = app.invoke(state)

    assert result["status"] == "completed"
    assert result["clarify_attempts"] == 1
    assert result["draft"]["proposed_deviation"]
    trace_text = " | ".join(result["trace"])
    assert "clarify(attempt=1)" in trace_text
    assert "validate: ok=True" in trace_text
    assert "output: status=completed" in trace_text
