import streamlit as st
import db
from llm import AVAILABLE_MODELS


def render():
    st.header("Agents")
    st.caption(
        "Two kinds of agent. A **Worker** owns one or more Skills (each skill is a "
        "task-node graph you build in the Workflows tab). A **Maestro** owns no skills "
        "itself — at run time it looks at every worker's skills and decides which to invoke."
    )

    with st.expander("Create a new agent", expanded=len(db.list_agents()) == 0):
        with st.form("create_agent_form", clear_on_submit=True):
            name = st.text_input("Agent name", placeholder="e.g. Sales Worker, or Maestro")
            agent_type = st.radio(
                "Agent type", ["worker", "maestro"], horizontal=True,
                help="Worker = does the actual work via assigned skills. "
                     "Maestro = orchestrates workers, doesn't hold skills itself.",
            )
            model = st.selectbox("Model (Groq)", AVAILABLE_MODELS)
            system_prompt = st.text_area(
                "System prompt",
                placeholder=(
                    "You are a meticulous sales data analyst..."
                    if agent_type == "worker" else
                    "You are the orchestrator. Read each worker's skills carefully and "
                    "pick the ones that genuinely fit the user's request..."
                ),
                height=100,
            )
            temperature = st.slider("Temperature", 0.0, 1.0, 0.3, 0.05)
            submitted = st.form_submit_button("Create agent")
            if submitted:
                if not name.strip():
                    st.error("Agent needs a name.")
                else:
                    db.create_agent(name.strip(), model, system_prompt, temperature, agent_type)
                    st.success(f"Created {agent_type} agent '{name}'")
                    st.rerun()

    st.divider()
    agents = db.list_agents()
    if not agents:
        st.info("No agents yet — create one above.")
        return

    all_skills = db.list_workflows()
    skill_options = {s["id"]: s["name"] for s in all_skills}

    maestros = [a for a in agents if a["agent_type"] == "maestro"]
    workers = [a for a in agents if a["agent_type"] == "worker"]

    if maestros:
        st.subheader("Maestro")
        for agent in maestros:
            _render_agent_card(agent, skill_options, is_worker=False)

    st.subheader("Workers")
    if not workers:
        st.info("No worker agents yet.")
    for agent in workers:
        _render_agent_card(agent, skill_options, is_worker=True)


def _render_agent_card(agent, skill_options, is_worker):
    with st.container(border=True):
        col1, col2 = st.columns([4, 1])
        with col1:
            st.markdown(f"**{agent['name']}**  ·  `{agent['model']}`  ·  temp {agent['temperature']}")
            if agent["system_prompt"]:
                st.caption(agent["system_prompt"][:200] + ("..." if len(agent["system_prompt"]) > 200 else ""))
            if is_worker:
                assigned = db.get_worker_skills(agent["id"])
                if assigned:
                    st.caption("Skills: " + ", ".join(s["name"] for s in assigned))
                else:
                    st.caption("⚠️ No skills assigned yet — this worker can't be used by a Maestro.")
        with col2:
            if st.button("Delete", key=f"del_agent_{agent['id']}", use_container_width=True):
                db.delete_agent(agent["id"])
                st.rerun()

        with st.expander("Edit"):
            with st.form(f"edit_agent_{agent['id']}"):
                new_name = st.text_input("Name", value=agent["name"])
                new_type = st.radio(
                    "Agent type", ["worker", "maestro"], horizontal=True,
                    index=0 if agent["agent_type"] == "worker" else 1,
                    key=f"type_{agent['id']}",
                )
                new_model = st.selectbox(
                    "Model", AVAILABLE_MODELS,
                    index=AVAILABLE_MODELS.index(agent["model"]) if agent["model"] in AVAILABLE_MODELS else 0,
                    key=f"model_{agent['id']}",
                )
                new_prompt = st.text_area("System prompt", value=agent["system_prompt"], height=100, key=f"prompt_{agent['id']}")
                new_temp = st.slider("Temperature", 0.0, 1.0, agent["temperature"], 0.05, key=f"temp_{agent['id']}")

                selected_skill_ids = []
                if new_type == "worker":
                    if skill_options:
                        current_skill_ids = [s["id"] for s in db.get_worker_skills(agent["id"])]
                        selected_skill_ids = st.multiselect(
                            "Skills (workflow graphs this worker can run)",
                            options=list(skill_options.keys()),
                            default=[sid for sid in current_skill_ids if sid in skill_options],
                            format_func=lambda x: skill_options[x],
                            key=f"skills_{agent['id']}",
                        )
                    else:
                        st.caption("No skill graphs exist yet — build one in the Workflows tab first.")
                else:
                    st.caption("Maestro agents don't hold skills directly.")

                if st.form_submit_button("Save changes"):
                    db.update_agent(agent["id"], new_name.strip(), new_model, new_prompt, new_temp, new_type)
                    if new_type == "worker":
                        db.set_worker_skills(agent["id"], selected_skill_ids)
                    else:
                        db.set_worker_skills(agent["id"], [])  # clear if converted to maestro
                    st.success("Saved.")
                    st.rerun()
