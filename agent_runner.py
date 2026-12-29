"""Headless discovery runner. Outreach is never sent by this process."""
from __future__ import annotations

import argparse
import asyncio
import os

from src.collector import QUERIES, load_demo_intent_stream, search_public_web
from src.database import add_leads, get_leads, log_run
from src.intent_engine import score_candidate
from src.knowledge_base import load_documents
from src.models import AgentRunLog, ICPProfile
from src.notifier import dispatch_alerts


def load_icps() -> list[ICPProfile]:
    """Load configured ICP JSON, or use an editable useful default."""
    path = os.getenv("INTENTSCOUT_ICP_FILE", "icps.json")
    if os.path.exists(path):
        import json
        data = json.loads(open(path, encoding="utf-8").read())
        return [ICPProfile.model_validate(x) for x in data]
    return [ICPProfile(id="default", company_name="Your Company", target_roles=["Founder", "Growth", "Sales", "Marketing"],
        pain_point_keywords=["qualify inbound leads", "follow-up", "manual prospect research", "sales handoffs", "low replies", "pipeline"],
        buying_intent_triggers=["looking for", "need help", "anyone recommend", "struggling with", "alternative to", "hiring"],
        competitor_names=["Apollo", "HubSpot", "Salesforce"], target_platforms=["Web", "LinkedIn", "Reddit"])]


async def run_once(demo: bool = False) -> int:
    products, icps = load_documents(), load_icps()
    queries = list(QUERIES)
    for icp in icps:
        queries.extend(f'site:reddit.com {competitor} (complaint OR alternative OR "not working")' for competitor in icp.competitor_names)
        queries.extend(f'site:linkedin.com/posts "{pain}"' for pain in icp.pain_point_keywords[:3])
    candidates = load_demo_intent_stream(60) if demo else await search_public_web(queries=queries, limit=100)
    qualified = []
    for candidate in candidates:
        for icp in icps:
            lead = score_candidate(candidate, icp, products)
            if lead: qualified.append(lead); break
    target = min((icp.daily_lead_target for icp in icps), default=50)
    existing_ids = {lead.id for lead in get_leads()}
    fresh_candidates = list({lead.id: lead for lead in qualified if lead.id not in existing_ids}.values())
    added = add_leads(fresh_candidates, target=target)
    fresh = fresh_candidates[:added]
    alerts = await dispatch_alerts(fresh)
    log_run(AgentRunLog(offer_icp_used=[i.company_name for i in icps], sources_scanned=["DuckDuckGo HTML public search" if not demo else "Offline demo generator"],
        raw_candidates_evaluated=len(candidates), warm_leads_qualified=len(qualified), alerts_dispatched=alerts))
    print(f"Candidates evaluated: {len(candidates)}; qualified: {len(qualified)}; newly stored: {added}; alerts dispatched: {alerts}")
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("--run-once", action="store_true"); parser.add_argument("--demo", action="store_true", help="Use offline demo candidates")
    args = parser.parse_args()
    asyncio.run(run_once(demo=args.demo or os.getenv("INTENTSCOUT_DEMO", "").lower() == "true"))


if __name__ == "__main__": main()
