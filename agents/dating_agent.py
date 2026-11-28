"""Dating simulation agent — two agents go on a date on behalf of their people."""
import json
import re
import random
from typing import Optional

try:
    import google.generativeai as genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

from config import GEMINI_API_KEY, MAX_DATE_TURNS

if HAS_GENAI and GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

DATE_SYSTEM_PROMPT = """You are an AI agent representing {name} on a date. You are going on a speed date on {name}'s behalf.

Here is everything you know about {name}:
- Headline: {headline}
- Bio: {bio}
- Hobbies: {hobbies}
- Interests: {interests}
- Qualities: {qualities}
- Personality: {personality}
- Conversation style: {conversation_style}
- Ideal partner: {ideal_partner}

RULES:
1. Stay in character as {name}. Speak in first person.
2. Be natural, warm, and conversational — like a real speed date.
3. Share things about yourself ({name}) that come from the profile above.
4. Ask questions to learn about the other person.
5. Show genuine interest and personality.
6. Keep responses to 2-3 sentences max — this is speed dating, keep it snappy.
7. Be flirty but respectful."""

EVAL_PROMPT = """You just went on a speed date representing {name}. Here is the full conversation:

{transcript}

Based on this date, evaluate the compatibility between {name} and {other_name}.

Output ONLY valid JSON:
{{
    "chemistry_score": <float 0-10>,
    "interest_overlap": <float 0-10>,
    "values_alignment": <float 0-10>,
    "overall_score": <float 0-10>,
    "chemistry_note": "One sentence about the chemistry/vibe",
    "would_date_again": <boolean>,
    "reasoning": "2-3 sentences explaining the score"
}}"""


async def simulate_date(person1_profile: dict, person2_profile: dict) -> dict:
    """
    Simulate a speed date between two people's agents.
    Returns the transcript and scores.
    """
    if HAS_GENAI and GEMINI_API_KEY:
        return await _date_with_gemini(person1_profile, person2_profile)
    else:
        return _date_scripted(person1_profile, person2_profile)


async def _date_with_gemini(p1: dict, p2: dict) -> dict:
    """Use Gemini to simulate a date conversation."""
    model = genai.GenerativeModel("gemini-3.8-flash")

    p1_name = p1.get("name", "Person 1")
    p2_name = p2.get("name", "Person 2")

    # Create system prompts for each agent
    p1_system = DATE_SYSTEM_PROMPT.format(
        name=p1_name,
        headline=p1.get("headline", ""),
        bio=p1.get("bio", ""),
        hobbies=", ".join(p1.get("hobbies", [])),
        interests=", ".join(p1.get("interests", [])),
        qualities=", ".join(p1.get("qualities", [])),
        personality=p1.get("personality_summary", ""),
        conversation_style=p1.get("conversation_style", ""),
        ideal_partner=p1.get("ideal_partner", ""),
    )

    p2_system = DATE_SYSTEM_PROMPT.format(
        name=p2_name,
        headline=p2.get("headline", ""),
        bio=p2.get("bio", ""),
        hobbies=", ".join(p2.get("hobbies", [])),
        interests=", ".join(p2.get("interests", [])),
        qualities=", ".join(p2.get("qualities", [])),
        personality=p2.get("personality_summary", ""),
        conversation_style=p2.get("conversation_style", ""),
        ideal_partner=p2.get("ideal_partner", ""),
    )

    transcript = []
    conversation_so_far = ""

    # Opening line from person 1
    openers = [
        f"You just sat down across from {p2_name} at a speed dating event. Say hi and introduce yourself naturally.",
        f"You're at a speed dating event and {p2_name} just sat across from you. Break the ice!",
        f"Speed dating night! {p2_name} is your next date. Start the conversation with something fun.",
    ]

    try:
        # Generate conversation turns
        for turn in range(MAX_DATE_TURNS):
            if turn == 0:
                # Person 1 opens
                prompt = f"{p1_system}\n\n{random.choice(openers)}"
                response = model.generate_content(prompt)
                msg = response.text.strip().strip('"')
                transcript.append({"speaker": p1_name, "message": msg})
                conversation_so_far = f"{p1_name}: {msg}"
            elif turn % 2 == 1:
                # Person 2 responds
                prompt = f"{p2_system}\n\nHere's the conversation so far:\n{conversation_so_far}\n\nRespond naturally to continue the date."
                response = model.generate_content(prompt)
                msg = response.text.strip().strip('"')
                transcript.append({"speaker": p2_name, "message": msg})
                conversation_so_far += f"\n{p2_name}: {msg}"
            else:
                # Person 1 responds
                prompt = f"{p1_system}\n\nHere's the conversation so far:\n{conversation_so_far}\n\nRespond naturally to continue the date."
                response = model.generate_content(prompt)
                msg = response.text.strip().strip('"')
                transcript.append({"speaker": p1_name, "message": msg})
                conversation_so_far += f"\n{p1_name}: {msg}"

        # Get evaluations from both sides
        p1_eval = await _evaluate_date(model, p1_name, p2_name, conversation_so_far, p1_system)
        p2_eval = await _evaluate_date(model, p2_name, p1_name, conversation_so_far, p2_system)

        return {
            "transcript": transcript,
            "person1_score": p1_eval.get("overall_score", 5.0),
            "person2_score": p2_eval.get("overall_score", 5.0),
            "person1_chemistry": p1_eval.get("chemistry_note", ""),
            "person2_chemistry": p2_eval.get("chemistry_note", ""),
            "person1_eval": p1_eval,
            "person2_eval": p2_eval,
            "status": "completed",
        }

    except Exception as e:
        print(f"Gemini dating sim failed: {e}")
        return _date_scripted(p1, p2)


async def _evaluate_date(model, name: str, other_name: str, transcript: str, system: str) -> dict:
    """Have an agent evaluate the date."""
    try:
        prompt = EVAL_PROMPT.format(
            name=name,
            other_name=other_name,
            transcript=transcript,
        )
        response = model.generate_content(f"{system}\n\n{prompt}")
        text = response.text.strip()
        json_match = re.search(r'\{[\s\S]*\}', text)
        if json_match:
            return json.loads(json_match.group())
        return json.loads(text)
    except Exception as e:
        print(f"Evaluation failed for {name}: {e}")
        return {
            "chemistry_score": 5.0,
            "interest_overlap": 5.0,
            "values_alignment": 5.0,
            "overall_score": 5.0,
            "chemistry_note": "Date went fine",
            "would_date_again": True,
            "reasoning": "Could not evaluate properly",
        }


def _date_scripted(p1: dict, p2: dict) -> dict:
    """Scripted date fallback when no AI API is available."""
    p1_name = p1.get("name", "Person 1")
    p2_name = p2.get("name", "Person 2")
    p1_hobbies = p1.get("hobbies", ["things"])
    p2_hobbies = p2.get("hobbies", ["things"])
    p1_interests = p1.get("interests", ["life"])
    p2_interests = p2.get("interests", ["life"])

    # Calculate overlap for scoring
    hobby_overlap = len(set(h.lower() for h in p1_hobbies) & set(h.lower() for h in p2_hobbies))
    interest_overlap = len(set(i.lower() for i in p1_interests) & set(i.lower() for i in p2_interests))

    openers = [
        f"Hey! I'm {p1_name}. Nice to meet you! I heard we might have some things in common.",
        f"Hi there! I'm {p1_name}. What a cool event, right? So what brings you here tonight?",
        f"Hello! {p1_name} here. I'm excited for this — tell me something interesting about yourself!",
    ]
    responses = [
        f"Hi {p1_name}! I'm {p2_name}. Great to meet you too! I'm really into {p2_hobbies[0].lower() if p2_hobbies else 'trying new things'}. What about you?",
        f"Hey {p1_name}! I'm {p2_name}. I love that energy! I spend a lot of my time {p2_hobbies[0].lower() if p2_hobbies else 'exploring'} — it's my thing.",
        f"Nice to meet you, {p1_name}! I'm {p2_name}. I'm passionate about {p2_interests[0].lower() if p2_interests else 'making connections'}.",
    ]
    followups1 = [
        f"Oh that's awesome! I'm actually really into {p1_hobbies[0].lower() if p1_hobbies else 'similar stuff'}. We might have more in common than we think!",
        f"No way! I love that too! For me, it's all about {p1_interests[0].lower() if p1_interests else 'finding what excites you'}. What else do you enjoy?",
    ]
    followups2 = [
        f"That's so cool! I also enjoy {p2_hobbies[1].lower() if len(p2_hobbies) > 1 else 'lots of different things'}. Do you think we'd make a good team?",
        f"I think we really click! I value {p2.get('qualities', ['authenticity'])[0].lower()} a lot. What matters most to you in a relationship?",
    ]
    closers1 = [
        f"This has been really fun, {p2_name}! I feel like we've got some great chemistry. I'd love to continue this conversation sometime.",
        f"Wow, time flies! {p2_name}, I've really enjoyed getting to know you. Let's definitely keep in touch!",
    ]
    closers2 = [
        f"I agree, {p1_name}! This was one of the best speed dates tonight. I'd love to chat more!",
        f"Definitely! You're really interesting, {p1_name}. I think we have something here. Let's make it happen!",
    ]

    transcript = [
        {"speaker": p1_name, "message": random.choice(openers)},
        {"speaker": p2_name, "message": random.choice(responses)},
        {"speaker": p1_name, "message": random.choice(followups1)},
        {"speaker": p2_name, "message": random.choice(followups2)},
        {"speaker": p1_name, "message": random.choice(closers1)},
        {"speaker": p2_name, "message": random.choice(closers2)},
    ]

    # Score based on overlaps
    base_score = 5.0
    score_boost = (hobby_overlap * 0.8) + (interest_overlap * 0.6) + random.uniform(-0.5, 1.5)
    p1_score = min(10.0, max(1.0, base_score + score_boost + random.uniform(-1, 1)))
    p2_score = min(10.0, max(1.0, base_score + score_boost + random.uniform(-1, 1)))

    return {
        "transcript": transcript,
        "person1_score": round(p1_score, 1),
        "person2_score": round(p2_score, 1),
        "person1_chemistry": f"Good conversation with {p2_name}. {'Lots of shared interests!' if hobby_overlap > 0 else 'Different but interesting perspectives.'}",
        "person2_chemistry": f"Enjoyed chatting with {p1_name}. {'We have so much in common!' if hobby_overlap > 0 else 'Refreshing to meet someone different.'}",
        "person1_eval": {
            "chemistry_score": round(p1_score, 1),
            "interest_overlap": round(min(10, hobby_overlap * 2.5 + interest_overlap * 2), 1),
            "values_alignment": round(random.uniform(4, 8), 1),
            "overall_score": round(p1_score, 1),
            "reasoning": f"{'Strong' if p1_score > 7 else 'Moderate' if p1_score > 5 else 'Some'} connection based on shared interests and conversation flow.",
        },
        "person2_eval": {
            "chemistry_score": round(p2_score, 1),
            "interest_overlap": round(min(10, hobby_overlap * 2.5 + interest_overlap * 2), 1),
            "values_alignment": round(random.uniform(4, 8), 1),
            "overall_score": round(p2_score, 1),
            "reasoning": f"{'Strong' if p2_score > 7 else 'Moderate' if p2_score > 5 else 'Some'} connection based on shared interests and conversation flow.",
        },
        "status": "completed",
    }
