"""Typed application models."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProductKnowledge(StrictModel):
    id: str
    name: str
    type: Literal["Paid Product/Service", "Free Lead Magnet"]
    description: str
    pain_points: list[str] = Field(default_factory=list)
    target_audience: str = ""
    benefits: list[str] = Field(default_factory=list)
    cta_link: str = ""


class ICPProfile(StrictModel):
    id: str
    company_name: str
    product_ids: list[str] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)
    target_industries: list[str] = Field(default_factory=list)
    pain_point_keywords: list[str] = Field(default_factory=list)
    buying_intent_triggers: list[str] = Field(default_factory=list)
    competitor_names: list[str] = Field(default_factory=list)
    target_platforms: list[str] = Field(default_factory=lambda: ["Web"])
    negative_exclusions: list[str] = Field(default_factory=list)
    daily_lead_target: int = Field(default=50, ge=1, le=500)
    daily_dm_cap: int = Field(default=30, ge=1, le=100)


class LeadStatus(StrEnum):
    NEW = "New"
    REQUESTED = "Connection Requested"
    CONNECTED = "Connected"
    DM_SENT = "DM Sent"
    FOLLOW_UP = "Follow-Up Due"
    REPLIED = "Replied"
    QUALIFIED = "Qualified"


class WarmLead(StrictModel):
    id: str
    name: str
    handle: str = ""
    headline: str = ""
    platform: str
    profile_url: str
    snippet: str
    intent_signals: list[str] = Field(default_factory=list)
    competitor_complaint: bool = False
    product_id: str | None = None
    lead_magnet_id: str | None = None
    warmth_score: int = Field(ge=0, le=100)
    intent_reasons: list[str] = Field(default_factory=list)
    connection_note: str = Field(max_length=249)
    post_accept_dm: str = ""
    casual_peer_dm: str = ""
    followup_dm: str = ""
    status: LeadStatus = LeadStatus.NEW
    batch_slot: Literal["Morning", "Afternoon", "Evening"] = "Morning"
    connected_at: datetime | None = None
    contacted_at: datetime | None = None
    next_followup_at: datetime | None = None
    icp_id: str
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("connection_note")
    @classmethod
    def short_note(cls, value: str) -> str:
        if len(value) >= 250:
            raise ValueError("connection_note must be under 250 characters")
        return value


class AgentRunLog(StrictModel):
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    offer_icp_used: list[str] = Field(default_factory=list)
    sources_scanned: list[str] = Field(default_factory=list)
    raw_candidates_evaluated: int = 0
    warm_leads_qualified: int = 0
    alerts_dispatched: int = 0
