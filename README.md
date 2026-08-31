# AI Studio

A self-hosted, no-code visual builder for LangGraph agentic workflows — your own
mini Mastra AI / LangSmith Studio, running locally with Streamlit + Groq.

Create **Agents** (a model + system prompt), assemble them into **Tasks**
(reusable units of work), then wire tasks together on a drag-and-drop
**Workflow** canvas — sequential chains, parallel fan-out/fan-in, and
conditional branches via **Switch** nodes. Hit **Run** to execute the
compiled LangGraph graph and watch each node complete live.

## Setup

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your [Groq API key](https://console.groq.com/keys):

```bash
cp .env.example .env
```

## Run

```bash
streamlit run app.py
```

Opens at `http://localhost:8501`. All data (agents/tasks/workflows) is stored
locally in `studio.db` (SQLite) — nothing leaves your machine except the
actual LLM calls to Groq.

## How to use it

1. **Agents tab** — create at least one agent (pick a Groq model, write a
   system prompt).
2. **Tasks tab** — create tasks: instructions + which agent runs them.
3. **Workflows tab**:
   - Create a new workflow.
   - Use "➕ Add a Task node" to drop tasks onto the canvas.
   - Drag from one node's edge to another to connect them. Multiple outgoing
     connections from one node = automatic parallel fan-out. Multiple
     incoming connections into one node = automatic fan-in (that node waits
     for all of them).
   - For conditional branching, use "➕ Add a Switch node" — pick which
     task's output to check, then define cases (`contains` / `==` / `>` /
     etc.) each pointing at a target node, plus a default fallback target.
     (Configure switch branches via the form in "⚙️ Configure switch
     branches" — not by dragging connections out of the switch node itself.)
   - Click **💾 Save workflow**.
4. **Run tab** — pick a workflow, type an input, hit Run. Each node's
   completion appears live in the Trace panel; outputs stream into the
   Outputs panel as they finish. The final leaf node's output is shown as
   the result, and the full trace is downloadable as Markdown.

## Architecture

```
app.py                 — Streamlit entry point, sidebar nav
db.py                  — SQLite persistence (agents, tasks, workflows, nodes, edges)
llm.py                 — Groq/ChatGroq wrapper
graph_compiler.py       — translates a saved visual workflow into a real
                          LangGraph StateGraph (the core "no-code → code" step)
executor.py             — streams the compiled graph node-by-node for the live UI
ui/
  agents_page.py
  tasks_page.py
  workflow_page.py      — the drag-and-drop canvas (streamlit-flow-component)
  run_page.py           — execution + live trace panel
```

### How the visual graph becomes a real LangGraph graph

Every workflow node writes its result into a shared `outputs` dict keyed by
node name — that's what lets any task's prompt automatically include every
prior step's output as context (no manual field-mapping required). Nodes
with no incoming edges become entry points (fanned out from `START`); nodes
with no outgoing edges connect to `END`. A node with two or more outgoing
edges is automatically a parallel fan-out in LangGraph — no special
configuration needed. Switch nodes compile to `add_conditional_edges`, with
their cases evaluated against the specified upstream node's text output at
runtime.

## Known limitations (v1)

- Switch-node branches are configured via a form, not by dragging edges out
  of the switch node — dragging a manual edge out of a switch node will
  still be saved, but won't participate in the actual branching logic.
- Switch conditions compare against raw LLM text output (`contains`, `==`,
  numeric comparisons via best-effort `float()` parsing) — for reliable
  numeric branching, prompt the task's agent to output a clean number/label
  as the last line of its response.
- No cycle/loop support yet (e.g., "retry until reviewer approves") — every
  node must be reachable from `START` with no cycles.
- Single-user, local only. For multi-user or deployed use you'd want to swap
  SQLite for a real database and add auth.

## Recreating the CSV Analyst project in this tool

The original hand-coded `csv-analyst-agent` project (Orchestrator → Sales/
Customer/Product agents in parallel → Anomaly agent → Recommendation agent →
Report agent) is a good first test: create 6 agents/tasks matching those
roles, wire them up with the same fan-out/fan-in shape on the canvas, save,
and run — the output should match what the original script produced.
