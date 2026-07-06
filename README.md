# Lore MVP

Lore is a precedent engine for company operations — "case law for company operations." It ingests real conversation threads, extracts structured evidence about how a team actually handled situations, and answers new questions with **precedent + confidence + receipts**, never with invented policy.

**Framing rule:** Lore never says "your policy is X." It says: *"In similar past cases, your team appears to have handled it by [X]"* — with confidence, signal scores, and links to source threads.

## Quick start

```bash
cp .env.example .env
# Edit .env with GITHUB_TOKEN and ANTHROPIC_API_KEY
docker compose up --build
```

- API: http://localhost:8000
- Web UI: http://localhost:5173
- Health: http://localhost:8000/health

## API

| Method | Path | Description |
|--------|------|-------------|
| POST | `/ingest` | Ingest GitHub Discussions by repo + discussion numbers |
| POST | `/extract` | Extract one case |
| POST | `/extract/all` | Extract all cases without an extraction |
| POST | `/query` | Ask a natural-language question |
| GET | `/cases` | List cases with latest extraction |
| GET | `/cases/{id}` | Case detail + events |
| GET | `/health` | Health check |

### Example: ingest → extract → query

```bash
curl -X POST http://localhost:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"repo":"vercel/next.js","discussion_numbers":[48110]}'

curl -X POST http://localhost:8000/extract/all

curl -X POST http://localhost:8000/query \
  -H 'Content-Type: application/json' \
  -d '{"question":"How does the team handle this kind of request?"}'
```

## Architecture

Plain Python function chain — no orchestration framework:

1. **Ingest** — GitHub GraphQL → `cases` + `case_events`
2. **Extract** — one Anthropic call per case → `extractions` (+ `precedents` if surfaceable)
3. **Index** — local sentence-transformers embedding at extraction time
4. **Query** — embed question, cosine retrieval, Anthropic synthesis with receipts

## Precedent surfacing (enforced in code)

| `primary_label` | Indexed? | Tier |
|-----------------|----------|------|
| `SETTLED_PRECEDENT` | Yes | `CONFIDENT` |
| `WORKAROUND_AS_POLICY` | Yes | `CAVEATED` |
| All other labels | **No** | — |

`platform_status` (`Answered`/`Closed`) is stored for audit only and is never used in extraction or surfacing decisions.

## Evaluation harness

```bash
python scripts/eval.py scripts/ground_truth.example.json --re-extract
```

Reports discrimination failures first (non-`SETTLED_PRECEDENT` ground truth labeled `SETTLED_PRECEDENT` with `HIGH` confidence), then label and per-signal match rates.

## Self-hosting on your own infrastructure

### Prerequisites

- Docker and Docker Compose
- `GITHUB_TOKEN` (read access to target repos/discussions)
- `ANTHROPIC_API_KEY`

### Three commands from clone to running UI

```bash
git clone <repo-url> && cd lore
cp .env.example .env   # fill in keys
docker compose up --build
```

Open http://localhost:5173

### Where data lives

Postgres data is in the named Docker volume `lore_pgdata`. Nothing is written outside the host unless you run backup scripts.

Wipe all local data:

```bash
docker compose down -v
```

### Backup / restore

```bash
./scripts/backup.sh
./scripts/restore.sh backups/lore_YYYYMMDD_HHMMSS.sql
```

### Network egress (only two outbound destinations)

1. **GitHub API** — discussion ingestion (`POST /ingest`)
2. **Anthropic API** — extraction and query synthesis

Embeddings run locally via `sentence-transformers`. No other external calls.

### Pluggable LLM endpoint

Set in `.env`:

- `ANTHROPIC_BASE_URL` — proxy/gateway URL (default `https://api.anthropic.com`)
- `ANTHROPIC_MODEL` — model name (default `claude-sonnet-4-6`)

## Configuration (`.env`)

See `.env.example` for all variables:

- `GITHUB_TOKEN`, `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`, `ANTHROPIC_MODEL`
- `DATABASE_URL`
- `INGEST_COMMENT_CAP` (default 400)
- `INGEST_CHAR_CAP` (default 150000)
- `SIMILARITY_FLOOR` (default 0.35)
- `EMBEDDING_MODEL` (default `all-MiniLM-L6-v2`)

## Acceptance criteria checklist

- [ ] **1. Ingest counts** — Small discussion stores with `partial_visibility=false`; very large thread hits cap with correct counts.
- [ ] **2. Extraction schema** — Valid JSON; five signals in separate DB columns.
- [ ] **3. Non-surfaceable labels** — `DISPUTED`, `NOISE`, `REVERSED_OR_SUPERSEDED`, `ONE_OFF` never in `precedents` or `/query` answers.
- [ ] **4. Workaround caveat** — `WORKAROUND_AS_POLICY` appears only with caveat framing.
- [ ] **5. No-match query** — Unmatched question returns "no precedent found" without LLM guess.
- [ ] **6. Receipts** — Every cited precedent includes URL + five separate signal scores.
- [ ] **7. Platform status unused** — `platform_status` only in ingestion/admin paths (`grep platform_status api/`).
- [ ] **8. Partial visibility** — Extraction on partial case never returns `HIGH` confidence for consensus-dependent judgments.

Verify #7:

```bash
grep -R "platform_status" api/ --exclude-dir=__pycache__
```

Expected: ingestion storage, case listing/detail display only — not extraction or query logic.

## Project layout

```
api/           FastAPI backend + prompts
web/           Minimal React UI (Vite)
scripts/       eval.py, backup.sh, restore.sh
docker-compose.yml
.env.example
```
