"""
Step 3 — Load matches.csv and deliveries.csv into PostgreSQL database: ipl
"""
import csv
import os
import time
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

# ── Config ─────────────────────────────────────────────────────────────────────
DB = dict(
    host=os.getenv("DB_HOST", "127.0.0.1"),
    port=int(os.getenv("DB_PORT", "5432")),
    dbname=os.getenv("DB_NAME", "ipl"),
    user=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD", ""),
)

BASE_DIR       = Path(__file__).resolve().parent.parent
MATCHES_CSV    = BASE_DIR / "data" / "processed" / "matches.csv"
DELIVERIES_CSV = BASE_DIR / "data" / "processed" / "deliveries.csv"


# ── Helpers ────────────────────────────────────────────────────────────────────
def connect():
    return psycopg2.connect(**DB)


def nullify(val: str):
    """Convert empty CSV strings to None (NULL in DB)."""
    return None if val.strip() == "" else val


def load_csv(path: Path) -> tuple[list[str], list[list]]:
    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        headers = next(reader)
        for row in reader:
            rows.append([nullify(v) for v in row])
    return headers, rows


# ── Schema ─────────────────────────────────────────────────────────────────────
DDL_MATCHES = """
CREATE TABLE IF NOT EXISTS matches (
    match_id         BIGINT      PRIMARY KEY,
    season           TEXT        NOT NULL,
    date             DATE,
    team1            TEXT,
    team2            TEXT,
    winner           TEXT,
    venue            TEXT,
    city             TEXT,
    player_of_match  TEXT,
    toss_winner      TEXT,
    toss_decision    TEXT
);
"""

DDL_DELIVERIES = """
CREATE TABLE IF NOT EXISTS deliveries (
    match_id         BIGINT      NOT NULL,
    season           TEXT        NOT NULL,
    inning           SMALLINT    NOT NULL,
    over             SMALLINT    NOT NULL,
    ball             SMALLINT,
    ball_seq         SMALLINT    NOT NULL,
    batting_team     TEXT,
    bowling_team     TEXT,
    batter           TEXT,
    bowler           TEXT,
    non_striker      TEXT,
    runs_batter      SMALLINT,
    runs_extras      SMALLINT,
    runs_total       SMALLINT,
    wides            SMALLINT    NOT NULL DEFAULT 0,
    noballs          SMALLINT    NOT NULL DEFAULT 0,
    byes             SMALLINT    NOT NULL DEFAULT 0,
    legbyes          SMALLINT    NOT NULL DEFAULT 0,
    wicket           SMALLINT,
    player_out       TEXT,
    dismissal_type   TEXT,
    PRIMARY KEY (match_id, inning, over, ball_seq)
);
"""

INDEXES = [
    # matches
    ("idx_matches_season",     "CREATE INDEX IF NOT EXISTS idx_matches_season    ON matches (season);"),
    ("idx_matches_teams",      "CREATE INDEX IF NOT EXISTS idx_matches_teams     ON matches (team1, team2);"),
    # deliveries
    ("idx_del_match_id",       "CREATE INDEX IF NOT EXISTS idx_del_match_id      ON deliveries (match_id);"),
    ("idx_del_season",         "CREATE INDEX IF NOT EXISTS idx_del_season        ON deliveries (season);"),
    ("idx_del_batter",         "CREATE INDEX IF NOT EXISTS idx_del_batter        ON deliveries (batter);"),
    ("idx_del_bowler",         "CREATE INDEX IF NOT EXISTS idx_del_bowler        ON deliveries (bowler);"),
]


# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    conn = connect()
    conn.autocommit = False
    cur = conn.cursor()

    # ── 1. Create tables ───────────────────────────────────────────────────────
    print("Creating tables...")
    cur.execute("DROP TABLE IF EXISTS deliveries CASCADE;")
    cur.execute("DROP TABLE IF EXISTS matches CASCADE;")
    cur.execute(DDL_MATCHES)
    cur.execute(DDL_DELIVERIES)
    conn.commit()
    print("  matches and deliveries tables created.\n")

    # ── 2. Load matches.csv ────────────────────────────────────────────────────
    print(f"Loading {MATCHES_CSV.name} ...")
    t0 = time.time()
    headers, rows = load_csv(MATCHES_CSV)
    placeholders = ",".join(["%s"] * len(headers))
    cols = ",".join(headers)
    execute_values(
        cur,
        f"INSERT INTO matches ({cols}) VALUES %s",
        rows,
        page_size=500,
    )
    conn.commit()
    elapsed = time.time() - t0
    print(f"  {len(rows):,} rows inserted in {elapsed:.1f}s\n")

    # ── 3. Load deliveries.csv ─────────────────────────────────────────────────
    print(f"Loading {DELIVERIES_CSV.name} ...")
    t0 = time.time()
    headers, rows = load_csv(DELIVERIES_CSV)
    cols = ",".join(headers)
    BATCH = 5000
    total = 0
    for i in range(0, len(rows), BATCH):
        batch = rows[i : i + BATCH]
        execute_values(
            cur,
            f"INSERT INTO deliveries ({cols}) VALUES %s",
            batch,
            page_size=BATCH,
        )
        total += len(batch)
        conn.commit()
        print(f"  ...{total:,} rows loaded", end="\r")
    elapsed = time.time() - t0
    print(f"  {total:,} rows inserted in {elapsed:.1f}s\n")

    # ── 4. Create indexes ──────────────────────────────────────────────────────
    print("Creating indexes...")
    for name, sql in INDEXES:
        cur.execute(sql)
        conn.commit()
        print(f"  {name} created")
    print()

    # ── 5. Validation ──────────────────────────────────────────────────────────
    print("=" * 55)
    print("VALIDATION")
    print("=" * 55)

    # Row counts
    cur.execute("SELECT COUNT(*) FROM matches;")
    match_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM deliveries;")
    del_count = cur.fetchone()[0]
    print(f"\nRow counts:")
    print(f"  matches:    {match_count:,}")
    print(f"  deliveries: {del_count:,}")

    # Duplicate match_id in matches
    cur.execute("SELECT COUNT(*) FROM (SELECT match_id FROM matches GROUP BY match_id HAVING COUNT(*) > 1) t;")
    dup_matches = cur.fetchone()[0]
    print(f"\nDuplicate match_ids in matches: {dup_matches}  ({'FAIL' if dup_matches else 'PASS'})")

    # Duplicate PK in deliveries
    cur.execute("""
        SELECT COUNT(*) FROM (
            SELECT match_id, inning, over, ball_seq
            FROM deliveries
            GROUP BY match_id, inning, over, ball_seq
            HAVING COUNT(*) > 1
        ) t;
    """)
    dup_del = cur.fetchone()[0]
    print(f"Duplicate delivery PKs:         {dup_del}  ({'FAIL' if dup_del else 'PASS'})")

    # NULL percentages for key columns
    print("\nNULL % on key columns:")
    null_checks = [
        ("matches",    "season"),
        ("matches",    "winner"),
        ("matches",    "date"),
        ("deliveries", "batter"),
        ("deliveries", "bowler"),
        ("deliveries", "runs_total"),
    ]
    for table, col in null_checks:
        cur.execute(f"""
            SELECT ROUND(100.0 * SUM(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END) / COUNT(*), 2)
            FROM {table};
        """)
        pct = cur.fetchone()[0]
        print(f"  {table}.{col}: {pct}% NULL")

    # Deliveries per season
    print("\nDeliveries per season:")
    cur.execute("SELECT season, COUNT(*) AS cnt FROM deliveries GROUP BY season ORDER BY season;")
    for row in cur.fetchall():
        print(f"  {row[0]:12s}: {row[1]:,}")

    # Top 10 run scorers
    print("\nTop 10 run scorers (all time):")
    cur.execute("""
        SELECT batter, SUM(runs_batter) AS total_runs
        FROM deliveries
        WHERE batter IS NOT NULL
        GROUP BY batter
        ORDER BY total_runs DESC
        LIMIT 10;
    """)
    for rank, (name, runs) in enumerate(cur.fetchall(), 1):
        print(f"  {rank:2}. {name:<30} {runs:,} runs")

    # Top 10 wicket takers
    print("\nTop 10 wicket takers (all time):")
    cur.execute("""
        SELECT bowler, COUNT(*) AS wickets
        FROM deliveries
        WHERE wicket = 1
          AND dismissal_type NOT IN ('run out', 'retired hurt', 'obstructing the field')
          AND bowler IS NOT NULL
        GROUP BY bowler
        ORDER BY wickets DESC
        LIMIT 10;
    """)
    for rank, (name, wkts) in enumerate(cur.fetchall(), 1):
        print(f"  {rank:2}. {name:<30} {wkts} wickets")

    # ── 6. Final report ────────────────────────────────────────────────────────
    print()
    print("=" * 55)
    print("STEP 3 COMPLETE\n")
    print(f"Database:  ipl  (PostgreSQL 18 @ 127.0.0.1:5432)")
    print(f"Tables:    matches, deliveries")
    print(f"Rows:      matches={match_count:,}  deliveries={del_count:,}")
    print(f"Indexes:   {len(INDEXES)} created")
    print(f"Validation passed: {'YES' if dup_matches == 0 and dup_del == 0 else 'NO — see warnings above'}")
    print("=" * 55)

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
