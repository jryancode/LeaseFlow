# Architecture

![Architecture](architecture.png)

## Design principles

**1. One agent brain, many channels.** SMS, voice, and web chat are just
transports. Each has a thin adapter that turns an inbound message into a single
normalized schema, then calls `agent_turn()`. Leasing logic is written once and
behaves identically everywhere. Adding WhatsApp is a new adapter, not a new agent.

**2. The MCP tool layer is the integration boundary.** The agent acts on the
world *only* through typed tools (`check_availability`, `book_tour`,
`search_knowledge`, `create_work_order`, `update_lead`). This has three payoffs:

- **Safety** — the agent cannot invent a unit, price, or policy. Every fact comes
  from a tool result sourced from the database.
- **Swappability** — connecting a real CRM or calendar means implementing a tool
  with the same signature. In production these tools live behind an MCP server;
  here they're in-process functions with identical JSON schemas, so promoting them
  is a move-the-file change.
- **Observability** — every tool call is timed and logged, producing the audit
  trail the dashboard streams.

**3. Model-agnostic loop.** `LEASEFLOW_PROVIDER` selects `openai`, `claude`, or
`local`. The real providers use native tool-calling; the local simulator is a
deterministic rule engine that drives the *same* tools, logging, and pipeline
updates. That makes the demo runnable with no keys and lets the eval suite run
free in CI.

## Request flow: "lead texts in → tour booked"

```
Twilio webhook
   → POST /api/message {channel, phone, text}
   → get_or_create_lead + conversation
   → agent_turn()
        ├─ extract structured fields
        ├─ update_lead   (persist + score)        [tool]
        ├─ check_availability                       [tool]  ← reads units table
        └─ book_tour     (guardrail: must be available) [tool]
   → reply returned to channel
   → dashboard /api/dashboard reflects new lead, tour, tool calls
```

## Data model (Postgres-shaped, SQLite locally)

`properties · units · leads · conversations · messages · tours · work_orders ·
documents (RAG chunks + embedding) · tool_calls (audit)`

The schema is written to map 1:1 onto Supabase/Postgres. The only prod-specific
change is the `documents.embedding` column becoming a `pgvector` type and the
connection string changing. Row-Level Security policies isolate per-property-
manager data for multi-tenancy, with roles for admin / leasing agent / VA.

## RAG

Lease policies are chunked and embedded (OpenAI `text-embedding-3-small` in prod,
a deterministic local embedding offline). `search_knowledge` does cosine
similarity over the vectors and returns the top chunks; the agent answers from
them and cites the source policy, so it never fabricates a rule — important for
liability.

## Why each technology

| Choice | Reason |
|---|---|
| FastAPI | async, webhook-friendly, fast to ship |
| MCP tool layer | swappable integrations; the agent's only way to act |
| OpenAI + Claude | route by task; model-agnostic loop avoids lock-in |
| Supabase/Postgres + pgvector | DB, auth, RLS multi-tenancy, and vector search in one |
| Twilio + ElevenLabs + Whisper | production voice/SMS path |
| n8n | visual follow-up/email workflows |
| Docker + VPS + Cloudflare Tunnel | reproducible, secure deploy with no open ports |
| Langfuse + Sentry | LLM cost/latency tracing + error tracking |
