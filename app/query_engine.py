"""
Step 6 — SQL Execution Layer.
Input:  RouteResult from router.py
Output: QueryResult(query, rows, answer, latency_ms, error)
Rule-based SQL templates only. No LLM.
"""

import time
from dataclasses import dataclass, field
from typing import Optional

import psycopg2
from psycopg2 import pool as _pg_pool

import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from router import RouteResult, route

# ── DB config ─────────────────────────────────────────────────────────────────

def _DB():
    return dict(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "ipl"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", ""),
    )

_pool = None

def _get_pool():
    global _pool
    if _pool is None:
        _pool = _pg_pool.SimpleConnectionPool(minconn=1, maxconn=10, **_DB())
    return _pool


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass
class QueryResult:
    query: str
    rows: list
    answer: str
    latency_ms: float = 0.0
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "query":      self.query,
            "rows":       self.rows,
            "answer":     self.answer,
            "latency_ms": self.latency_ms,
            "error":      self.error,
        }


# ── Season normalisation ───────────────────────────────────────────────────────
# CricSheet stores some seasons as cross-year strings (e.g. "2020/21").
# Users always type the prominent calendar year ("2020", "2010", "2008").

_SEASON_MAP: dict = {
    "2007": "2007/08",   # inaugural season ran in 2008; labeled 2007/08 in source
    "2008": "2007/08",
    "2010": "2009/10",   # CLT20/IPL season labeled 2009/10
    "2020": "2020/21",   # IPL 2020 held in UAE; labeled 2020/21 in source
}


def _norm_season(season: str | None) -> str | None:
    if season is None:
        return None
    return _SEASON_MAP.get(season, season)


# ── Metric → ORDER BY maps ────────────────────────────────────────────────────

_BATTING_ORDER: dict = {
    "sixes":       "sixes DESC",
    "fours":       "fours DESC",
    "strike_rate": "strike_rate DESC",
    "average":     "average DESC",
    "runs":        "runs DESC",
}

_BOWLING_ORDER: dict = {
    "economy": "economy ASC",   # lower is better
    "wickets": "wickets DESC",
}


# ── SQL builders ──────────────────────────────────────────────────────────────

def _build_winner_lookup(ents: dict) -> tuple:
    teams  = ents.get("teams", [])
    season = _norm_season(ents.get("season"))
    conds, params = [], []

    if len(teams) >= 2:
        t1, t2 = teams[0], teams[1]
        conds.append("((team1 = %s AND team2 = %s) OR (team1 = %s AND team2 = %s))")
        params += [t1, t2, t2, t1]
    elif len(teams) == 1:
        t = teams[0]
        conds.append("(team1 = %s OR team2 = %s)")
        params += [t, t]

    if season:
        conds.append("season = %s")
        params.append(season)

    where = " AND ".join(conds) if conds else "TRUE"
    sql = (
        f"SELECT date, team1, team2, winner, venue, player_of_match\n"
        f"FROM matches\n"
        f"WHERE {where}\n"
        f"ORDER BY date DESC\n"
        f"LIMIT 10"
    )
    return sql, params


def _build_batting_stats(ents: dict) -> tuple:
    players = ents.get("players", [])
    season  = _norm_season(ents.get("season"))
    conds, params = [], []

    if players:
        conds.append("player = ANY(%s)")
        params.append(players)
    if season:
        conds.append("season = %s")
        params.append(season)

    where    = " AND ".join(conds) if conds else "TRUE"
    metric   = ents.get("batting_metric", "runs")
    order_by = _BATTING_ORDER.get(metric, "runs DESC")
    sql = (
        f"SELECT player, season, runs, innings, balls, fours, sixes, strike_rate, average\n"
        f"FROM player_batting_stats\n"
        f"WHERE {where}\n"
        f"ORDER BY {order_by}\n"
        f"LIMIT 10"
    )
    return sql, params


def _build_bowling_stats(ents: dict) -> tuple:
    players = ents.get("players", [])
    season  = _norm_season(ents.get("season"))
    conds, params = [], []

    if players:
        conds.append("bowler = ANY(%s)")
        params.append(players)
    if season:
        conds.append("season = %s")
        params.append(season)

    where    = " AND ".join(conds) if conds else "TRUE"
    metric   = ents.get("bowling_metric", "wickets")
    order_by = _BOWLING_ORDER.get(metric, "wickets DESC")
    sql = (
        f"SELECT bowler, season, wickets, balls, runs_conceded, economy, matches\n"
        f"FROM player_bowling_stats\n"
        f"WHERE {where}\n"
        f"ORDER BY {order_by}\n"
        f"LIMIT 10"
    )
    return sql, params


def _build_season_awards(ents: dict) -> tuple:
    season = _norm_season(ents.get("season"))
    if season:
        sql = (
            "SELECT season, orange_cap, purple_cap, champion\n"
            "FROM season_awards\n"
            "WHERE season = %s\n"
            "ORDER BY season"
        )
        return sql, [season]
    sql = (
        "SELECT season, orange_cap, purple_cap, champion\n"
        "FROM season_awards\n"
        "ORDER BY season"
    )
    return sql, []


def _build_head_to_head(ents: dict) -> tuple:
    teams = ents.get("teams", [])

    if len(teams) < 2:
        if len(teams) == 1:
            t = teams[0]
            sql = (
                "SELECT team1, team2, matches, wins_team1, wins_team2\n"
                "FROM head_to_head\n"
                "WHERE team1 = %s OR team2 = %s\n"
                "ORDER BY matches DESC\n"
                "LIMIT 10"
            )
            return sql, [t, t]
        # No teams — top matchups
        sql = (
            "SELECT team1, team2, matches, wins_team1, wins_team2\n"
            "FROM head_to_head\n"
            "ORDER BY matches DESC\n"
            "LIMIT 10"
        )
        return sql, []

    t1, t2 = teams[0], teams[1]
    a, b = (t1, t2) if t1 <= t2 else (t2, t1)
    sql = (
        "SELECT team1, team2, matches, wins_team1, wins_team2\n"
        "FROM head_to_head\n"
        "WHERE team1 = %s AND team2 = %s"
    )
    return sql, [a, b]


def _build_team_stats(ents: dict) -> tuple:
    teams  = ents.get("teams", [])
    season = _norm_season(ents.get("season"))
    conds, params = [], []

    if teams:
        conds.append("team = ANY(%s)")
        params.append(teams)
    if season:
        conds.append("season = %s")
        params.append(season)

    where = " AND ".join(conds) if conds else "TRUE"
    sql = (
        f"SELECT team, season, matches, wins, losses, win_pct\n"
        f"FROM team_stats\n"
        f"WHERE {where}\n"
        f"ORDER BY season, win_pct DESC\n"
        f"LIMIT 20"
    )
    return sql, params


def _build_comparison(ents: dict, table: str) -> tuple:
    players = ents.get("players", [])
    teams   = ents.get("teams", [])
    season  = _norm_season(ents.get("season"))

    if table == "team_stats":
        conds, params = [], []
        if teams:
            conds.append("team = ANY(%s)")
            params.append(teams)
        if season:
            conds.append("season = %s")
            params.append(season)
        where = " AND ".join(conds) if conds else "TRUE"
        sql = (
            f"SELECT team, season, matches, wins, losses, win_pct\n"
            f"FROM team_stats\n"
            f"WHERE {where}\n"
            f"ORDER BY team, season\n"
            f"LIMIT 30"
        )
        return sql, params

    # Default: player_batting_stats
    conds, params = [], []
    if players:
        conds.append("player = ANY(%s)")
        params.append(players)
    if season:
        conds.append("season = %s")
        params.append(season)
    where = " AND ".join(conds) if conds else "TRUE"
    sql = (
        f"SELECT player, season, runs, innings, strike_rate, average, fours, sixes\n"
        f"FROM player_batting_stats\n"
        f"WHERE {where}\n"
        f"ORDER BY player, season\n"
        f"LIMIT 30"
    )
    return sql, params


def _build_summary(ents: dict) -> tuple:
    players = ents.get("players", [])
    teams   = ents.get("teams", [])
    season  = _norm_season(ents.get("season"))

    if players:
        conds = ["player = ANY(%s)"]
        params = [players]
        if season:
            conds.append("season = %s")
            params.append(season)
        where = " AND ".join(conds)
        sql = (
            f"SELECT player,\n"
            f"       SUM(runs)    AS runs,\n"
            f"       SUM(innings) AS innings,\n"
            f"       SUM(balls)   AS balls,\n"
            f"       SUM(fours)   AS fours,\n"
            f"       SUM(sixes)   AS sixes,\n"
            f"       ROUND(SUM(runs) * 100.0 / NULLIF(SUM(balls), 0), 2) AS career_sr\n"
            f"FROM player_batting_stats\n"
            f"WHERE {where}\n"
            f"GROUP BY player\n"
            f"ORDER BY runs DESC"
        )
        return sql, params

    if teams:
        conds = ["team = ANY(%s)"]
        params = [teams]
        if season:
            conds.append("season = %s")
            params.append(season)
        where = " AND ".join(conds)
        sql = (
            f"SELECT team,\n"
            f"       COUNT(*)     AS seasons,\n"
            f"       SUM(matches) AS matches,\n"
            f"       SUM(wins)    AS wins,\n"
            f"       SUM(losses)  AS losses,\n"
            f"       ROUND(SUM(wins) * 100.0 / NULLIF(SUM(matches), 0), 2) AS career_win_pct\n"
            f"FROM team_stats\n"
            f"WHERE {where}\n"
            f"GROUP BY team\n"
            f"ORDER BY career_win_pct DESC"
        )
        return sql, params

    # Generic fallback: all-time top run scorers
    sql = (
        "SELECT player, SUM(runs) AS runs, COUNT(*) AS seasons\n"
        "FROM player_batting_stats\n"
        "GROUP BY player\n"
        "ORDER BY runs DESC\n"
        "LIMIT 10"
    )
    return sql, []


# ── SQL dispatch ──────────────────────────────────────────────────────────────

def _build_sql(rr: RouteResult) -> tuple:
    qt    = rr.query_type
    ents  = rr.entities
    table = rr.table

    if qt == "winner_lookup":   return _build_winner_lookup(ents)
    if qt == "batting_stats":   return _build_batting_stats(ents)
    if qt == "bowling_stats":   return _build_bowling_stats(ents)
    if qt == "season_awards":   return _build_season_awards(ents)
    if qt == "head_to_head":    return _build_head_to_head(ents)
    if qt == "team_stats":      return _build_team_stats(ents)
    if qt == "comparison":      return _build_comparison(ents, table)
    if qt == "summary":         return _build_summary(ents)
    raise ValueError(f"Unknown query_type: {qt!r}")


# ── Answer formatter ──────────────────────────────────────────────────────────

def _v(x) -> str:
    return "N/A" if x is None else str(x)


def _format_answer(qt: str, raw_rows: list, ents: dict, cols: list) -> str:
    if not raw_rows:
        return "No data found."

    def rd(r):
        return dict(zip(cols, r))

    if qt == "winner_lookup":
        parts = []
        for r in raw_rows:
            d = rd(r)
            w, t1, t2, date = d.get("winner"), d.get("team1"), d.get("team2"), d.get("date")
            venue = d.get("venue") or ""
            pom   = d.get("player_of_match") or ""
            if w:
                loser = t2 if w == t1 else t1
                s = f"{w} beat {loser} ({date})"
                if venue:
                    s += f" at {venue}"
                if pom:
                    s += f"  [PoM: {pom}]"
            else:
                s = f"{t1} vs {t2} ({date}) — no result"
            parts.append(s)
        return "\n".join(parts)

    if qt == "batting_stats":
        parts = []
        for r in raw_rows:
            d = rd(r)
            parts.append(
                f"{_v(d.get('player'))} ({_v(d.get('season'))}): "
                f"{_v(d.get('runs'))} runs in {_v(d.get('innings'))} innings  "
                f"4s {_v(d.get('fours'))}  6s {_v(d.get('sixes'))}  "
                f"SR {_v(d.get('strike_rate'))}  Avg {_v(d.get('average'))}"
            )
        return "\n".join(parts)

    if qt == "bowling_stats":
        parts = []
        for r in raw_rows:
            d = rd(r)
            parts.append(
                f"{_v(d.get('bowler'))} ({_v(d.get('season'))}): "
                f"{_v(d.get('wickets'))} wkts in {_v(d.get('matches'))} matches  "
                f"Econ {_v(d.get('economy'))}"
            )
        return "\n".join(parts)

    if qt == "season_awards":
        parts = []
        for r in raw_rows:
            d = rd(r)
            parts.append(
                f"{_v(d.get('season'))}: "
                f"Orange Cap – {_v(d.get('orange_cap'))}  "
                f"Purple Cap – {_v(d.get('purple_cap'))}  "
                f"Champion – {_v(d.get('champion'))}"
            )
        return "\n".join(parts)

    if qt == "head_to_head":
        dicts = [rd(r) for r in raw_rows]
        t1 = dicts[0]["team1"]
        t2 = dicts[0]["team2"]
        total_m  = sum(d["matches"]    for d in dicts)
        total_w1 = sum(d["wins_team1"] for d in dicts)
        total_w2 = sum(d["wins_team2"] for d in dicts)
        return (
            f"{t1} vs {t2}: {total_m} matches — "
            f"{t1} {total_w1} wins, {t2} {total_w2} wins"
        )

    if qt == "team_stats":
        parts = []
        for r in raw_rows:
            d = rd(r)
            parts.append(
                f"{_v(d.get('team'))} ({_v(d.get('season'))}): "
                f"{_v(d.get('matches'))} matches  "
                f"{_v(d.get('wins'))} wins  {_v(d.get('losses'))} losses  "
                f"Win% {_v(d.get('win_pct'))}"
            )
        return "\n".join(parts)

    if qt == "comparison":
        parts = []
        for r in raw_rows:
            d = rd(r)
            if "runs" in cols:
                parts.append(
                    f"{_v(d.get('player'))} ({_v(d.get('season'))}): "
                    f"{_v(d.get('runs'))} runs  "
                    f"SR {_v(d.get('strike_rate'))}  Avg {_v(d.get('average'))}"
                )
            else:
                parts.append(
                    f"{_v(d.get('team'))} ({_v(d.get('season'))}): "
                    f"{_v(d.get('wins'))} wins / {_v(d.get('matches'))} matches  "
                    f"Win% {_v(d.get('win_pct'))}"
                )
        return "\n".join(parts)

    if qt == "summary":
        parts = []
        for r in raw_rows:
            d = rd(r)
            if "career_sr" in cols:
                parts.append(
                    f"{_v(d.get('player'))}: {_v(d.get('runs'))} runs  "
                    f"{_v(d.get('innings'))} innings  "
                    f"SR {_v(d.get('career_sr'))}  "
                    f"4s {_v(d.get('fours'))}  6s {_v(d.get('sixes'))}"
                )
            elif "career_win_pct" in cols:
                parts.append(
                    f"{_v(d.get('team'))}: {_v(d.get('seasons'))} seasons  "
                    f"{_v(d.get('matches'))} matches  "
                    f"{_v(d.get('wins'))} wins  Win% {_v(d.get('career_win_pct'))}"
                )
            else:
                parts.append(str(d))
        return "\n".join(parts)

    # Fallback
    return "\n".join(str(dict(zip(cols, r))) for r in raw_rows[:5])


# ── Main execute ──────────────────────────────────────────────────────────────

def execute(rr: RouteResult) -> QueryResult:
    try:
        sql, params = _build_sql(rr)
    except Exception as exc:
        return QueryResult(query="", rows=[], answer="", error=f"build error: {exc}")

    t0   = time.time()
    conn = None
    try:
        pool = _get_pool()
        conn = pool.getconn()
        cur  = conn.cursor()
        cur.execute(sql, params or None)
        raw_rows = cur.fetchall()
        cols     = [d[0] for d in cur.description]
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
            _get_pool().putconn(conn)
        lat = round((time.time() - t0) * 1000, 1)
        return QueryResult(query=sql, rows=[], answer="", latency_ms=lat,
                           error=f"db error: {exc}")
    else:
        _get_pool().putconn(conn)

    lat    = round((time.time() - t0) * 1000, 1)
    answer = _format_answer(rr.query_type, raw_rows, rr.entities, cols)
    rows   = [dict(zip(cols, r)) for r in raw_rows]

    return QueryResult(query=sql, rows=rows, answer=answer, latency_ms=lat)


# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json, sys
    q  = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "virat kohli runs 2016"
    rr = route(q)
    print(f"Route : {rr.query_type} -> {rr.table}  conf={rr.confidence}")
    print(f"Ents  : {rr.entities}\n")
    qr = execute(rr)
    if qr.error:
        print(f"ERROR : {qr.error}")
    else:
        print(f"Query :\n{qr.query}\n")
        print(f"Rows  : {len(qr.rows)}  Latency: {qr.latency_ms}ms\n")
        print(f"Answer:\n{qr.answer}")
