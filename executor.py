"""
executor.py — runs a compiled LangGraph graph and yields per-node events
so the UI can render a live status panel (like a LangSmith trace list).
"""


def run_workflow_streaming(compiled_graph, input_text: str, dataset_profiles: dict = None):
    """
    Generator yielding dicts: {"node": str, "status": "running"|"done"|"error", "output": str|None}
    Final yield has node == "__final__" with the full end state.

    dataset_profiles: {csv_name: profile_text}, from data_loader.profile_all() —
    injected into every task's prompt so agents work with real data, not just instructions.
    """
    initial_state = {
        "inputs": {"text": input_text, "datasets": dataset_profiles or {}},
        "outputs": {},
        "log": [],
    }
    accumulated_outputs = {}

    try:
        for step in compiled_graph.stream(initial_state, stream_mode="updates"):
            for node_key, update in step.items():
                if node_key == "__interrupt__":
                    continue
                output = None
                if isinstance(update, dict):
                    outputs = update.get("outputs", {})
                    if node_key in outputs:
                        output = outputs[node_key]
                        accumulated_outputs[node_key] = output
                yield {"node": node_key, "status": "done", "output": output}
    except Exception as exc:  # surface the error to the UI instead of crashing the app
        yield {"node": "error", "status": "error", "output": str(exc)}
        return

    yield {"node": "__final__", "status": "done", "output": accumulated_outputs}
