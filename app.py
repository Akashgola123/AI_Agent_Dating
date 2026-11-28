"""
Agentic Dating Site — Main Application
AI agents date on behalf of real people, using their LinkedIn + Instagram profiles.
"""
import asyncio
import datetime
import json
import os
from pathlib import Path
from typing import Optional, List

from fastapi import FastAPI, Request, Depends, HTTPException, BackgroundTasks, Query
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import init_db, get_db, AsyncSessionLocal
from models import Person, Profile, Date, Ranking
from scraper.linkedin import scrape_linkedin
from scraper.instagram import scrape_instagram
from agents.profile_agent import analyze_profile
from agents.dating_agent import simulate_date
from agents.ranking_agent import compute_rankings
from config import GEMINI_API_KEY, APIFY_API_TOKEN

app = FastAPI(title="Agentic Dating Site", version="1.0.0")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files and templates
BASE_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# Global state for progress tracking
progress_state = {
    "status": "idle",
    "current_step": "",
    "progress": 0,
    "total": 0,
    "log": [],
}


# ─── Pydantic Schemas ───────────────────────────────────────────

class PersonCreate(BaseModel):
    name: str
    linkedin_url: str
    instagram_url: str
    photo_url: str = ""

class PersonBulk(BaseModel):
    persons: List[PersonCreate]

class RunDatingRequest(BaseModel):
    person_ids: Optional[List[int]] = None  # None = all persons


# ─── Startup ─────────────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    await init_db()


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    fav_path = BASE_DIR / "static" / "images" / "favicon.svg"
    if fav_path.exists():
        return FileResponse(fav_path, media_type="image/svg+xml")
    raise HTTPException(status_code=404, detail="Favicon not found")

# ─── Page Routes ─────────────────────────────────────────────────

def render_template(name: str, request: Request, **context):
    """Render Jinja2 template across both Starlette <0.29 and >=0.29."""
    try:
        return templates.TemplateResponse(request=request, name=name, context=context)
    except TypeError:
        return templates.TemplateResponse(name, {"request": request, **context})

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return render_template("index.html", request)

@app.get("/profiles", response_class=HTMLResponse)
async def profiles_page(request: Request):
    return render_template("profiles.html", request)

@app.get("/profile/{person_id}", response_class=HTMLResponse)
async def profile_page(request: Request, person_id: int):
    return render_template("profile_detail.html", request, person_id=person_id)

@app.get("/dating", response_class=HTMLResponse)
async def dating_page(request: Request):
    return render_template("dating.html", request)

@app.get("/rankings", response_class=HTMLResponse)
async def rankings_page(request: Request):
    return render_template("rankings.html", request)

@app.get("/demo", response_class=HTMLResponse)
async def demo_page(request: Request):
    return render_template("demo.html", request)


# ─── API: Persons ────────────────────────────────────────────────

@app.post("/api/persons")
async def create_person(person: PersonCreate, db: AsyncSession = Depends(get_db)):
    """Add a new person with their LinkedIn and Instagram URLs."""
    new_person = Person(
        name=person.name,
        linkedin_url=person.linkedin_url,
        instagram_url=person.instagram_url,
        photo_url=person.photo_url,
    )
    db.add(new_person)
    await db.commit()
    await db.refresh(new_person)
    return {"id": new_person.id, "name": new_person.name, "message": "Person added successfully"}


@app.post("/api/persons/bulk")
async def create_persons_bulk(data: PersonBulk, db: AsyncSession = Depends(get_db)):
    """Add multiple persons at once."""
    created = []
    for p in data.persons:
        new_person = Person(
            name=p.name,
            linkedin_url=p.linkedin_url,
            instagram_url=p.instagram_url,
            photo_url=p.photo_url,
        )
        db.add(new_person)
        await db.flush()
        created.append({"id": new_person.id, "name": new_person.name})
    await db.commit()
    return {"created": created, "count": len(created)}


@app.get("/api/persons")
async def list_persons(db: AsyncSession = Depends(get_db)):
    """List all persons."""
    result = await db.execute(
        select(Person).options(selectinload(Person.profile)).order_by(Person.id)
    )
    persons = result.scalars().all()
    return [{
        "id": p.id,
        "name": p.name,
        "linkedin_url": p.linkedin_url,
        "instagram_url": p.instagram_url,
        "photo_url": p.photo_url,
        "analyzed": p.profile.analyzed if p.profile else False,
        "created_at": str(p.created_at),
    } for p in persons]


@app.get("/api/persons/{person_id}")
async def get_person(person_id: int, db: AsyncSession = Depends(get_db)):
    """Get a person's full profile."""
    result = await db.execute(
        select(Person).options(selectinload(Person.profile)).where(Person.id == person_id)
    )
    person = result.scalar_one_or_none()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")

    profile_data = None
    if person.profile:
        profile_data = {
            "bio": person.profile.bio,
            "headline": person.profile.headline,
            "location": person.profile.location,
            "needs": person.profile.needs or [],
            "hobbies": person.profile.hobbies or [],
            "interests": person.profile.interests or [],
            "qualities": person.profile.qualities or [],
            "personality_summary": person.profile.personality_summary,
            "conversation_style": person.profile.conversation_style,
            "ideal_partner": person.profile.ideal_partner,
            "analyzed": person.profile.analyzed,
            "analyzed_at": str(person.profile.analyzed_at) if person.profile.analyzed_at else None,
        }

    return {
        "id": person.id,
        "name": person.name,
        "linkedin_url": person.linkedin_url,
        "instagram_url": person.instagram_url,
        "photo_url": person.photo_url,
        "profile": profile_data,
    }


@app.delete("/api/persons/{person_id}")
async def delete_person(person_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a person and all associated data."""
    result = await db.execute(select(Person).where(Person.id == person_id))
    person = result.scalar_one_or_none()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")
    await db.delete(person)
    await db.commit()
    return {"message": f"Person {person_id} deleted"}


# ─── API: Analysis ───────────────────────────────────────────────

@app.post("/api/analyze/{person_id}")
async def analyze_person(person_id: int, db: AsyncSession = Depends(get_db)):
    """Scrape a person's profiles and generate their dating profile analysis."""
    result = await db.execute(
        select(Person).options(selectinload(Person.profile)).where(Person.id == person_id)
    )
    person = result.scalar_one_or_none()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")

    # Scrape LinkedIn
    linkedin_data = await scrape_linkedin(person.linkedin_url)
    # Scrape Instagram
    instagram_data = await scrape_instagram(person.instagram_url)

    # Run AI analysis
    analysis = await analyze_profile(linkedin_data, instagram_data)

    # Update or create profile
    if person.profile:
        profile = person.profile
    else:
        profile = Profile(person_id=person.id)
        db.add(profile)

    profile.bio = analysis.get("bio", "")
    profile.headline = analysis.get("headline", "")
    profile.location = analysis.get("location", "")
    profile.needs = analysis.get("needs", [])
    profile.hobbies = analysis.get("hobbies", [])
    profile.interests = analysis.get("interests", [])
    profile.qualities = analysis.get("qualities", [])
    profile.personality_summary = analysis.get("personality_summary", "")
    profile.conversation_style = analysis.get("conversation_style", "")
    profile.ideal_partner = analysis.get("ideal_partner", "")
    profile.raw_linkedin = json.dumps(linkedin_data, default=str)
    profile.raw_instagram = json.dumps(instagram_data, default=str)
    profile.analyzed = True
    profile.analyzed_at = datetime.datetime.utcnow()

    # Update person's name and photo if scraped
    if analysis.get("name") and analysis["name"] != "Unknown":
        person.name = analysis["name"]
    if not person.photo_url and instagram_data.get("profile_pic_url"):
        person.photo_url = instagram_data["profile_pic_url"]

    await db.commit()
    await db.refresh(person)

    return {
        "person_id": person.id,
        "name": person.name,
        "analysis": analysis,
        "linkedin_success": linkedin_data.get("success", False),
        "instagram_success": instagram_data.get("success", False),
    }


@app.post("/api/analyze/all")
async def analyze_all(background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    """Analyze all persons' profiles."""
    result = await db.execute(select(Person).order_by(Person.id))
    persons = result.scalars().all()

    if not persons:
        raise HTTPException(status_code=400, detail="No persons to analyze")

    background_tasks.add_task(_analyze_all_task, [p.id for p in persons])
    return {"message": f"Started analysis for {len(persons)} persons", "count": len(persons)}


async def _analyze_all_task(person_ids: List[int]):
    """Background task to analyze all persons."""
    global progress_state
    progress_state = {
        "status": "analyzing",
        "current_step": "Analyzing profiles...",
        "progress": 0,
        "total": len(person_ids),
        "log": [],
    }

    for i, pid in enumerate(person_ids):
        async with AsyncSessionLocal() as db:
            try:
                result = await db.execute(
                    select(Person).options(selectinload(Person.profile)).where(Person.id == pid)
                )
                person = result.scalar_one_or_none()
                if not person:
                    continue

                progress_state["current_step"] = f"Analyzing {person.name}..."
                progress_state["log"].append(f"📊 Analyzing {person.name}...")

                linkedin_data = await scrape_linkedin(person.linkedin_url)
                instagram_data = await scrape_instagram(person.instagram_url)
                analysis = await analyze_profile(linkedin_data, instagram_data)

                if person.profile:
                    profile = person.profile
                else:
                    profile = Profile(person_id=person.id)
                    db.add(profile)

                profile.bio = analysis.get("bio", "")
                profile.headline = analysis.get("headline", "")
                profile.location = analysis.get("location", "")
                profile.needs = analysis.get("needs", [])
                profile.hobbies = analysis.get("hobbies", [])
                profile.interests = analysis.get("interests", [])
                profile.qualities = analysis.get("qualities", [])
                profile.personality_summary = analysis.get("personality_summary", "")
                profile.conversation_style = analysis.get("conversation_style", "")
                profile.ideal_partner = analysis.get("ideal_partner", "")
                profile.raw_linkedin = json.dumps(linkedin_data, default=str)
                profile.raw_instagram = json.dumps(instagram_data, default=str)
                profile.analyzed = True
                profile.analyzed_at = datetime.datetime.utcnow()

                if analysis.get("name") and analysis["name"] != "Unknown":
                    person.name = analysis["name"]

                await db.commit()
                progress_state["log"].append(f"✅ {person.name} analyzed")

            except Exception as e:
                progress_state["log"].append(f"❌ Error analyzing person {pid}: {str(e)}")

            progress_state["progress"] = i + 1

    progress_state["status"] = "analysis_complete"
    progress_state["current_step"] = "All profiles analyzed!"


# ─── API: Dating ─────────────────────────────────────────────────

@app.post("/api/dating/start")
async def start_dating(
    request_data: RunDatingRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Start the dating simulation between all analyzed persons."""
    if request_data.person_ids:
        result = await db.execute(
            select(Person).options(selectinload(Person.profile))
            .where(Person.id.in_(request_data.person_ids))
        )
    else:
        result = await db.execute(
            select(Person).options(selectinload(Person.profile))
        )

    persons = result.scalars().all()
    analyzed = [p for p in persons if p.profile and p.profile.analyzed]

    if len(analyzed) < 2:
        raise HTTPException(status_code=400, detail="Need at least 2 analyzed persons to start dating")

    background_tasks.add_task(_dating_task, [p.id for p in analyzed])
    total_dates = len(analyzed) * (len(analyzed) - 1) // 2
    return {
        "message": f"Dating started for {len(analyzed)} persons ({total_dates} dates)",
        "persons": len(analyzed),
        "total_dates": total_dates,
    }


async def _dating_task(person_ids: List[int]):
    """Background task to run all dates."""
    global progress_state

    # Generate all pairs
    pairs = []
    for i, p1_id in enumerate(person_ids):
        for p2_id in person_ids[i + 1:]:
            pairs.append((p1_id, p2_id))

    progress_state = {
        "status": "dating",
        "current_step": "Setting up dates...",
        "progress": 0,
        "total": len(pairs),
        "log": [],
    }

    for i, (p1_id, p2_id) in enumerate(pairs):
        async with AsyncSessionLocal() as db:
            try:
                # Check if date already exists
                existing = await db.execute(
                    select(Date).where(
                        ((Date.person1_id == p1_id) & (Date.person2_id == p2_id)) |
                        ((Date.person1_id == p2_id) & (Date.person2_id == p1_id))
                    )
                )
                if existing.scalar_one_or_none():
                    progress_state["progress"] = i + 1
                    continue

                # Load profiles
                r1 = await db.execute(
                    select(Person).options(selectinload(Person.profile)).where(Person.id == p1_id)
                )
                r2 = await db.execute(
                    select(Person).options(selectinload(Person.profile)).where(Person.id == p2_id)
                )
                person1 = r1.scalar_one()
                person2 = r2.scalar_one()

                p1_profile = _profile_to_dict(person1)
                p2_profile = _profile_to_dict(person2)

                progress_state["current_step"] = f"💕 {person1.name} dating {person2.name}..."
                progress_state["log"].append(f"💕 {person1.name} ↔ {person2.name} — date starting...")

                # Simulate the date
                date_result = await simulate_date(p1_profile, p2_profile)

                # Save the date
                new_date = Date(
                    person1_id=p1_id,
                    person2_id=p2_id,
                    transcript=date_result["transcript"],
                    person1_score=date_result["person1_score"],
                    person2_score=date_result["person2_score"],
                    person1_chemistry=date_result.get("person1_chemistry", ""),
                    person2_chemistry=date_result.get("person2_chemistry", ""),
                    status="completed",
                    completed_at=datetime.datetime.utcnow(),
                )
                db.add(new_date)
                await db.commit()

                p1_emoji = "🔥" if date_result["person1_score"] > 7 else "😊" if date_result["person1_score"] > 5 else "😐"
                p2_emoji = "🔥" if date_result["person2_score"] > 7 else "😊" if date_result["person2_score"] > 5 else "😐"
                progress_state["log"].append(
                    f"  {p1_emoji} {person1.name}: {date_result['person1_score']}/10  |  "
                    f"{p2_emoji} {person2.name}: {date_result['person2_score']}/10"
                )

            except Exception as e:
                progress_state["log"].append(f"❌ Error: {person1.name if 'person1' in dir() else p1_id} ↔ {person2.name if 'person2' in dir() else p2_id}: {str(e)}")

            progress_state["progress"] = i + 1

    # Now compute rankings
    progress_state["status"] = "ranking"
    progress_state["current_step"] = "Computing rankings..."
    progress_state["log"].append("\n🏆 Computing final rankings...")

    await _compute_all_rankings(person_ids)

    progress_state["status"] = "complete"
    progress_state["current_step"] = "All done! 🎉"
    progress_state["log"].append("✅ All dates completed and rankings computed!")


async def _compute_all_rankings(person_ids: List[int]):
    """Compute rankings for all persons."""
    global progress_state

    async with AsyncSessionLocal() as db:
        # Load all profiles
        all_profiles = {}
        for pid in person_ids:
            r = await db.execute(
                select(Person).options(selectinload(Person.profile)).where(Person.id == pid)
            )
            person = r.scalar_one()
            all_profiles[pid] = _profile_to_dict(person)

        # For each person, gather their dates and compute rankings
        for pid in person_ids:
            # Get all dates involving this person
            dates_result = await db.execute(
                select(Date).where(
                    (Date.person1_id == pid) | (Date.person2_id == pid)
                ).where(Date.status == "completed")
            )
            dates = dates_result.scalars().all()

            date_data = []
            for d in dates:
                if d.person1_id == pid:
                    date_data.append({
                        "other_person_id": d.person2_id,
                        "score": d.person1_score,
                        "chemistry": d.person1_chemistry,
                        "values_alignment": 50,
                    })
                else:
                    date_data.append({
                        "other_person_id": d.person1_id,
                        "score": d.person2_score,
                        "chemistry": d.person2_chemistry,
                        "values_alignment": 50,
                    })

            if not date_data:
                continue

            # Compute rankings
            person_profile = all_profiles[pid]
            rankings = await compute_rankings(person_profile, date_data, all_profiles)

            # Delete old rankings
            await db.execute(
                Ranking.__table__.delete().where(Ranking.person_id == pid)
            )

            # Save new rankings
            for r in rankings:
                # Find the person ID for this match
                match_pid = r.get("match_person_id")
                if not match_pid:
                    for opid, oprof in all_profiles.items():
                        if oprof.get("name") == r.get("match_name") and opid != pid:
                            match_pid = opid
                            break
                if not match_pid:
                    continue

                new_ranking = Ranking(
                    person_id=pid,
                    ranked_person_id=match_pid,
                    compatibility_score=r.get("compatibility_score", 0),
                    rank=r.get("rank", 0),
                    reasoning=r.get("reasoning", ""),
                    chemistry_score=r.get("chemistry_score", 0),
                    interest_overlap=r.get("interest_overlap", 0),
                    values_alignment=r.get("values_alignment", 0),
                )
                db.add(new_ranking)

            progress_state["log"].append(f"  🏆 Rankings computed for {person_profile.get('name', pid)}")

        await db.commit()


def _profile_to_dict(person: Person) -> dict:
    """Convert a Person with Profile to a dict for agents."""
    p = person.profile
    return {
        "name": person.name,
        "headline": p.headline if p else "",
        "bio": p.bio if p else "",
        "hobbies": p.hobbies if p else [],
        "interests": p.interests if p else [],
        "qualities": p.qualities if p else [],
        "needs": p.needs if p else [],
        "personality_summary": p.personality_summary if p else "",
        "conversation_style": p.conversation_style if p else "",
        "ideal_partner": p.ideal_partner if p else "",
    }


# ─── API: Dates ──────────────────────────────────────────────────

@app.get("/api/dates")
async def list_dates(db: AsyncSession = Depends(get_db)):
    """List all completed dates."""
    result = await db.execute(
        select(Date)
        .options(selectinload(Date.person1), selectinload(Date.person2))
        .where(Date.status == "completed")
        .order_by(Date.id.desc())
    )
    dates = result.scalars().all()
    return [{
        "id": d.id,
        "person1": {"id": d.person1.id, "name": d.person1.name, "photo_url": d.person1.photo_url},
        "person2": {"id": d.person2.id, "name": d.person2.name, "photo_url": d.person2.photo_url},
        "transcript": d.transcript,
        "person1_score": d.person1_score,
        "person2_score": d.person2_score,
        "person1_chemistry": d.person1_chemistry,
        "person2_chemistry": d.person2_chemistry,
        "created_at": str(d.created_at),
    } for d in dates]


@app.get("/api/dates/{date_id}")
async def get_date(date_id: int, db: AsyncSession = Depends(get_db)):
    """Get a single date with full transcript."""
    result = await db.execute(
        select(Date)
        .options(selectinload(Date.person1), selectinload(Date.person2))
        .where(Date.id == date_id)
    )
    d = result.scalar_one_or_none()
    if not d:
        raise HTTPException(status_code=404, detail="Date not found")

    return {
        "id": d.id,
        "person1": {"id": d.person1.id, "name": d.person1.name, "photo_url": d.person1.photo_url},
        "person2": {"id": d.person2.id, "name": d.person2.name, "photo_url": d.person2.photo_url},
        "transcript": d.transcript,
        "person1_score": d.person1_score,
        "person2_score": d.person2_score,
        "person1_chemistry": d.person1_chemistry,
        "person2_chemistry": d.person2_chemistry,
        "status": d.status,
        "created_at": str(d.created_at),
    }


# ─── API: Rankings ───────────────────────────────────────────────

@app.get("/api/rankings")
async def get_all_rankings(db: AsyncSession = Depends(get_db)):
    """Get rankings for all persons."""
    result = await db.execute(
        select(Person).options(selectinload(Person.profile)).order_by(Person.id)
    )
    persons = result.scalars().all()

    all_rankings = {}
    for person in persons:
        rank_result = await db.execute(
            select(Ranking)
            .where(Ranking.person_id == person.id)
            .order_by(Ranking.rank)
        )
        rankings = rank_result.scalars().all()

        if rankings:
            # Get match names
            match_ids = [r.ranked_person_id for r in rankings]
            matches_result = await db.execute(
                select(Person).where(Person.id.in_(match_ids))
            )
            matches = {m.id: m for m in matches_result.scalars().all()}

            all_rankings[person.id] = {
                "person": {
                    "id": person.id,
                    "name": person.name,
                    "photo_url": person.photo_url,
                    "headline": person.profile.headline if person.profile else "",
                },
                "matches": [{
                    "rank": r.rank,
                    "person": {
                        "id": r.ranked_person_id,
                        "name": matches[r.ranked_person_id].name if r.ranked_person_id in matches else "Unknown",
                        "photo_url": matches[r.ranked_person_id].photo_url if r.ranked_person_id in matches else "",
                    },
                    "compatibility_score": r.compatibility_score,
                    "reasoning": r.reasoning,
                    "chemistry_score": r.chemistry_score,
                    "interest_overlap": r.interest_overlap,
                    "values_alignment": r.values_alignment,
                } for r in rankings],
            }

    return all_rankings


@app.get("/api/rankings/{person_id}")
async def get_person_rankings(person_id: int, db: AsyncSession = Depends(get_db)):
    """Get rankings for a specific person."""
    result = await db.execute(select(Person).where(Person.id == person_id))
    person = result.scalar_one_or_none()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")

    rank_result = await db.execute(
        select(Ranking).where(Ranking.person_id == person_id).order_by(Ranking.rank)
    )
    rankings = rank_result.scalars().all()

    match_ids = [r.ranked_person_id for r in rankings]
    if match_ids:
        matches_result = await db.execute(
            select(Person).where(Person.id.in_(match_ids))
        )
        matches = {m.id: m for m in matches_result.scalars().all()}
    else:
        matches = {}

    return {
        "person": {"id": person.id, "name": person.name, "photo_url": person.photo_url},
        "matches": [{
            "rank": r.rank,
            "person": {
                "id": r.ranked_person_id,
                "name": matches.get(r.ranked_person_id, Person(name="Unknown")).name,
                "photo_url": matches.get(r.ranked_person_id, Person(photo_url="")).photo_url,
            },
            "compatibility_score": r.compatibility_score,
            "reasoning": r.reasoning,
            "chemistry_score": r.chemistry_score,
            "interest_overlap": r.interest_overlap,
            "values_alignment": r.values_alignment,
        } for r in rankings],
    }


# ─── API: Progress ───────────────────────────────────────────────

@app.get("/api/progress")
async def get_progress():
    """Get current progress of background tasks."""
    return progress_state


# ─── API: Run Full Pipeline ─────────────────────────────────────

@app.post("/api/run-all")
async def run_full_pipeline(background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    """Run the full pipeline: analyze all profiles, run all dates, compute rankings."""
    result = await db.execute(select(Person).order_by(Person.id))
    persons = result.scalars().all()

    if len(persons) < 2:
        raise HTTPException(status_code=400, detail="Need at least 2 persons")

    background_tasks.add_task(_full_pipeline_task, [p.id for p in persons])
    return {"message": f"Full pipeline started for {len(persons)} persons"}


async def _full_pipeline_task(person_ids: List[int]):
    """Run the complete pipeline."""
    global progress_state

    # Phase 1: Analyze all profiles
    progress_state = {
        "status": "analyzing",
        "current_step": "Phase 1: Analyzing profiles...",
        "progress": 0,
        "total": len(person_ids),
        "log": ["🚀 Starting full pipeline...", ""],
        "phase": "analyze",
    }

    for i, pid in enumerate(person_ids):
        async with AsyncSessionLocal() as db:
            try:
                result = await db.execute(
                    select(Person).options(selectinload(Person.profile)).where(Person.id == pid)
                )
                person = result.scalar_one_or_none()
                if not person:
                    continue

                # Skip if already analyzed
                if person.profile and person.profile.analyzed:
                    progress_state["log"].append(f"⏭️  {person.name} — already analyzed")
                    progress_state["progress"] = i + 1
                    continue

                progress_state["current_step"] = f"Analyzing {person.name}..."
                progress_state["log"].append(f"📊 Analyzing {person.name}...")

                linkedin_data = await scrape_linkedin(person.linkedin_url)
                instagram_data = await scrape_instagram(person.instagram_url)
                analysis = await analyze_profile(linkedin_data, instagram_data)

                if person.profile:
                    profile = person.profile
                else:
                    profile = Profile(person_id=person.id)
                    db.add(profile)

                profile.bio = analysis.get("bio", "")
                profile.headline = analysis.get("headline", "")
                profile.location = analysis.get("location", "")
                profile.needs = analysis.get("needs", [])
                profile.hobbies = analysis.get("hobbies", [])
                profile.interests = analysis.get("interests", [])
                profile.qualities = analysis.get("qualities", [])
                profile.personality_summary = analysis.get("personality_summary", "")
                profile.conversation_style = analysis.get("conversation_style", "")
                profile.ideal_partner = analysis.get("ideal_partner", "")
                profile.raw_linkedin = json.dumps(linkedin_data, default=str)
                profile.raw_instagram = json.dumps(instagram_data, default=str)
                profile.analyzed = True
                profile.analyzed_at = datetime.datetime.utcnow()

                if analysis.get("name") and analysis["name"] != "Unknown":
                    person.name = analysis["name"]

                await db.commit()
                progress_state["log"].append(f"✅ {person.name} analyzed")

            except Exception as e:
                progress_state["log"].append(f"❌ Error analyzing {pid}: {str(e)}")

            progress_state["progress"] = i + 1

    # Phase 2: Dating simulation
    progress_state["log"].append("")
    progress_state["log"].append("💕 Phase 2: Speed Dating Simulation...")
    progress_state["log"].append("")
    await _dating_task(person_ids)


# ─── API: Seed Demo Data ────────────────────────────────────────

@app.post("/api/seed-demo")
async def seed_demo_data(db: AsyncSession = Depends(get_db)):
    """Seed the database with demo data (25 real people with pre-analyzed profiles)."""
    demo_file = BASE_DIR / "demo_data.json"
    if not demo_file.exists():
        raise HTTPException(status_code=404, detail="Demo data file not found")

    with open(demo_file) as f:
        demo_data = json.load(f)

    created = 0
    for person_data in demo_data:
        # Check if already exists
        existing = await db.execute(
            select(Person).where(Person.linkedin_url == person_data["linkedin_url"])
        )
        if existing.scalar_one_or_none():
            continue

        person = Person(
            name=person_data["name"],
            linkedin_url=person_data["linkedin_url"],
            instagram_url=person_data["instagram_url"],
            photo_url=person_data.get("photo_url", ""),
        )
        db.add(person)
        await db.flush()

        profile = Profile(
            person_id=person.id,
            bio=person_data.get("bio", ""),
            headline=person_data.get("headline", ""),
            location=person_data.get("location", ""),
            needs=person_data.get("needs", []),
            hobbies=person_data.get("hobbies", []),
            interests=person_data.get("interests", []),
            qualities=person_data.get("qualities", []),
            personality_summary=person_data.get("personality_summary", ""),
            conversation_style=person_data.get("conversation_style", ""),
            ideal_partner=person_data.get("ideal_partner", ""),
            raw_linkedin=json.dumps({"url": person_data["linkedin_url"], "name": person_data["name"]}),
            raw_instagram=json.dumps({"url": person_data["instagram_url"], "username": person_data.get("instagram_username", "")}),
            analyzed=True,
            analyzed_at=datetime.datetime.utcnow(),
        )
        db.add(profile)
        created += 1

    await db.commit()
    return {"message": f"Seeded {created} demo profiles", "total": len(demo_data)}


@app.post("/api/reset")
async def reset_data(db: AsyncSession = Depends(get_db)):
    """Reset all data — delete everything."""
    await db.execute(Ranking.__table__.delete())
    await db.execute(Date.__table__.delete())
    await db.execute(Profile.__table__.delete())
    await db.execute(Person.__table__.delete())
    await db.commit()
    return {"message": "All data reset"}


# ─── API: Stats ──────────────────────────────────────────────────

@app.get("/api/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    """Get overall statistics."""
    persons = await db.execute(select(func.count(Person.id)))
    profiles = await db.execute(
        select(func.count(Profile.id)).where(Profile.analyzed == True)
    )
    dates = await db.execute(
        select(func.count(Date.id)).where(Date.status == "completed")
    )
    rankings = await db.execute(select(func.count(Ranking.id)))

    return {
        "persons": persons.scalar() or 0,
        "analyzed_profiles": profiles.scalar() or 0,
        "completed_dates": dates.scalar() or 0,
        "rankings": rankings.scalar() or 0,
        "has_gemini": bool(GEMINI_API_KEY),
        "has_apify": bool(APIFY_API_TOKEN),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
