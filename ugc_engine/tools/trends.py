"""Trend research through Firecrawl's current v2 Search API."""
import requests
from ..config import FIRECRAWL_API_KEY


def search_trends(query: str) -> dict:
    """Return normalized web results (title, url, description) for agent/UI consumers."""
    if not FIRECRAWL_API_KEY:
        return {"error": "FIRECRAWL_API_KEY not set"}
    try:
        response = requests.post(
            "https://api.firecrawl.dev/v2/search",
            headers={"Authorization": f"Bearer {FIRECRAWL_API_KEY}", "Content-Type": "application/json"},
            json={"query": query, "sources": [{"type": "web"}, {"type": "news"}], "limit": 8},
            timeout=(15, 90),
        )
        if not response.ok:
            return {"error": f"Firecrawl {response.status_code}: {response.text[:300]}"}
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        return {"error": f"Firecrawl request failed: {str(exc)[:250]}"}
    if not isinstance(payload, dict):
        return {"error": "Firecrawl returned an unexpected response format"}
    data = payload.get("data") or {}
    # v2 groups result types (web/news); accept the older list shape for account compatibility.
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = (data.get("web") or []) + (data.get("news") or [])
    else:
        return {"error": "Firecrawl returned an unexpected data structure"}
    results = []
    seen = set()
    for item in items:
        if not isinstance(item, dict): continue
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        results.append({"title": item.get("title") or "Untitled result",
                        "url": url,
                        "description": item.get("description") or item.get("snippet") or item.get("markdown") or ""})
    return {"results": results, "query": query, "provider": "firecrawl-v2"}
