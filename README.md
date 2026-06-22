# IPL Cricket RAG — Natural Language Query Engine

A retrieval-augmented generation (RAG) system for querying IPL cricket statistics
using natural language. Questions are routed to rule-based SQL templates against a
PostgreSQL database; a local Ollama LLM optionally phrases the results into fluent
natural-language answers.

No embeddings. No vector database. No cloud API required.

---

## Architecture

```
User question
      │
      ▼
┌─────────────┐     confidence < 0.20     ┌───────────────┐
│   Router    │ ─────────────────────────▶│  Fallback msg │
│  router.py  │                           └───────────────┘
└─────────────┘
      │ RouteResult (query_type, entities, table)
      ▼
┌──────────────────┐   DB error / empty    ┌───────────────┐
│  Query Engine    │ ─────────────────────▶│  Fallback msg │
│ query_engine.py  │                       └───────────────┘
└──────────────────┘
      │ rows (list of dicts)
      ▼
┌─────────────┐   USE_LLM=0 or Ollama down
│  LLM Layer  │ ──────────────────────────▶ deterministic answer
│   llm.py   │
└─────────────┘
      │
      ▼
  Natural-language answer
```

### Query types supported

| Query type | Example question |
|---|---|
| `winner_lookup` | "Who won MI vs CSK in 2019?" |
| `batting_stats` | "Virat Kohli's runs in 2016" |
| `bowling_stats` | "Top wicket takers in IPL 2019" |
| `season_awards` | "Who won the Orange Cap in 2020?" |
| `head_to_head` | "MI vs CSK all-time head to head" |
| `team_stats` | "CSK win percentage by season" |
| `comparison` | "Compare Rohit Sharma and Virat Kohli" |
| `summary` | "Career stats of MS Dhoni" |

---

## Project Structure

```
ipl-rag/
├── app/
│   ├── qa_engine.py         # Orchestrates the full pipeline (entry point)
│   ├── router.py            # Rule-based question classifier + entity extractor
│   ├── query_engine.py      # SQL builder + executor, returns QueryResult
│   ├── llm.py               # Ollama integration — phrases SQL rows as natural language
│   └── hard_validation.py   # Input guards and edge-case validators
├── scripts/
│   ├── extract_matches.py   # JSON → matches.csv
│   ├── extract_deliveries.py# JSON → deliveries.csv
│   ├── load_postgres.py     # CSVs → PostgreSQL
│   ├── create_analytics.py  # Builds derived analytics tables
│   ├── team_canonical.py    # Team name normalisation helper
│   └── README.md            # ETL run instructions
├── data/
│   ├── raw/                 # Raw CricSheet JSON (not committed — see data/README.md)
│   └── processed/           # Generated CSVs (not committed)
├── .env.example             # Environment variable template
├── requirements.txt
└── README.md
```

---

## Prerequisites

| Requirement | Version |
|---|---|
| Python | 3.10+ |
| PostgreSQL | 14+ |
| Ollama | latest |
| Ollama model | `qwen2.5:3b` (or any model you prefer) |

---

## Setup

### 1. Clone and install dependencies

```bash
git clone https://github.com/your-username/ipl-rag.git
cd ipl-rag
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
# Edit .env with your PostgreSQL credentials and Ollama settings
```

### 3. Set up the database

Create a PostgreSQL database named `ipl`, then set credentials via environment
variables (see `.env.example`) — no hardcoded passwords needed.

### 4. Download raw data and run ETL

Download the IPL JSON dataset from [Cricsheet](https://cricsheet.org/downloads/)
and follow the instructions in [data/README.md](data/README.md).

```bash
python scripts/extract_matches.py
python scripts/extract_deliveries.py
python scripts/load_postgres.py
python scripts/create_analytics.py
```

### 5. Start Ollama (optional — for LLM-phrased answers)

```bash
ollama serve
ollama pull qwen2.5:3b
```

---

## Usage

### Interactive CLI

```bash
python app/qa_engine.py
```

```
IPL QA — type your question and press Enter. Type 'exit' to quit.

Question: Who won the most matches in IPL 2016?
Answer  : Sunrisers Hyderabad won the most matches in IPL 2016.

Question: Head to head between Mumbai Indians and Chennai Super Kings
Answer  : Mumbai Indians played against Chennai Super Kings in 41 matches
          with Chennai Super Kings having 21 wins and Mumbai Indians having 20 wins.
```

### Programmatic API

```python
from app.qa_engine import ask

result = ask("Top wicket takers in IPL 2019")
print(result.answer)
print(result.query)      # SQL that was executed
print(result.latency_ms) # end-to-end latency
```

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `DB_HOST` | `127.0.0.1` | PostgreSQL host |
| `DB_PORT` | `5432` | PostgreSQL port |
| `DB_NAME` | `ipl` | Database name |
| `DB_USER` | `postgres` | Database user |
| `DB_PASSWORD` | *(empty)* | Database password — **set this in `.env`** |
| `USE_LLM` | `1` | Set to `0` to skip Ollama and return the deterministic answer |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Ollama model name |
| `OLLAMA_TIMEOUT` | `30` | Seconds before Ollama request times out |

---

## Reliability

- If Ollama is **down or slow**, the system returns the deterministic SQL-formatted answer — no crash, no hang beyond the timeout.
- If the question **cannot be routed** (confidence < 0.20), a safe fallback message is returned.
- If the **database query fails**, the error is captured in `QAResult.error` and the fallback message is shown.
- The LLM is **never called** when rows are empty or when any error occurred upstream.

---

## Data coverage

- Seasons: **2007/08 – 2026** (as available in the CricSheet dataset)
- Questions referencing seasons outside this range return a clear out-of-range message.

---

## License

MIT
