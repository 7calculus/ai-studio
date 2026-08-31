"""
db.py — SQLite persistence layer for the AI Studio.

Architecture (v2):
    agents          : two kinds —
                       'worker'  agents own one or more Skills (see below)
                       'maestro' agents own no skills; at run time they read
                                 every worker's skills and decide which to invoke
    tasks           : reusable units of work, each bound to one agent
    workflows       : a graph of task nodes (sequential/parallel/switch) —
                       THIS is what a "Skill" is. No separate skill storage;
                       a skill IS a saved workflow, just assigned to a worker.
    workflow_nodes / workflow_edges : the graph itself (unchanged from v1)
    worker_skills   : which workflows (skills) a given worker agent owns
"""

import sqlite3
import json
import time
from contextlib import contextmanager

DB_PATH = "studio.db"


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_conn():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _column_exists(conn, table, column):
    cols = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    return column in cols


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS agents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                model TEXT NOT NULL,
                system_prompt TEXT NOT NULL DEFAULT '',
                temperature REAL NOT NULL DEFAULT 0.3,
                agent_type TEXT NOT NULL DEFAULT 'worker',   -- 'worker' | 'maestro'
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                instructions TEXT NOT NULL DEFAULT '',
                agent_id INTEGER,
                created_at REAL NOT NULL,
                FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS workflows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS workflow_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow_id INTEGER NOT NULL,
                node_key TEXT NOT NULL,
                node_type TEXT NOT NULL,            -- 'task' | 'switch'
                task_id INTEGER,
                pos_x REAL NOT NULL DEFAULT 0,
                pos_y REAL NOT NULL DEFAULT 0,
                switch_config TEXT,                  -- JSON, only for node_type='switch'
                FOREIGN KEY (workflow_id) REFERENCES workflows(id) ON DELETE CASCADE,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS workflow_edges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow_id INTEGER NOT NULL,
                source_key TEXT NOT NULL,
                target_key TEXT NOT NULL,
                label TEXT,
                FOREIGN KEY (workflow_id) REFERENCES workflows(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS worker_skills (
                agent_id INTEGER NOT NULL,
                workflow_id INTEGER NOT NULL,
                PRIMARY KEY (agent_id, workflow_id),
                FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE,
                FOREIGN KEY (workflow_id) REFERENCES workflows(id) ON DELETE CASCADE
            );

            DROP TABLE IF EXISTS agent_skills;
            DROP TABLE IF EXISTS skills;
            """
        )
        # Migrations for DBs created before this version
        if not _column_exists(conn, "agents", "agent_type"):
            conn.execute("ALTER TABLE agents ADD COLUMN agent_type TEXT NOT NULL DEFAULT 'worker'")
        if not _column_exists(conn, "workflows", "description"):
            conn.execute("ALTER TABLE workflows ADD COLUMN description TEXT NOT NULL DEFAULT ''")


# ---------------------------------------------------------------- agents ----
def create_agent(name, model, system_prompt, temperature, agent_type="worker"):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO agents (name, model, system_prompt, temperature, agent_type, created_at) VALUES (?,?,?,?,?,?)",
            (name, model, system_prompt, temperature, agent_type, time.time()),
        )
        return cur.lastrowid


def list_agents():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM agents ORDER BY created_at")]


def list_worker_agents():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM agents WHERE agent_type='worker' ORDER BY created_at"
        )]


def list_maestro_agents():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM agents WHERE agent_type='maestro' ORDER BY created_at"
        )]


def get_agent(agent_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        return dict(r) if r else None


def update_agent(agent_id, name, model, system_prompt, temperature, agent_type):
    with get_conn() as conn:
        conn.execute(
            "UPDATE agents SET name=?, model=?, system_prompt=?, temperature=?, agent_type=? WHERE id=?",
            (name, model, system_prompt, temperature, agent_type, agent_id),
        )


def delete_agent(agent_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM agents WHERE id=?", (agent_id,))


# ----------------------------------------------------------------- tasks ----
def create_task(name, instructions, agent_id):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (name, instructions, agent_id, created_at) VALUES (?,?,?,?)",
            (name, instructions, agent_id, time.time()),
        )
        return cur.lastrowid


def list_tasks():
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT tasks.*, agents.name AS agent_name
               FROM tasks LEFT JOIN agents ON tasks.agent_id = agents.id
               ORDER BY tasks.created_at"""
        ).fetchall()
        return [dict(r) for r in rows]


def get_task(task_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return dict(r) if r else None


def update_task(task_id, name, instructions, agent_id):
    with get_conn() as conn:
        conn.execute(
            "UPDATE tasks SET name=?, instructions=?, agent_id=? WHERE id=?",
            (name, instructions, agent_id, task_id),
        )


def delete_task(task_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))


# ------------------------------------------------------------- workflows ----
# A "workflow" here doubles as a Skill once it's assigned to a worker agent
# (see worker_skills below) — same storage, same canvas builder, dual purpose.
def create_workflow(name, description=""):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO workflows (name, description, created_at) VALUES (?,?,?)",
            (name, description, time.time()),
        )
        return cur.lastrowid


def list_workflows():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM workflows ORDER BY created_at")]


def get_workflow(workflow_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM workflows WHERE id=?", (workflow_id,)).fetchone()
        return dict(r) if r else None


def update_workflow_meta(workflow_id, name, description):
    with get_conn() as conn:
        conn.execute(
            "UPDATE workflows SET name=?, description=? WHERE id=?",
            (name, description, workflow_id),
        )


def delete_workflow(workflow_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM workflow_nodes WHERE workflow_id=?", (workflow_id,))
        conn.execute("DELETE FROM workflow_edges WHERE workflow_id=?", (workflow_id,))
        conn.execute("DELETE FROM worker_skills WHERE workflow_id=?", (workflow_id,))
        conn.execute("DELETE FROM workflows WHERE id=?", (workflow_id,))


def save_workflow_graph(workflow_id, nodes, edges):
    with get_conn() as conn:
        conn.execute("DELETE FROM workflow_nodes WHERE workflow_id=?", (workflow_id,))
        conn.execute("DELETE FROM workflow_edges WHERE workflow_id=?", (workflow_id,))
        for n in nodes:
            conn.execute(
                """INSERT INTO workflow_nodes
                   (workflow_id, node_key, node_type, task_id, pos_x, pos_y, switch_config)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    workflow_id,
                    n["node_key"],
                    n["node_type"],
                    n.get("task_id"),
                    n.get("pos_x", 0),
                    n.get("pos_y", 0),
                    json.dumps(n["switch_config"]) if n.get("switch_config") else None,
                ),
            )
        for e in edges:
            conn.execute(
                "INSERT INTO workflow_edges (workflow_id, source_key, target_key, label) VALUES (?,?,?,?)",
                (workflow_id, e["source_key"], e["target_key"], e.get("label")),
            )


def load_workflow_graph(workflow_id):
    with get_conn() as conn:
        node_rows = conn.execute(
            "SELECT * FROM workflow_nodes WHERE workflow_id=?", (workflow_id,)
        ).fetchall()
        edge_rows = conn.execute(
            "SELECT * FROM workflow_edges WHERE workflow_id=?", (workflow_id,)
        ).fetchall()

    nodes = []
    for r in node_rows:
        d = dict(r)
        d["switch_config"] = json.loads(d["switch_config"]) if d["switch_config"] else None
        nodes.append(d)
    edges = [dict(r) for r in edge_rows]
    return nodes, edges


# ---------------------------------------------------------- worker skills ----
# Which skill-graphs (workflows) a given Worker agent owns. A Maestro agent
# never appears here — it doesn't own skills, it invokes workers that do.
def set_worker_skills(agent_id, workflow_ids):
    """Full overwrite of a worker agent's assigned skills (workflows)."""
    with get_conn() as conn:
        conn.execute("DELETE FROM worker_skills WHERE agent_id=?", (agent_id,))
        for wid in workflow_ids:
            conn.execute(
                "INSERT OR IGNORE INTO worker_skills (agent_id, workflow_id) VALUES (?,?)",
                (agent_id, wid),
            )


def get_worker_skills(agent_id):
    """Returns the list of workflow dicts (skills) this worker agent owns."""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT workflows.* FROM workflows
               JOIN worker_skills ON workflows.id = worker_skills.workflow_id
               WHERE worker_skills.agent_id = ?
               ORDER BY workflows.created_at""",
            (agent_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_worker_agents_with_skills():
    """Every worker agent, each with its list of assigned skill-workflows.
    This is exactly what the Maestro needs to see in order to route a request."""
    workers = list_worker_agents()
    for w in workers:
        w["skills"] = get_worker_skills(w["id"])
    return workers
