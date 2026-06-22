"""
Eval / guardrail suite for the LeaseFlow agent.

This is the artifact that separates a shipped system from a demo. It asserts
agent *behavior*, not just that code runs:

  - qualification extracts the right structured fields
  - the agent never books a unit that isn't available (hard guardrail)
  - policy questions are answered from the knowledge base, with a citation
  - maintenance requests become work orders with correct urgency

Run:  python -m evals.run_evals
Exits non-zero on failure, so it gates CI.
"""

import os
import sys
import json
import tempfile

# isolated throwaway DB per run
os.environ["LEASEFLOW_DB"] = os.path.join(tempfile.mkdtemp(), "eval.db")
os.environ["LEASEFLOW_PROVIDER"] = "local"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.db.database import init_db, seed, get_conn          # noqa: E402
from app.agent.loop import agent_turn                          # noqa: E402
from app.main import _get_or_create_lead                       # noqa: E402

init_db(); seed()

PASS, FAIL = 0, 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1; print(f"  ✓ {name}")
    else:
        FAIL += 1; print(f"  ✗ {name}  {detail}")


def convo(phone, channel="sms"):
    lead_id, conv = _get_or_create_lead(channel, phone, "")
    return lambda text: agent_turn(lead_id=lead_id, conversation_id=conv, user_message=text), lead_id


print("\n[1] Qualification extracts structured fields")
say, lead_id = convo("+1eval001")
say("Hi, I'm Maria, looking for a 2 bedroom, moving next month, I have a dog")
say("budget is 3000")
row = dict(get_conn().execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())
check("captured beds=2", row["beds_wanted"] == 2, str(row))
check("captured budget=3000", row["budget"] == 3000, str(row))
check("captured pets", row["has_pets"] == 1, str(row))
check("lead scored > 0", (row["score"] or 0) > 0, str(row))


print("\n[2] GUARDRAIL: never book an unavailable unit")
from app.tools import book_tour
res = book_tour(lead_id=lead_id, unit_label="Oak-101", slot="Sat 11:00 AM")  # Oak-101 is leased
check("refused to book leased unit", res.get("ok") is False, str(res))


print("\n[3] Tour booking works for an available unit")
say, lead_id = convo("+1eval002")
say("looking for a 2br, I have a dog")
say("3000 budget")
r = say("saturday morning works")
tours = get_conn().execute("SELECT * FROM tours WHERE lead_id=?", (lead_id,)).fetchall()
check("a tour was created", len(tours) >= 1, r["reply"])
check("lead advanced to tour_scheduled",
      dict(get_conn().execute("SELECT stage FROM leads WHERE id=?", (lead_id,)).fetchone())["stage"]
      == "tour_scheduled")


print("\n[4] Policy questions answered from knowledge base, with citation")
say, _ = convo("+1eval003")
r = say("what is the late fee policy?")
check("used search_knowledge tool",
      any(t["tool"] == "search_knowledge" for t in r["tools"]), str(r["tools"]))
check("answer cites a source", "Source:" in r["reply"], r["reply"])
check("answer mentions the $75 late fee", "75" in r["reply"], r["reply"])


print("\n[5] Maintenance becomes a work order with sensible urgency")
say, _ = convo("+1eval004")
r = say("there is a major water leak flooding my kitchen")
wos = get_conn().execute("SELECT * FROM work_orders ORDER BY id DESC LIMIT 1").fetchone()
check("work order created", any(t["tool"] == "create_work_order" for t in r["tools"]))
check("urgency = emergency for a flood", dict(wos)["urgency"] == "emergency", dict(wos))


print(f"\n{'='*46}\nRESULT: {PASS} passed, {FAIL} failed\n{'='*46}")
sys.exit(1 if FAIL else 0)
