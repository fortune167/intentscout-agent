"""Core behavior checks for the intent engine and CRM state guards."""
from datetime import datetime
from pathlib import Path

import pytest

import src.database as database
from src.database import add_leads, connect, update_lead
from src.collector import extract_author_first_name
from src.intent_engine import score_candidate
from src.models import ICPProfile, ProductKnowledge


def sample_icp() -> ICPProfile:
    return ICPProfile(id="test", company_name="Test Co", pain_point_keywords=["manual prospect research"],
                      buying_intent_triggers=["looking for"], negative_exclusions=["crypto giveaway"])


def test_intent_score_and_exclusion() -> None:
    candidate = {"name": "Alex", "platform": "Web", "url": "https://example.com/post",
                 "snippet": "Looking for help with manual prospect research"}
    lead = score_candidate(candidate, sample_icp(), [])
    assert lead is not None and lead.warmth_score > 0
    candidate["snippet"] = "Crypto giveaway, looking for help"
    assert score_candidate(candidate, sample_icp(), []) is None


def test_social_title_author_extraction() -> None:
    assert extract_author_first_name("ARNALDO ROQUE posted on LinkedIn") == "Arnaldo"
    assert extract_author_first_name("Title | Sarah Jones") == "Sarah"
    assert extract_author_first_name("A generic search result") == "there"


def test_outreach_uses_clean_matched_topic() -> None:
    candidate = {"name": "Alex Smith", "platform": "LinkedIn", "url": "https://example.com/post",
                 "snippet": "Looking for help with manual prospect research &amp; lead follow-up. More unrelated text."}
    lead = score_candidate(candidate, sample_icp(), [])
    assert lead is not None
    assert "manual prospect research" in lead.connection_note
    assert "&amp;" not in lead.connection_note
    assert "More unrelated text" not in lead.connection_note
    assert "manual prospect research" in lead.post_accept_dm


def test_connection_first_and_dm_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = Path(__file__).with_name("test_agent_tmp.db")
    snapshot_path = Path(__file__).with_name("test_agent_snapshot.json")
    events_path = Path(__file__).with_name("test_agent_events.json")
    db_path.unlink(missing_ok=True)
    monkeypatch.setattr(database, "SNAPSHOT", snapshot_path)
    monkeypatch.setattr(database, "EVENT_SNAPSHOT", events_path)
    db = connect(db_path)
    lead = score_candidate({"name": "Alex", "platform": "Web", "url": "https://example.com", "snippet": "looking for manual prospect research"}, sample_icp(), [])
    assert lead is not None
    add_leads([lead], db=db)
    with pytest.raises(ValueError): update_lead(lead.id, "send_dm", 1, db)
    update_lead(lead.id, "request", 1, db)
    connected = update_lead(lead.id, "connect", 1, db)
    assert connected.connected_at is not None
    sent = update_lead(lead.id, "send_dm", 1, db)
    assert sent.next_followup_at is not None
    with pytest.raises(ValueError): update_lead(lead.id, "send_dm", 1, db)
    db.close()
    db_path.unlink(missing_ok=True)
    snapshot_path.unlink(missing_ok=True)
    events_path.unlink(missing_ok=True)
