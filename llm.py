"""
llm.py — thin wrapper around ChatGroq so the rest of the app never
touches the LLM SDK directly. Swap providers here in one place if needed.
"""

import os
from langchain_groq import ChatGroq

# Models confirmed live on Groq as of writing. If a call 404s with
# "model does not exist", check console.groq.com/docs/models and update this list.
AVAILABLE_MODELS = [
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
]


def get_llm(model: str, temperature: float = 0.3):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Add it to your .env file before running agents."
        )
    return ChatGroq(model=model, temperature=temperature, api_key=api_key)


def run_agent(agent: dict, user_prompt: str) -> str:
    """
    agent: a dict from db.get_agent() — {name, model, system_prompt, temperature}
    Returns the raw text response.
    """
    llm = get_llm(agent["model"], agent["temperature"])
    messages = []
    if agent.get("system_prompt"):
        messages.append(("system", agent["system_prompt"]))
    messages.append(("user", user_prompt))
    result = llm.invoke(messages)
    return result.content
