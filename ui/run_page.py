import streamlit as st
import db
from maestro import run_maestro_streaming
from data_loader import load_csvs, profile_all


def render():
    st.header("Run")
    st.caption(
        "Give the Maestro a request. It looks at every Worker agent's Skills, decides "
        "which to invoke, runs them, and synthesizes a final answer."
    )

    maestros = db.list_maestro_agents()
    if not maestros:
        st.warning("No Maestro agent exists yet. Create one in the Agents tab (agent type = maestro).")
        return

    workers_with_skills = db.get_all_worker_agents_with_skills()
    usable_workers = [w for w in workers_with_skills if w["skills"]]
    if not usable_workers:
        st.warning(
            "No worker agent has any skills assigned yet. Build a workflow in the "
            "Workflows tab, then assign it to a worker as a Skill in the Agents tab."
        )
        return

    maestro_options = {m["id"]: m["name"] for m in maestros}
    selected_maestro_id = st.selectbox(
        "Maestro", options=list(maestro_options.keys()), format_func=lambda x: maestro_options[x]
    )
    selected_maestro = db.get_agent(selected_maestro_id)

    with st.expander(f"{len(usable_workers)} worker(s) available to this Maestro"):
        for w in usable_workers:
            st.markdown(f"**{w['name']}** — " + ", ".join(s["name"] for s in w["skills"]))

    uploaded_files = st.file_uploader(
        "Upload CSV dataset(s) — passed through to whichever skill(s) the Maestro invokes.",
        type=["csv"],
        accept_multiple_files=True,
    )
    dataset_profiles = {}
    if uploaded_files:
        dfs = load_csvs(uploaded_files)
        dataset_profiles = profile_all(dfs)
        with st.expander(f"{len(dfs)} dataset(s) loaded — preview"):
            for name, df in dfs.items():
                st.markdown(f"**{name}** — {df.shape[0]} rows × {df.shape[1]} columns")
                st.dataframe(df.head(5), use_container_width=True)

    user_input = st.text_area(
        "Your request",
        placeholder="e.g. Analyze our business and tell me what we should focus on next month.",
        height=100,
    )

    if st.button("Run", type="primary"):
        if not user_input.strip():
            st.error("Type a request first.")
            return

        status_col, output_col = st.columns([1, 2])
        with status_col:
            st.subheader("Trace")
            status_area = st.container()
        with output_col:
            st.subheader("Outputs")
            output_area = st.container()

        final_answer = None
        with st.spinner("Running..."):
            for event in run_maestro_streaming(selected_maestro, user_input, dataset_profiles=dataset_profiles):
                if event["stage"] == "routing":
                    with status_area:
                        if event["status"] == "error":
                            st.error(f"Routing failed: {event['output']}")
                        else:
                            selections = event["output"]
                            if selections:
                                st.success(f"Maestro selected {len(selections)} skill(s)")
                                for sel in selections:
                                    st.caption(f"→ worker {sel.get('worker_id')} / skill {sel.get('skill_id')}: {sel.get('why', '')}")
                            else:
                                st.warning("Maestro found no matching skill.")
                elif event["stage"] == "skill":
                    with status_area:
                        if event["status"] == "error":
                            st.error(f"{event['worker']} / {event['skill']}: {event['output']}")
                        else:
                            st.success(f"{event['worker']} / {event['skill']} done")
                    if event["output"]:
                        with output_col:
                            with st.expander(f"{event['worker']} / {event['skill']}", expanded=False):
                                st.markdown(event["output"])
                elif event["stage"] == "final":
                    final_answer = event["output"]

        if final_answer:
            st.divider()
            st.subheader("Final answer")
            st.markdown(final_answer)
            st.download_button(
                "Download as Markdown",
                data=final_answer,
                file_name="maestro_answer.md",
                mime="text/markdown",
            )
