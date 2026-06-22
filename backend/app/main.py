"""
LeaseFlow AI -- FastAPI application.

Exposes:
  POST /api/message        unified channel endpoint (sms | chat | voice)
  GET  /api/dashboard      everything the ops dashboard needs in one call
  GET  /api/conversation/{id}
  POST /api/seed/reset     wipe leads/convos for a clean demo run
  GET  /                   serves the single-page dashboard

In production the /api/message endpoint sits behind Twilio (SMS/voice/WhatsApp)
webhooks and a web-chat widget. The voice path adds STT (Whisper/Deepgram) in
front and ElevenLabs TTS after -- but it calls this exact same handler, because
the agent brain is channel-agnostic.
"""

import os
import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .db.database import init_db, seed, get_conn
from .agent.loop import agent_turn

app = FastAPI(title="LeaseFlow AI")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@app.on_event("startup")
def _startup():
    init_db()
    seed()


class InboundMessage(BaseModel):
    channel: str = "sms"          # sms | chat | voice
    phone: str = "+15550100"
    text: str
    name: str | None = None


def _get_or_create_lead(channel, phone, name):
    conn = get_conn()
    row = conn.execute("SELECT * FROM leads WHERE phone=?", (phone,)).fetchone()
    if row:
        lead = dict(row)
        conv = conn.execute(
            "SELECT * FROM conversations WHERE lead_id=? ORDER BY id DESC LIMIT 1",
            (lead["id"],),
        ).fetchone()
        conv_id = conv["id"]
        conn.close()
        return lead["id"], conv_id
    cur = conn.execute(
        "INSERT INTO leads (name, phone, channel, stage, created_at) VALUES (?,?,?,?,?)",
        (name, phone, channel, "new", datetime.now().isoformat()),
    )
    lead_id = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO conversations (lead_id, channel, created_at) VALUES (?,?,?)",
        (lead_id, channel, datetime.now().isoformat()),
    )
    conv_id = cur2.lastrowid
    conn.commit()
    conn.close()
    return lead_id, conv_id


@app.post("/api/message")
def inbound(msg: InboundMessage):
    lead_id, conv_id = _get_or_create_lead(msg.channel, msg.phone, msg.name)
    result = agent_turn(lead_id=lead_id, conversation_id=conv_id,
                        user_message=msg.text)
    return {
        "conversation_id": conv_id,
        "lead_id": lead_id,
        "reply": result["reply"],
        "tools": result["tools"],
        "trace": result["trace"],
    }


@app.get("/api/dashboard")
def dashboard():
    conn = get_conn()
    leads = [dict(r) for r in conn.execute(
        "SELECT * FROM leads ORDER BY id DESC").fetchall()]
    tours = [dict(r) for r in conn.execute(
        """SELECT t.*, u.unit_label, l.name AS lead_name
           FROM tours t JOIN units u ON u.id=t.unit_id
           LEFT JOIN leads l ON l.id=t.lead_id ORDER BY t.id DESC""").fetchall()]
    work_orders = [dict(r) for r in conn.execute(
        "SELECT * FROM work_orders ORDER BY id DESC").fetchall()]
    units = [dict(r) for r in conn.execute(
        "SELECT * FROM units ORDER BY rent").fetchall()]
    tool_calls = [dict(r) for r in conn.execute(
        "SELECT tool, args, latency_ms, created_at FROM tool_calls "
        "ORDER BY id DESC LIMIT 25").fetchall()]

    stages = ["new", "qualifying", "qualified", "tour_scheduled", "leased", "lost"]
    pipeline = {s: [l for l in leads if l["stage"] == s] for s in stages}

    total_tool_calls = conn.execute("SELECT COUNT(*) c FROM tool_calls").fetchone()["c"]
    avg_latency = conn.execute(
        "SELECT AVG(latency_ms) a FROM tool_calls").fetchone()["a"] or 0
    conn.close()

    metrics = {
        "total_leads": len(leads),
        "tours_booked": len([t for t in tours if t["status"] == "scheduled"]),
        "open_work_orders": len([w for w in work_orders if w["status"] == "open"]),
        "tool_calls": total_tool_calls,
        "avg_tool_latency_ms": round(avg_latency, 1),
        "provider": os.environ.get("LEASEFLOW_PROVIDER", "local"),
    }
    return {"pipeline": pipeline, "leads": leads, "tours": tours,
            "work_orders": work_orders, "units": units,
            "tool_calls": tool_calls, "metrics": metrics}


@app.get("/api/conversation/{conv_id}")
def conversation(conv_id: int):
    conn = get_conn()
    msgs = [dict(r) for r in conn.execute(
        "SELECT role, content, meta, created_at FROM messages "
        "WHERE conversation_id=? ORDER BY id", (conv_id,)).fetchall()]
    conn.close()
    return {"messages": msgs}


@app.post("/api/seed/reset")
def reset():
    conn = get_conn()
    for t in ["messages", "conversations", "tours", "tool_calls", "leads", "work_orders"]:
        conn.execute(f"DELETE FROM {t}")
    conn.execute("UPDATE units SET status='available' WHERE unit_label != 'Oak-101'")
    conn.commit()
    conn.close()
    seed()  # re-seed the baseline work order
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")
