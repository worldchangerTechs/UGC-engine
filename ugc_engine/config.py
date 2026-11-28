import os
from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("MODEL", "gemini-2.5-flash")
NICHE = os.getenv("NICHE", "general")
PLATFORMS = [p.strip() for p in os.getenv("PLATFORMS", "tiktok,instagram").split(",") if p.strip()]
BRAND_VOICE = os.getenv("BRAND_VOICE", "Friendly and direct")
try:
    POSTS_PER_CYCLE = max(1, min(20, int(os.getenv("POSTS_PER_CYCLE", "3"))))
except (TypeError, ValueError):
    POSTS_PER_CYCLE = 3
AI_DISCLOSURE = os.getenv("AI_DISCLOSURE", "Made with AI assistance.")
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"
DB_PATH = os.getenv("DB_PATH", "ugc_engine.db")

FIRECRAWL_API_KEY = os.getenv("FIRECRAWL_API_KEY", "")
UPLOAD_POST_API_KEY = os.getenv("UPLOAD_POST_API_KEY", "")
UPLOAD_POST_PROFILE = os.getenv("UPLOAD_POST_PROFILE", "")
