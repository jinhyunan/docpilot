"""Compile the declarative deviation_review.yaml into a langgraph StateGraph.

Supports exactly the node/router/edge vocabulary that deviation_review.yaml
uses (YAGNI): node type llm -> nodes.NODE_FUNCTIONS bound with node_cfg;
node type tool -> nodes.NODE_FUNCTIONS bound as-is; router -> add_conditional_edges
per source using routers.ROUTERS. No string-expression evaluation.

Pinned against langgraph==1.2.7; the compile test catches API drift.
"""
from __future__ import annotations

import functools
from typing import Any

import yaml
from langgraph.graph import END, StateGraph

import agents.nodes as nodes
from agents.routers import ROUTERS
from agents.state import ReviewState

EXPECTED_NODES = frozenset(
    {"extract", "clarify", "validate", "draft", "qa_gate", "flag_ambiguous", "output"}
)

_LLM_CFG_KEYS = ("system", "prompt", "model", "temperature")


def load_workflow(yaml_path: str) -> dict[str, Any]:
    """Parse a workflow YAML file into a plain dict."""
    with open(yaml_path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _resolve_target(name: str) -> Any:
    """Map a YAML edge/router target to a node name or the langgraph END sentinel."""
    return END if name == "END" else name


def build_graph(yaml_path: str):
    """Load the YAML and compile it into an invokable langgraph app."""
    workflow = load_workflow(yaml_path)
    graph = StateGraph(ReviewState)

    for node in workflow["nodes"]:
        name = node["name"]
        node_type = node["type"]
        fn = nodes.NODE_FUNCTIONS[name]
        if node_type == "llm":
            cfg = {key: node[key] for key in _LLM_CFG_KEYS}
            graph.add_node(name, functools.partial(fn, node_cfg=cfg))
        elif node_type == "tool":
            graph.add_node(name, fn)
        else:
            raise ValueError(f"Unsupported node type '{node_type}' for node '{name}'")

    for router in workflow["routers"]:
        route_fn = ROUTERS[router["fn"]]
        label_map = {label: _resolve_target(target) for label, target in router["map"].items()}
        for source in router["source"]:
            graph.add_conditional_edges(source, route_fn, label_map)

    for edge in workflow["edges"]:
        graph.add_edge(edge["from"], _resolve_target(edge["to"]))

    graph.set_entry_point(workflow["entry"])
    return graph.compile()
