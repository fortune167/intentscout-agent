"""Explainable intent scoring and concise human-reviewed copy suggestions."""
from __future__ import annotations

import os
import re
import html
from hashlib import sha256

import httpx

from src.knowledge_base import match_products
from src.models import ICPProfile, ProductKnowledge, WarmLead

BUYING = ("looking for", "anyone recommend", "struggling with", "need help", "hiring", "alternative to", "seeking", "looking to", "recommendation")
COMPLAINTS = ("alternative", "not working", "frustrated", "issue", "problem", "too expensive", "overpriced", "cancel", "complaint", "doesn't work", "does not work", "struggling")
BANNED = ("i hope this finds you well", "synergy", "elevate", "game-changer", "delve", "reach out to connect")


def _clean(text: str) -> str:
    for phrase in BANNED:
        text = re.sub(re.escape(phrase), "", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def _matched_topic(snippet: str, pain_terms: list[str], intent_terms: list[str]) -> str:
    """Return a short topic phrase, not a clipped copy of the source snippet."""
    text = re.sub(r"\s+", " ", html.unescape(snippet)).strip()
    matched_pains = [term.strip() for term in pain_terms if term.strip() and term.lower() in text.lower()]
    if matched_pains:
        return max(matched_pains, key=lambda term: (len(term.split()), len(term)))
    clauses = [part.strip(" \t\r\n.,;:!?—–-") for part in re.split(r"(?<=[.!?;])\s+", text) if part.strip()]
    chosen = next((clause for term in pain_terms for clause in clauses if term.lower() in clause.lower()), None)
    if chosen is None:
        chosen = next((clause for clause in clauses if any(trigger.lower() in clause.lower() for trigger in intent_terms)), None)
    chosen = chosen or (clauses[0] if clauses else "your work")
    for trigger in sorted((*BUYING, *intent_terms), key=len, reverse=True):
        chosen = re.sub(rf"^\s*{re.escape(trigger)}\b\s*", "", chosen, flags=re.I)
    chosen = re.sub(r"^(?:about|with|for|that|how)\s+", "", chosen, flags=re.I)
    chosen = re.sub(r"\s+", " ", chosen).strip(" .,;:!?—–-")
    if not chosen:
        chosen = next((term for term in pain_terms if term), "your work")
    return " ".join(chosen.split()[:12]).rstrip(" .,;:!?—–-")


def score_candidate(candidate: dict[str, str], icp: ICPProfile, products: list[ProductKnowledge]) -> WarmLead | None:
    snippet = html.unescape(candidate.get("snippet", ""))
    headline = html.unescape(candidate.get("headline", ""))
    raw_name = html.unescape(candidate.get("name", ""))
    hay = " ".join([snippet, headline, raw_name]).lower()
    if any(term.lower() in hay for term in icp.negative_exclusions):
        return None
    reasons: list[str] = []
    intent = [phrase for phrase in (*BUYING, *icp.buying_intent_triggers) if phrase.lower() in hay]
    pain = [term for term in icp.pain_point_keywords if term.lower() in hay]
    competitor = [name for name in icp.competitor_names if name.lower() in hay and any(term in hay for term in COMPLAINTS)]
    if intent: reasons.append("Buying intent: " + ", ".join(dict.fromkeys(intent[:3])))
    if pain: reasons.append("Pain point: " + ", ".join(pain[:3]))
    if competitor: reasons.append("Competitor complaint: " + ", ".join(competitor[:2]))
    if not (intent or pain or competitor): return None
    score = min(100, 25 + min(40, 12 * len(intent)) + min(25, 8 * len(pain)) + (18 if competitor else 0))
    magnet, paid = match_products(snippet, products)
    topic = _matched_topic(snippet, pain, intent)
    generic_names = {"there", "public web author", "public reddit author", "unknown"}
    first_name = raw_name.strip().split()[0].capitalize() if raw_name.strip().lower() not in generic_names and raw_name.strip() else "there"
    note = _clean(f"Hi {first_name}, I saw your post about {topic}. That topic caught my eye. Glad to connect.")[:249]
    offer = magnet or paid
    dm = _clean(f"Thanks for connecting. Your post about {topic} stood out. {('I have a short resource, ' + offer.name + ', that may help' + (': ' + offer.cta_link if offer.cta_link else '') + '.') if offer else 'Happy to compare notes if useful.'} Would that be useful?")
    dm = " ".join(dm.split()[:54])
    casual = _clean(f"Your point about {topic[:80]} resonated. What have you tried so far?")
    stable_id = sha256(candidate.get("url", snippet).encode("utf-8")).hexdigest()[:16]
    return WarmLead(id="lead_" + stable_id, name=candidate.get("name", "Unknown"), handle=candidate.get("handle", ""),
        headline=headline, platform=candidate.get("platform", "Web"), profile_url=candidate.get("url", ""), snippet=snippet,
        intent_signals=list(dict.fromkeys(intent + pain)), competitor_complaint=bool(competitor), product_id=paid.id if paid else None,
        lead_magnet_id=magnet.id if magnet else None, warmth_score=score, intent_reasons=reasons,
        connection_note=note, post_accept_dm=dm, casual_peer_dm=casual, followup_dm="Quick bump in case this got buried. Would the resource be useful, or is this not a priority right now?",
        icp_id=icp.id)


def generate_reply_suggestion(lead: WarmLead, incoming_reply: str, products: list[ProductKnowledge]) -> str:
    """Draft a short reply; never sends it. API support is opt-in via OPENAI_API_KEY."""
    api_key = os.getenv("OPENAI_API_KEY")
    if api_key:
        try:
            response = httpx.post("https://api.openai.com/v1/responses", headers={"Authorization": f"Bearer {api_key}"},
                json={"model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                      "instructions": "Draft a concise, natural human reply to the prospect. Under 55 words. Ask one low-friction question. Do not use: I hope this finds you well, synergy, elevate, game-changer, delve, reach out to connect. Do not invent pricing or product facts.",
                      "input": f"Lead context: {lead.snippet}\nProspect reply: {incoming_reply}"}, timeout=15)
            response.raise_for_status()
            body = response.json()
            text_out = body.get("output_text", "").strip()
            if not text_out:
                text_out = " ".join(part.get("text", "") for item in body.get("output", [])
                                     for part in item.get("content", []) if part.get("type") == "output_text").strip()
            if text_out:
                cleaned = _clean(text_out)
                words = cleaned.split()
                return " ".join(words[:54])
        except (httpx.HTTPError, ValueError, KeyError):
            pass
    text = incoming_reply.lower()
    offer = next((p for p in products if p.id in {lead.product_id, lead.lead_magnet_id}), None)
    if "price" in text or "cost" in text or "pricing" in text:
        answer = f"Fair question. {offer.name + ' is ' if offer else 'I can share the details '}priced based on the scope, and I can send the current options if useful." if offer else "Fair question. I can share the current options and pricing. What scope are you considering?"
    elif any(x in text for x in ("later", "timing", "busy", "next month")):
        answer = "Makes sense. When would be a better time for me to follow up?"
    elif any(x in text for x in ("tell me", "details", "more info", "interested")):
        answer = f"Sure. {offer.description[:150] if offer else 'What would be most useful to know first?'} What would you like to solve first?"
    else:
        answer = "Thanks for the reply. What would be most useful for me to clarify?"
    return _clean(answer)[:400]
