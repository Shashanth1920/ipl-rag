"""
Step 4 — Create derived analytics tables in PostgreSQL database: ipl
"""
import os
import psycopg2

DB = dict(
    host=os.getenv("DB_HOST", "127.0.0.1"),
    port=int(os.getenv("DB_PORT", "5432")),
    dbname=os.getenv("DB_NAME", "ipl"),
    user=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD", ""),
)


def connect():
    return psycopg2.connect(**DB)


# ── DDL ────────────────────────────────────────────────────────────────────────

DDL_TABLES = [
    ("player_batting_stats", """
CREATE TABLE player_batting_stats (
    season        TEXT,
    player        TEXT,
    matches       INTEGER,
    innings       INTEGER,
    runs          INTEGER,
    balls         INTEGER,
    fours         INTEGER,
    sixes         INTEGER,
    strike_rate   NUMERIC(6,2),
    average       NUMERIC(6,2),
    PRIMARY KEY (season, player)
);"""),

    ("player_bowling_stats", """
CREATE TABLE player_bowling_stats (
    season         TEXT,
    bowler         TEXT,
    matches        INTEGER,
    balls          INTEGER,
    runs_conceded  INTEGER,
    wickets        INTEGER,
    economy        NUMERIC(6,2),
    PRIMARY KEY (season, bowler)
);"""),

    ("team_stats", """
CREATE TABLE team_stats (
    season   TEXT,
    team     TEXT,
    matches  INTEGER,
    wins     INTEGER,
    losses   INTEGER,
    win_pct  NUMERIC(5,2),
    PRIMARY KEY (season, team)
);"""),

    ("head_to_head", """
CREATE TABLE head_to_head (
    team1        TEXT,
    team2        TEXT,
    matches      INTEGER,
    wins_team1   INTEGER,
    wins_team2   INTEGER,
    PRIMARY KEY (team1, team2)
);"""),

    ("season_awards", """
CREATE TABLE season_awards (
    season      TEXT PRIMARY KEY,
    orange_cap  TEXT,
    purple_cap  TEXT,
    champion    TEXT
);"""),
]

INDEXES = [
    ("idx_bat_season",    "CREATE INDEX idx_bat_season    ON player_batting_stats (season);"),
    ("idx_bat_player",    "CREATE INDEX idx_bat_player    ON player_batting_stats (player);"),
    ("idx_bowl_season",   "CREATE INDEX idx_bowl_season   ON player_bowling_stats (season);"),
    ("idx_bowl_bowler",   "CREATE INDEX idx_bowl_bowler   ON player_bowling_stats (bowler);"),
    ("idx_team_season",   "CREATE INDEX idx_team_season   ON team_stats (season);"),
    ("idx_h2h_teams",     "CREATE INDEX idx_h2h_teams     ON head_to_head (team1, team2);"),
    ("idx_awards_season", "CREATE INDEX idx_awards_season ON season_awards (season);"),
]


# ── Insert SQL ─────────────────────────────────────────────────────────────────

INSERT_BATTING = """
INSERT INTO player_batting_stats
    (season, player, matches, innings, runs, balls, fours, sixes, strike_rate, average)
SELECT
    season,
    batter                                                                      AS player,
    COUNT(DISTINCT match_id)                                                    AS matches,
    COUNT(DISTINCT (match_id::text || '-' || inning::text))                     AS innings,
    SUM(runs_batter)                                                                        AS runs,
    COUNT(*) FILTER (WHERE wides = 0)                                                       AS balls,
    SUM(CASE WHEN runs_batter = 4 THEN 1 ELSE 0 END)                                        AS fours,
    SUM(CASE WHEN runs_batter = 6 THEN 1 ELSE 0 END)                                        AS sixes,
    ROUND(SUM(runs_batter) * 100.0 / NULLIF(COUNT(*) FILTER (WHERE wides = 0), 0), 2)       AS strike_rate,
    ROUND(SUM(runs_batter)::numeric
          / NULLIF(SUM(CASE WHEN player_out = batter THEN 1 ELSE 0 END), 0), 2) AS average
FROM deliveries
WHERE batter IS NOT NULL
GROUP BY season, batter;
"""

INSERT_BOWLING = """
INSERT INTO player_bowling_stats
    (season, bowler, matches, balls, runs_conceded, wickets, economy)
SELECT
    season,
    bowler,
    COUNT(DISTINCT match_id)                                                         AS matches,
    COUNT(*) FILTER (WHERE wides = 0 AND noballs = 0)                                AS balls,
    SUM(runs_batter + wides + noballs)                                               AS runs_conceded,
    SUM(CASE
            WHEN wicket = 1
             AND COALESCE(dismissal_type, '')
                 NOT IN ('run out', 'retired hurt', 'obstructing the field')
            THEN 1 ELSE 0
        END)                                                                         AS wickets,
    ROUND(SUM(runs_batter + wides + noballs) * 6.0
          / NULLIF(COUNT(*) FILTER (WHERE wides = 0 AND noballs = 0), 0), 2)         AS economy
FROM deliveries
WHERE bowler IS NOT NULL
GROUP BY season, bowler;
"""

INSERT_TEAM = """
INSERT INTO team_stats (season, team, matches, wins, losses, win_pct)
WITH team_appearances AS (
    SELECT season, team1 AS team, winner FROM matches
    UNION ALL
    SELECT season, team2 AS team, winner FROM matches
)
SELECT
    season,
    team,
    COUNT(*)                                                                     AS matches,
    SUM(CASE WHEN winner = team THEN 1 ELSE 0 END)                               AS wins,
    SUM(CASE WHEN winner <> team AND winner IS NOT NULL THEN 1 ELSE 0 END)       AS losses,
    ROUND(SUM(CASE WHEN winner = team THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS win_pct
FROM team_appearances
WHERE team IS NOT NULL
GROUP BY season, team;
"""

INSERT_H2H = """
INSERT INTO head_to_head (team1, team2, matches, wins_team1, wins_team2)
WITH normalized AS (
    SELECT
        CASE WHEN team1 <= team2 THEN team1 ELSE team2 END AS team1,
        CASE WHEN team1 <= team2 THEN team2 ELSE team1 END AS team2,
        winner
    FROM matches
    WHERE team1 IS NOT NULL AND team2 IS NOT NULL
)
SELECT
    team1,
    team2,
    COUNT(*)                                         AS matches,
    SUM(CASE WHEN winner = team1 THEN 1 ELSE 0 END)  AS wins_team1,
    SUM(CASE WHEN winner = team2 THEN 1 ELSE 0 END)  AS wins_team2
FROM normalized
GROUP BY team1, team2;
"""

# champion = winner of the last match by date in each season (best proxy for Final winner)
INSERT_AWARDS = """
INSERT INTO season_awards (season, orange_cap, purple_cap, champion)
WITH run_ranks AS (
    SELECT
        season,
        batter,
        SUM(runs_batter) AS runs,
        ROW_NUMBER() OVER (PARTITION BY season ORDER BY SUM(runs_batter) DESC, batter) AS rk
    FROM deliveries
    WHERE batter IS NOT NULL
    GROUP BY season, batter
),
wicket_ranks AS (
    SELECT
        season,
        bowler,
        COUNT(*) AS wickets,
        ROW_NUMBER() OVER (PARTITION BY season ORDER BY COUNT(*) DESC, bowler) AS rk
    FROM deliveries
    WHERE wicket = 1
      AND COALESCE(dismissal_type, '')
          NOT IN ('run out', 'retired hurt', 'obstructing the field')
      AND bowler IS NOT NULL
    GROUP BY season, bowler
),
champions AS (
    SELECT DISTINCT ON (season)
        season,
        winner
    FROM matches
    WHERE winner IS NOT NULL
    ORDER BY season, date DESC
)
SELECT
    r.season,
    r.batter   AS orange_cap,
    w.bowler   AS purple_cap,
    c.winner   AS champion
FROM run_ranks   r
JOIN wicket_ranks w ON r.season = w.season AND w.rk = 1
JOIN champions    c ON r.season = c.season
WHERE r.rk = 1;
"""


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    conn = connect()
    conn.autocommit = False
    cur = conn.cursor()

    # 1. Drop existing analytics tables
    print("Dropping existing analytics tables (if any)...")
    for name, _ in reversed(DDL_TABLES):
        cur.execute(f"DROP TABLE IF EXISTS {name};")
    conn.commit()

    # 2. Create tables
    print("Creating analytics tables...")
    for name, ddl in DDL_TABLES:
        cur.execute(ddl)
    conn.commit()
    print("  5 tables created.\n")

    # 3. Populate tables
    populates = [
        ("player_batting_stats", INSERT_BATTING),
        ("player_bowling_stats", INSERT_BOWLING),
        ("team_stats",           INSERT_TEAM),
        ("head_to_head",         INSERT_H2H),
        ("season_awards",        INSERT_AWARDS),
    ]
    row_counts = {}
    for table, sql in populates:
        print(f"Populating {table} ...")
        cur.execute(sql)
        conn.commit()
        cur.execute(f"SELECT COUNT(*) FROM {table};")
        n = cur.fetchone()[0]
        row_counts[table] = n
        print(f"  {n:,} rows inserted\n")

    # 4. Create indexes
    print("Creating indexes...")
    for name, sql in INDEXES:
        cur.execute(sql)
        conn.commit()
        print(f"  {name}")
    print()

    # 5. Validation
    print("=" * 64)
    print("VALIDATION")
    print("=" * 64)

    print("\nTop run scorer per season:")
    cur.execute("""
        SELECT s.season, s.player, s.runs
        FROM player_batting_stats s
        JOIN (
            SELECT season, MAX(runs) AS max_runs
            FROM player_batting_stats
            GROUP BY season
        ) mx ON s.season = mx.season AND s.runs = mx.max_runs
        ORDER BY s.season;
    """)
    for row in cur.fetchall():
        print(f"  {row[0]:12s}  {row[1]:<30} {row[2]:,} runs")

    print("\nTop wicket taker per season:")
    cur.execute("""
        SELECT s.season, s.bowler, s.wickets
        FROM player_bowling_stats s
        JOIN (
            SELECT season, MAX(wickets) AS max_wkts
            FROM player_bowling_stats
            GROUP BY season
        ) mx ON s.season = mx.season AND s.wickets = mx.max_wkts
        ORDER BY s.season;
    """)
    for row in cur.fetchall():
        print(f"  {row[0]:12s}  {row[1]:<30} {row[2]} wickets")

    print("\nCross-check totals:")
    cur.execute("SELECT SUM(runs) FROM player_batting_stats;")
    bat_runs = cur.fetchone()[0]
    cur.execute("SELECT SUM(runs_batter) FROM deliveries;")
    del_runs = cur.fetchone()[0]
    runs_ok = bat_runs == del_runs
    print(f"  Total runs  — batting_stats={bat_runs:,}  deliveries={del_runs:,}  match={'YES' if runs_ok else 'NO'}")

    cur.execute("SELECT SUM(wickets) FROM player_bowling_stats;")
    bowl_wkts = cur.fetchone()[0]
    cur.execute("""
        SELECT COUNT(*) FROM deliveries
        WHERE wicket = 1
          AND COALESCE(dismissal_type, '')
              NOT IN ('run out', 'retired hurt', 'obstructing the field');
    """)
    del_wkts = cur.fetchone()[0]
    wkts_ok = bowl_wkts == del_wkts
    print(f"  Total wkts  — bowling_stats={bowl_wkts:,}  deliveries={del_wkts:,}   match={'YES' if wkts_ok else 'NO'}")

    print("\nSeason awards:")
    cur.execute("""
        SELECT season, orange_cap, purple_cap, champion
        FROM season_awards
        ORDER BY season;
    """)
    for row in cur.fetchall():
        print(f"  {row[0]:12s}  OC: {str(row[1]):<26} PC: {str(row[2]):<26} Champion: {row[3]}")

    # 6. Final report
    print()
    print("=" * 64)
    print("STEP 4 COMPLETE\n")
    print("Tables:")
    for t, n in row_counts.items():
        print(f"  {t:<30} {n:,} rows")
    print()
    print("Rows:")
    total = sum(row_counts.values())
    for t, n in row_counts.items():
        print(f"  {t}: {n:,}")
    print(f"  {'TOTAL'}: {total:,}")
    print()
    print("Validation:")
    print(f"  runs match:    {'YES' if runs_ok else 'NO'}")
    print(f"  wickets match: {'YES' if wkts_ok else 'NO'}")
    print(f"  Indexes:       {len(INDEXES)} created")
    print("=" * 64)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
