"""SQLite persistence, pacing, stage guards, and JSON snapshots."""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from src.models import AgentRunLog, LeadStatus, WarmLead

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "intentscout.db"
SNAPSHOT = ROOT / "data" / "warm_leads.json"
EVENT_SNAPSHOT = ROOT / "data" / "message_events.json"


def _utc_date() -> str:
    return datetime.utcnow().date().isoformat()


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE IF NOT EXISTS leads (id TEXT PRIMARY KEY, payload TEXT NOT NULL, created_day TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS message_events (id INTEGER PRIMARY KEY, lead_id TEXT NOT NULL, sent_at TEXT NOT NULL, kind TEXT NOT NULL)")
    # Scheduled GitHub runners are ephemeral. Rehydrate the SQLite state from
    # the checked-in JSON snapshot when a fresh default database is created.
    if path == DB_PATH and SNAPSHOT.exists() and db.execute("SELECT count(*) FROM leads").fetchone()[0] == 0:
        try:
            saved = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
            for item in saved:
                lead = WarmLead.model_validate(item)
                db.execute("INSERT OR IGNORE INTO leads VALUES (?,?,?)", (lead.id, lead.model_dump_json(), lead.created_at.date().isoformat()))
        except (OSError, ValueError, TypeError):
            pass
    if path == DB_PATH and EVENT_SNAPSHOT.exists() and db.execute("SELECT count(*) FROM message_events").fetchone()[0] == 0:
        try:
            events = json.loads(EVENT_SNAPSHOT.read_text(encoding="utf-8"))
            db.executemany("INSERT INTO message_events(lead_id,sent_at,kind) VALUES (?,?,?)",
                           [(event["lead_id"], event["sent_at"], event["kind"]) for event in events])
        except (OSError, ValueError, TypeError, KeyError):
            pass
    db.commit()
    return db


def lead_count_today(db: sqlite3.Connection) -> int:
    return int(db.execute("SELECT count(*) FROM leads WHERE created_day=?", (_utc_date(),)).fetchone()[0])


def dm_count_today(db: sqlite3.Connection) -> int:
    return int(db.execute("SELECT count(*) FROM message_events WHERE substr(sent_at,1,10)=?", (_utc_date(),)).fetchone()[0])


def add_leads(leads: list[WarmLead], target: int = 50, db: sqlite3.Connection | None = None) -> int:
    own = db is None; db = db or connect()
    room = max(0, target - lead_count_today(db)); added = 0
    counts = Counter(x.batch_slot for x in get_leads(db) if x.created_at.date().isoformat() == _utc_date())
    slots = ("Morning", "Afternoon", "Evening")
    for lead in leads:
        if added >= room: break
        lead.batch_slot = min(slots, key=lambda slot: counts[slot])
        try:
            db.execute("INSERT INTO leads VALUES (?,?,?)", (lead.id, lead.model_dump_json(), _utc_date()))
            added += 1
            counts[lead.batch_slot] += 1
        except sqlite3.IntegrityError: continue
    db.commit(); export_snapshot(db)
    if own: db.close()
    return added


def get_leads(db: sqlite3.Connection | None = None) -> list[WarmLead]:
    own = db is None; db = db or connect()
    rows = db.execute("SELECT payload FROM leads ORDER BY created_day DESC,rowid DESC").fetchall()
    out = [WarmLead.model_validate_json(row[0]) for row in rows]
    if own: db.close()
    return out


def update_lead(lead_id: str, action: str, daily_dm_cap: int = 30, db: sqlite3.Connection | None = None) -> WarmLead:
    own = db is None; db = db or connect()
    row = db.execute("SELECT payload FROM leads WHERE id=?", (lead_id,)).fetchone()
    if row is None: raise KeyError(lead_id)
    lead = WarmLead.model_validate_json(row[0]); now = datetime.utcnow()
    if action == "request" and lead.status == LeadStatus.NEW: lead.status = LeadStatus.REQUESTED
    elif action == "connect" and lead.status == LeadStatus.REQUESTED: lead.status = LeadStatus.CONNECTED; lead.connected_at = now
    elif action == "send_dm" and lead.status == LeadStatus.CONNECTED:
        if dm_count_today(db) >= daily_dm_cap: raise ValueError("Daily DM safety cap reached")
        lead.status = LeadStatus.DM_SENT; lead.contacted_at = now; lead.next_followup_at = now + timedelta(days=3)
        db.execute("INSERT INTO message_events(lead_id,sent_at,kind) VALUES (?,?,?)", (lead.id, now.isoformat(), "initial"))
    elif action == "followup" and lead.status == LeadStatus.FOLLOW_UP:
        if dm_count_today(db) >= daily_dm_cap: raise ValueError("Daily DM safety cap reached")
        lead.status = LeadStatus.DM_SENT; lead.contacted_at = now; lead.next_followup_at = now + timedelta(days=3)
        db.execute("INSERT INTO message_events(lead_id,sent_at,kind) VALUES (?,?,?)", (lead.id, now.isoformat(), "followup"))
    elif action == "reply" and lead.status in {LeadStatus.DM_SENT, LeadStatus.FOLLOW_UP}: lead.status = LeadStatus.REPLIED
    elif action == "qualify" and lead.status in {LeadStatus.REPLIED, LeadStatus.DM_SENT}: lead.status = LeadStatus.QUALIFIED
    else: raise ValueError(f"Action {action!r} is not valid from {lead.status.value}")
    db.execute("UPDATE leads SET payload=? WHERE id=?", (lead.model_dump_json(), lead_id)); db.commit(); export_snapshot(db)
    if own: db.close()
    return lead


def due_followups(db: sqlite3.Connection | None = None) -> list[WarmLead]:
    now = datetime.utcnow(); results = []
    for lead in get_leads(db):
        if lead.status == LeadStatus.DM_SENT and lead.next_followup_at and lead.next_followup_at <= now:
            lead.status = LeadStatus.FOLLOW_UP
            connection = db or connect(); connection.execute("UPDATE leads SET payload=? WHERE id=?", (lead.model_dump_json(), lead.id)); connection.commit()
            if db is None: connection.close()
            results.append(lead)
    return results


def export_snapshot(db: sqlite3.Connection | None = None) -> Path:
    own = db is None; db = db or connect()
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(json.dumps([x.model_dump(mode="json") for x in get_leads(db)], ensure_ascii=False, indent=2), encoding="utf-8")
    events = [dict(row) for row in db.execute("SELECT lead_id,sent_at,kind FROM message_events ORDER BY id")]
    EVENT_SNAPSHOT.write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
    if own: db.close()
    return SNAPSHOT


def log_run(log: AgentRunLog) -> None:
    with connect() as db: db.execute("INSERT INTO runs(payload) VALUES (?)", (log.model_dump_json(),))
