# IntentScout AI — Autonomous Warm-Intent Lead Engine & Human-in-the-Loop Outreach CRM

IntentScout is a Python/Streamlit command center for discovering public buying-intent conversations, matching them to local product and lead-magnet documents, and managing a paced, human-sent outreach workflow. It does not log in to social accounts or send LinkedIn messages. Public search results can be incomplete or blocked; use the offline demo for a reliable walkthrough.

## Run locally

Python 3.11 or newer is recommended.

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

For a headless public discovery run:

```powershell
python agent_runner.py --run-once
```

To exercise discovery with synthetic, clearly labeled demo profiles and no API access:

```powershell
python agent_runner.py --run-once --demo
```

The runner stores data in `intentscout.db` and writes portable `data/warm_leads.json` and `data/message_events.json` snapshots. SQLite is the source of truth; a fresh scheduled runner restores both snapshots before discovery. The UI can also add demo leads from its Discover tab.

## Product knowledge and ICPs

Put `.md` or `.txt` documents in `knowledge_base/`. Use fields such as:

```text
Name: Example offer
Type: Free Lead Magnet
Audience: B2B founders
Pain points: slow follow-up, missed buying signals
Benefits: qualification worksheet, action checklist
CTA: https://example.com/resource
```

The matcher uses a compact pure-Python TF-IDF cosine score. It chooses one best matching free resource and paid offer when the local text has a nonzero match. UI-added offers currently live in the Streamlit session; add durable offers as files in `knowledge_base/`.

An optional `icps.json` is a JSON array of `ICPProfile` objects. Set `INTENTSCOUT_ICP_FILE` to its path. Without it, a useful default ICP is loaded. Example:

```json
[{"id":"acme","company_name":"Acme","product_ids":[],"target_roles":["Founder","RevOps"],"target_industries":["B2B SaaS"],"pain_point_keywords":["manual prospect research","follow-up"],"buying_intent_triggers":["looking for","need help"],"competitor_names":["Apollo"],"target_platforms":["Web","LinkedIn","Reddit"],"negative_exclusions":["job board spam"],"daily_lead_target":50,"daily_dm_cap":30}]
```

## Human-in-the-loop workflow

1. Review each public post/profile and the intent reason tags.
2. Copy a short connection note and open the public profile to decide whether to send it.
3. Mark the connection request only after you send it yourself.
4. Mark accepted only when the person actually connects. This unlocks the tailored DM draft.
5. Send the message yourself, then mark it sent. A three-day follow-up timer begins.
6. Review replies and use the reply assistant as a draft, not an automatic response.

Daily discovery defaults to 50 new records and the UI/runner's DM safety default is 30. New leads are distributed across morning, afternoon, and evening queue labels. `connected_at`, `contacted_at`, and follow-up timestamps are stored in UTC. The labels help pace human work; they do not schedule or send messages.

The “Copy note & open profile” action opens the public URL and displays selectable copy. Browsers do not permit a pure-Python Streamlit server to silently write to a user's clipboard, so copy the visible text manually.

## Free scheduled GitHub Actions runner

Push the project to a private GitHub repository, then enable Actions. The workflow runs every six hours and can also be triggered manually. Add optional provider values under **Settings → Secrets and variables → Actions**:

- `WHATSAPP_RECIPIENTS`: comma-separated international phone numbers (country code, no spaces)
- `CALLMEBOT_API_KEYS`: matching comma-separated personal API keys in the same order
- Optional `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and `DISCORD_WEBHOOK_URL`

### WhatsApp CallMeBot setup

CallMeBot requires you to opt in your own WhatsApp number and obtain the personal API key through its current activation flow. Follow the activation instructions on the [CallMeBot WhatsApp API page](https://www.callmebot.com/blog/free-api-whatsapp-messages/), then store the number and key as GitHub Actions secrets. Never put a real key in `.env.example`, source code, or a committed workflow. Provider availability and free-tier terms can change; alerts fail independently and the run continues if an alert provider is unavailable.

GitHub-hosted runners are scheduled best-effort, not a guaranteed 24/7 service. Search engines can throttle automated public searches. The workflow writes `data/warm_leads.json` back to the repository using the workflow's contents permission; if you prefer not to retain lead snapshots in Git, remove the snapshot commit step and use a private artifact/storage option.

## Mobile use

For a quick mobile demo, deploy the repo to a Streamlit-compatible Python host and open its HTTPS URL on your phone. Configure secrets in the host's secret manager, not in source files. For GitHub discovery, keep the Actions workflow enabled independently. Review your host's access controls before placing prospect data there; this app does not include user authentication.

## Files

- `app.py` — Streamlit command center
- `agent_runner.py` — headless one-shot public discovery
- `src/` — Pydantic models, knowledge matching, intent scoring, public collector, alerts, SQLite CRM
- `knowledge_base/` — local offer specs
- `.github/workflows/autonomous_agent.yml` — six-hour scheduled discovery

No credentials are required for offline operation. `OPENAI_API_KEY` is reserved as an optional configuration point; core discovery, matching, and drafting work locally with pure-Python logic.
