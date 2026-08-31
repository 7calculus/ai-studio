import streamlit as st
import db


def render():
    st.header("Tasks (Skills)")
    st.caption(
        "A task is a reusable unit of work: instructions + the agent that carries them out. "
        "Drop tasks onto a workflow canvas to build a pipeline."
    )

    agents = db.list_agents()
    if not agents:
        st.warning("Create at least one agent first (see the Agents tab) before adding tasks.")
        return

    agent_options = {a["id"]: f"{a['name']} ({a['model']})" for a in agents}

    with st.expander("Create a new task", expanded=len(db.list_tasks()) == 0):
        with st.form("create_task_form", clear_on_submit=True):
            name = st.text_input("Task name", placeholder="e.g. Analyze sales trends")
            instructions = st.text_area(
                "Instructions",
                placeholder="Analyze the sales data. Identify growth/decline trends and cite specific numbers.",
                height=120,
            )
            agent_id = st.selectbox(
                "Agent", options=list(agent_options.keys()), format_func=lambda x: agent_options[x]
            )
            submitted = st.form_submit_button("Create task")
            if submitted:
                if not name.strip():
                    st.error("Task needs a name.")
                else:
                    db.create_task(name.strip(), instructions, agent_id)
                    st.success(f"Created task '{name}'")
                    st.rerun()

    st.divider()
    tasks = db.list_tasks()
    if not tasks:
        st.info("No tasks yet — create one above.")
        return

    for task in tasks:
        with st.container(border=True):
            col1, col2 = st.columns([4, 1])
            with col1:
                agent_label = task["agent_name"] or "no agent assigned"
                st.markdown(f"**{task['name']}**  ·  agent: {agent_label}")
                if task["instructions"]:
                    st.caption(task["instructions"][:200] + ("..." if len(task["instructions"]) > 200 else ""))
            with col2:
                if st.button("Delete", key=f"del_task_{task['id']}", use_container_width=True):
                    db.delete_task(task["id"])
                    st.rerun()

            with st.expander("Edit"):
                with st.form(f"edit_task_{task['id']}"):
                    new_name = st.text_input("Name", value=task["name"])
                    new_instructions = st.text_area("Instructions", value=task["instructions"], height=120)
                    current_agent_id = task["agent_id"] if task["agent_id"] in agent_options else list(agent_options.keys())[0]
                    new_agent_id = st.selectbox(
                        "Agent",
                        options=list(agent_options.keys()),
                        format_func=lambda x: agent_options[x],
                        index=list(agent_options.keys()).index(current_agent_id),
                        key=f"agent_select_{task['id']}",
                    )
                    if st.form_submit_button("Save changes"):
                        db.update_task(task["id"], new_name.strip(), new_instructions, new_agent_id)
                        st.success("Saved.")
                        st.rerun()
