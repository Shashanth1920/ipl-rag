import os
import sys
import streamlit as st

# Load .env BEFORE importing app modules so DB env vars are available
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "app"))

st.set_page_config(
    page_title="IPL Q&A",
    page_icon="🏏",
    layout="centered",
)

st.title("🏏 IPL Cricket Q&A")
st.caption("Ask anything about IPL matches, players, teams, and stats (2007–2026).")

# ── DB setup check ─────────────────────────────────────────────────────────────

def _env_file():
    return os.path.join(os.path.dirname(__file__), ".env")

def _write_env(host, port, dbname, user, password, use_llm, model):
    with open(_env_file(), "w") as f:
        f.write(f"DB_HOST={host}\n")
        f.write(f"DB_PORT={port}\n")
        f.write(f"DB_NAME={dbname}\n")
        f.write(f"DB_USER={user}\n")
        f.write(f"DB_PASSWORD={password}\n")
        f.write(f"USE_LLM={1 if use_llm else 0}\n")
        f.write(f"OLLAMA_MODEL={model}\n")
        f.write(f"OLLAMA_TIMEOUT=30\n")

if not os.path.exists(_env_file()) or not os.getenv("DB_PASSWORD"):
    st.warning("Database not configured. Fill in your PostgreSQL credentials to continue.")
    with st.form("db_setup"):
        host     = st.text_input("Host",     value="127.0.0.1")
        port     = st.number_input("Port",   value=5432, step=1)
        dbname   = st.text_input("Database", value="ipl")
        user     = st.text_input("User",     value="postgres")
        password = st.text_input("Password", type="password")
        use_llm  = st.checkbox("Use Ollama LLM for natural-language answers", value=True)
        model    = st.text_input("Ollama model", value="qwen2.5:3b")
        save     = st.form_submit_button("Save & connect", use_container_width=True)

    if save:
        if not password:
            st.error("Password is required.")
        else:
            _write_env(host, int(port), dbname, user, password, use_llm, model)
            st.success("Configuration saved. Reloading…")
            st.rerun()
    st.stop()

# ── Lazy import after env is loaded ────────────────────────────────────────────

try:
    from qa_engine import ask, QAResult  # type: ignore[import]
except Exception as e:
    st.error(f"Failed to connect to the database: {e}")
    st.info("Check your credentials in the `.env` file or delete it to reconfigure.")
    if st.button("Reconfigure"):
        os.remove(_env_file())
        st.rerun()
    st.stop()

# ── Q&A UI ─────────────────────────────────────────────────────────────────────

if "history" not in st.session_state:
    st.session_state.history = []

with st.form("question_form", clear_on_submit=True):
    question = st.text_input(
        "Your question",
        placeholder="e.g. How many runs did Virat Kohli score in 2016?",
        label_visibility="collapsed",
    )
    submitted = st.form_submit_button("Ask", use_container_width=True)

if submitted and question.strip():
    with st.spinner("Querying…"):
        result: QAResult = ask(question.strip())
    st.session_state.history.insert(0, result)

for result in st.session_state.history:
    with st.container():
        st.markdown(f"**Q:** {result.question}")
        st.success(result.answer)

        if result.error:
            st.error(f"Error: {result.error}")

        st.divider()

if not st.session_state.history:
    st.info("Type a question above and press **Ask** to get started.")
    st.markdown(
        """
**Example questions:**
- Who won IPL 2023?
- How many wickets did Jasprit Bumrah take in 2020?
- MI vs CSK all-time record
- Top scorer in IPL 2019
- Compare Kohli and Rohit batting stats
        """
    )

with st.sidebar:
    st.header("Settings")
    if st.button("Reconfigure database"):
        if os.path.exists(_env_file()):
            os.remove(_env_file())
        st.rerun()
