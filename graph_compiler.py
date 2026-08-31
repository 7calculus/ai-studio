"""
graph_compiler.py — turns a visually-built workflow (nodes + edges, as saved
by db.save_workflow_graph) into a real, runnable LangGraph StateGraph.

Design notes:
- State is generic on purpose: every task node writes its result into
  state["outputs"][node_key], so the graph works for ANY user-defined
  workflow without needing a custom schema per project.
- "Auto piping" (per the agreed design): each task's prompt is built from
  its own instructions + the full accumulated outputs so far + the
  original input. The task's own agent decides what's relevant.
- Switch nodes are pass-through nodes in the graph; the actual branching
  happens via add_conditional_edges reading switch_config.
- Nodes with no incoming edges become entry points (fanned out from START).
- Nodes with no outgoing edges are wired to END.
"""

import operator
from typing import TypedDict, Annotated
from langgraph.graph import StateGraph, START, END

from llm import run_agent


def _merge_dicts(a: dict, b: dict) -> dict:
    return {**a, **b}


class FlowState(TypedDict):
    inputs: dict
    outputs: Annotated[dict, _merge_dicts]
    log: Annotated[list, operator.add]


# ---------------------------------------------------------------- helpers ----
def _build_prompt(task: dict, state: FlowState) -> str:
    context_lines = []
    for key, val in state["outputs"].items():
        context_lines.append(f"--- Output of '{key}' ---\n{val}")
    context_block = "\n\n".join(context_lines) if context_lines else "(no prior outputs yet)"

    dataset_profiles = state["inputs"].get("datasets", {})
    if dataset_profiles:
        datasets_block = "\n\n".join(dataset_profiles.values())
    else:
        datasets_block = "(no datasets uploaded for this run)"

    return f"""{task['instructions']}

## Original input / question
{state['inputs'].get('text', '')}

## Available datasets
You have real, actual data below — base your analysis on these numbers,
don't invent figures. Use exact column names as shown.
{datasets_block}

## Context from previous steps
{context_block}
"""

def _make_task_node(node_key: str, task: dict, agent: dict):
    def _node(state: FlowState):
        prompt = _build_prompt(task, state)
        result = run_agent(agent, prompt)
        return {
            "outputs": {node_key: result},
            "log": [f"{node_key} completed"],
        }

    return _node


def _make_passthrough_node(node_key: str):
    """Used for switch nodes — they don't produce output themselves,
    they only decide where to route next."""

    def _node(state: FlowState):
        return {"log": [f"{node_key} evaluated"]}

    return _node


_OPS = {
    "==": lambda a, b: str(a).strip() == str(b).strip(),
    "!=": lambda a, b: str(a).strip() != str(b).strip(),
    "contains": lambda a, b: str(b).strip().lower() in str(a).strip().lower(),
    ">": lambda a, b: _num(a) > _num(b),
    "<": lambda a, b: _num(a) < _num(b),
    ">=": lambda a, b: _num(a) >= _num(b),
    "<=": lambda a, b: _num(a) <= _num(b),
}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def _make_router(node_key: str, switch_config: dict, valid_labels: list):
    """
    switch_config = {
        "check_node": "<node_key whose output to inspect>",
        "cases": [{"op": "contains", "value": "urgent", "label": "case_1"}, ...],
        "default_label": "default"
    }
    Returns a function usable with add_conditional_edges.
    """

    def _router(state: FlowState) -> str:
        source_val = state["outputs"].get(switch_config.get("check_node", ""), "")
        for case in switch_config.get("cases", []):
            op_fn = _OPS.get(case.get("op", "contains"))
            if op_fn and op_fn(source_val, case.get("value", "")):
                label = case.get("label")
                if label in valid_labels:
                    return label
        return switch_config.get("default_label", "default")

    return _router


# ------------------------------------------------------------------ main ----
def compile_workflow(nodes: list, edges: list, tasks_by_id: dict, agents_by_id: dict):
    """
    nodes: list of dicts from db.load_workflow_graph — includes node_key, node_type,
           task_id, switch_config
    edges: list of dicts — source_key, target_key, label
    tasks_by_id / agents_by_id: {id: dict} lookups
    """
    builder = StateGraph(FlowState)

    node_by_key = {n["node_key"]: n for n in nodes}

    # add every node to the graph
    for n in nodes:
        key = n["node_key"]
        if n["node_type"] == "task":
            task = tasks_by_id.get(n["task_id"])
            if not task:
                raise ValueError(f"Node '{key}' references a task that no longer exists.")
            agent = agents_by_id.get(task["agent_id"])
            if not agent:
                raise ValueError(f"Task '{task['name']}' has no valid agent assigned.")
            builder.add_node(key, _make_task_node(key, task, agent))
        elif n["node_type"] == "switch":
            builder.add_node(key, _make_passthrough_node(key))
        else:
            raise ValueError(f"Unknown node_type '{n['node_type']}' on node '{key}'")

    # incoming/outgoing edge bookkeeping
    incoming = {key: [] for key in node_by_key}
    outgoing = {key: [] for key in node_by_key}
    for e in edges:
        if e["source_key"] not in node_by_key or e["target_key"] not in node_by_key:
            continue
        outgoing[e["source_key"]].append(e)
        incoming[e["target_key"]].append(e)

    # wire edges
    for key, node in node_by_key.items():
        if node["node_type"] == "switch":
            out_edges = outgoing[key]
            labels = [e["label"] or e["target_key"] for e in out_edges]
            mapping = {(e["label"] or e["target_key"]): e["target_key"] for e in out_edges}
            switch_config = dict(node["switch_config"] or {})
            switch_config.setdefault("default_label", "default")
            if switch_config["default_label"] not in mapping and out_edges:
                # fall back to the last edge as default if none explicitly labeled 'default'
                fallback_edge = out_edges[-1]
                mapping.setdefault(
                    switch_config["default_label"],
                    fallback_edge["label"] or fallback_edge["target_key"],
                )
                mapping[switch_config["default_label"]] = fallback_edge["target_key"]
            router = _make_router(key, switch_config, list(mapping.keys()))
            builder.add_conditional_edges(key, router, mapping)
        else:
            # plain edges — multiple outgoing edges here == automatic parallel fan-out
            for e in outgoing[key]:
                target = node_by_key.get(e["target_key"])
                if target and target["node_type"] == "switch":
                    builder.add_edge(key, e["target_key"])
                elif target:
                    builder.add_edge(key, e["target_key"])

    # entry points: any node with no incoming edges
    entry_nodes = [key for key, ins in incoming.items() if not ins]
    if not entry_nodes:
        raise ValueError("Workflow has no entry point — every node has an incoming edge (cycle?).")
    for key in entry_nodes:
        builder.add_edge(START, key)

    # exit points: any node with no outgoing edges (and not a switch, which always routes somewhere)
    exit_nodes = [
        key for key, node in node_by_key.items()
        if node["node_type"] != "switch" and not outgoing[key]
    ]
    for key in exit_nodes:
        builder.add_edge(key, END)

    return builder.compile()
