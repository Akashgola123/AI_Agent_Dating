"""LinkedIn public profile scraper using Apify (with httpx fallback)."""
import asyncio
import re
import httpx
from bs4 import BeautifulSoup
from config import (
    USER_AGENT,
    SCRAPE_TIMEOUT,
    APIFY_API_TOKEN,
    APIFY_LINKEDIN_ACTOR,
)

try:
    from apify_client import ApifyClient
    HAS_APIFY = True
except ImportError:
    HAS_APIFY = False


async def scrape_linkedin(url: str) -> dict:
    """
    Scrape a public LinkedIn profile page via Apify Actor.
    Falls back to direct httpx + BeautifulSoup if Apify is not configured or fails.
    """
    url = normalize_linkedin_url(url)

    if HAS_APIFY and APIFY_API_TOKEN:
        apify_result = await asyncio.to_thread(_scrape_linkedin_apify_sync, url)
        if apify_result.get("success"):
            return apify_result

    return await _scrape_linkedin_httpx(url)


def _scrape_linkedin_apify_sync(url: str) -> dict:
    """Run Apify LinkedIn Profile Scraper actor synchronously."""
    result = {
        "url": url,
        "name": "",
        "headline": "",
        "location": "",
        "summary": "",
        "experience": [],
        "education": [],
        "skills": [],
        "raw_text": "",
        "source": "apify",
        "success": False,
    }

    try:
        client = ApifyClient(APIFY_API_TOKEN)
        run_input = {
            "profileUrls": [url],
        }
        run = client.actor(APIFY_LINKEDIN_ACTOR).call(run_input=run_input, timeout_secs=SCRAPE_TIMEOUT * 2)
        dataset_id = run.get("defaultDatasetId")
        if not dataset_id:
            result["raw_text"] = "Apify LinkedIn run returned no dataset"
            return result

        items = list(client.dataset(dataset_id).iterate_items())
        if not items:
            result["raw_text"] = "Apify LinkedIn dataset was empty"
            return result

        item = items[0]
        full_name = item.get("fullName") or f"{item.get('firstName', '')} {item.get('lastName', '')}".strip()
        result["name"] = full_name
        result["headline"] = item.get("headline") or item.get("jobTitle") or ""
        result["location"] = item.get("addressWithCountry") or item.get("location") or ""
        result["summary"] = item.get("about") or item.get("summary") or ""

        for exp in (item.get("experiences") or item.get("experience") or [])[:5]:
            if isinstance(exp, dict):
                title = exp.get("title", "")
                company = exp.get("subtitle") or exp.get("companyName") or ""
                desc = exp.get("caption") or exp.get("description") or ""
                parts = [p for p in [title, company, desc] if p]
                if parts:
                    result["experience"].append(" | ".join(parts))
            elif isinstance(exp, str):
                result["experience"].append(exp)

        for edu in (item.get("educations") or item.get("education") or [])[:3]:
            if isinstance(edu, dict):
                school = edu.get("title") or edu.get("schoolName") or ""
                degree = edu.get("subtitle") or edu.get("degreeName") or ""
                parts = [p for p in [school, degree] if p]
                if parts:
                    result["education"].append(" | ".join(parts))
            elif isinstance(edu, str):
                result["education"].append(edu)

        for skill in (item.get("skills") or [])[:15]:
            if isinstance(skill, dict):
                name = skill.get("title") or skill.get("name") or ""
                if name:
                    result["skills"].append(name)
            elif isinstance(skill, str):
                result["skills"].append(skill)

        result["raw_text"] = str(item)[:5000]
        result["success"] = bool(result["name"] or result["headline"] or result["summary"])
        return result

    except Exception as e:
        result["raw_text"] = f"Apify LinkedIn error: {str(e)}"
        return result


async def _scrape_linkedin_httpx(url: str) -> dict:
    """Fallback direct HTTP scraper for LinkedIn public profile."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Cache-Control": "max-age=0",
    }

    result = {
        "url": url,
        "name": "",
        "headline": "",
        "location": "",
        "summary": "",
        "experience": [],
        "education": [],
        "skills": [],
        "raw_text": "",
        "source": "httpx",
        "success": False,
    }

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=SCRAPE_TIMEOUT) as client:
            response = await client.get(url, headers=headers)

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")
                result = parse_linkedin_html(soup, url)
                result["source"] = "httpx"
                result["success"] = True
            elif response.status_code == 999:
                result["raw_text"] = f"LinkedIn returned 999 (blocked). Set APIFY_API_TOKEN to scrape via Apify. URL: {url}"
                result["success"] = False
            else:
                result["raw_text"] = f"HTTP {response.status_code} for {url}"
                result["success"] = False

    except Exception as e:
        result["raw_text"] = f"Error scraping LinkedIn: {str(e)}"
        result["success"] = False

    return result


def normalize_linkedin_url(url: str) -> str:
    """Normalize a LinkedIn profile URL."""
    url = url.strip().rstrip("/")
    if not url.startswith("http"):
        url = "https://" + url
    return url


def parse_linkedin_html(soup: BeautifulSoup, url: str) -> dict:
    """Parse LinkedIn public profile HTML."""
    result = {
        "url": url,
        "name": "",
        "headline": "",
        "location": "",
        "summary": "",
        "experience": [],
        "education": [],
        "skills": [],
        "raw_text": "",
        "success": False,
    }

    name_tag = soup.find("h1")
    if name_tag:
        result["name"] = name_tag.get_text(strip=True)

    headline_tag = soup.find("div", class_=re.compile(r"headline|top-card-layout__headline"))
    if headline_tag:
        result["headline"] = headline_tag.get_text(strip=True)
    else:
        meta = soup.find("meta", {"name": "description"})
        if meta:
            result["headline"] = meta.get("content", "")

    loc_tag = soup.find("span", class_=re.compile(r"location|top-card-layout__first-subline"))
    if loc_tag:
        result["location"] = loc_tag.get_text(strip=True)

    about_section = soup.find("section", class_=re.compile(r"summary|about"))
    if about_section:
        result["summary"] = about_section.get_text(strip=True)

    exp_section = soup.find("section", class_=re.compile(r"experience"))
    if exp_section:
        exp_items = exp_section.find_all("li")
        for item in exp_items[:5]:
            result["experience"].append(item.get_text(strip=True, separator=" | "))

    edu_section = soup.find("section", class_=re.compile(r"education"))
    if edu_section:
        edu_items = edu_section.find_all("li")
        for item in edu_items[:3]:
            result["education"].append(item.get_text(strip=True, separator=" | "))

    skills_section = soup.find("section", class_=re.compile(r"skills"))
    if skills_section:
        skill_items = skills_section.find_all("span", class_=re.compile(r"skill-name"))
        for item in skill_items[:10]:
            result["skills"].append(item.get_text(strip=True))

    main_content = soup.find("main") or soup.find("body")
    if main_content:
        result["raw_text"] = main_content.get_text(separator="\n", strip=True)[:5000]

    if not result["name"] and soup.title:
        title = soup.title.get_text(strip=True)
        if " - " in title:
            result["name"] = title.split(" - ")[0].strip()
        elif " | " in title:
            result["name"] = title.split(" | ")[0].strip()

    return result


def extract_linkedin_username(url: str) -> str:
    """Extract the username from a LinkedIn URL."""
    match = re.search(r'linkedin\.com/in/([^/?]+)', url)
    return match.group(1) if match else ""
