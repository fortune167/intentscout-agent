"""IntentScout AI Streamlit command center."""
from __future__ import annotations

import csv
import asyncio
import io
import json
import os
import re
from datetime import date
from pathlib import Path

import streamlit as st

from agent_runner import run_once
from src.collector import load_demo_intent_stream
from src.database import add_leads, connect, dm_count_today, due_followups, get_leads, lead_count_today, update_lead
from src.intent_engine import generate_reply_suggestion, score_candidate
from src.knowledge_base import load_documents, parse_document
from src.models import ICPProfile, ProductKnowledge
from src.notifier import whatsapp_link

st.set_page_config(page_title="IntentScout AI", page_icon="🧭", layout="wide")
st.title("🧭 IntentScout AI")
st.caption("Autonomous warm intent discovery · Human in the loop outreach CRM")
st.warning("**Connection first, human sent.** IntentScout searches public pages only and never logs into LinkedIn or sends connection requests/DMs. Review every lead and send messages yourself. Respect platform rules, applicable privacy law, and opt-outs.")

@st.cache_data
def products_from_disk() -> list[ProductKnowledge]: return load_documents()

products = products_from_disk()
if "extra_products" not in st.session_state: st.session_state.extra_products = []
products += st.session_state.extra_products
default_icp = ICPProfile(id="default", company_name="Your Company", target_roles=["Founder", "Growth", "Sales", "Marketing"],
    pain_point_keywords=["leads", "follow-up", "prospect research", "pipeline", "CRM", "outreach"],
    buying_intent_triggers=["looking for", "need help", "anyone recommend", "struggling with", "alternative to", "hiring"],
    competitor_names=["Apollo", "HubSpot", "Salesforce"])
icps = [default_icp]
icp_path = os.getenv("INTENTSCOUT_ICP_FILE", "icps.json")
if Path(icp_path).exists():
    try:
        icps = [ICPProfile.model_validate(item) for item in json.loads(Path(icp_path).read_text(encoding="utf-8"))]
        if not icps: icps = [default_icp]
    except (OSError, ValueError, TypeError): icps = [default_icp]

with st.sidebar:
    st.header("Workspace")
    selected_icp = st.selectbox("Company / ICP", icps, format_func=lambda item: item.company_name)
    target = st.number_input("Daily discovered lead target", 1, 500, selected_icp.daily_lead_target)
    dm_cap = st.number_input("Daily DM safety cap", 1, 100, selected_icp.daily_dm_cap)
    batch_filter = st.selectbox("Action batch", ["All", "Morning", "Afternoon", "Evening"])
    st.divider()
    st.subheader("Knowledge base")
    uploaded = st.file_uploader("Add .md or .txt offer document", type=["md", "txt"])
    if uploaded:
        try:
            uploaded_text = uploaded.getvalue().decode("utf-8")
            parse_document(uploaded_text, uploaded.name.rsplit(".", 1)[0])
            if st.button("Add uploaded offer"):
                stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", uploaded.name.rsplit(".", 1)[0]).strip("_") or "offer"
                path = Path(__file__).parent / "knowledge_base" / f"{stem}.md"
                path.write_text(uploaded_text, encoding="utf-8")
                products_from_disk.clear(); st.rerun()
        except (UnicodeDecodeError, ValueError) as exc: st.error(f"Could not parse document: {exc}")
    with st.form("offer_form"):
        offer_name = st.text_input("Offer name")
        offer_type = st.selectbox("Offer type", ["Free Lead Magnet", "Paid Product/Service"])
        offer_desc = st.text_area("Description and pain points")
        offer_link = st.text_input("CTA / link")
        if st.form_submit_button("Add offer") and offer_name:
            stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", offer_name).strip("_") or "offer"
            content = f"Name: {offer_name}\nType: {offer_type}\nCTA: {offer_link}\n\n{offer_desc}\n"
            (Path(__file__).parent / "knowledge_base" / f"{stem}.md").write_text(content, encoding="utf-8")
            products_from_disk.clear(); st.rerun()

db = connect()
due = due_followups(db)
leads = get_leads(db)
today_leads = lead_count_today(db); today_dms = dm_count_today(db)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Leads discovered today", f"{today_leads} / {target}")
c2.metric("Connection requests sent", sum(x.status.value != "New" for x in leads))
c3.metric("DMs sent today", f"{today_dms} / {dm_cap}")
c4.metric("Follow-ups due", len([x for x in leads if x.status.value == "Follow-Up Due"]))
c1.progress(min(1.0, today_leads / target)); c3.progress(min(1.0, today_dms / dm_cap))
if due: st.info(f"{len(due)} three-day follow-up(s) are now due. Review the queue below.")

tab_queue, tab_discover, tab_knowledge, tab_export = st.tabs(["Action queue", "Discover", "Knowledge base", "Export"])
with tab_discover:
    st.write("Discover synthetic demo leads offline or search public web and social results live.")
    demo_col, live_col = st.columns(2)
    if demo_col.button("Discover demo leads"):
        found = []
        icp = selected_icp.model_copy(update={"daily_lead_target": int(target)})
        for candidate in load_demo_intent_stream(60):
            lead = score_candidate(candidate, icp, products)
            if lead: found.append(lead)
        count = add_leads(found, int(target), db); st.success(f"Added {count} leads, subject to today's target and duplicate checks."); st.rerun()
    if live_col.button("Run live web search now"):
        with st.spinner("Searching public web and social intent signals…"):
            try:
                count = asyncio.run(run_once(demo=False))
            except Exception as exc:
                st.error(f"Live search could not finish: {exc}")
            else:
                st.success(f"Live search finished. Added {count} new warm lead(s).")
                st.rerun()
    st.caption("Public search may return limited results based on search engine availability. The offline generator is for product demos.")

with tab_queue:
    shown = [x for x in leads if batch_filter == "All" or x.batch_slot == batch_filter]
    if not shown: st.info("No leads in this queue yet. Discover demo leads or run the headless collector.")
    for lead in shown:
        with st.container(border=True):
            left, right = st.columns([4, 1]); left.subheader(f"{lead.name} · {lead.warmth_score}/100"); right.write(lead.status.value)
            st.write(f"**{lead.headline}** · {lead.platform} · [Open public profile/post]({lead.profile_url})")
            st.write(lead.snippet)
            if lead.intent_reasons: st.caption(" · ".join(lead.intent_reasons))
            if lead.status.value == "New":
                st.code(lead.connection_note, language=None)
                a, b = st.columns(2)
                a.link_button("Open profile · copy note above", lead.profile_url, help="Use the code block copy control, then review the public profile.")
                if b.button("Mark connection requested", key=f"request_{lead.id}"): update_lead(lead.id, "request", int(dm_cap), db); st.rerun()
            elif lead.status.value == "Connection Requested":
                if st.button("Mark connection accepted", key=f"connect_{lead.id}"): update_lead(lead.id, "connect", int(dm_cap), db); st.rerun()
            if lead.status.value == "Connected":
                st.code(lead.post_accept_dm, language=None)
                st.link_button("Open LinkedIn · copy DM above", lead.profile_url)
                if st.button("Mark DM sent · starts 3-day timer", key=f"sent_{lead.id}", disabled=today_dms >= dm_cap): update_lead(lead.id, "send_dm", int(dm_cap), db); st.rerun()
            elif lead.status.value in {"DM Sent", "Follow-Up Due"}:
                st.caption("Follow-up: " + lead.followup_dm)
                if lead.status.value == "Follow-Up Due" and st.button("Mark follow-up sent", key=f"follow_{lead.id}"):
                    # A follow-up is a manual action and reuses the DM stage; cap still applies via storage guard.
                    try: update_lead(lead.id, "followup", int(dm_cap), db)
                    except ValueError as exc: st.error(str(exc))
                if st.button("Mark prospect replied", key=f"replied_{lead.id}"):
                    update_lead(lead.id, "reply", int(dm_cap), db); st.rerun()
            elif lead.status.value == "Replied":
                if st.button("Mark qualified", key=f"qualified_{lead.id}"):
                    update_lead(lead.id, "qualify", int(dm_cap), db); st.rerun()
            with st.expander("Reply / objection assistant"):
                incoming = st.text_input("Prospect reply", key=f"reply_{lead.id}")
                if st.button("Draft reply suggestion", key=f"draft_{lead.id}"):
                    st.write(generate_reply_suggestion(lead, incoming, products))
            phone = st.text_input("WhatsApp number (optional)", key=f"phone_{lead.id}", placeholder="2348012345678")
            if phone: st.link_button("Forward lead on WhatsApp", whatsapp_link(phone, lead))

with tab_knowledge:
    st.write("Offer documents are read from `knowledge_base/`. UI additions stay in this browser session.")
    if products:
        for item in products: st.markdown(f"**{item.name}** · {item.type}\n\n{item.description}\n\nCTA: {item.cta_link or '—'}")
    else: st.info("Add `.md` or `.txt` product documents to knowledge_base/ or upload them in the sidebar.")

with tab_export:
    rows = [x.model_dump(mode="json") for x in leads]
    st.download_button("Download JSON", json.dumps(rows, ensure_ascii=False, indent=2), "warm_leads.json", "application/json")
    if rows:
        buf = io.StringIO(); writer = csv.DictWriter(buf, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
        st.download_button("Download CSV", buf.getvalue(), "warm_leads.csv", "text/csv")
        st.download_button("Download Markdown", "\n\n".join(f"## {x.name} — {x.warmth_score}/100\n{x.snippet}\nStatus: {x.status.value}\n{ x.profile_url }" for x in leads), "warm_leads.md", "text/markdown")
db.close()
