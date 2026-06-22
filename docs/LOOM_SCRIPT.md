# LeaseFlow AI — Loom Video Script (≈ 3 min 30 s)

**Goal of the video:** in under 4 minutes, make the client think *"this person
already understands my product and can build it."* Lead with the wow, speak in
business outcomes, show the system is supervised and production-shaped — not a toy.

**Before you record**
- Run `./scripts/run.sh`, open `http://localhost:8000`, click **↻ Reset demo** for a clean board.
- Have the SMS tab selected. Zoom browser to ~110% so text is legible.
- Close other tabs. Use a headset. Smile — it carries in your voice.
- Record in **two panes visible at once**: chat on the left, ops board on the right.

---

## [0:00–0:20] — Hook (say this over the clean dashboard)

> "Quick demo of a system I built called **LeaseFlow AI** — AI agents that run
> the leasing pipeline end to end for a property management company. On the left
> is a tenant texting in. On the right is the live operations dashboard the
> leasing team watches. Same thing your team would see. Let me show you a real
> lead come through."

*(Don't explain architecture yet. Get to the action.)*

---

## [0:20–1:05] — Wow #1: a lead texts in, the agent qualifies + checks REAL inventory

**On screen:** type into the SMS box:
> `Hi, is the 2BR on Oak St still available? Moving next month, I have a dog.`

Click **Send.** As the agent replies, narrate:

> "Notice it responded in a couple of seconds, any time of day. And it's not
> guessing — see those little tags under the message? `update_lead`,
> `check_availability`. It just pulled **live inventory from the database** and
> saved what it learned about this lead. Look at the board —"

**Point to the right:** the new lead has appeared in the **pipeline**, and the
**tool activity** log is streaming the calls with millisecond latencies.

> "— the lead is already in the pipeline with a score, and every action the agent
> took is logged right here. Nothing happens in a black box."

Type:
> `My budget is about $3000`

> "Now it has budget too — watch the lead score climb."

---

## [1:05–1:45] — Wow #2: it books the tour autonomously

Type:
> `Saturday morning works`

When it confirms, narrate:

> "It just **booked the tour** — picked the slot, confirmed it, and —" *(point
> right)* "— the tour shows up on the board and the lead moved to **Tour
> scheduled**. No human touched it. That's the whole point: a prospect who texts
> at 9 PM gets qualified and booked instantly, instead of a callback two days
> later when they've already leased somewhere else."

---

## [1:45–2:20] — Wow #3: same brain on another channel

Click the **Voice** tab (or **Web chat**). Type one of the quick replies:
> `Calling about a 1 bedroom under 2300`

> "This is the same agent — I just switched channels. In production this voice
> path runs through Twilio and ElevenLabs so it answers the **phone** as a
> receptionist, but it's the **same brain and the same tools**. You write your
> leasing rules once and they're consistent on SMS, web chat, and the phone."

---

## [2:20–2:55] — Wow #4: it answers policy questions WITHOUT making things up

Back on any channel, type:
> `Can I rent a second parking spot, and what's the late fee?`

When it answers with a citation:

> "This is the part that protects you. It answered from your **actual lease
> documents** and **cited the policy** — see the source. It will not invent a
> rule or a fee, because that's a liability. If it doesn't know, it says so and
> escalates."

*(Optional, if time:)* type `the AC in my unit is dead` and show the **work
order** appear with an urgency tag.

> "And maintenance requests get triaged into work orders automatically, with
> urgency — a flood is an emergency, a slow drip is routine."

---

## [2:55–3:20] — The system view (this is what says 'senior engineer')

Slowly pan across the right side:

> "Stepping back — this is a **supervised, observable** system. Live pipeline,
> the tour calendar, work orders, real inventory, and a full audit trail of every
> tool call with its latency. A human can watch every conversation and take over
> any thread. Under the hood the integrations are built as **swappable tools** —
> so pointing this at *your* CRM, *your* calendar, and *your* listings is a
> configuration job, not a rebuild. It runs in Docker, model-agnostic across
> OpenAI and Claude, with a guardrail test suite so it can't, for example, book a
> unit that's already leased."

---

## [3:20–3:30] — Close (the line that wins the contract)

> "This is running locally right now, but it's built exactly the way I'd ship it
> to production. Point me at your systems and I can have this handling your real
> leads in days. Happy to walk through any piece of it — thanks for watching."

---

## Delivery notes

- **Pace:** let each tool result land before talking over the next one. Silence
  while the board updates is good — it lets them *see* it work.
- **Business language, not jargon:** say "it pulled live inventory," not "it
  invoked the check_availability MCP tool." Say the engineering term once, then
  the benefit.
- **The four wow beats, in order:** instant grounded reply → autonomous booking →
  one brain across channels → cited policy answer. If you're short on time, cut
  the maintenance demo, never the booking or the citation.
- **End on the offer**, not on features. "Point me at your systems and this is on
  your real leads in days" is the sentence that converts a demo into a contract.

## Optional 60-second cut (for the top of the README / first DM)

Hook (0:00–0:10) → SMS qualify + live board (0:10–0:35) → tour booked + pipeline
moves (0:35–0:50) → one-line close (0:50–1:00). Drop voice, RAG, and maintenance.
