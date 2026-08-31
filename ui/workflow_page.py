import streamlit as st
from streamlit_flow import streamlit_flow
from streamlit_flow.elements import StreamlitFlowNode, StreamlitFlowEdge
from streamlit_flow.state import StreamlitFlowState

import db

SWITCH_OPS = ["contains", "==", "!=", ">", "<", ">=", "<="]

# Black + orange theme, 3D "pressed pill" look. Applied both when a node is
# freshly added AND when a saved workflow is reloaded from the DB — style
# must be set in BOTH places or it reverts on reload (that was the bug).
TASK_STYLE = {
    "backgroundColor": "#1a1a1a",
    "color": "#ffffff",
    "border": "2px solid #f97316",
    "borderRadius": "9999px",
    "padding": "10px 22px",
    "fontWeight": "700",
    "fontSize": "14px",
    "boxShadow": "0 4px 0 #7c2d12, 0 6px 12px rgba(0,0,0,0.5)",
}
SWITCH_STYLE = {
    "backgroundColor": "#2a1608",
    "color": "#ffb37a",
    "border": "2px solid #fb923c",
    "borderRadius": "9999px",
    "padding": "10px 22px",
    "fontWeight": "700",
    "fontSize": "14px",
    "boxShadow": "0 4px 0 #7c2d12, 0 6px 12px rgba(0,0,0,0.5)",
}


def _sanitize_key(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text.strip().lower())


def _load_into_session(workflow_id):
    nodes_db, edges_db = db.load_workflow_graph(workflow_id)
    task_map = {t["id"]: t for t in db.list_tasks()}

    flow_nodes = []
    for n in nodes_db:
        if n["node_type"] == "task":
            task = task_map.get(n["task_id"])
            label = f"{task['name']}" if task else "⚠️ missing task"
        else:
            label = f"{n['node_key']}"
        node_style = TASK_STYLE if n["node_type"] == "task" else SWITCH_STYLE
        flow_nodes.append(
            StreamlitFlowNode(
                id=n["node_key"],
                pos=(n["pos_x"], n["pos_y"]),
                data={"content": label, "node_type": n["node_type"], "task_id": n["task_id"],
                      "switch_config": n["switch_config"]},
                node_type="default",
                connectable=True,
                draggable=True,
                style=dict(node_style),
            )
        )

    flow_edges = [
        StreamlitFlowEdge(
            id=f"{e['source_key']}->{e['target_key']}->{e['label'] or ''}",
            source=e["source_key"],
            target=e["target_key"],
            label=e["label"] or "",
            animated=True,
            marker_end={"type": "arrowclosed"},
        )
        for e in edges_db
    ]

    st.session_state.flow_state = StreamlitFlowState(nodes=flow_nodes, edges=flow_edges)
    st.session_state.loaded_workflow_id = workflow_id


def render():
    st.header("Workflows")
    st.caption(
        "Drag task nodes onto the canvas, connect them, and configure switch nodes for "
        "branching. A saved workflow can be assigned to a Worker agent as a Skill in the "
        "Agents tab — write a clear description below so the Maestro can pick it correctly."
    )

    workflows = db.list_workflows()

    col_a, col_b = st.columns([3, 1])
    with col_a:
        new_wf_name = st.text_input("New workflow name", key="new_wf_name", label_visibility="collapsed",
                                     placeholder="New workflow name...")
    with col_b:
        if st.button("Create workflow", use_container_width=True):
            if new_wf_name.strip():
                wf_id = db.create_workflow(new_wf_name.strip())
                st.session_state.selected_workflow_id = wf_id
                st.rerun()
        st.divider()
        
    with st.expander("Auto-generate a skill from a description"):
        st.caption(
            "Describe what this skill should accomplish — the planner picks from "
            "your EXISTING tasks and wires them into a graph automatically. It "
            "won't invent new tasks, only arrange what you've already built."
        )
        goal_text = st.text_area(
            "What should this skill do?",
            placeholder="e.g. Analyze sales, customer, and product data in "
            "parallel, detect anomalies, then produce a final report with "
            "recommendations.",
            key="auto_gen_goal",
        )
        new_wf_name_auto = st.text_input(
            "Name for the new skill", key="auto_gen_wf_name", placeholder="Auto-generated skill"
        )
        if st.button("Generate skill"):
            if not goal_text.strip():
                st.error("Describe what the skill should do first.")
            else:
                from workflow_planner import generate_workflow_plan
                try:
                    with st.spinner("Planning skill..."):
                        plan = generate_workflow_plan(goal_text, db.list_tasks())

                    wf_id = db.create_workflow(
                        new_wf_name_auto.strip() or "Auto-generated skill",
                        description=goal_text.strip(),
                    )

                    nodes_to_save = [
                        {
                            "node_key": n["key"], "node_type": "task", "task_id": n["task_id"],
                            "pos_x": 100 + 180 * (i % 4), "pos_y": 100 + 160 * (i // 4),
                            "switch_config": None,
                        }
                        for i, n in enumerate(plan["nodes"])
                    ]
                    edges_to_save = [
                        {"source_key": e["source"], "target_key": e["target"], "label": None}
                        for e in plan["edges"]
                    ]
                    db.save_workflow_graph(wf_id, nodes_to_save, edges_to_save)

                    st.session_state.selected_workflow_id = wf_id
                    st.session_state.pop("loaded_workflow_id", None)
                    st.success(f"Generated skill with {len(nodes_to_save)} nodes — scroll down to see it.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Couldn't generate a skill: {exc}")
    if not workflows:
        st.info("Create a workflow above to get started.")
        return

    wf_options = {w["id"]: w["name"] for w in workflows}
    selected_id = st.selectbox(
        "Select workflow",
        options=list(wf_options.keys()),
        format_func=lambda x: wf_options[x],
        index=list(wf_options.keys()).index(st.session_state.get("selected_workflow_id", workflows[0]["id"]))
        if st.session_state.get("selected_workflow_id", workflows[0]["id"]) in wf_options else 0,
    )
    st.session_state.selected_workflow_id = selected_id

    current_wf = db.get_workflow(selected_id)
    with st.expander("Skill description (shown to the Maestro when routing)", expanded=not current_wf.get("description")):
        new_desc = st.text_area(
            "What does this skill/workflow do?",
            value=current_wf.get("description", ""),
            placeholder="e.g. Analyzes sales, customer, and product CSVs in parallel, "
            "flags anomalies, and produces prioritized recommendations.",
            key=f"desc_{selected_id}",
        )
        if st.button("Save description", key=f"save_desc_{selected_id}"):
            db.update_workflow_meta(selected_id, current_wf["name"], new_desc)
            st.success("Saved.")
            st.rerun()

    if st.session_state.get("loaded_workflow_id") != selected_id:
        _load_into_session(selected_id)

    tasks = db.list_tasks()
    task_options = {t["id"]: t["name"] for t in tasks}

    # ---- toolbar: add nodes -------------------------------------------------

    
    with st.expander("Add a Task node"):
        if not tasks:
            st.warning("No tasks yet — create one in the Tasks tab first.")
        else:
            c1, c2 = st.columns([3, 1])
            with c1:
                chosen_task_id = st.selectbox(
                    "Task", options=list(task_options.keys()), format_func=lambda x: task_options[x],
                    key="add_task_select",
                )
            with c2:
                if st.button("Add to canvas"):
                    base_key = _sanitize_key(task_options[chosen_task_id])
                    existing_keys = {n.id for n in st.session_state.flow_state.nodes}
                    key = base_key
                    i = 2
                    while key in existing_keys:
                        key = f"{base_key}_{i}"
                        i += 1
                    new_node = StreamlitFlowNode(
                        id=key,
                        pos=(100 + 40 * len(existing_keys), 100 + 40 * len(existing_keys)),
                        data={"content": f"{task_options[chosen_task_id]}", "node_type": "task",
                              "task_id": chosen_task_id, "switch_config": None},
                        node_type="default",
                        connectable=True,
                         style=TASK_STYLE,
                    )
                    st.session_state.flow_state.nodes.append(new_node)
                    st.rerun()

    with st.expander("Add a Switch node (conditional branch)"):
        current_task_node_ids = [
            n.id for n in st.session_state.flow_state.nodes if n.data.get("node_type") == "task"
        ]
        if not current_task_node_ids:
            st.warning("Add at least one Task node to the canvas first — a switch checks a task's output.")
        else:
            switch_name = st.text_input("Switch node name", placeholder="e.g. route_on_anomaly", key="switch_name")
            check_node = st.selectbox("Check the output of node", options=current_task_node_ids, key="switch_check_node")
            if st.button("Add switch node"):
                key = _sanitize_key(switch_name) or f"switch_{len(st.session_state.flow_state.nodes)}"
                new_node = StreamlitFlowNode(
                    id=key,
                    pos=(300, 300),
                    data={"content": f"{key}", "node_type": "switch", "task_id": None,
                          "switch_config": {"check_node": check_node, "cases": [], "default_label": "default"}},
                    node_type="default",
                    connectable=True,
                    style=SWITCH_STYLE,
                )
                st.session_state.flow_state.nodes.append(new_node)
                st.rerun()

    # ---- configure existing switch nodes' cases -----------------------------
    switch_nodes = [n for n in st.session_state.flow_state.nodes if n.data.get("node_type") == "switch"]
    all_node_ids = [n.id for n in st.session_state.flow_state.nodes]
    if switch_nodes:
        with st.expander("Configure switch branches"):
            for sn in switch_nodes:
                st.markdown(f"**{sn.id}** — checks output of `{sn.data['switch_config'].get('check_node')}`")
                cfg = sn.data["switch_config"]
                cases = cfg.get("cases", [])
                for i, case in enumerate(cases):
                    st.caption(f"if {case['op']} '{case['value']}' → `{case['target']}`")
                cc1, cc2, cc3, cc4 = st.columns([2, 2, 3, 1])
                with cc1:
                    op = st.selectbox("op", SWITCH_OPS, key=f"op_{sn.id}", label_visibility="collapsed")
                with cc2:
                    val = st.text_input("value", key=f"val_{sn.id}", label_visibility="collapsed", placeholder="value")
                with cc3:
                    target_options = [nid for nid in all_node_ids if nid != sn.id]
                    target = st.selectbox("target", target_options, key=f"target_{sn.id}", label_visibility="collapsed")
                with cc4:
                    if st.button("Add", key=f"addcase_{sn.id}"):
                        cases.append({"op": op, "value": val, "target": target, "label": f"case_{len(cases)+1}"})
                        cfg["cases"] = cases
                        sn.data["switch_config"] = cfg
                        st.rerun()

                default_options = [nid for nid in all_node_ids if nid != sn.id]
                if default_options:
                    default_target = st.selectbox(
                        "Default (no case matches) →", default_options,
                        key=f"default_{sn.id}",
                    )
                    cfg["default_target"] = default_target
                    sn.data["switch_config"] = cfg
                st.divider()

    st.divider()

    # ---- canvas --------------------------------------------------------------
    new_state = streamlit_flow(
        key=f"flow_{selected_id}",
        state=st.session_state.flow_state,
        height=550,
        fit_view=True,
        show_controls=True,
        show_minimap=False,
        allow_new_edges=True,
        animate_new_edges=True,
        get_node_on_click=True,
        enable_node_menu=True,
        enable_edge_menu=True,
    )
    st.session_state.flow_state = new_state

    col_save, col_clear = st.columns([1, 1])
    with col_save:
        if st.button("Save workflow", type="primary", use_container_width=True):
            nodes_to_save = []
            for n in st.session_state.flow_state.nodes:
                nodes_to_save.append({
                    "node_key": n.id,
                    "node_type": n.data.get("node_type", "task"),
                    "task_id": n.data.get("task_id"),
                    "pos_x": n.position["x"],
                    "pos_y": n.position["y"],
                    "switch_config": n.data.get("switch_config"),
                })

            edges_to_save = []
            # plain edges drawn on canvas (task->task, task->switch, switch endpoints, etc.)
            for e in st.session_state.flow_state.edges:
                edges_to_save.append({
                    "source_key": e.source,
                    "target_key": e.target,
                    "label": e.label or None,
                })
            # switch case edges, derived from each switch node's configured cases + default
            for n in st.session_state.flow_state.nodes:
                if n.data.get("node_type") == "switch":
                    cfg = n.data.get("switch_config") or {}
                    for case in cfg.get("cases", []):
                        edges_to_save.append({
                            "source_key": n.id, "target_key": case["target"], "label": case["label"]
                        })
                    if cfg.get("default_target"):
                        edges_to_save.append({
                            "source_key": n.id, "target_key": cfg["default_target"], "label": "default"
                        })

            db.save_workflow_graph(selected_id, nodes_to_save, edges_to_save)
            st.success("Workflow saved.")

    with col_clear:
        if st.button(" Delete this workflow", use_container_width=True):
            db.delete_workflow(selected_id)
            st.session_state.pop("loaded_workflow_id", None)
            st.session_state.pop("selected_workflow_id", None)
            st.rerun()
