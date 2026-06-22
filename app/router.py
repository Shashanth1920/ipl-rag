"""
Step 5 — Question Router: natural language -> {table, query_type, entities, confidence}
Rule-based only. No LLM. No embeddings.
"""

import re
from dataclasses import dataclass
from typing import Optional


# ── Data class ─────────────────────────────────────────────────────────────────

@dataclass
class RouteResult:
    table: str
    query_type: str
    entities: dict
    confidence: float

    def to_dict(self) -> dict:
        return {
            "table": self.table,
            "query_type": self.query_type,
            "entities": self.entities,
            "confidence": self.confidence,
        }


# ── Entity dictionaries ────────────────────────────────────────────────────────

_TEAM_ALIASES: dict = {
    "mumbai indians": "Mumbai Indians",
    "mi": "Mumbai Indians",
    "chennai super kings": "Chennai Super Kings",
    "csk": "Chennai Super Kings",
    # RCB — both old and new name resolve to current canonical
    "royal challengers bangalore": "Royal Challengers Bengaluru",
    "royal challengers bengaluru": "Royal Challengers Bengaluru",
    "rcb": "Royal Challengers Bengaluru",
    "kolkata knight riders": "Kolkata Knight Riders",
    "kkr": "Kolkata Knight Riders",
    # Delhi — old name resolves to current canonical
    "delhi capitals": "Delhi Capitals",
    "dc": "Delhi Capitals",
    "delhi daredevils": "Delhi Capitals",
    "dd": "Delhi Capitals",
    "rajasthan royals": "Rajasthan Royals",
    "rr": "Rajasthan Royals",
    "sunrisers hyderabad": "Sunrisers Hyderabad",
    "srh": "Sunrisers Hyderabad",
    # Punjab — old name resolves to current canonical
    "punjab kings": "Punjab Kings",
    "pbks": "Punjab Kings",
    "kings xi punjab": "Punjab Kings",
    "kxip": "Punjab Kings",
    # Gujarat — genuinely different franchises, kept separate
    "gujarat titans": "Gujarat Titans",
    "gt": "Gujarat Titans",
    "gujarat lions": "Gujarat Lions",
    "gl": "Gujarat Lions",
    "lucknow super giants": "Lucknow Super Giants",
    "lsg": "Lucknow Super Giants",
    # Defunct franchises — genuinely different, kept as-is
    "deccan chargers": "Deccan Chargers",
    "pune warriors": "Pune Warriors",
    # Rising Pune — both spellings resolve to canonical plural
    "rising pune supergiant": "Rising Pune Supergiants",
    "rising pune supergiants": "Rising Pune Supergiants",
    "rps": "Rising Pune Supergiants",
    "kochi tuskers kerala": "Kochi Tuskers Kerala",
    "kochi": "Kochi Tuskers Kerala",
}

_PLAYER_ALIASES: dict = {
    "virat": "V Kohli",               "kohli": "V Kohli",
    "virat kohli": "V Kohli",
    "rohit": "RG Sharma",             "rohit sharma": "RG Sharma",
    "dhoni": "MS Dhoni",              "ms dhoni": "MS Dhoni",
    "ab": "AB de Villiers",           "de villiers": "AB de Villiers",
    "ab de villiers": "AB de Villiers",
    "warner": "DA Warner",            "david warner": "DA Warner",
    "bumrah": "JJ Bumrah",            "jasprit bumrah": "JJ Bumrah",
    "chahal": "YS Chahal",            "yuzvendra chahal": "YS Chahal",
    "jadeja": "RA Jadeja",            "ravindra jadeja": "RA Jadeja",
    "hardik": "HH Pandya",            "hardik pandya": "HH Pandya",
    "rahul": "KL Rahul",              "kl rahul": "KL Rahul",
    "raina": "SK Raina",              "suresh raina": "SK Raina",
    "gambhir": "G Gambhir",           "gautam gambhir": "G Gambhir",
    "yuvraj": "Yuvraj Singh",         "yuvraj singh": "Yuvraj Singh",
    "sachin": "SR Tendulkar",         "tendulkar": "SR Tendulkar",
    "gayle": "CH Gayle",              "chris gayle": "CH Gayle",
    "malinga": "SL Malinga",          "lasith malinga": "SL Malinga",
    "pollard": "KA Pollard",          "kieron pollard": "KA Pollard",
    "narine": "SP Narine",            "sunil narine": "SP Narine",
    "russell": "AD Russell",          "andre russell": "AD Russell",
    "buttler": "JC Buttler",          "jos buttler": "JC Buttler",
    "pant": "RR Pant",                "rishabh pant": "RR Pant",
    "gill": "Shubman Gill",           "shubman gill": "Shubman Gill",
    "kishan": "IS Kishan",            "ishan kishan": "IS Kishan",
    "samson": "SV Samson",            "sanju samson": "SV Samson",
    "rabada": "K Rabada",             "kagiso rabada": "K Rabada",
    "tahir": "Imran Tahir",           "imran tahir": "Imran Tahir",
    "faf": "F du Plessis",            "du plessis": "F du Plessis",
    "dhawan": "S Dhawan",             "shikhar dhawan": "S Dhawan",
    "ashwin": "R Ashwin",             "r ashwin": "R Ashwin",
    "kuldeep": "Kuldeep Yadav",       "kuldeep yadav": "Kuldeep Yadav",
    "shami": "Mohammed Shami",        "mohammed shami": "Mohammed Shami",
    "shreyas": "SS Iyer",             "shreyas iyer": "SS Iyer",
    "gaikwad": "Ruturaj Gaikwad",     "ruturaj gaikwad": "Ruturaj Gaikwad",
    "stokes": "BA Stokes",            "ben stokes": "BA Stokes",
    "dravid": "R Dravid",             "rahul dravid": "R Dravid",
    "sehwag": "V Sehwag",             "virender sehwag": "V Sehwag",
    "iyer": "SS Iyer",
}


# ── Routing patterns ───────────────────────────────────────────────────────────

_PATTERNS: dict = {
    "season_awards": [
        r"\borange\s+cap\b",
        r"\bpurple\s+cap\b",
        r"\bipl\s+(champion|winner|title|trophy)\b",
        r"\bwon\s+(the\s+)?ipl\b",
        r"\bwho\s+won\s+(the\s+)?ipl\b",
        r"\bipl\b.{0,20}\bwinner\b",
        r"\bipl\b.{0,20}\bchampion\b",
    ],
    "head_to_head": [
        r"\bhead.?to.?head\b",
        r"\bh2h\b",
        r"\bvs\.?\s",
        r"\bversus\b",
        r"\brecord\b",
        r"\bhow\s+many\s+times\b",
        r"\bfaced\b",
        r"\bagainst\b",
    ],
    "winner_lookup": [
        r"\bwho\s+won\b",
        r"\bwinner\s+of\b",
        r"\bwon\s+the\s+match\b",
        r"\bbeat\b",
        r"\bbeaten\b",
        r"\bdefeated\b",
        r"\bmatch\s+result\b",
        r"\boutcome\b",
        r"\bfinal\s+result\b",
        r"\bresult\b",
    ],
    "batting_stats": [
        r"\bruns?\b",
        r"\bbatting\b",
        r"\bbatter\b",
        r"\bscored?\b",
        r"\bcenturi(es)?\b",
        r"\bfifti(es)?\b",
        r"\bstrike\s+rate\b",
        r"\bbatting\s+average\b",
        r"\btop\s+scor(er|e)\b",
        r"\bmost\s+runs\b",
        r"\bhighest\s+(run|score)\b",
        r"\bfours?\b",
        r"\bsixes?\b",
    ],
    "bowling_stats": [
        r"\bwickets?\b",
        r"\bbowling\b",
        r"\bbowled\b",
        r"\bbowler\b",
        r"\beconomy\b",
        r"\bmost\s+wickets\b",
        r"\bbest\s+bowler\b",
        r"\bhat.?trick\b",
        r"\bbowling\s+average\b",
        r"\bbowling\s+figures?\b",
        r"\bovers?\s+bowled\b",
        r"\bruns?\s+conceded\b",
    ],
    "team_stats": [
        r"\bteam\s+(performance|stats?|record|wins?|results?)\b",
        r"\bwin\s+pct\b",
        r"\bwin\s+percentage\b",
        r"\bbest\s+team\b",
        r"\bhow\s+many\s+(matches?|games?|wins?)\b",
        r"\bseason\s+record\b",
        r"\bpoints\s+table\b",
        r"\bwhich\s+teams?\b",
        r"\bteams?\s+(that\s+)?(played|participated|took\s+part|competed)\b",
        r"\bteams?\s+in\s+(ipl|the\s+ipl|season)\b",
        r"\bhow\s+many\s+teams?\b",
        r"\blist\s+(of\s+)?teams?\b",
        r"\ball\s+teams?\b",
    ],
    "comparison": [
        r"\bcompare\b",
        r"\bbetter\s+(batsman|batter|bowler|player|team)\b",
        r"\bwho\s+is\s+(the\s+)?better\b",
        r"\bwho\s+has\s+more\b",
        r"\bwho\s+is\s+(the\s+)?best\b",
    ],
    "summary": [
        r"\btell\s+me\s+about\b",
        r"\boverview\b",
        r"\bsummar(y|ize)\b",
        r"\bhistory\s+of\b",
        r"\bprofile\b",
        r"\bcareer\s+(stats?|record|of)\b",
        r"\ball.?time\b",
        r"\boverall\s+(stats?|record|performance)\b",
    ],
}

_COMPILED: dict = {
    qt: [re.compile(p, re.IGNORECASE) for p in pats]
    for qt, pats in _PATTERNS.items()
}

_TABLE_MAP: dict = {
    "season_awards": "season_awards",
    "head_to_head":  "head_to_head",
    "winner_lookup": "matches",
    "batting_stats": "player_batting_stats",
    "bowling_stats": "player_bowling_stats",
    "team_stats":    "team_stats",
    "comparison":    "player_batting_stats",  # overridden to team_stats when teams present
    "summary":       "matches",
}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _hits(text: str, patterns: list) -> int:
    return sum(1 for p in patterns if p.search(text))


def _confidence(hits: int) -> float:
    if hits >= 3:
        return 0.90
    if hits == 2:
        return 0.75
    if hits == 1:
        return 0.60
    return 0.00


# ── Entity extraction ──────────────────────────────────────────────────────────

def _season(text: str) -> Optional[str]:
    m = re.search(r'\b(20(?:0[7-9]|1[0-9]|2[0-6]))\b', text)
    return m.group(1) if m else None


_BATTING_METRIC_PATTERNS = [
    ("sixes",       re.compile(r'\bsixes?\b', re.IGNORECASE)),
    ("fours",       re.compile(r'\bfours?\b', re.IGNORECASE)),
    ("strike_rate", re.compile(r'\bstrike\s+rate\b', re.IGNORECASE)),
    ("average",     re.compile(r'\bbatting\s+average\b', re.IGNORECASE)),
]

_BOWLING_METRIC_PATTERNS = [
    ("economy", re.compile(r'\beconomy\b', re.IGNORECASE)),
]


def _teams(text: str) -> list:
    found, lower = [], text.lower()
    for alias in sorted(_TEAM_ALIASES, key=len, reverse=True):
        if re.search(r'(?<![a-z])' + re.escape(alias) + r'(?![a-z])', lower):
            can = _TEAM_ALIASES[alias]
            if can not in found:
                found.append(can)
    return found


def _players(text: str) -> list:
    found, lower = [], text.lower()
    for alias in sorted(_PLAYER_ALIASES, key=len, reverse=True):
        if len(alias) < 3:
            continue
        if re.search(r'(?<![a-z])' + re.escape(alias) + r'(?![a-z])', lower):
            can = _PLAYER_ALIASES[alias]
            if can not in found:
                found.append(can)
    return found


def extract_entities(text: str) -> dict:
    batting_metric = "runs"
    for name, pat in _BATTING_METRIC_PATTERNS:
        if pat.search(text):
            batting_metric = name
            break

    bowling_metric = "wickets"
    for name, pat in _BOWLING_METRIC_PATTERNS:
        if pat.search(text):
            bowling_metric = name
            break

    return {
        "season":         _season(text),
        "teams":          _teams(text),
        "players":        _players(text),
        "batting_metric": batting_metric,
        "bowling_metric": bowling_metric,
    }


# ── Main router ────────────────────────────────────────────────────────────────

def route(question: str) -> RouteResult:
    """
    Route a natural language IPL question to the appropriate table and intent.

    Priority chain (highest to lowest):
      1. season_awards  — orange/purple cap, IPL champion/winner
      2. head_to_head   — vs + 2 teams (no winner signal), or 2 teams + h2h keyword
      3. winner_lookup  — vs + 2 teams + winner signal, or beat/defeated + match context
      4. scored routing — highest keyword-hit count across remaining types
    """
    text     = question.strip()
    lower    = text.lower()
    ents     = extract_entities(text)

    n_teams   = len(ents["teams"])
    has_vs    = bool(re.search(r'\bvs\.?\s|\bversus\b', lower))
    winner_h  = _hits(lower, _COMPILED["winner_lookup"])
    awards_h  = _hits(lower, _COMPILED["season_awards"])
    h2h_h     = _hits(lower, _COMPILED["head_to_head"])

    # ── 1. Season awards ───────────────────────────────────────────────────────
    # Suppress if this looks like a specific match result ("who won MI vs CSK 2019")
    if awards_h >= 1 and not (has_vs and n_teams >= 2 and winner_h >= 1):
        return RouteResult(
            table="season_awards",
            query_type="season_awards",
            entities=ents,
            confidence=_confidence(awards_h),
        )

    # ── 2. Head-to-head / winner disambiguation when "vs" present ─────────────
    if has_vs and n_teams >= 2:
        if winner_h >= 1:
            # "who won MI vs CSK 2020" — specific match result
            return RouteResult(
                table="matches",
                query_type="winner_lookup",
                entities=ents,
                confidence=0.90,
            )
        # "MI vs CSK all-time record" — overall h2h
        return RouteResult(
            table="head_to_head",
            query_type="head_to_head",
            entities=ents,
            confidence=0.95,
        )

    # ── 3. Head-to-head without "vs" — two teams + h2h keyword ────────────────
    if n_teams >= 2 and h2h_h >= 1:
        return RouteResult(
            table="head_to_head",
            query_type="head_to_head",
            entities=ents,
            confidence=_confidence(h2h_h),
        )

    # ── 4. Winner lookup — beat/defeated + match context ──────────────────────
    if winner_h >= 1 and (n_teams >= 1 or ents["season"]):
        return RouteResult(
            table="matches",
            query_type="winner_lookup",
            entities=ents,
            confidence=_confidence(winner_h),
        )

    # ── 5. Scored routing ──────────────────────────────────────────────────────
    scores = {qt: _hits(lower, pats) for qt, pats in _COMPILED.items()}
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    best_qt, best_h = ranked[0]
    second_qt, second_h = ranked[1] if len(ranked) > 1 else ("", 0)

    # Zero hits — entity-based fallback
    if best_h == 0:
        if n_teams >= 2:
            return RouteResult("head_to_head", "head_to_head", ents, 0.40)
        if ents["players"]:
            return RouteResult("player_batting_stats", "batting_stats", ents, 0.30)
        # No keywords AND no entities → off-topic; confidence below _MIN_CONFIDENCE
        return RouteResult("matches", "summary", ents, 0.10)

    # Tiebreakers
    if best_h == second_h:
        # Explicit compare keyword wins over batting/bowling/team
        if scores.get("comparison", 0) >= 1 and best_qt in ("batting_stats", "bowling_stats", "team_stats"):
            best_qt = "comparison"
            best_h  = scores["comparison"]
        # Bowling beats batting on wicket keyword
        elif best_qt == "batting_stats" and second_qt == "bowling_stats":
            if re.search(r'\bwickets?\b', lower):
                best_qt, best_h = "bowling_stats", second_h

    # Confidence + entity boosters
    conf = _confidence(best_h)
    if best_qt in ("batting_stats", "bowling_stats") and ents["players"]:
        conf = min(conf + 0.05, 0.95)
    if best_qt == "team_stats" and n_teams >= 1:
        conf = min(conf + 0.05, 0.95)
    if best_qt == "comparison":
        if len(ents["players"]) >= 2 or n_teams >= 2:
            conf = min(conf + 0.10, 0.95)

    # Comparison table depends on entity type
    table = _TABLE_MAP[best_qt]
    if best_qt == "comparison" and n_teams >= 1 and not ents["players"]:
        table = "team_stats"

    return RouteResult(
        table=table,
        query_type=best_qt,
        entities=ents,
        confidence=round(conf, 2),
    )


# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json, sys
    q = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "virat kohli runs 2016"
    r = route(q)
    print(json.dumps(r.to_dict(), indent=2, default=str))
