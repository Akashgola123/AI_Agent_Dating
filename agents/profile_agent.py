"""Profile analysis agent — reads LinkedIn + Instagram and builds a dating profile."""
import json
import re
from typing import Optional

try:
    import google.generativeai as genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

from config import GEMINI_API_KEY, GEMINI_MODEL

if HAS_GENAI and GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

ANALYSIS_PROMPT = """You are an expert dating profile analyst. You have been given data scraped from a person's public LinkedIn profile and public Instagram profile. Your job is to create a comprehensive dating profile for this person based ONLY on the information provided.

LINKEDIN DATA:
{linkedin_data}

INSTAGRAM DATA:
{instagram_data}

Based on this information, create a detailed dating profile analysis. Output ONLY valid JSON with the following structure:

{{
    "name": "Person's full name",
    "age_estimate": "Estimated age range (e.g., '25-30')",
    "location": "Where they are based",
    "headline": "A catchy one-line summary of who they are",
    "bio": "A 2-3 sentence dating bio written in first person as if the person wrote it",
    "needs": ["List of 3-5 things this person likely needs in a relationship based on their profile"],
    "hobbies": ["List of 4-6 hobbies/activities they seem to enjoy"],
    "interests": ["List of 4-6 interests/passions they have"],
    "qualities": ["List of 4-6 personal qualities/traits evident from their profiles"],
    "personality_summary": "A paragraph describing their personality, values, and what makes them unique",
    "conversation_style": "How this person likely communicates — formal, casual, witty, intellectual, warm, etc.",
    "ideal_partner": "A paragraph describing what kind of partner would be ideal for this person based on the analysis",
    "fun_facts": ["2-3 interesting observations about this person"],
    "deal_breakers": ["2-3 likely deal-breakers based on their profile"]
}}

Be creative but grounded in the data. If information is limited, make reasonable inferences.
Respond ONLY with the JSON, no other text."""


async def analyze_profile(linkedin_data: dict, instagram_data: dict) -> dict:
    """
    Analyze LinkedIn + Instagram data and produce a dating profile.
    Uses Gemini API if available, otherwise uses rule-based analysis.
    """
    if HAS_GENAI and GEMINI_API_KEY:
        return await _analyze_with_gemini(linkedin_data, instagram_data)
    else:
        return _analyze_rule_based(linkedin_data, instagram_data)


async def _analyze_with_gemini(linkedin_data: dict, instagram_data: dict) -> dict:
    """Use Gemini to analyze the profile."""
    try:
        model = genai.GenerativeModel(GEMINI_MODEL)

        prompt = ANALYSIS_PROMPT.format(
            linkedin_data=json.dumps(linkedin_data, indent=2, default=str),
            instagram_data=json.dumps(instagram_data, indent=2, default=str),
        )

        response = model.generate_content(prompt)
        text = response.text.strip()

        # Extract JSON from the response
        json_match = re.search(r'\{[\s\S]*\}', text)
        if json_match:
            return json.loads(json_match.group())
        return json.loads(text)

    except Exception as e:
        print(f"Gemini analysis failed: {e}")
        return _analyze_rule_based(linkedin_data, instagram_data)


def _analyze_rule_based(linkedin_data: dict, instagram_data: dict) -> dict:
    """Rule-based analysis as fallback when no AI API is available."""
    name = (
        linkedin_data.get("name", "")
        or instagram_data.get("full_name", "")
        or "Unknown"
    )
    headline = linkedin_data.get("headline", "")
    location = linkedin_data.get("location", "")
    summary = linkedin_data.get("summary", "")
    bio = instagram_data.get("bio", "")
    hashtags = instagram_data.get("hashtags", [])
    captions = instagram_data.get("recent_captions", [])
    experience = linkedin_data.get("experience", [])
    education = linkedin_data.get("education", [])
    skills = linkedin_data.get("skills", [])

    # Infer hobbies from hashtags and captions
    hobby_keywords = {
        "travel": ["travel", "wanderlust", "adventure", "explore", "vacation", "trip"],
        "fitness": ["fitness", "gym", "workout", "running", "yoga", "crossfit", "health"],
        "photography": ["photography", "photo", "camera", "portrait", "landscape"],
        "cooking": ["cooking", "food", "foodie", "chef", "recipe", "baking"],
        "music": ["music", "concert", "guitar", "piano", "singing", "dj"],
        "reading": ["reading", "books", "bookworm", "literature"],
        "art": ["art", "painting", "drawing", "creative", "design"],
        "sports": ["sports", "basketball", "football", "soccer", "tennis", "golf"],
        "hiking": ["hiking", "mountains", "nature", "outdoors", "camping"],
        "tech": ["tech", "coding", "programming", "startup", "innovation"],
    }

    all_text = " ".join([
        bio, summary, headline,
        " ".join(hashtags),
        " ".join(captions[:5]),
        " ".join(skills),
    ]).lower()

    hobbies = []
    interests = []
    for hobby, keywords in hobby_keywords.items():
        if any(kw in all_text for kw in keywords):
            hobbies.append(hobby.title())

    if not hobbies:
        hobbies = ["Exploring new places", "Learning new things", "Spending time with friends"]

    # Infer qualities from professional background
    qualities = []
    if experience:
        qualities.append("Ambitious")
        qualities.append("Career-driven")
    if education:
        qualities.append("Educated")
    if hashtags:
        qualities.append("Social")
        qualities.append("Creative")
    if any(kw in all_text for kw in ["volunteer", "community", "helping", "charity"]):
        qualities.append("Compassionate")
    if any(kw in all_text for kw in ["leader", "ceo", "founder", "director", "manager"]):
        qualities.append("Leadership-oriented")

    if not qualities:
        qualities = ["Interesting", "Genuine", "Open-minded"]

    # Build interests from various signals
    interests = list(set(hashtags[:6])) if hashtags else ["Personal growth", "Networking", "Culture"]

    # Infer needs
    needs = [
        "Genuine connection",
        "Intellectual stimulation",
        "Shared experiences",
    ]
    if any(kw in all_text for kw in ["family", "kids", "children"]):
        needs.append("Family-oriented partner")
    if any(kw in all_text for kw in ["adventure", "travel", "explore"]):
        needs.append("Adventure and spontaneity")

    return {
        "name": name,
        "age_estimate": "25-35",
        "location": location or "Not specified",
        "headline": headline or f"{name} — Looking for meaningful connections",
        "bio": bio or summary or f"Hi, I'm {name}. I'm passionate about what I do and looking to meet someone who shares my enthusiasm for life.",
        "needs": needs[:5],
        "hobbies": hobbies[:6],
        "interests": interests[:6],
        "qualities": qualities[:6],
        "personality_summary": f"{name} appears to be a {'driven professional' if experience else 'creative individual'} with interests in {', '.join(hobbies[:3]).lower()}. {'Based in ' + location + ', they' if location else 'They'} seem to value authenticity and meaningful connections.",
        "conversation_style": "Engaging and thoughtful" if summary else "Casual and friendly",
        "ideal_partner": f"Someone who appreciates {', '.join(hobbies[:2]).lower()} and shares a passion for {', '.join(interests[:2]).lower() if interests else 'personal growth'}.",
        "fun_facts": [
            f"Active on Instagram with {instagram_data.get('post_count', 'several')} posts",
            f"Professional background in {headline.split('at')[0].strip() if 'at' in headline else 'their field'}" if headline else "Multi-faceted individual",
        ],
        "deal_breakers": ["Dishonesty", "Lack of ambition", "Closed-mindedness"],
    }
