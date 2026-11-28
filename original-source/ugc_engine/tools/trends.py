"""Trend research via Firecrawl search. Verify the endpoint against Firecrawl's docs."""
import requests
from ..config import FIRECRAWL_API_KEY

def search_trends(query: str) -> dict:
    """Search the web for what is trending. Use specific queries like
    'trending TikTok hooks fitness this week' or 'rising Instagram Reels formats'.

    Args:
        query: the search query.
    Returns:
        dict with a list of results (title, url, description).
    """
    if not FIRECRAWL_API_KEY:
        return {"error": "FIRECRAWL_API_KEY not set"}
    r = requests.post(
        "https://api.firecrawl.dev/v1/search",
        headers={"Authorization": f"Bearer {FIRECRAWL_API_KEY}"},
        json={"query": query, "limit": 8},
        timeout=60,
    )
    if not r.ok:
        return {"error": f"{r.status_code} {r.text[:200]}"}
    items = r.json().get("data", [])
    return {"results": [{"title": i.get("title"), "url": i.get("url"),
                         "description": i.get("description")} for i in items]}
