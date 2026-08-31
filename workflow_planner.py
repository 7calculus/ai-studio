"""
workflow_planner.py — generates an entire workflow graph (nodes + edges)
from a plain-English goal, by picking and arranging your EXISTING tasks
(which already carry their assigned agent + skills).

This doesn't invent new agents/tasks — it composes what you've already
built into a DAG. That's the "automation" layer on top of Agents/Skills/Tasks.
"""

import json
import re
from llm import get_llm

PLANNER_MODEL = "openai/gpt-oss-120b"


def _extract_json(text: str) -> dict:
    """Strip markdown code fences if the model wrapped its JSON in them."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"No JSON object found in planner response:\n{text}")
    return json.loads(match.group(0))


def _build_planner_prompt(goal: str, tasks: list) -> str:
    task_lines = []
    for t in tasks:
        agent_bit = f" (agent: {t.get('agent_name') or 'none'})"
        task_lines.append(f"- id={t['id']} | \"{t['name']}\"{agent_bit} — {t['instructions'][:150]}")
    tasks_block = "\n".join(task_lines) if task_lines else "(no tasks exist yet)"

    return f"""You are a workflow architect. Given a goal and a library of existing
tasks (each already bound to an agent with its own skills), design a workflow
graph that accomplishes the goal by selecting and connecting a SUBSET of these
tasks. Do not invent new tasks — only use the task ids listed below.

## Goal
{goal}

## Available tasks
{tasks_block}

## Rules
- Use 2 or more tasks if the goal warrants it, forming a real pipeline.
- Independent tasks that can run at the same time should be PARALLEL
  (multiple nodes with the same predecessor, all feeding into one later node).
- Sequential steps should chain one after another.
- Every node needs a unique short "key" (lowercase, underscores, no spaces).
- Respond with ONLY valid JSON, no prose, no markdown fences, in this exact shape:

{{
  "nodes": [
    {{"key": "some_key", "task_id": 3}},
    {{"key": "another_key", "task_id": 7}}
  ],
  "edges": [
    {{"source": "some_key", "target": "another_key"}}
  ]
}}
"""


def generate_workflow_plan(goal: str, tasks: list) -> dict:
    """
    tasks: list of dicts from db.list_tasks() — must include id, name,
           instructions, agent_name.
    Returns {"nodes": [{"key":..., "task_id":...}], "edges": [{"source":..., "target":...}]}
    Raises ValueError if the model's output can't be parsed or references
    a task_id that doesn't exist.
    """
    if not tasks:
        raise ValueError("No tasks exist yet — create some in the Tasks tab before auto-generating a workflow.")

    llm = get_llm(PLANNER_MODEL, temperature=0.2)
    prompt = _build_planner_prompt(goal, tasks)
    result = llm.invoke([("system", "You output only valid JSON, nothing else."), ("user", prompt)])
    plan = _extract_json(result.content)

    valid_ids = {t["id"] for t in tasks}
    for node in plan.get("nodes", []):
        if node["task_id"] not in valid_ids:
            raise ValueError(f"Planner referenced task_id {node['task_id']}, which doesn't exist.")

    if not plan.get("nodes"):
        raise ValueError("Planner returned an empty workflow — try rephrasing the goal.")

    return plan
