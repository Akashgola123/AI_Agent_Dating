"""Application configuration."""
import os
from pathlib import Path

# Try to load python-dotenv if installed, otherwise manual fallback
BASE_DIR = Path(__file__).resolve().parent
env_file = BASE_DIR / ".env"

if env_file.exists():
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path=env_file)
    except ImportError:
        # Fallback simple .env parser
        with open(env_file, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if key not in os.environ:
                        os.environ[key] = val


BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite+aiosqlite:///{BASE_DIR}/data/dating.db")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
APIFY_API_TOKEN = os.getenv("APIFY_API_TOKEN", "")
APIFY_LINKEDIN_ACTOR = os.getenv("APIFY_LINKEDIN_ACTOR", "dev_fusion/linkedin-profile-scraper")
APIFY_INSTAGRAM_ACTOR = os.getenv("APIFY_INSTAGRAM_ACTOR", "apify/instagram-profile-scraper")
SECRET_KEY = os.getenv("SECRET_KEY", "agentic-dating-secret-key-change-in-prod")

# Scraping settings
SCRAPE_TIMEOUT = int(os.getenv("SCRAPE_TIMEOUT", "30"))
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Dating simulation settings
MAX_DATE_TURNS = int(os.getenv("MAX_DATE_TURNS", "6"))
DATES_PER_PERSON = int(os.getenv("DATES_PER_PERSON", "10"))

# Ensure data directory exists
(BASE_DIR / "data").mkdir(exist_ok=True)
