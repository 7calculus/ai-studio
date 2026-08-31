"""
maestro.py — the orchestration layer. A Maestro agent looks at every Worker
agent and the Skills (workflow graphs) each one owns, decides which
worker(s)/skill(s) best answer the user's input, runs those skill-graphs
(via the existing graph_compiler/executor machinery — nothing new needed
there, a Skill IS a Workflow), then synthesizes a final answer from
whatever those skill-graphs produced.

This is a generator (like executor.run_workflow_streaming) so the Run page
can render a live trace: routing decision -> each skill executing -> final
synthesized answer.
"""

import json
import re

import db
from llm import run_agent
from graph_compiler import compile_workflow


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON object found in Maestro's routing response:\n{text}")
    return json.loads(match.group(0))


def _build_routing_prompt(user_input: str, workers: list, dataset_names: list) -> str:
    worker_lines = []
    for w in workers:
        skill_lines = [f'    - skill_id={s["id"]} "{s["name"]}" — {s["description"] or "(no description)"}'
                        for s in w["skills"]]
        skills_block = "\n".join(skill_lines) if skill_lines else "    (no skills assigned — cannot be used)"
        worker_lines.append(f'- worker_id={w["id"]} "{w["name"]}" — {w["system_prompt"][:150]}\n{skills_block}')
    workers_block = "\n".join(worker_lines) if worker_lines else "(no worker agents exist)"

    datasets_line = f"Datasets available this run: {dataset_names}" if dataset_names else "No datasets uploaded this run."

    return f"""You are the orchestrator ("Maestro") for a team of worker AI agents.
Each worker owns one or more Skills (a skill is a multi-step task pipeline).
Given the user's request, decide which worker(s) and which of their specific
skill(s) should run to produce the answer. You may select more than one if
the request genuinely needs multiple skills; don't over-select.

## User request
{user_input}

{datasets_line}

## Available workers and their skills
{workers_block}

## Respond with ONLY valid JSON, no prose, in this exact shape:
{{
  "selections": [
    {{"worker_id": 1, "skill_id": 3, "why": "one short phrase"}}
  ]
}}
If nothing fits, return {{"selections": []}}.
"""


def run_maestro_streaming(maestro_agent: dict, user_input: str, dataset_profiles: dict = None):
    """
    Generator yielding dicts:
      {"stage": "routing", "status": "done", "output": <selections list>}
      {"stage": "skill", "worker": str, "skill": str, "status": "done"|"error", "output": str}
      {"stage": "final", "status": "done", "output": str}
    """
    dataset_profiles = dataset_profiles or {}
    workers = db.get_all_worker_agents_with_skills()

    # ---- 1. routing: ask the Maestro which worker(s)/skill(s) to invoke ----
    routing_prompt = _build_routing_prompt(user_input, workers, list(dataset_profiles.keys()))
    try:
        routing_raw = run_agent(maestro_agent, routing_prompt)
        plan = _extract_json(routing_raw)
        selections = plan.get("selections", [])
    except Exception as exc:
        yield {"stage": "routing", "status": "error", "output": f"Routing failed: {exc}"}
        return

    yield {"stage": "routing", "status": "done", "output": selections}

    if not selections:
        yield {"stage": "final", "status": "done",
               "output": "The Maestro didn't find any worker skill suited to this request."}
        return

    # ---- 2. run each selected skill-graph (skill == a saved workflow) ----
    tasks_by_id = {t["id"]: t for t in db.list_tasks()}
    agents_by_id = {a["id"]: a for a in db.list_agents()}
    workers_by_id = {w["id"]: w for w in workers}

    skill_results = []  # (worker_name, skill_name, output_text)
    for sel in selections:
        worker = workers_by_id.get(sel.get("worker_id"))
        skill_row = db.get_workflow(sel.get("skill_id"))
        worker_name = worker["name"] if worker else f"worker_{sel.get('worker_id')}"
        skill_name = skill_row["name"] if skill_row else f"skill_{sel.get('skill_id')}"

        if not worker or not skill_row:
            yield {"stage": "skill", "worker": worker_name, "skill": skill_name,
                   "status": "error", "output": "Referenced worker or skill no longer exists."}
            continue

        try:
            nodes, edges = db.load_workflow_graph(skill_row["id"])
            if not nodes:
                raise ValueError("This skill has an empty graph — add task nodes to it in the Workflows tab.")
            graph = compile_workflow(nodes, edges, tasks_by_id, agents_by_id)
            final_state = graph.invoke({
                "inputs": {"text": user_input, "datasets": dataset_profiles},
                "outputs": {},
                "log": [],
            })
            leaf_keys = {n["node_key"] for n in nodes} - {e["source_key"] for e in edges}
            leaf_texts = [final_state["outputs"][k] for k in leaf_keys if k in final_state["outputs"]]
            output_text = "\n\n".join(leaf_texts) if leaf_texts else json.dumps(final_state["outputs"])

            skill_results.append((worker_name, skill_name, output_text))
            yield {"stage": "skill", "worker": worker_name, "skill": skill_name,
                   "status": "done", "output": output_text}
        except Exception as exc:
            yield {"stage": "skill", "worker": worker_name, "skill": skill_name,
                   "status": "error", "output": str(exc)}

    if not skill_results:
        yield {"stage": "final", "status": "done",
               "output": "None of the selected skills produced usable output."}
        return

    # ---- 3. synthesize a final answer from everything the skills produced ----
    synthesis_context = "\n\n".join(
        f"--- {w} / {s} ---\n{out}" for w, s, out in skill_results
    )
    synthesis_prompt = f"""Original user request:
{user_input}

Your worker agents ran the following skills and produced these results:

{synthesis_context}

Write the final answer to the user, synthesizing the above into one clear
response. Don't just concatenate — actually integrate the findings.
"""
    try:
        final_answer = run_agent(maestro_agent, synthesis_prompt)
    except Exception as exc:
        final_answer = f"(Synthesis step failed: {exc})\n\nRaw results:\n{synthesis_context}"

    yield {"stage": "final", "status": "done", "output": final_answer}
