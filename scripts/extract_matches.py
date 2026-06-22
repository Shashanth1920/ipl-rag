import json
import csv
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from team_canonical import canonicalize

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).resolve().parent.parent
JSON_DIR   = BASE_DIR / "data" / "raw" / "raw" / "ipl_json (1)"
OUTPUT_CSV = BASE_DIR / "data" / "processed" / "matches.csv"

FIELDS = [
    "match_id", "season", "date", "team1", "team2",
    "winner", "venue", "city", "player_of_match",
    "toss_winner", "toss_decision",
]


def extract_match(filepath: Path) -> dict:
    with open(filepath, encoding="utf-8") as f:
        raw = json.load(f)

    info = raw.get("info", {})
    teams = info.get("teams", [])
    outcome = info.get("outcome", {})
    toss = info.get("toss", {})
    pom = info.get("player_of_match", [])
    dates = info.get("dates", [])

    return {
        "match_id":       filepath.stem,
        "season":         info.get("season"),
        "date":           dates[0] if dates else None,
        "team1":          canonicalize(teams[0] if len(teams) > 0 else None),
        "team2":          canonicalize(teams[1] if len(teams) > 1 else None),
        "winner":         canonicalize(outcome.get("winner")),
        "venue":          info.get("venue"),
        "city":           info.get("city"),
        "player_of_match": pom[0] if pom else None,
        "toss_winner":    canonicalize(toss.get("winner")),
        "toss_decision":  toss.get("decision"),
    }


def main():
    if not JSON_DIR.exists():
        raise FileNotFoundError(f"JSON directory not found: {JSON_DIR}")

    json_files = sorted(JSON_DIR.glob("*.json"))
    print(f"Found {len(json_files)} JSON files in {JSON_DIR}\n")

    rows = []
    failed = []

    for fp in json_files:
        try:
            rows.append(extract_match(fp))
        except Exception as e:
            failed.append(fp.name)
            print(f"  FAILED: {fp.name} — {e}")

    # ── Write CSV ──────────────────────────────────────────────────────────────
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nWrote {len(rows)} rows to {OUTPUT_CSV}\n")

    # ── Validation ─────────────────────────────────────────────────────────────

    # Check 1: duplicate match_ids
    ids = [r["match_id"] for r in rows]
    duplicates = [mid for mid in set(ids) if ids.count(mid) > 1]

    # Check 2: winner must belong to team1 or team2
    bad_winner = [
        r["match_id"]
        for r in rows
        if r["winner"] is not None
        and r["winner"] not in (r["team1"], r["team2"])
    ]
    if bad_winner:
        print(f"  WARNING — winner not in teams for match_ids: {bad_winner}")

    # Check 3: season must not be null
    null_season = [r["match_id"] for r in rows if r["season"] is None]
    if null_season:
        print(f"  WARNING — null season for match_ids: {null_season}")

    # Check 4: matches per season
    season_counts: dict = {}
    for r in rows:
        s = str(r["season"]) if r["season"] is not None else "NULL"
        season_counts[s] = season_counts.get(s, 0) + 1

    season_dist = "\n".join(
        f"    {s}: {c}" for s, c in sorted(season_counts.items())
    )

    # ── Final report ───────────────────────────────────────────────────────────
    print("=" * 50)
    print("STEP 1 COMPLETE\n")
    print(f"Rows:    {len(rows)}")
    print(f"Columns: {len(FIELDS)}  {FIELDS}")
    print(f"Failed files: {failed if failed else 'None'}")
    print(f"Duplicates:   {duplicates if duplicates else 'None'}")
    print(f"Season distribution:\n{season_dist}")
    print("=" * 50)


if __name__ == "__main__":
    main()
