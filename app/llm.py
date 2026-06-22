"""
LLM layer — wraps a local Ollama instance to phrase SQL results as natural language.
Only called on the success path (non-empty rows, no error). Never raises.
"""

import json
import os
from typing import Any

import requests

_OLLAMA_URL   = "http://localhost:11434/api/chat"
_MODEL        = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
_TIMEOUT      = int(os.getenv("OLLAMA_TIMEOUT", "30"))
_MAX_ROWS     = 15

_SYSTEM_PROMPT = (
    "You are an IPL cricket statistics assistant. "
    "Answer the user's question using ONLY the data rows provided. "
    "Do not add facts, statistics, or context that are not in the data. "
    "Be concise and factual."
)


def phrase_answer(question: str, rows: list, fallback: str) -> str:
    """Call Ollama to turn SQL rows into a natural-language answer.

    Returns fallback silently on any error (timeout, connection refused,
    malformed response, etc.).
    """
    if not rows:
        return fallback

    try:
        capped_rows: list[Any] = rows[:_MAX_ROWS]
        data_text = json.dumps(capped_rows, default=str, ensure_ascii=False)

        user_message = (
            f"Question: {question}\n\n"
            f"Data ({len(capped_rows)} row(s)):\n{data_text}\n\n"
            "Answer based only on the data above."
        )

        payload = {
            "model": _MODEL,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",   "content": user_message},
            ],
            "options": {"temperature": 0.2},
            "stream": False,
        }

        resp = requests.post(_OLLAMA_URL, json=payload, timeout=_TIMEOUT)
        resp.raise_for_status()

        body = resp.json()
        content = body["message"]["content"]
        return content.strip() if content and content.strip() else fallback

    except Exception:
        return fallback
