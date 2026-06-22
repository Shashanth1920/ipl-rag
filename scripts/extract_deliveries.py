import json
import csv
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from team_canonical import canonicalize

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).resolve().parent.parent
JSON_DIR   = BASE_DIR / "data" / "raw" / "raw" / "ipl_json (1)"
OUTPUT_CSV = BASE_DIR / "data" / "processed" / "deliveries.csv"

FIELDS = [
    "match_id", "season", "inning",
    "over", "ball", "ball_seq",
    "batting_team", "bowling_team",
    "batter", "bowler", "non_striker",
    "runs_batter", "runs_extras", "runs_total",
    "wides", "noballs", "byes", "legbyes",
    "wicket", "player_out", "dismissal_type",
]


def extract_deliveries(filepath: Path) -> list[dict]:
    with open(filepath, encoding="utf-8") as f:
        raw = json.load(f)

    info   = raw.get("info", {})
    match_id = filepath.stem
    season   = info.get("season")
    teams    = info.get("teams", [])          # [team_a, team_b]
    rows     = []

    for inning_idx, innings in enumerate(raw.get("innings", []), start=1):
        batting_team = innings.get("team")
        # bowling team = the other team in the match
        bowling_team = next(
            (t for t in teams if t != batting_team), None
        )

        for over_obj in innings.get("overs", []):
            deliveries = over_obj.get("deliveries", [])
            for ball_seq, ball_obj in enumerate(deliveries, start=1):
                actual = ball_obj.get("actual_delivery", "")
                # parse "over.ball" from actual_delivery string
                # ball repeats for wides/no-balls (expected cricket behaviour)
                try:
                    parts = str(actual).split(".")
                    over_num = int(parts[0])
                    ball_num = int(parts[1])
                except (IndexError, ValueError):
                    over_num = over_obj.get("over")
                    ball_num = None

                runs        = ball_obj.get("runs", {})
                extras      = ball_obj.get("extras", {})
                wickets     = ball_obj.get("wickets", [])
                first_wkt   = wickets[0] if wickets else {}

                rows.append({
                    "match_id":       match_id,
                    "season":         season,
                    "inning":         inning_idx,
                    "over":           over_num,
                    "ball":           ball_num,
                    "ball_seq":       ball_seq,
                    "batting_team":   canonicalize(batting_team),
                    "bowling_team":   canonicalize(bowling_team),
                    "batter":         ball_obj.get("batter"),
                    "bowler":         ball_obj.get("bowler"),
                    "non_striker":    ball_obj.get("non_striker"),
                    "runs_batter":    runs.get("batter"),
                    "runs_extras":    runs.get("extras"),
                    "runs_total":     runs.get("total"),
                    "wides":          extras.get("wides", 0),
                    "noballs":        extras.get("noballs", 0),
                    "byes":           extras.get("byes", 0),
                    "legbyes":        extras.get("legbyes", 0),
                    "wicket":         1 if wickets else 0,
                    "player_out":     first_wkt.get("player_out"),
                    "dismissal_type": first_wkt.get("kind"),
                })

    return rows


def main():
    if not JSON_DIR.exists():
        raise FileNotFoundError(f"JSON directory not found: {JSON_DIR}")

    json_files = sorted(JSON_DIR.glob("*.json"))
    print(f"Found {len(json_files)} JSON files\n")

    all_rows   = []
    failed     = []
    processed  = 0

    for fp in json_files:
        try:
            rows = extract_deliveries(fp)
            all_rows.extend(rows)
            processed += 1
        except Exception as e:
            failed.append(fp.name)
            print(f"  FAILED: {fp.name} — {e}")

    print(f"Matches processed:    {processed}")
    print(f"Deliveries extracted: {len(all_rows)}")

    # ── Write CSV ──────────────────────────────────────────────────────────────
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"Rows written:         {len(all_rows)}")
    print(f"Output:               {OUTPUT_CSV}\n")

    # ── Validation ─────────────────────────────────────────────────────────────

    # Check 1: unique (match_id, inning, over, ball_seq)
    # Note: (match_id, inning, over, ball) has expected repeats for wides/no-balls —
    # those don't advance the legal delivery count so ball resets to the same number.
    # ball_seq is the true unique index (delivery position within the over).
    seen  = set()
    dupes = []
    for r in all_rows:
        key = (r["match_id"], r["inning"], r["over"], r["ball_seq"])
        if key in seen:
            dupes.append(key)
        seen.add(key)
    if dupes:
        print(f"  WARNING — {len(dupes)} duplicate (match_id, inning, over, ball_seq) keys")
        print(f"  Examples: {dupes[:5]}")
    else:
        print("  Check 1 PASSED: No duplicate (match_id, inning, over, ball_seq) keys")

    # Informational: how many deliveries share the same (match_id, inning, over, ball)
    seen2  = set()
    ball_repeats = 0
    for r in all_rows:
        key = (r["match_id"], r["inning"], r["over"], r["ball"])
        if key in seen2:
            ball_repeats += 1
        seen2.add(key)
    print(f"  Note: {ball_repeats} deliveries share a ball number with another in the same over "
          f"(wides/no-balls — expected cricket behaviour, not data errors)")

    # Check 2: runs_total >= runs_batter
    bad_runs = [
        (r["match_id"], r["inning"], r["over"], r["ball"])
        for r in all_rows
        if r["runs_total"] is not None
        and r["runs_batter"] is not None
        and r["runs_total"] < r["runs_batter"]
    ]
    if bad_runs:
        print(f"  WARNING — {len(bad_runs)} rows where runs_total < runs_batter")
        print(f"  Examples: {bad_runs[:5]}")
    else:
        print("  Check 2 PASSED: runs_total >= runs_batter for all rows")

    # Check 3: season not null
    null_season = [r["match_id"] for r in all_rows if r["season"] is None]
    if null_season:
        unique_bad = list(set(null_season))
        print(f"  WARNING — null season in {len(unique_bad)} match(es): {unique_bad[:5]}")
    else:
        print("  Check 3 PASSED: No null seasons")

    # Check 4: deliveries per season
    season_counts: dict = {}
    for r in all_rows:
        s = str(r["season"]) if r["season"] is not None else "NULL"
        season_counts[s] = season_counts.get(s, 0) + 1

    season_dist = "\n".join(
        f"    {s}: {c}" for s, c in sorted(season_counts.items())
    )

    # ── Final report ───────────────────────────────────────────────────────────
    print()
    print("=" * 50)
    print("STEP 2 COMPLETE\n")
    print(f"Rows:    {len(all_rows)}")
    print(f"Columns: {len(FIELDS)}  {FIELDS}")
    print(f"Failed files: {failed if failed else 'None'}")
    print(f"Season distribution:\n{season_dist}")
    print("=" * 50)


if __name__ == "__main__":
    main()
