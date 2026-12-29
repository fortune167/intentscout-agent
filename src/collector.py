"""Public web search and deterministic offline demonstration candidates."""
from __future__ import annotations

import asyncio
import html
import re
import xml.etree.ElementTree as ET

import httpx

QUERIES = ["site:linkedin.com/posts \"looking for\" consultant", "site:threads.net \"need help\" business",
           "site:reddit.com \"alternative to\" software", "site:linkedin.com/posts \"struggling with\"",
           "site:reddit.com \"anyone recommend\" marketing"]


def _clean_scraped(value: str) -> str:
    """Remove markup and decode entities from scraped public text."""
    return html.unescape(re.sub(r"<[^>]*>", " ", value)).strip()


def extract_author_first_name(title: str) -> str:
    """Extract a likely author first name from common social search titles."""
    clean_title = _clean_scraped(title)
    patterns = (
        r"^(.+?)\s+(?:posted|shared|published)\s+(?:on\s+)?(?:LinkedIn|Threads|Instagram|Facebook|Reddit)\b",
        r"\|\s*([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,3})\s*$",
        r"^([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,3})\s*[|:–—-]",
    )
    for pattern in patterns:
        match = re.search(pattern, clean_title, flags=re.I if "posted|shared|published" in pattern else 0)
        if match:
            words = re.findall(r"[\w'’.-]+", match.group(1))
            if words:
                return words[0].capitalize()
    return "there"


async def search_public_web(queries: list[str] | None = None, limit: int = 50) -> list[dict[str, str]]:
    """Fetch public DuckDuckGo HTML results; respects ordinary public web access only."""
    headers = {"User-Agent": "IntentScoutAI/1.0 (public search; contact: local user)"}
    async with httpx.AsyncClient(timeout=15, headers=headers, follow_redirects=True) as client:
        async def one(query: str) -> list[dict[str, str]]:
            try:
                response = await client.get("https://html.duckduckgo.com/html/", params={"q": query})
                response.raise_for_status()
                html = response.text
                anchors = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.I | re.S)
                snippets = re.findall(r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', html, re.I | re.S)
                found = []
                for i, (url, title) in enumerate(anchors):
                    clean_title = _clean_scraped(title)
                    clean_snippet = _clean_scraped(snippets[i]) if i < len(snippets) else clean_title
                    found.append({"name": extract_author_first_name(clean_title), "headline": clean_title, "platform": "Web", "url": url,
                                  "snippet": clean_snippet})
                return found
            except (httpx.HTTPError, ValueError): return []
        batches = await asyncio.gather(*(one(q) for q in (queries or QUERIES)))
    unique = {item["url"]: item for batch in batches for item in batch}
    rss = await search_public_rss((queries or QUERIES)[:5], client_timeout=15)
    unique.update({item["url"]: item for item in rss})
    return list(unique.values())[:limit]


async def search_public_rss(queries: list[str], client_timeout: float = 15) -> list[dict[str, str]]:
    """Read public Reddit search RSS feeds (no account or private endpoint access)."""
    headers = {"User-Agent": "IntentScoutAI/1.0 public RSS reader"}
    async with httpx.AsyncClient(timeout=client_timeout, headers=headers, follow_redirects=True) as client:
        async def one(query: str) -> list[dict[str, str]]:
            try:
                response = await client.get("https://www.reddit.com/search.rss", params={"q": query, "sort": "new", "limit": 25})
                response.raise_for_status()
                root = ET.fromstring(response.text)
                entries = [x for x in root.iter() if x.tag.rsplit("}", 1)[-1] in {"entry", "item"}]
                output = []
                for entry in entries:
                    fields = {child.tag.rsplit("}", 1)[-1]: (child.text or "").strip() for child in entry}
                    url = fields.get("link", "")
                    if not url:
                        url = next((child.attrib.get("href", "") for child in entry if child.tag.rsplit("}", 1)[-1] == "link"), "")
                    title, snippet = fields.get("title", "Public Reddit post"), fields.get("description", fields.get("content", ""))
                    if url:
                        clean_title = _clean_scraped(title)
                        clean_snippet = _clean_scraped(snippet or title)
                        output.append({"name": extract_author_first_name(clean_title), "headline": clean_title, "platform": "Reddit", "url": url, "snippet": clean_snippet})
                return output
            except (httpx.HTTPError, ET.ParseError, ValueError): return []
        batches = await asyncio.gather(*(one(query) for query in queries))
    return [item for batch in batches for item in batch]


def load_demo_intent_stream(count: int = 60) -> list[dict[str, str]]:
    people = ["Maya Chen", "Jordan Okafor", "Sam Rivera", "Amina Bello", "Theo Martin", "Priya Shah", "Noah Kim", "Lena Fischer", "Chris Adeyemi", "Ravi Patel"]
    pains = ["looking for a better way to qualify inbound leads", "struggling with follow-up after demos", "anyone recommend a simple CRM for a small team", "need help reducing manual prospect research", "looking for alternatives to expensive lead tools", "hiring a growth marketer to improve pipeline", "our current outreach is getting low replies", "need help organizing sales handoffs", "anyone recommend a practical intent workflow", "struggling to prioritize warm prospects"]
    roles = ["Founder", "Head of Growth", "Sales Lead", "Marketing Director", "RevOps Manager"]
    out = []
    for i in range(count):
        out.append({"name": people[i % len(people)], "headline": roles[i % len(roles)], "platform": "LinkedIn",
                    "url": f"https://www.linkedin.com/search/results/content/?keywords=demo-{i+1}",
                    "snippet": f"{pains[i % len(pains)]}. Building a small B2B team and comparing options this quarter.", "handle": f"@demo_{i+1}"})
    return out
