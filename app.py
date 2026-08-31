import streamlit as st
from dotenv import load_dotenv

load_dotenv()

import db
from ui import agents_page, tasks_page, workflow_page, run_page

from PIL import Image

icon_image = Image.open("assets/icon.png")
st.set_page_config(page_title="AI Studio", page_icon=icon_image, layout="wide")

db.init_db()

if "flow_state" not in st.session_state:
    from streamlit_flow.state import StreamlitFlowState
    st.session_state.flow_state = StreamlitFlowState(nodes=[], edges=[])

# ---------------------------------------------------------------- theme -----
# Black + orange, 3D "pressed" buttons. .streamlit/config.toml sets the base
# dark palette; this CSS layers on the tactile button/input styling that
# Streamlit's theme system alone can't do.
st.markdown(
    """
    <style>
    /* 3D pressable buttons everywhere (st.button, st.form_submit_button, download_button) */
    div.stButton > button,
    div.stDownloadButton > button,
    div[data-testid="stFormSubmitButton"] > button {
        background: linear-gradient(180deg, #ff9d4d 0%, #f97316 55%, #ea580c 100%);
        color: #14100b;
        border: none;
        border-radius: 10px;
        padding: 0.55em 1.4em;
        font-weight: 700;
        letter-spacing: 0.02em;
        box-shadow: 0 4px 0 #9a3412, 0 8px 14px rgba(0,0,0,0.45);
        transition: transform 0.06s ease, box-shadow 0.06s ease, filter 0.15s ease;
    }
    div.stButton > button:hover,
    div.stDownloadButton > button:hover,
    div[data-testid="stFormSubmitButton"] > button:hover {
        filter: brightness(1.08);
    }
    div.stButton > button:active,
    div.stDownloadButton > button:active,
    div[data-testid="stFormSubmitButton"] > button:active {
        transform: translateY(4px);
        box-shadow: 0 0px 0 #9a3412, 0 2px 6px rgba(0,0,0,0.45);
    }

    /* Secondary buttons (delete, etc.) — same 3D feel, muted dark-grey instead of orange */
    div.stButton > button[kind="secondary"] {
        background: linear-gradient(180deg, #3a3a3a 0%, #262626 55%, #1a1a1a 100%);
        color: #f5f5f5;
        box-shadow: 0 4px 0 #000000, 0 8px 14px rgba(0,0,0,0.45);
    }

    /* Cards (st.container(border=True)) — subtle orange edge glow */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-color: #3a1f0f !important;
        box-shadow: 0 2px 10px rgba(249, 115, 22, 0.08);
    }

    /* Sidebar accent */
    section[data-testid="stSidebar"] {
        border-right: 2px solid #f97316;
    }

    h1, h2, h3 { color: #ffffff; }

    /* ---------------------------------------------------------------
       Sidebar: full orange 3D embossed panel, white "popped" text,
       nav items that react to hover and click.
       --------------------------------------------------------------- */
    section[data-testid="stSidebar"] {
        background: linear-gradient(160deg, #ff9d4d 0%, #f97316 45%, #c2410c 100%);
        border-right: none;
        box-shadow: inset -6px 0 14px rgba(0,0,0,0.25), 6px 0 20px rgba(0,0,0,0.4);
    }

    /* All sidebar text: white with a dark drop-shadow so letters "pop" off the orange */
    section[data-testid="stSidebar"] * {
        color: #ffffff !important;
        text-shadow: 0 2px 0 rgba(0,0,0,0.35), 0 1px 3px rgba(0,0,0,0.4);
    }

    section[data-testid="stSidebar"] h1 {
        text-shadow: 0 3px 0 rgba(0,0,0,0.4), 0 4px 10px rgba(0,0,0,0.5);
        letter-spacing: 0.02em;
    }

    section[data-testid="stSidebar"] hr {
        border-color: rgba(255,255,255,0.35);
    }

        /* Sidebar nav buttons — force identical size regardless of label length */
    section[data-testid="stSidebar"] div.stButton > button {
        height: 48px;
        width: 100%;
        display: flex;
        align-items: center;
        justify-content: center;
        margin: 4px 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

import base64

with open("assets/icon.png", "rb") as f:
    icon_b64 = base64.b64encode(f.read()).decode()

st.sidebar.markdown(
    f"""
    <div style="display: flex; align-items: center; gap: 14px; margin-bottom: 4px;">
        <img src="data:image/png;base64,{icon_b64}" width="40" height="40" style="display:block;">
        <span style="font-size: 28px; font-weight: 700; color: white;
                      text-shadow: 0 2px 0 rgba(0,0,0,0.35), 0 1px 3px rgba(0,0,0,0.4);">
            AI Studio
        </span>
    </div>
    """,
    unsafe_allow_html=True,
)
st.sidebar.caption(" ")
PAGES = {
    "Agents": agents_page,
    "Tasks": tasks_page,
    "Skills": workflow_page,
    "Run": run_page,
}

if "nav_choice" not in st.session_state:
    st.session_state.nav_choice = "Agents"

for page_name in PAGES:
    is_active = st.session_state.nav_choice == page_name
    if st.sidebar.button(
        page_name,
        key=f"nav_{page_name}",
        use_container_width=True,
        type="primary" if is_active else "secondary",
    ):
        st.session_state.nav_choice = page_name
        st.rerun()


PAGES[st.session_state.nav_choice].render()