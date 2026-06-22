"""
Step 7 — Unified QA Pipeline.
Input:  natural language question (str)
Output: QAResult(question, route, query, answer, latency_ms, error)
No embeddings. No vector DB.
Optional local Ollama LLM for natural-language phrasing (USE_LLM env var).
"""

import re
import time
import os
from dataclasses import dataclass
from typing import Optional

import sys
sys.path.insert(0, os.path.dirname(__file__))

from router import route as _route, RouteResult
from query_engine import execute as _execute, QueryResult
from llm import phrase_answer as _phrase_answer

USE_LLM = os.getenv("USE_LLM", "1") == "1"

_FALLBACK     = "I don't have enough structured IPL data to answer."
_OUT_OF_RANGE = "No IPL data available for that season."
_MIN_CONFIDENCE = 0.20

_YEAR_ANY = re.compile(r'\b(\d{4})\b')

# Matches 4-digit numbers that are stat quantities, not season years.
# Covers "2000 runs", "scored 2000", "hit 2000 runs", etc.
_QUANTITY_NUMBER = re.compile(
    r'\b\d{4}\s+(?:runs?|wickets?|matches?|balls?|sixes?|fours?|centuries|fifties|overs?)\b'
    r'|\b(?:scored?|hit|made|conceded?|accumulated?|smashed?|took)\s+\d{4}\b',
    re.IGNORECASE,
)


def _bad_year(text: str) -> bool:
    """True if the question contains a season-context year outside 2007-2026.

    Numbers that are clearly stat quantities (e.g. "2000 runs") are not
    treated as year references and are skipped.
    """
    quantity_starts: set = set()
    for m in _QUANTITY_NUMBER.finditer(text):
        inner = re.search(r'\d{4}', m.group())
        if inner:
            quantity_starts.add(m.start() + inner.start())

    for m in _YEAR_ANY.finditer(text):
        if m.start() in quantity_starts:
            continue
        y = int(m.group(1))
        if 1800 <= y <= 2100 and not (2007 <= y <= 2026):
            return True
    return False


@dataclass
class QAResult:
    question: str
    route: dict
    query: str
    answer: str
    latency_ms: float
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "question":   self.question,
            "route":      self.route,
            "query":      self.query,
            "answer":     self.answer,
            "latency_ms": self.latency_ms,
            "error":      self.error,
        }


def ask(question: str) -> QAResult:
    """
    Route, execute, and format a single IPL question.

    Returns QAResult with:
      - answer: human-readable string (or _FALLBACK on failure)
      - route:  RouteResult.to_dict()
      - query:  SQL string (empty on route/build failure)
      - latency_ms: end-to-end wall-clock time
      - error:  set on exceptions; None on clean paths (including empty results)
    """
    t0 = time.time()

    # ── 0. Year range guard ───────────────────────────────────────────────────
    if _bad_year(question.strip()):
        lat = round((time.time() - t0) * 1000, 1)
        return QAResult(
            question=question,
            route={},
            query="",
            answer=_OUT_OF_RANGE,
            latency_ms=lat,
        )

    # ── 1. Route ──────────────────────────────────────────────────────────────
    try:
        rr: RouteResult = _route(question.strip())
    except Exception as exc:
        lat = round((time.time() - t0) * 1000, 1)
        return QAResult(
            question=question,
            route={},
            query="",
            answer=_FALLBACK,
            latency_ms=lat,
            error=f"route error: {exc}",
        )

    if rr.confidence < _MIN_CONFIDENCE:
        lat = round((time.time() - t0) * 1000, 1)
        return QAResult(
            question=question,
            route=rr.to_dict(),
            query="",
            answer=_FALLBACK,
            latency_ms=lat,
        )

    # ── 2. Execute ────────────────────────────────────────────────────────────
    try:
        qr: QueryResult = _execute(rr)
    except Exception as exc:
        lat = round((time.time() - t0) * 1000, 1)
        return QAResult(
            question=question,
            route=rr.to_dict(),
            query="",
            answer=_FALLBACK,
            latency_ms=lat,
            error=f"execute error: {exc}",
        )

    if qr.error:
        lat = round((time.time() - t0) * 1000, 1)
        return QAResult(
            question=question,
            route=rr.to_dict(),
            query=qr.query,
            answer=_FALLBACK,
            latency_ms=lat,
            error=qr.error,
        )

    lat = round((time.time() - t0) * 1000, 1)

    if not qr.rows:
        return QAResult(
            question=question,
            route=rr.to_dict(),
            query=qr.query,
            answer="No data found for that query.",
            latency_ms=lat,
        )

    answer = qr.answer
    if USE_LLM:
        answer = _phrase_answer(question, qr.rows, qr.answer)

    return QAResult(
        question=question,
        route=rr.to_dict(),
        query=qr.query,
        answer=answer,
        latency_ms=lat,
    )


# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("IPL QA — type your question and press Enter. Type 'exit' to quit.\n")
    while True:
        try:
            q = input("Question: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            continue
        if q.lower() in ("exit", "quit"):
            break
        r = ask(q)
        print(f"\nAnswer  : {r.answer}")
        if r.error:
            print(f"Error   : {r.error}")
        print()
