"""Ranking agent — computes final compatibility rankings for each person."""
import json
import re
from typing import List, Dict

try:
    import google.generativeai as genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

from config import GEMINI_API_KEY

if HAS_GENAI and GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

RANKING_PROMPT = """You are a dating compatibility analyst. Given the following dating results for {name}, rank their potential matches from best to worst.

{name}'s Profile:
- Needs: {needs}
- Hobbies: {hobbies}
- Interests: {interests}
- Ideal Partner: {ideal_partner}

Date Results:
{date_results}

Rank the matches from best to worst. Output ONLY valid JSON as an array:
[
    {{
        "match_name": "Name",
        "compatibility_score": <float 0-100>,
        "reasoning": "Brief explanation of why this is their #N match"
    }}
]

Sort from highest compatibility to lowest."""


async def compute_rankings(
    person_profile: dict,
    dates: List[Dict],
    all_profiles: Dict[int, dict],
) -> List[Dict]:
    """
    Compute rankings for a person based on their dates and profile compatibility.
    """
    if HAS_GENAI and GEMINI_API_KEY:
        return await _rank_with_gemini(person_profile, dates, all_profiles)
    else:
        return _rank_rule_based(person_profile, dates, all_profiles)


async def _rank_with_gemini(
    person_profile: dict,
    dates: List[Dict],
    all_profiles: Dict[int, dict],
) -> List[Dict]:
    """Use Gemini to rank matches."""
    try:
        model = genai.GenerativeModel("gemini-3.8-flash")

        # Format date results
        date_results = []
        for d in dates:
            other_id = d["other_person_id"]
            other_profile = all_profiles.get(other_id, {})
            date_results.append({
                "match_name": other_profile.get("name", f"Person {other_id}"),
                "date_score": d.get("score", 5.0),
                "chemistry_note": d.get("chemistry", ""),
                "their_hobbies": other_profile.get("hobbies", []),
                "their_interests": other_profile.get("interests", []),
            })

        prompt = RANKING_PROMPT.format(
            name=person_profile.get("name", "Unknown"),
            needs=", ".join(person_profile.get("needs", [])),
            hobbies=", ".join(person_profile.get("hobbies", [])),
            interests=", ".join(person_profile.get("interests", [])),
            ideal_partner=person_profile.get("ideal_partner", ""),
            date_results=json.dumps(date_results, indent=2),
        )

        response = model.generate_content(prompt)
        text = response.text.strip()

        # Extract JSON array
        json_match = re.search(r'\[[\s\S]*\]', text)
        if json_match:
            rankings = json.loads(json_match.group())
        else:
            rankings = json.loads(text)

        # Add rank numbers
        for i, r in enumerate(rankings):
            r["rank"] = i + 1

        return rankings

    except Exception as e:
        print(f"Gemini ranking failed: {e}")
        return _rank_rule_based(person_profile, dates, all_profiles)


def _rank_rule_based(
    person_profile: dict,
    dates: List[Dict],
    all_profiles: Dict[int, dict],
) -> List[Dict]:
    """Rule-based ranking fallback."""
    rankings = []

    p_hobbies = set(h.lower() for h in person_profile.get("hobbies", []))
    p_interests = set(i.lower() for i in person_profile.get("interests", []))
    p_needs = set(n.lower() for n in person_profile.get("needs", []))

    for d in dates:
        other_id = d["other_person_id"]
        other_profile = all_profiles.get(other_id, {})
        other_name = other_profile.get("name", f"Person {other_id}")

        o_hobbies = set(h.lower() for h in other_profile.get("hobbies", []))
        o_interests = set(i.lower() for i in other_profile.get("interests", []))
        o_qualities = set(q.lower() for q in other_profile.get("qualities", []))

        # Calculate compatibility components
        hobby_overlap = len(p_hobbies & o_hobbies)
        interest_overlap = len(p_interests & o_interests)

        # Date score (from the actual date)
        date_score = d.get("score", 5.0)

        # Compute composite score (0-100)
        hobby_score = min(30, hobby_overlap * 10)
        interest_score = min(20, interest_overlap * 7)
        date_component = date_score * 5  # 0-50 from the date itself

        total = hobby_score + interest_score + date_component
        total = min(100, max(0, total))

        # Build reasoning
        shared = []
        if p_hobbies & o_hobbies:
            shared.append(f"shared hobbies ({', '.join(p_hobbies & o_hobbies)})")
        if p_interests & o_interests:
            shared.append(f"common interests ({', '.join(p_interests & o_interests)})")

        if shared:
            reasoning = f"Strong match with {', '.join(shared)}. Date chemistry was {'great' if date_score > 7 else 'good' if date_score > 5 else 'moderate'}."
        else:
            reasoning = f"{'Good' if date_score > 6 else 'Moderate'} chemistry during the date. Different backgrounds could bring complementary perspectives."

        rankings.append({
            "match_name": other_name,
            "match_person_id": other_id,
            "compatibility_score": round(total, 1),
            "reasoning": reasoning,
            "chemistry_score": round(date_score * 10, 1),
            "interest_overlap": round((hobby_score + interest_score) / 50 * 100, 1),
            "values_alignment": round(d.get("values_alignment", 50), 1),
        })

    # Sort by compatibility score descending
    rankings.sort(key=lambda x: x["compatibility_score"], reverse=True)

    # Add rank numbers
    for i, r in enumerate(rankings):
        r["rank"] = i + 1

    return rankings
