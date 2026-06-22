"""
SQLite-backed data layer for LeaseFlow AI.

Local-first by design: no external Postgres/Supabase needed to run the demo.
The schema mirrors a production Supabase/Postgres model 1:1 (same tables,
same columns), so swapping the connection string to Postgres is a config
change, not a rewrite. pgvector would replace the JSON embedding column.
"""

import sqlite3
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = os.environ.get(
    "LEASEFLOW_DB",
    str(Path(__file__).resolve().parents[3] / "data" / "leaseflow.db"),
)


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS properties (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS units (
    id INTEGER PRIMARY KEY,
    property_id INTEGER REFERENCES properties(id),
    unit_label TEXT NOT NULL,
    beds INTEGER NOT NULL,
    baths REAL NOT NULL,
    rent INTEGER NOT NULL,
    pets_allowed INTEGER NOT NULL,
    available_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'available'  -- available | leased
);

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY,
    name TEXT,
    phone TEXT,
    channel TEXT NOT NULL,            -- sms | voice | chat
    budget INTEGER,
    beds_wanted INTEGER,
    move_in TEXT,
    has_pets INTEGER,
    stage TEXT NOT NULL DEFAULT 'new', -- new | qualifying | qualified | tour_scheduled | leased | lost
    score INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER REFERENCES leads(id),
    channel TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER REFERENCES conversations(id),
    role TEXT NOT NULL,              -- user | agent | tool | system
    content TEXT NOT NULL,
    meta TEXT,                       -- JSON: tool calls, citations, etc.
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tours (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER REFERENCES leads(id),
    unit_id INTEGER REFERENCES units(id),
    slot TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS work_orders (
    id INTEGER PRIMARY KEY,
    unit_label TEXT,
    tenant_name TEXT,
    category TEXT NOT NULL,          -- plumbing | electrical | hvac | appliance | other
    urgency TEXT NOT NULL,           -- emergency | high | routine
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    chunk TEXT NOT NULL,
    embedding TEXT                   -- JSON float array (pgvector in prod)
);

CREATE TABLE IF NOT EXISTS tool_calls (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER,
    tool TEXT NOT NULL,
    args TEXT,
    result TEXT,
    latency_ms INTEGER,
    created_at TEXT NOT NULL
);
"""


def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def seed():
    """Idempotent seed with realistic property data."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) AS c FROM properties")
    if cur.fetchone()["c"] > 0:
        conn.close()
        return

    cur.execute(
        "INSERT INTO properties (id, name, address) VALUES (?,?,?)",
        (1, "Oakwood Residences", "120 Oak Street, Santa Clara, CA"),
    )

    today = datetime.now().date()
    units = [
        # property, label, beds, baths, rent, pets, available_on, status
        (1, "Oak-201", 2, 1.0, 2850, 1, str(today + timedelta(days=14)), "available"),
        (1, "Oak-204", 2, 2.0, 3100, 1, str(today + timedelta(days=30)), "available"),
        (1, "Oak-110", 1, 1.0, 2200, 0, str(today + timedelta(days=7)), "available"),
        (1, "Oak-305", 3, 2.0, 3950, 1, str(today + timedelta(days=45)), "available"),
        (1, "Oak-101", 1, 1.0, 2150, 1, str(today), "leased"),
    ]
    cur.executemany(
        """INSERT INTO units
           (property_id, unit_label, beds, baths, rent, pets_allowed, available_on, status)
           VALUES (?,?,?,?,?,?,?,?)""",
        units,
    )

    # Knowledge base for RAG (lease policies). Embeddings added by ingest script.
    docs = [
        ("Lease Policy - Pets",
         "Pets are allowed in pet-friendly units with a one-time pet deposit of $500 "
         "and monthly pet rent of $50 per pet. A maximum of two pets per unit is permitted. "
         "Breed restrictions apply for dogs over 50 pounds."),
        ("Lease Policy - Late Fees",
         "Rent is due on the 1st of each month. A late fee of $75 is applied if rent is not "
         "received by the 5th. An additional $10 per day accrues after the 10th."),
        ("Lease Policy - Parking",
         "Each unit includes one assigned parking space. A second space may be rented for "
         "$125 per month subject to availability. Guest parking is available in the visitor lot."),
        ("Lease Policy - Maintenance",
         "Routine maintenance requests are addressed within 48 hours. Emergencies such as "
         "flooding, gas leaks, or no heat are addressed within 4 hours. Submit requests via the "
         "resident portal or by texting the property line."),
        ("Lease Policy - Lease Terms",
         "Standard lease term is 12 months. Early termination requires 60 days notice and a fee "
         "equal to two months rent. Month-to-month renewal is available at a $200 monthly premium."),
        ("Lease Policy - Application",
         "Applicants must show gross monthly income of at least 2.5x the monthly rent. A "
         "background and credit check is required. Application fee is $45 per adult applicant."),
    ]
    cur.executemany(
        "INSERT INTO documents (title, chunk, embedding) VALUES (?,?,NULL)", docs
    )

    # A couple of seeded work orders so the board isn't empty on first load
    now = datetime.now().isoformat()
    cur.executemany(
        """INSERT INTO work_orders
           (unit_label, tenant_name, category, urgency, summary, status, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        [
            ("Oak-204", "Dana Reyes", "hvac", "routine",
             "AC not cooling on warm afternoons.", "open", now),
        ],
    )

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    seed()
    print(f"Initialized and seeded DB at {DB_PATH}")
