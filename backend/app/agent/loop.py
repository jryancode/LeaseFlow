"""
The LeaseFlow agent loop.

This is the single "brain" shared by every channel (SMS, voice, web chat). A
channel adapter turns an inbound message into a call to `agent_turn`; the loop
decides whether to answer directly or call tools, executes them, and returns the
final reply plus a structured trace of everything it did.

Model strategy:
  - PROVIDER=openai  -> OpenAI tool-calling (GPT-4-class)
  - PROVIDER=claude  -> Anthropic tool-calling
  - PROVIDER=local   -> deterministic rule-based simulator (no API key, no net)

The local simulator is not a toy: it exercises the *exact same* tool layer,
audit logging, and pipeline updates as the real models. It exists so the demo
runs on any machine, and so the eval suite is free to run in CI.
"""

import os
import json
from datetime import datetime
from ..tools import TOOL_SCHEMAS, run_tool
from ..db.database import get_conn

PROVIDER = os.environ.get("LEASEFLOW_PROVIDER", "local").lower()

SYSTEM_PROMPT = """You are the AI leasing agent for Oakwood Residences, a property \
management company. You are warm, concise, and professional -- you sound like a \
sharp leasing coordinator, not a robot.

Your job:
- Qualify prospects: learn their budget, beds wanted, move-in date, and pets.
- Use check_availability to find REAL units. Never invent a unit, price, or date.
- When a prospect likes a unit, offer specific tour slots and use book_tour.
- Answer policy questions ONLY using search_knowledge, and cite the policy.
- For maintenance issues from current tenants, use create_work_order.
- Save what you learn with update_lead and advance their stage.
- Keep replies short enough to read on a phone. One question at a time.

Never promise anything not backed by a tool result."""


# ---------------------------------------------------------------------------
# Conversation persistence helpers
# ---------------------------------------------------------------------------

def _save_message(conversation_id, role, content, meta=None):
    conn = get_conn()
    conn.execute(
        """INSERT INTO messages (conversation_id, role, content, meta, created_at)
           VALUES (?,?,?,?,?)""",
        (conversation_id, role, content,
         json.dumps(meta) if meta else None, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def _history(conversation_id):
    conn = get_conn()
    rows = conn.execute(
        "SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id",
        (conversation_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------

def agent_turn(*, lead_id, conversation_id, user_message):
    """Run one full turn. Returns {reply, trace:[...], tools:[...]}"""
    _save_message(conversation_id, "user", user_message)

    if PROVIDER == "openai":
        result = _run_openai(lead_id, conversation_id)
    elif PROVIDER == "claude":
        result = _run_claude(lead_id, conversation_id)
    else:
        result = _run_local(lead_id, conversation_id, user_message)

    _save_message(conversation_id, "agent", result["reply"],
                  meta={"tools": result["tools"]})
    return result


# ---------------------------------------------------------------------------
# Local deterministic simulator (default; no API key required)
# ---------------------------------------------------------------------------

import re

def _lead(lead_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
    conn.close()
    return dict(row) if row else {}


def _extract(msg):
    """Light entity extraction so the offline simulator feels intelligent."""
    out = {}
    m = re.search(r"\$?\s?(\d{3,5})", msg.replace(",", ""))
    if m and int(m.group(1)) > 800:
        out["budget"] = int(m.group(1))
    if re.search(r"\b1\s?(bed|br|bedroom)|\bone bed", msg, re.I): out["beds_wanted"] = 1
    if re.search(r"\b2\s?(bed|br|bedroom)|\btwo bed", msg, re.I): out["beds_wanted"] = 2
    if re.search(r"\b3\s?(bed|br|bedroom)|\bthree bed", msg, re.I): out["beds_wanted"] = 3
    if re.search(r"\b(dog|cat|pet|pets)\b", msg, re.I): out["has_pets"] = True
    if re.search(r"next month|move(-| )?in|moving", msg, re.I):
        out["move_in"] = "next month"
    m2 = re.search(r"\bi'?m ([A-Z][a-z]+)", msg)
    if m2: out["name"] = m2.group(1)
    return out


def _run_local(lead_id, conversation_id, msg):
    tools_used = []
    lead = _lead(lead_id)

    def call(name, args):
        res = run_tool(name, args, lead_id=lead_id, conversation_id=conversation_id)
        tools_used.append({"tool": name, "args": args, "result": res})
        return res

    low = msg.lower()

    # 1) Maintenance intent -> work order
    if any(w in low for w in ["leak", "broken", "not working", "no heat",
                              "no hot water", "flood", "ac ", "a/c", "clogged",
                              "won't", "wont", "repair", "fix"]):
        urgency = "emergency" if any(w in low for w in
                  ["flood", "gas", "no heat", "leak"]) else "routine"
        category = ("plumbing" if any(w in low for w in ["leak", "clog", "water", "flood"])
                    else "hvac" if any(w in low for w in ["heat", "ac", "a/c", "cold", "hot"])
                    else "electrical" if any(w in low for w in ["power", "outlet", "light"])
                    else "appliance" if any(w in low for w in ["fridge", "stove", "oven", "washer"])
                    else "other")
        res = call("create_work_order", {
            "category": category, "urgency": urgency, "summary": msg.strip(),
            "unit_label": lead.get("name") and None,
        })
        reply = (f"Got it -- I've logged a {urgency} {category} request "
                 f"(#{res.get('work_order_id')}). "
                 + ("Because this is urgent, our team will be in touch within 4 hours."
                    if urgency == "emergency"
                    else "Maintenance will reach out within 48 hours to schedule."))
        return {"reply": reply, "tools": tools_used, "trace": _trace(tools_used)}

    # 2) Policy question -> RAG
    if any(w in low for w in ["policy", "fee", "deposit", "parking", "allowed",
                              "rule", "late", "income", "application", "break my lease",
                              "terminate", "how much is", "second spot"]):
        res = call("search_knowledge", {"query": msg})
        top = res["results"][0] if res["results"] else None
        if top:
            reply = (f"{_summarize_policy(top['chunk'], msg)} "
                     f"(Source: {top['title']}.)")
        else:
            reply = "Let me check with the office and get right back to you on that."
        return {"reply": reply, "tools": tools_used, "trace": _trace(tools_used)}

    # 3) Leasing flow: extract -> persist -> qualify or search -> book
    extracted = _extract(msg)
    if extracted:
        extracted["stage"] = "qualifying"
        call("update_lead", extracted)
        lead.update(extracted)

    # If they're ready (we know beds or budget), check availability
    if extracted.get("beds_wanted") or extracted.get("budget") or "available" in low \
            or "looking" in low:
        avail = call("check_availability", {
            "beds": lead.get("beds_wanted"),
            "max_rent": lead.get("budget"),
            "needs_pets": bool(lead.get("has_pets")),
        })
        units = avail["units"]
        if units:
            u = units[0]
            missing = []
            if not lead.get("budget"): missing.append("your budget")
            if not lead.get("move_in"): missing.append("your ideal move-in date")
            ask = (" To line up the best fit, what's "
                   + " and ".join(missing) + "?") if missing else \
                  f" Want me to set up a tour of {u['unit_label']}? I have Sat 11:00 AM or Sun 2:00 PM."
            reply = (f"Great news -- we have {u['unit_label']}, a {u['beds']}BR/"
                     f"{u['baths']}BA at ${u['rent']}/mo"
                     + (", pet-friendly" if u['pets_allowed'] else "")
                     + f", available {u['available_on']}." + ask)
        else:
            reply = ("I don't have an exact match open right now, but inventory moves "
                     "fast. What's your move-in date so I can flag the next opening for you?")
        return {"reply": reply, "tools": tools_used, "trace": _trace(tools_used)}

    # 4) Booking confirmation
    if any(w in low for w in ["sat", "sun", "yes", "book", "2:00", "11:00",
                              "morning", "afternoon", "works"]):
        avail = call("check_availability", {
            "beds": lead.get("beds_wanted"), "max_rent": lead.get("budget"),
            "needs_pets": bool(lead.get("has_pets"))})
        if avail["units"]:
            unit = avail["units"][0]["unit_label"]
            slot = "Sat 11:00 AM" if "sat" in low or "morning" in low or "11" in low \
                   else "Sun 2:00 PM"
            res = call("book_tour", {"unit_label": unit, "slot": slot})
            if res.get("ok"):
                reply = (f"You're all set -- tour of {unit} on {slot}. "
                         f"I'll text a reminder the day before. Anything else I can help with?")
            else:
                reply = f"That unit just got taken -- {res.get('error')} Let me find you another."
            return {"reply": reply, "tools": tools_used, "trace": _trace(tools_used)}

    # 5) Default greeting / qualify
    reply = ("Hi! Thanks for reaching out to Oakwood Residences. "
             "I can check what's available and book you a tour. "
             "How many bedrooms are you looking for, and what's your monthly budget?")
    return {"reply": reply, "tools": tools_used, "trace": _trace(tools_used)}


def _summarize_policy(chunk, question=""):
    """Return the sentence(s) from the policy most relevant to the question,
    so answers contain the actual numbers (fees, deposits) the user asked for."""
    sentences = [s.strip() for s in chunk.split(". ") if s.strip()]
    if not question:
        return sentences[0].rstrip(".") + "."
    terms = [w for w in question.lower().replace("?", "").split() if len(w) > 3]
    best = max(sentences,
               key=lambda s: sum(1 for t in terms if t in s.lower()))
    # if the best sentence references a number, include the next one for context
    return best.rstrip(".") + "."


def _trace(tools_used):
    return [{"step": i + 1, "tool": t["tool"], "args": t["args"]}
            for i, t in enumerate(tools_used)]


# ---------------------------------------------------------------------------
# Real model providers (used when an API key is configured)
# ---------------------------------------------------------------------------

def _openai_tools():
    return [{"type": "function", "function": s} for s in TOOL_SCHEMAS]


def _run_openai(lead_id, conversation_id):
    from openai import OpenAI
    client = OpenAI()
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    for m in _history(conversation_id):
        msgs.append({"role": "user" if m["role"] == "user" else "assistant",
                     "content": m["content"]})
    tools_used = []
    for _ in range(6):  # max tool-calling hops
        resp = client.chat.completions.create(
            model=os.environ.get("LEASEFLOW_MODEL", "gpt-4o-mini"),
            messages=msgs, tools=_openai_tools(), tool_choice="auto",
        )
        choice = resp.choices[0].message
        if not choice.tool_calls:
            return {"reply": choice.content or "", "tools": tools_used,
                    "trace": _trace(tools_used)}
        msgs.append(choice)
        for tc in choice.tool_calls:
            args = json.loads(tc.function.arguments or "{}")
            res = run_tool(tc.function.name, args,
                           lead_id=lead_id, conversation_id=conversation_id)
            tools_used.append({"tool": tc.function.name, "args": args, "result": res})
            msgs.append({"role": "tool", "tool_call_id": tc.id,
                         "content": json.dumps(res)})
    return {"reply": "Let me connect you with our team to finish up.",
            "tools": tools_used, "trace": _trace(tools_used)}


def _run_claude(lead_id, conversation_id):
    import anthropic
    client = anthropic.Anthropic()
    tools = [{"name": s["name"], "description": s["description"],
              "input_schema": s["parameters"]} for s in TOOL_SCHEMAS]
    msgs = []
    for m in _history(conversation_id):
        msgs.append({"role": "user" if m["role"] == "user" else "assistant",
                     "content": m["content"]})
    tools_used = []
    for _ in range(6):
        resp = client.messages.create(
            model=os.environ.get("LEASEFLOW_MODEL", "claude-sonnet-4-6"),
            max_tokens=1024, system=SYSTEM_PROMPT, tools=tools, messages=msgs,
        )
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text")
            return {"reply": text, "tools": tools_used, "trace": _trace(tools_used)}
        msgs.append({"role": "assistant", "content": resp.content})
        tool_results = []
        for b in resp.content:
            if b.type == "tool_use":
                res = run_tool(b.name, b.input,
                               lead_id=lead_id, conversation_id=conversation_id)
                tools_used.append({"tool": b.name, "args": b.input, "result": res})
                tool_results.append({"type": "tool_result", "tool_use_id": b.id,
                                     "content": json.dumps(res)})
        msgs.append({"role": "user", "content": tool_results})
    return {"reply": "Let me connect you with our team to finish up.",
            "tools": tools_used, "trace": _trace(tools_used)}
