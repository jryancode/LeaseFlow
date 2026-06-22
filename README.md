# LeaseFlow AI

**Autonomous AI agents for real estate leasing & property operations.**
One agent brain handles lead qualification, tour booking, lease-policy Q&A, and
maintenance triage — across SMS, voice, and web chat — supervised in real time
from an operations dashboard.

> Runs fully locally with **zero API keys** (a deterministic agent simulator drives
> the exact same tool layer, audit logging, and pipeline as the real models).
> Add an OpenAI or Anthropic key to switch the same loop onto live LLMs.

![Dashboard](docs/dashboard.png)

---

## Why this exists

Property managers lose most of their leads to slow response time — a prospect who
texts at 9 PM gets a callback two days later, after they've toured three other
places. Meanwhile leasing agents drown in "is this still available?", tour
scheduling, no-show chasing, and maintenance intake.

LeaseFlow puts an AI agent on the front line 24/7. It qualifies the lead, checks
**real** live inventory, books the tour into the calendar, answers policy
questions **grounded in the actual lease documents** (no hallucinated rules), and
triages maintenance into work orders — while a human supervises every thread from
the dashboard.

---

## What it does

| Capability | How |
|---|---|
| **Lead qualification** | Agent extracts budget, beds, move-in date, pets; scores and advances the lead through the pipeline |
| **Live availability** | `check_availability` tool queries the unit database — the agent can never invent a listing or price |
| **Autonomous tour booking** | `book_tour` writes to the calendar and moves the lead to *Tour scheduled*; a hard guardrail blocks booking unavailable units |
| **Grounded policy answers (RAG)** | `search_knowledge` retrieves from lease docs and answers **with a citation** |
| **Maintenance triage** | Classifies category + urgency and opens a work order; floods/leaks → emergency |
| **One brain, every channel** | SMS, voice, and web chat all route to the same agent loop and the same tools |
| **Supervised + observable** | Live pipeline, tours, work orders, and a streaming tool-call audit trail with latencies |

---

## Architecture

![Architecture](docs/architecture.png)

The design decision that matters: **the MCP tool layer is the integration
boundary.** The agent only ever touches the world through a small set of typed
tools. Connecting a real CRM, calendar, or property-management system means adding
a tool — not rewriting the agent. The agent loop is **model-agnostic** (OpenAI,
Claude, or the offline simulator) and **channel-agnostic** (a thin adapter
normalizes every channel into one message schema).

See [`docs/architecture.md`](docs/architecture.md) for the full data flow.

---

## Quickstart

```bash
git clone https://github.com/<you>/leaseflow-ai
cd leaseflow-ai
./scripts/run.sh           # creates venv, seeds DB, starts server
# open http://localhost:8000
```

Or with Docker:

```bash
docker compose up --build
# open http://localhost:8000
```

Then, in the left panel, text the agent (or click a quick-reply) and watch the
ops board on the right update live.

### Switch to real LLMs / channels

```bash
cp .env.example .env
# set LEASEFLOW_PROVIDER=openai (or claude) and add your API key
```

No code changes — the same agent loop runs on GPT-4-class, Claude, or the local
simulator.

---

## Tech stack

**Backend** FastAPI · Python · model-agnostic agent loop
**Agent** OpenAI / Anthropic tool-calling · MCP-style tool layer · RAG retrieval
**Data** PostgreSQL / Supabase in prod (pgvector for RAG) · SQLite locally
**Frontend** Realtime ops dashboard (ships as a single-page app; Next.js in prod)
**Channels** Twilio (SMS/voice/WhatsApp) · ElevenLabs TTS · Whisper/Deepgram STT
**Automation** n8n for follow-up sequences
**Infra** Docker · VPS · Cloudflare Tunnel · Langfuse + Sentry observability

Every technology maps to a real production requirement — see
[`docs/architecture.md`](docs/architecture.md) for the rationale.

---

## Reliability: evals are first-class

Agent behavior is asserted by a guardrail suite, not just "does it run":

```bash
python -m evals.run_evals
```

```
[1] Qualification extracts structured fields           ✓✓✓✓
[2] GUARDRAIL: never book an unavailable unit           ✓
[3] Tour booking works for an available unit            ✓✓
[4] Policy answers come from the KB, with a citation    ✓✓✓
[5] Maintenance → work order with correct urgency       ✓✓
RESULT: 12 passed, 0 failed
```

This suite gates CI, so a regression that lets the agent book a leased unit or
hallucinate a policy fails the build.

---

## Repository layout

```
leaseflow-ai/
├── backend/app/
│   ├── main.py            # FastAPI: channels, dashboard API, static serving
│   ├── agent/
│   │   ├── loop.py        # model-agnostic agent loop (openai|claude|local)
│   │   └── embeddings.py  # RAG embeddings (OpenAI or offline fallback)
│   ├── tools.py           # MCP-style tool layer (the integration boundary)
│   └── db/database.py     # schema + seed (Postgres-shaped, SQLite-backed)
├── frontend/index.html    # realtime ops dashboard
├── evals/run_evals.py     # behavioral guardrail suite
├── docs/                  # architecture diagram + screenshots
├── scripts/run.sh         # one-command local run
├── Dockerfile · docker-compose.yml
└── .env.example
```

---

## Roadmap

- **MVP (done):** SMS lead → qualify → check availability → book tour → pipeline
- **Demo features (done):** voice + chat channels on one brain, RAG policy Q&A,
  maintenance triage, live audit trail, eval suite
- **Production:** Twilio + ElevenLabs voice path, Supabase migration + RLS
  multi-tenancy, n8n follow-up sequences, Langfuse tracing, Cloudflare deploy

---

## License

MIT
