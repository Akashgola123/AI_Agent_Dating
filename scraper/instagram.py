"""Instagram public profile scraper using Apify (with httpx fallback)."""
import asyncio
import re
import json
import httpx
from bs4 import BeautifulSoup
from config import (
    USER_AGENT,
    SCRAPE_TIMEOUT,
    APIFY_API_TOKEN,
    APIFY_INSTAGRAM_ACTOR,
)

try:
    from apify_client import ApifyClient
    HAS_APIFY = True
except ImportError:
    HAS_APIFY = False


async def scrape_instagram(url: str) -> dict:
    """
    Scrape a public Instagram profile page via Apify Actor.
    Falls back to direct httpx + BeautifulSoup if Apify is not configured or fails.
    """
    username = extract_instagram_username(url)
    if not username:
        return {"url": url, "username": "", "success": False, "raw_text": "Invalid Instagram URL"}

    if HAS_APIFY and APIFY_API_TOKEN:
        apify_result = await asyncio.to_thread(_scrape_instagram_apify_sync, username, url)
        if apify_result.get("success"):
            return apify_result

    return await _scrape_instagram_httpx(username, url)


def _scrape_instagram_apify_sync(username: str, url: str) -> dict:
    """Run Apify Instagram Profile Scraper actor synchronously."""
    result = {
        "url": url,
        "username": username,
        "full_name": "",
        "bio": "",
        "follower_count": 0,
        "following_count": 0,
        "post_count": 0,
        "is_private": False,
        "profile_pic_url": "",
        "recent_captions": [],
        "hashtags": [],
        "raw_text": "",
        "source": "apify",
        "success": False,
    }

    try:
        client = ApifyClient(APIFY_API_TOKEN)
        run_input = {
            "usernames": [username],
        }
        run = client.actor(APIFY_INSTAGRAM_ACTOR).call(run_input=run_input, timeout_secs=SCRAPE_TIMEOUT * 2)
        dataset_id = run.get("defaultDatasetId")
        if not dataset_id:
            result["raw_text"] = "Apify Instagram run returned no dataset"
            return result

        items = list(client.dataset(dataset_id).iterate_items())
        if not items:
            result["raw_text"] = "Apify Instagram dataset was empty"
            return result

        item = items[0]
        result["full_name"] = item.get("fullName") or ""
        result["bio"] = item.get("biography") or ""
        result["follower_count"] = item.get("followersCount") or 0
        result["following_count"] = item.get("followsCount") or 0
        result["post_count"] = item.get("postsCount") or 0
        result["is_private"] = bool(item.get("private", False))
        result["profile_pic_url"] = item.get("profilePicUrlHD") or item.get("profilePicUrl") or ""

        hashtags = []
        for post in (item.get("latestPosts") or [])[:12]:
            caption = post.get("caption") or ""
            if caption:
                result["recent_captions"].append(caption[:500])
                hashtags.extend(re.findall(r'#(\w+)', caption))
            if post.get("hashtags"):
                hashtags.extend(post.get("hashtags"))

        result["hashtags"] = list(set(hashtags))[:30]
        result["raw_text"] = str(item)[:5000]
        result["success"] = bool(result["full_name"] or result["bio"] or result["recent_captions"])
        return result

    except Exception as e:
        result["raw_text"] = f"Apify Instagram error: {str(e)}"
        return result


async def _scrape_instagram_httpx(username: str, url: str) -> dict:
    """Fallback direct HTTP scraper for Instagram public profile."""
    result = {
        "url": url,
        "username": username,
        "full_name": "",
        "bio": "",
        "follower_count": 0,
        "following_count": 0,
        "post_count": 0,
        "is_private": False,
        "profile_pic_url": "",
        "recent_captions": [],
        "hashtags": [],
        "raw_text": "",
        "source": "httpx",
        "success": False,
    }

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
    }

    try:
        profile_url = f"https://www.instagram.com/{username}/"

        async with httpx.AsyncClient(follow_redirects=True, timeout=SCRAPE_TIMEOUT) as client:
            response = await client.get(profile_url, headers=headers)

            if response.status_code == 200:
                result = parse_instagram_html(response.text, username, url)
                result["source"] = "httpx"
                result["success"] = True
            else:
                result["raw_text"] = f"HTTP {response.status_code} for {profile_url}"

    except Exception as e:
        result["raw_text"] = f"Error scraping Instagram: {str(e)}"

    return result


def parse_instagram_html(html: str, username: str, url: str) -> dict:
    """Parse Instagram profile HTML to extract profile data."""
    result = {
        "url": url,
        "username": username,
        "full_name": "",
        "bio": "",
        "follower_count": 0,
        "following_count": 0,
        "post_count": 0,
        "is_private": False,
        "profile_pic_url": "",
        "recent_captions": [],
        "hashtags": [],
        "raw_text": "",
        "success": False,
    }

    soup = BeautifulSoup(html, "lxml")

    meta_desc = soup.find("meta", {"property": "og:description"})
    if meta_desc:
        desc = meta_desc.get("content", "")
        result["bio"] = desc
        count_match = re.search(
            r'([\d,.]+[KMB]?)\s*Followers?,\s*([\d,.]+[KMB]?)\s*Following,\s*([\d,.]+[KMB]?)\s*Posts?',
            desc
        )
        if count_match:
            result["follower_count"] = parse_count(count_match.group(1))
            result["following_count"] = parse_count(count_match.group(2))
            result["post_count"] = parse_count(count_match.group(3))
            bio_parts = desc.split(" - ", 1)
            if len(bio_parts) > 1:
                result["bio"] = bio_parts[1].strip()

    meta_title = soup.find("meta", {"property": "og:title"})
    if meta_title:
        title = meta_title.get("content", "")
        name_match = re.search(r'^(.+?)\s*\(@', title)
        if name_match:
            result["full_name"] = name_match.group(1).strip()

    og_image = soup.find("meta", {"property": "og:image"})
    if og_image:
        result["profile_pic_url"] = og_image.get("content", "")

    scripts = soup.find_all("script", type="application/ld+json")
    for script in scripts:
        try:
            data = json.loads(script.string)
            if isinstance(data, dict):
                if "name" in data:
                    result["full_name"] = result["full_name"] or data.get("name", "")
                if "description" in data:
                    result["bio"] = result["bio"] or data.get("description", "")
                if "image" in data:
                    result["profile_pic_url"] = result["profile_pic_url"] or data.get("image", "")
        except (json.JSONDecodeError, TypeError):
            continue

    shared_data_match = re.search(r'window\._sharedData\s*=\s*({.+?});</script>', html)
    if shared_data_match:
        try:
            shared = json.loads(shared_data_match.group(1))
            user_data = (
                shared.get("entry_data", {})
                .get("ProfilePage", [{}])[0]
                .get("graphql", {})
                .get("user", {})
            )
            if user_data:
                result["full_name"] = result["full_name"] or user_data.get("full_name", "")
                result["bio"] = result["bio"] or user_data.get("biography", "")
                result["follower_count"] = result["follower_count"] or user_data.get("edge_followed_by", {}).get("count", 0)
                result["following_count"] = result["following_count"] or user_data.get("edge_follow", {}).get("count", 0)
                result["post_count"] = result["post_count"] or user_data.get("edge_owner_to_timeline_media", {}).get("count", 0)
                result["is_private"] = user_data.get("is_private", False)
                result["profile_pic_url"] = result["profile_pic_url"] or user_data.get("profile_pic_url_hd", "")

                edges = user_data.get("edge_owner_to_timeline_media", {}).get("edges", [])
                for edge in edges[:12]:
                    node = edge.get("node", {})
                    caption_edges = node.get("edge_media_to_caption", {}).get("edges", [])
                    if caption_edges:
                        caption = caption_edges[0].get("node", {}).get("text", "")
                        if caption:
                            result["recent_captions"].append(caption[:500])
                            tags = re.findall(r'#(\w+)', caption)
                            result["hashtags"].extend(tags)
        except (json.JSONDecodeError, TypeError, IndexError, KeyError):
            pass

    result["hashtags"] = list(set(result["hashtags"]))[:30]

    body = soup.find("body")
    if body:
        result["raw_text"] = body.get_text(separator="\n", strip=True)[:5000]

    return result


def parse_count(count_str: str) -> int:
    """Parse a count string like '1.5K' or '2.3M' into an integer."""
    count_str = count_str.replace(",", "").strip()
    multipliers = {"K": 1000, "M": 1000000, "B": 1000000000}
    for suffix, mult in multipliers.items():
        if count_str.upper().endswith(suffix):
            try:
                return int(float(count_str[:-1]) * mult)
            except ValueError:
                return 0
    try:
        return int(count_str)
    except ValueError:
        return 0


def extract_instagram_username(url: str) -> str:
    """Extract username from an Instagram URL."""
    url = url.strip().rstrip("/")
    match = re.search(r'instagram\.com/([A-Za-z0-9_.]+)', url)
    if match:
        username = match.group(1)
        if username.lower() in ("p", "reel", "stories", "explore", "accounts"):
            return ""
        return username
    if re.match(r'^[A-Za-z0-9_.]+$', url):
        return url
    return ""
