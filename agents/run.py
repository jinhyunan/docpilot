"""CLI entry point for the deviation-review agent.

    python -m agents.run --workflow deviation_review --input agents/samples/ambiguous_clause.json
    python -m agents.run --all-samples

Requires OPENROUTER_API_KEY in the environment for the real LLM calls.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from agents.graph_builder import build_graph, load_workflow
from agents.state import initial_state

WORKFLOWS_DIR = Path(__file__).resolve().parent / "workflows"
SAMPLES_DIR = Path(__file__).resolve().parent / "samples"


def run_one(workflow_name: str, sample_path: str) -> dict[str, Any]:
    """Compile the workflow and run one sample file through it."""
    yaml_path = str(WORKFLOWS_DIR / f"{workflow_name}.yaml")
    workflow = load_workflow(yaml_path)
    app = build_graph(yaml_path)
    sample = json.loads(Path(sample_path).read_text(encoding="utf-8"))
    state = initial_state(sample["clause"], sample.get("context", ""), workflow["limits"])
    return app.invoke(state)


def format_result(source: str, result: dict[str, Any]) -> str:
    """Render trace + final structured result for one run."""
    lines = [f"=== {source} ===", "trace:"]
    lines += [f"  {i + 1}. {step}" for i, step in enumerate(result.get("trace", []))]
    lines.append(f"status: {result.get('status')}")
    lines.append(f"clarify_attempts: {result.get('clarify_attempts')}")
    lines.append("extraction: " + json.dumps(result.get("extraction", {}), ensure_ascii=False))
    lines.append("draft: " + json.dumps(result.get("draft", {}), ensure_ascii=False))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agents.run", description="DocPilot deviation-review agent")
    parser.add_argument("--workflow", default="deviation_review", help="workflow name (YAML stem)")
    parser.add_argument("--input", help="path to a single sample JSON file")
    parser.add_argument("--all-samples", action="store_true", help="run every file in agents/samples/")
    args = parser.parse_args(argv)

    if args.all_samples:
        targets = sorted(SAMPLES_DIR.glob("*.json"))
    elif args.input:
        targets = [Path(args.input)]
    else:
        parser.error("provide --input <file> or --all-samples")
        return 2  # unreachable; parser.error exits

    for target in targets:
        result = run_one(args.workflow, str(target))
        print(format_result(target.name, result))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
