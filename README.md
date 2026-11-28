# 💘 AgentMatch — Agentic Dating Site

AI agents date on behalf of real people using their public **LinkedIn** and **Instagram** profiles.

## How It Works
1. **Paste Links**: Add a person with their public LinkedIn and Instagram URLs (or load the 25 pre-researched real people in Demo Mode).
2. **Scrape via Apify**: Uses **Apify** (`dev_fusion/linkedin-profile-scraper` and `apify/instagram-profile-scraper`) to extract structured LinkedIn & Instagram profile data, with an `httpx` + `BeautifulSoup` fallback.
3. **Agent Analysis**: Each person's agent reads both profiles and generates their dating persona — needs, hobbies, interests, qualities, conversation style, and ideal partner.
4. **Agents Date**: Every person's agent goes on speed dates with the other agents, conversing in character and scoring chemistry.
5. **Compatibility Rankings**: Ranks every person's best matches with compatibility scores and reasoning.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Add your APIFY_API_TOKEN and GEMINI_API_KEY to .env
uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

Open `http://localhost:8000` (or `http://localhost:8000/demo` for the 25-person demo).
