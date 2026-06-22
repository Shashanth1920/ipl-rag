# ETL Scripts

Run these **in order** from the project root after downloading the raw data
(see [../data/README.md](../data/README.md)).

| Step | Script | What it does |
|------|--------|--------------|
| 1 | `extract_matches.py` | Parses match-level JSON → `data/processed/matches.csv` |
| 2 | `extract_deliveries.py` | Parses ball-by-ball JSON → `data/processed/deliveries.csv` |
| 3 | `load_postgres.py` | Loads both CSVs into PostgreSQL (`matches`, `deliveries` tables) |
| 4 | `create_analytics.py` | Builds derived analytics views/tables used by the query engine |
| 5 *(optional)* | `audit.py` | Read-only validation report — checks row counts, NULL rates, aggregate totals, and benchmark query latency |

```bash
python scripts/extract_matches.py
python scripts/extract_deliveries.py
python scripts/load_postgres.py
python scripts/create_analytics.py

# optional — validate the database is healthy before running the app
python scripts/audit.py
```

## Prerequisites

- PostgreSQL running locally on port 5432 with a database named `ipl`
- DB credentials configured (see `.env.example` in the project root)
- Python dependencies installed: `pip install -r requirements.txt`
