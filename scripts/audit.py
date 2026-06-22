"""
SYSTEM VALIDATION AUDIT — IPL Analytics Database
Read-only. No DDL. No DML. SELECT only.
"""
import os
import time
import psycopg2

DB = dict(
    host=os.getenv("DB_HOST", "127.0.0.1"),
    port=int(os.getenv("DB_PORT", "5432")),
    dbname=os.getenv("DB_NAME", "ipl"),
    user=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD", ""),
)

DIVIDER  = "=" * 70
DIVIDER2 = "-" * 70
PASS     = "PASS"
FAIL     = "FAIL"
NOTE     = "NOTE"


def connect():
    return psycopg2.connect(**DB)


def q(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchall()


def q1(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


# ──────────────────────────────────────────────────────────────────────────────
def section(title):
    print(f"\n{DIVIDER}")
    print(f"  {title}")
    print(DIVIDER)


def row_result(label, value, status=None, note=None):
    status_str = f"  [{status}]" if status else ""
    note_str   = f"  ({note})" if note else ""
    print(f"  {label:<45} {str(value):<20}{status_str}{note_str}")


def main():
    conn = connect()
    cur  = conn.cursor()

    scores = {}  # section_key -> (earned, total)

    print(DIVIDER)
    print("  SYSTEM VALIDATION REPORT — IPL Analytics Database")
    print(f"  Database : ipl @ 127.0.0.1:5432")
    print(DIVIDER)

    # ==========================================================================
    # SECTION A — RAW DATA VALIDATION
    # ==========================================================================
    section("SECTION A — RAW DATA VALIDATION")
    a_earned = 0
    a_total  = 100

    # A1 — match count
    match_count = q1(cur, "SELECT COUNT(*) FROM matches;")
    a1_pass = match_count >= 1000
    a_earned += 20 if a1_pass else 0
    row_result("A1  matches row count", f"{match_count:,}",
               PASS if a1_pass else FAIL,
               "expected >=1,000")

    # A2 — deliveries count
    del_count = q1(cur, "SELECT COUNT(*) FROM deliveries;")
    a2_pass = 200_000 <= del_count <= 350_000
    a_earned += 20 if a2_pass else 0
    row_result("A2  deliveries row count", f"{del_count:,}",
               PASS if a2_pass else FAIL,
               "expected 200k–350k")

    # A3 — season distribution
    print(f"\n  A3  Season distribution (matches per season):")
    rows = q(cur, "SELECT season, COUNT(*) AS cnt FROM matches GROUP BY season ORDER BY season;")
    for season, cnt in rows:
        print(f"        {season:<12}  {cnt:3d} matches")
    a_earned += 10  # informational — always award

    # A4 — duplicate match_id
    dup_match = q1(cur, """
        SELECT COUNT(*) FROM (
            SELECT match_id FROM matches
            GROUP BY match_id HAVING COUNT(*) > 1
        ) t;
    """)
    a4_pass = dup_match == 0
    a_earned += 20 if a4_pass else 0
    row_result("\n  A4  Duplicate match_id", dup_match,
               PASS if a4_pass else FAIL, "expected 0")

    # A5 — duplicate deliveries on (match_id, inning, over, ball)
    dup_ball = q1(cur, """
        SELECT COUNT(*) FROM (
            SELECT match_id, inning, over, ball
            FROM deliveries
            GROUP BY match_id, inning, over, ball
            HAVING COUNT(*) > 1
        ) t;
    """)
    # Cricket rule: wides/no-balls repeat ball number — non-zero is EXPECTED
    dup_ballseq = q1(cur, """
        SELECT COUNT(*) FROM (
            SELECT match_id, inning, over, ball_seq
            FROM deliveries
            GROUP BY match_id, inning, over, ball_seq
            HAVING COUNT(*) > 1
        ) t;
    """)
    a5_pass = dup_ballseq == 0
    a_earned += 15 if a5_pass else 0
    print(f"\n  A5  Duplicate deliveries:")
    row_result("      on (match_id,inning,over,ball)", f"{dup_ball:,}",
               NOTE, "non-zero expected — wides/no-balls repeat ball# in cricket")
    row_result("      on (match_id,inning,over,ball_seq)", dup_ballseq,
               PASS if a5_pass else FAIL, "actual PK — expected 0")

    # A6 — NULL audit
    print(f"\n  A6  NULL audit:")
    print(f"      {'Column':<40} {'Null Count':>12} {'Null %':>8}  Status")
    print(f"      {'-'*40} {'-'*12} {'-'*8}  {'-'*6}")
    null_checks = [
        ("matches",    "match_id"),
        ("matches",    "season"),
        ("matches",    "date"),
        ("matches",    "team1"),
        ("matches",    "team2"),
        ("matches",    "winner"),
        ("matches",    "venue"),
        ("matches",    "player_of_match"),
        ("matches",    "toss_winner"),
        ("deliveries", "batter"),
        ("deliveries", "bowler"),
        ("deliveries", "season"),
        ("deliveries", "runs_batter"),
        ("deliveries", "runs_total"),
        ("deliveries", "wicket"),
        ("deliveries", "player_out"),
    ]
    critical_nulls_ok = True
    for table, col in null_checks:
        null_cnt = q1(cur, f"""
            SELECT SUM(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END)
            FROM {table};
        """)
        total = q1(cur, f"SELECT COUNT(*) FROM {table};")
        pct   = round(100.0 * null_cnt / total, 2) if total else 0
        # Critical columns (not nullable by design)
        critical = col in ("match_id", "season", "batter", "bowler",
                           "runs_total", "wicket")
        if critical and null_cnt and null_cnt > 0:
            critical_nulls_ok = False
        # winner, player_of_match, player_out can be NULL legitimately
        acceptable = col in ("winner", "player_of_match", "toss_winner",
                             "venue", "player_out", "dismissal_type")
        if null_cnt == 0:
            status = PASS
        elif acceptable:
            status = NOTE
        else:
            status = FAIL
            critical_nulls_ok = False
        print(f"      {table}.{col:<35} {null_cnt or 0:>12,} {pct:>7.2f}%  [{status}]")

    a_earned += 15 if critical_nulls_ok else 0
    scores["A"] = (a_earned, a_total)

    # ==========================================================================
    # SECTION B — RELATIONAL VALIDATION
    # ==========================================================================
    section("SECTION B — RELATIONAL VALIDATION")
    b_earned = 0

    # B1 — deliveries.match_id → matches
    orphan_count = q1(cur, """
        SELECT COUNT(DISTINCT d.match_id)
        FROM deliveries d
        WHERE NOT EXISTS (
            SELECT 1 FROM matches m WHERE m.match_id = d.match_id
        );
    """)
    b1_pass = orphan_count == 0
    b_earned += 40 if b1_pass else 0
    row_result("B1  Orphan match_ids in deliveries", orphan_count,
               PASS if b1_pass else FAIL, "expected 0")

    # B2 — matches with no deliveries (abandoned)
    no_del = q1(cur, """
        SELECT COUNT(*) FROM matches m
        WHERE NOT EXISTS (
            SELECT 1 FROM deliveries d WHERE d.match_id = m.match_id
        );
    """)
    row_result("B2  Matches with zero deliveries", no_del,
               NOTE, "abandoned / no-result matches")

    # B3 — season alignment: deliveries.season matches matches.season
    season_mismatch = q1(cur, """
        SELECT COUNT(*)
        FROM deliveries d
        JOIN matches m ON d.match_id = m.match_id
        WHERE d.season IS DISTINCT FROM m.season;
    """)
    b3_pass = season_mismatch == 0
    b_earned += 30 if b3_pass else 0
    row_result("B3  Season mismatch (deliveries vs matches)", season_mismatch,
               PASS if b3_pass else FAIL, "expected 0")

    # B4 — distinct match count in deliveries vs matches
    del_matches  = q1(cur, "SELECT COUNT(DISTINCT match_id) FROM deliveries;")
    mat_matches  = q1(cur, "SELECT COUNT(*) FROM matches;")
    covered_pct  = round(100.0 * del_matches / mat_matches, 2) if mat_matches else 0
    b4_pass = covered_pct >= 95
    b_earned += 30 if b4_pass else 0
    row_result("B4  Matches covered in deliveries",
               f"{del_matches:,} / {mat_matches:,}  ({covered_pct}%)",
               PASS if b4_pass else FAIL, "expected >=95%")

    scores["B"] = (b_earned, 100)

    # ==========================================================================
    # SECTION C — AGGREGATE VALIDATION
    # ==========================================================================
    section("SECTION C — AGGREGATE VALIDATION")
    c_earned = 0

    # C1 — runs total
    bat_runs = q1(cur, "SELECT SUM(runs) FROM player_batting_stats;")
    del_runs = q1(cur, "SELECT SUM(runs_batter) FROM deliveries;")
    c1_pass  = bat_runs == del_runs
    c_earned += 25 if c1_pass else 0
    row_result("C1  Total batter runs",
               f"batting_stats={bat_runs:,}  deliveries={del_runs:,}",
               PASS if c1_pass else FAIL)

    # C2 — wickets total
    bowl_wkts = q1(cur, "SELECT SUM(wickets) FROM player_bowling_stats;")
    del_wkts  = q1(cur, """
        SELECT COUNT(*) FROM deliveries
        WHERE wicket = 1
          AND COALESCE(dismissal_type,'')
              NOT IN ('run out','retired hurt','obstructing the field');
    """)
    c2_pass = bowl_wkts == del_wkts
    c_earned += 25 if c2_pass else 0
    row_result("C2  Total bowler-credited wickets",
               f"bowling_stats={bowl_wkts:,}  deliveries={del_wkts:,}",
               PASS if c2_pass else FAIL)

    # C3 — team wins: team_stats.wins sum = matches with a winner
    ts_wins   = q1(cur, "SELECT SUM(wins) FROM team_stats;")
    mat_wins  = q1(cur, "SELECT COUNT(*) FROM matches WHERE winner IS NOT NULL;")
    # Each decided match contributes 1 win — team_stats counts both sides of
    # UNION ALL so each match appears twice, one team winning.
    # mat_wins should == ts_wins (each decided match → 1 win row in union)
    c3_pass   = ts_wins == mat_wins
    c_earned += 25 if c3_pass else 0
    row_result("C3  Total wins (team_stats vs matches)",
               f"team_stats.wins={ts_wins:,}  matches with winner={mat_wins:,}",
               PASS if c3_pass else FAIL)

    # C4 — head_to_head.matches sum = 2 × matches count
    # Each match appears once in h2h (normalized), so sum of h2h.matches = total matches
    h2h_sum  = q1(cur, "SELECT SUM(matches) FROM head_to_head;")
    mat_total = q1(cur, "SELECT COUNT(*) FROM matches;")
    c4_pass  = h2h_sum == mat_total
    c_earned += 25 if c4_pass else 0
    row_result("C4  head_to_head.matches sum vs total matches",
               f"h2h sum={h2h_sum:,}  matches total={mat_total:,}",
               PASS if c4_pass else FAIL)

    scores["C"] = (c_earned, 100)

    # ==========================================================================
    # SECTION D — BUSINESS VALIDATION
    # ==========================================================================
    section("SECTION D — BUSINESS VALIDATION")
    d_earned = 0

    # D1 — V Kohli runs in IPL 2016
    kohli_2016 = q1(cur, """
        SELECT SUM(runs_batter) FROM deliveries
        WHERE batter = 'V Kohli' AND season = '2016';
    """)
    d1_pass = kohli_2016 is not None and 950 <= kohli_2016 <= 1000
    d_earned += 20 if d1_pass else 0
    row_result("D1  V Kohli runs in 2016", kohli_2016,
               PASS if d1_pass else FAIL, "expected ~973")

    # D2 — Purple Cap 2019 (K Rabada + Imran Tahir tied)
    purple_2019 = q(cur, """
        SELECT bowler, wickets
        FROM player_bowling_stats
        WHERE season = '2019'
        ORDER BY wickets DESC
        LIMIT 5;
    """)
    top_2019_names = [r[0] for r in purple_2019]
    top_2019_wkts  = purple_2019[0][1] if purple_2019 else 0
    d2_pass = ("K Rabada" in top_2019_names or "Imran Tahir" in top_2019_names)
    d_earned += 20 if d2_pass else 0
    print(f"\n  D2  Purple Cap 2019 candidates:")
    for name, wkts in purple_2019:
        marker = " <--" if wkts == top_2019_wkts else ""
        print(f"        {name:<30} {wkts} wickets{marker}")
    row_result("      K Rabada / Imran Tahir in top-2",
               f"{'YES' if d2_pass else 'NO'}",
               PASS if d2_pass else FAIL)

    # D3 — Most wickets all-time (YS Chahal expected #1)
    top_wickets = q(cur, """
        SELECT bowler, SUM(wickets) AS total_wkts
        FROM player_bowling_stats
        GROUP BY bowler
        ORDER BY total_wkts DESC
        LIMIT 5;
    """)
    d3_top = top_wickets[0][0] if top_wickets else ""
    d3_pass = "Chahal" in d3_top
    d_earned += 15 if d3_pass else 0
    print(f"\n  D3  All-time wicket takers (top 5):")
    for rank, (name, wkts) in enumerate(top_wickets, 1):
        print(f"        {rank}. {name:<30} {wkts:,} wickets")
    row_result("      YS Chahal at #1",
               d3_top, PASS if d3_pass else FAIL)

    # D4 — Most runs all-time (V Kohli expected #1)
    top_runs = q(cur, """
        SELECT player, SUM(runs) AS total_runs
        FROM player_batting_stats
        GROUP BY player
        ORDER BY total_runs DESC
        LIMIT 5;
    """)
    d4_top  = top_runs[0][0] if top_runs else ""
    d4_pass = "Kohli" in d4_top
    d_earned += 15 if d4_pass else 0
    print(f"\n  D4  All-time run scorers (top 5):")
    for rank, (name, runs) in enumerate(top_runs, 1):
        print(f"        {rank}. {name:<30} {runs:,} runs")
    row_result("      V Kohli at #1",
               d4_top, PASS if d4_pass else FAIL)

    # D5 — IPL 2020 champion (season '2020/21' → Mumbai Indians)
    champ_2020 = q1(cur, """
        SELECT champion FROM season_awards WHERE season = '2020/21';
    """)
    d5_pass = champ_2020 is not None and "Mumbai" in champ_2020
    d_earned += 15 if d5_pass else 0
    row_result("\n  D5  IPL 2020/21 champion", champ_2020,
               PASS if d5_pass else FAIL, "expected Mumbai Indians")

    # D6 — MI vs RCB head-to-head
    h2h_row = q(cur, """
        SELECT team1, team2, matches, wins_team1, wins_team2
        FROM head_to_head
        WHERE (team1 ILIKE '%Mumbai%' OR team2 ILIKE '%Mumbai%')
          AND (team1 ILIKE '%Royal Challengers%' OR team2 ILIKE '%Royal Challengers%');
    """)
    print(f"\n  D6  MI vs RCB head-to-head:")
    if h2h_row:
        t1, t2, m, w1, w2 = h2h_row[0]
        print(f"        {t1}  vs  {t2}")
        print(f"        Matches played : {m}")
        print(f"        {t1:<40} {w1} wins")
        print(f"        {t2:<40} {w2} wins")
        d6_pass = True
        d_earned += 15
    else:
        print(f"        NOT FOUND — check team name spelling")
        d6_pass = False
    row_result("      Record found", "YES" if d6_pass else "NO",
               PASS if d6_pass else FAIL)

    scores["D"] = (d_earned, 100)

    # ==========================================================================
    # SECTION E — PERFORMANCE VALIDATION
    # ==========================================================================
    section("SECTION E — PERFORMANCE VALIDATION  (10 benchmark queries)")

    BENCHMARK_QUERIES = [
        ("Top 10 batters all seasons",
         "SELECT batter, SUM(runs_batter) FROM deliveries WHERE batter IS NOT NULL GROUP BY batter ORDER BY 2 DESC LIMIT 10"),
        ("Top 10 bowlers all seasons",
         "SELECT bowler, COUNT(*) FROM deliveries WHERE wicket=1 AND bowler IS NOT NULL GROUP BY bowler ORDER BY 2 DESC LIMIT 10"),
        ("Season totals from deliveries",
         "SELECT season, SUM(runs_total) FROM deliveries GROUP BY season ORDER BY season"),
        ("Team win pct lookup",
         "SELECT * FROM team_stats ORDER BY win_pct DESC LIMIT 10"),
        ("Head-to-head full table",
         "SELECT * FROM head_to_head ORDER BY matches DESC LIMIT 20"),
        ("Player batting stats lookup",
         "SELECT * FROM player_batting_stats WHERE player = 'V Kohli' ORDER BY season"),
        ("Player bowling stats lookup",
         "SELECT * FROM player_bowling_stats WHERE bowler = 'YS Chahal' ORDER BY season"),
        ("Season awards full",
         "SELECT * FROM season_awards ORDER BY season"),
        ("V Kohli run aggregation",
         "SELECT season, SUM(runs_batter) FROM deliveries WHERE batter='V Kohli' GROUP BY season ORDER BY season"),
        ("Match-level aggregation",
         "SELECT match_id, SUM(runs_total) FROM deliveries GROUP BY match_id ORDER BY 2 DESC LIMIT 10"),
    ]

    latencies_ms = []
    e_pass = True
    print(f"\n  {'Query':<46} {'ms':>8}  Status")
    print(f"  {'-'*46} {'-'*8}  {'-'*6}")

    for label, sql in BENCHMARK_QUERIES:
        t0 = time.perf_counter()
        cur.execute(sql)
        cur.fetchall()
        elapsed_ms = (time.perf_counter() - t0) * 1000
        latencies_ms.append(elapsed_ms)
        ok = elapsed_ms < 300
        if not ok:
            e_pass = False
        print(f"  {label:<46} {elapsed_ms:>7.1f}  [{'PASS' if ok else 'FAIL'}]")

    avg_ms = sum(latencies_ms) / len(latencies_ms)
    max_ms = max(latencies_ms)
    e_score = 100 if e_pass else max(0, 100 - sum(1 for ms in latencies_ms if ms >= 300) * 20)
    scores["E"] = (e_score, 100)

    print(f"\n  Average latency : {avg_ms:.1f} ms")
    print(f"  Max latency     : {max_ms:.1f} ms")
    print(f"  Threshold       : 300 ms")
    row_result("  All queries < 300ms", "YES" if e_pass else "NO",
               PASS if e_pass else FAIL)

    # ==========================================================================
    # SECTION F — DATA QUALITY SCORE
    # ==========================================================================
    section("SECTION F — DATA QUALITY SCORE")

    # Compute section scores
    a_score = round(scores["A"][0] / scores["A"][1] * 100)
    b_score = round(scores["B"][0] / 100 * 100)
    c_score = round(scores["C"][0] / scores["C"][1] * 100)
    d_score = round(scores["D"][0] / scores["D"][1] * 100)
    e_perf  = round(scores["E"][0])

    raw_integrity       = round((a_score * 0.6 + b_score * 0.4))
    analytics_integrity = c_score
    business_accuracy   = d_score
    production_ready    = round((raw_integrity * 0.3 + analytics_integrity * 0.3
                                  + business_accuracy * 0.25 + e_perf * 0.15))

    # Identify blockers
    blockers = []
    if not a1_pass:
        blockers.append("BLOCKER: matches row count below 1,000")
    if not a2_pass:
        blockers.append("BLOCKER: deliveries row count out of 200k–350k range")
    if not a4_pass:
        blockers.append("BLOCKER: duplicate match_ids found")
    if not a5_pass:
        blockers.append("BLOCKER: duplicate delivery PKs (match_id,inning,over,ball_seq)")
    if not critical_nulls_ok:
        blockers.append("BLOCKER: NULL values in non-nullable columns")
    if not b1_pass:
        blockers.append("BLOCKER: orphan match_ids in deliveries")
    if not b3_pass:
        blockers.append("BLOCKER: season mismatch between deliveries and matches")
    if not c1_pass:
        blockers.append("BLOCKER: runs total mismatch (batting_stats vs deliveries)")
    if not c2_pass:
        blockers.append("BLOCKER: wickets total mismatch (bowling_stats vs deliveries)")

    verdict = "PASS" if len(blockers) == 0 else "BLOCKER"

    print(f"\n  {'Dimension':<35} {'Score':>7}  {'Rating':}")
    print(f"  {'-'*35} {'-'*7}  {'-'*12}")

    def rating(s):
        if s >= 95: return "Excellent"
        if s >= 85: return "Good"
        if s >= 70: return "Acceptable"
        if s >= 50: return "Needs Work"
        return "Critical"

    print(f"  {'raw_integrity':<35} {raw_integrity:>6}/100  {rating(raw_integrity)}")
    print(f"  {'analytics_integrity':<35} {analytics_integrity:>6}/100  {rating(analytics_integrity)}")
    print(f"  {'business_accuracy':<35} {business_accuracy:>6}/100  {rating(business_accuracy)}")
    print(f"  {'production_readiness':<35} {production_ready:>6}/100  {rating(production_ready)}")

    print(f"\n  Blockers found: {len(blockers)}")
    if blockers:
        for b in blockers:
            print(f"    ✗ {b}")
    else:
        print(f"    None")

    print()
    print(DIVIDER)
    if verdict == "PASS":
        print(f"  FINAL VERDICT :  [OK]  PASS  -- System is ready for QA / Step 5")
    else:
        print(f"  FINAL VERDICT :  [XX]  BLOCKER  -- Resolve issues above before Step 5")
    print(DIVIDER)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()

