"""
Tool layer for the LeaseFlow agent.

These functions are the agent's "hands." In production each of these is an MCP
tool exposed by an MCP server; here they're in-process functions with identical
signatures and JSON schemas, so promoting them to a standalone MCP server is a
move-the-file operation, not a redesign.

The agent only ever acts on the world through these tools. It cannot invent a
listing, a price, or a policy -- every fact is sourced from the database. That
grounding is what makes the system safe to put in front of real prospects.
"""

import json
import time
from datetime import datetime, timedelta
from .db.database import get_conn

# ---------------------------------------------------------------------------
# Tool registry: JSON schemas the LLM sees (OpenAI / Claude tool-calling format)
# ---------------------------------------------------------------------------

TOOL_SCHEMAS = [
    {
        "name": "check_availability",
        "description": "Check real available units. Use whenever a prospect asks "
                       "what's available or mentions beds/budget/move-in date.",
        "parameters": {
            "type": "object",
            "properties": {
                "beds": {"type": "integer", "description": "Min bedrooms wanted"},
                "max_rent": {"type": "integer", "description": "Max monthly rent"},
                "needs_pets": {"type": "boolean", "description": "Pet-friendly required"},
            },
        },
    },
    {
        "name": "book_tour",
        "description": "Book a tour of a specific unit for the lead at a given slot. "
                       "Only call after a unit has been confirmed available.",
        "parameters": {
            "type": "object",
            "properties": {
                "unit_label": {"type": "string"},
                "slot": {"type": "string", "description": "Human time, e.g. 'Sat 11:00 AM'"},
            },
            "required": ["unit_label", "slot"],
        },
    },
    {
        "name": "search_knowledge",
        "description": "Search lease policies and property FAQ to answer resident or "
                       "prospect questions about rules, fees, parking, pets, etc.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "create_work_order",
        "description": "Create a maintenance work order from a tenant request.",
        "parameters": {
            "type": "object",
            "properties": {
                "category": {"type": "string",
                             "enum": ["plumbing", "electrical", "hvac", "appliance", "other"]},
                "urgency": {"type": "string", "enum": ["emergency", "high", "routine"]},
                "summary": {"type": "string"},
                "unit_label": {"type": "string"},
                "tenant_name": {"type": "string"},
            },
            "required": ["category", "urgency", "summary"],
        },
    },
    {
        "name": "update_lead",
        "description": "Save structured details learned about the lead (budget, beds, "
                       "move-in date, pets, name) and advance their pipeline stage.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "budget": {"type": "integer"},
                "beds_wanted": {"type": "integer"},
                "move_in": {"type": "string"},
                "has_pets": {"type": "boolean"},
                "stage": {"type": "string",
                          "enum": ["qualifying", "qualified", "tour_scheduled", "lost"]},
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def _log_tool(conversation_id, tool, args, result, latency_ms):
    conn = get_conn()
    conn.execute(
        """INSERT INTO tool_calls (conversation_id, tool, args, result, latency_ms, created_at)
           VALUES (?,?,?,?,?,?)""",
        (conversation_id, tool, json.dumps(args),
         json.dumps(result)[:2000], latency_ms, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def check_availability(beds=None, max_rent=None, needs_pets=None, **_):
    conn = get_conn()
    q = "SELECT unit_label, beds, baths, rent, pets_allowed, available_on FROM units WHERE status='available'"
    params = []
    if beds is not None:
        q += " AND beds >= ?"; params.append(beds)
    if max_rent is not None:
        q += " AND rent <= ?"; params.append(max_rent)
    if needs_pets:
        q += " AND pets_allowed = 1"
    q += " ORDER BY rent ASC"
    rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    conn.close()
    return {"units": rows, "count": len(rows)}


def book_tour(lead_id, unit_label, slot, **_):
    conn = get_conn()
    unit = conn.execute(
        "SELECT id, status FROM units WHERE unit_label = ?", (unit_label,)
    ).fetchone()
    if not unit:
        conn.close()
        return {"ok": False, "error": f"Unit {unit_label} not found."}
    if unit["status"] != "available":
        conn.close()
        # Guardrail: never book a leased unit, even if the model tries.
        return {"ok": False, "error": f"Unit {unit_label} is no longer available."}
    conn.execute(
        """INSERT INTO tours (lead_id, unit_id, slot, status, created_at)
           VALUES (?,?,?,?,?)""",
        (lead_id, unit["id"], slot, "scheduled", datetime.now().isoformat()),
    )
    conn.execute("UPDATE leads SET stage='tour_scheduled' WHERE id=?", (lead_id,))
    conn.commit()
    conn.close()
    return {"ok": True, "unit_label": unit_label, "slot": slot,
            "confirmation": f"Tour booked for {unit_label} at {slot}."}


def search_knowledge(query, **_):
    """Cosine similarity over stored embeddings; falls back to keyword match
    when embeddings haven't been generated (offline mode)."""
    from .agent.embeddings import embed, cosine
    conn = get_conn()
    rows = conn.execute("SELECT title, chunk, embedding FROM documents").fetchall()
    conn.close()

    scored = []
    qvec = embed(query)
    for r in rows:
        if r["embedding"] and qvec:
            score = cosine(qvec, json.loads(r["embedding"]))
        else:
            # keyword fallback
            terms = [w for w in query.lower().split() if len(w) > 3]
            hay = (r["title"] + " " + r["chunk"]).lower()
            score = sum(1 for t in terms if t in hay) / (len(terms) or 1)
        scored.append((score, r["title"], r["chunk"]))
    scored.sort(reverse=True, key=lambda x: x[0])
    top = scored[:2]
    return {"results": [{"title": t, "chunk": c, "score": round(s, 3)}
                        for s, t, c in top]}


def create_work_order(category, urgency, summary, unit_label=None, tenant_name=None, **_):
    conn = get_conn()
    cur = conn.execute(
        """INSERT INTO work_orders
           (unit_label, tenant_name, category, urgency, summary, status, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (unit_label, tenant_name, category, urgency, summary, "open",
         datetime.now().isoformat()),
    )
    wid = cur.lastrowid
    conn.commit()
    conn.close()
    return {"ok": True, "work_order_id": wid, "category": category, "urgency": urgency}


def update_lead(lead_id, **fields):
    allowed = {"name", "budget", "beds_wanted", "move_in", "has_pets", "stage"}
    sets, params = [], []
    for k, v in fields.items():
        if k in allowed and v is not None:
            sets.append(f"{k}=?")
            params.append(int(v) if k == "has_pets" else v)
    if not sets:
        return {"ok": True, "updated": 0}
    # simple lead scoring
    conn = get_conn()
    params.append(lead_id)
    conn.execute(f"UPDATE leads SET {', '.join(sets)} WHERE id=?", params)
    lead = dict(conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())
    score = 0
    if lead.get("budget"): score += 30
    if lead.get("move_in"): score += 25
    if lead.get("beds_wanted"): score += 20
    if lead.get("name"): score += 15
    if lead.get("has_pets") is not None: score += 10
    conn.execute("UPDATE leads SET score=? WHERE id=?", (score, lead_id))
    conn.commit()
    conn.close()
    return {"ok": True, "score": score}


# Dispatcher used by the agent loop --------------------------------------------

_IMPL = {
    "check_availability": check_availability,
    "book_tour": book_tour,
    "search_knowledge": search_knowledge,
    "create_work_order": create_work_order,
    "update_lead": update_lead,
}

# Tools that need the lead/conversation context injected automatically
_CONTEXT_TOOLS = {"book_tour": ["lead_id"], "update_lead": ["lead_id"]}


def run_tool(name, args, *, lead_id=None, conversation_id=None):
    """Execute a tool by name with timing + audit logging."""
    impl = _IMPL.get(name)
    if not impl:
        return {"error": f"Unknown tool {name}"}
    call_args = dict(args)
    for needed in _CONTEXT_TOOLS.get(name, []):
        if needed == "lead_id":
            call_args["lead_id"] = lead_id
    t0 = time.time()
    try:
        result = impl(**call_args)
    except Exception as e:  # tools never crash the agent loop
        result = {"error": str(e)}
    latency = int((time.time() - t0) * 1000)
    _log_tool(conversation_id, name, args, result, latency)
    return result
