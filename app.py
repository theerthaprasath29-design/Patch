from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Literal, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from ai import (
    GeminiNotConfiguredError,
    GeminiRequestError,
    chat_with_agent,
    evaluate_idea_with_ai,
    fetch_software_solvable_problems,
    generate_idea_from_feedback,
    grade_pitch_session,
    roleplay_customer_pitch,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "patch_data.json"
NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}

app = FastAPI(title="Patch — Real Community Problems & Local Business Ideas")


@app.middleware("http")
async def authenticate_api_requests(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)

    supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    supabase_key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY", "")
    if not supabase_url or not supabase_key:
        return JSONResponse(
            {"detail": "Supabase authentication is not configured on the server."},
            status_code=503,
        )

    scheme, _, access_token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not access_token:
        return JSONResponse({"detail": "Sign in is required."}, status_code=401)

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(
                f"{supabase_url}/auth/v1/user",
                headers={
                    "apikey": supabase_key,
                    "Authorization": f"Bearer {access_token}",
                },
            )
    except httpx.RequestError:
        return JSONResponse(
            {"detail": "Could not verify the Supabase session. Please try again."},
            status_code=503,
        )

    if response.status_code != 200:
        return JSONResponse({"detail": "Your session is invalid or expired. Please sign in again."}, status_code=401)

    try:
        user = response.json()
    except ValueError:
        return JSONResponse({"detail": "Supabase returned an invalid session response."}, status_code=502)
    if not isinstance(user, dict) or not user.get("id"):
        return JSONResponse({"detail": "Supabase returned an invalid session response."}, status_code=502)

    request.state.auth_user = user
    return await call_next(request)


STANDARD_CATEGORIES = [
    "Local & Personal Services",
    "Digital Marketing & Media",
    "Retail & E-Commerce",
    "Education & Coaching",
    "Sports & Entertainment",
    "Finance & Accounting",
    "Tech, AI & Sustainability",
]

LEGACY_CATEGORY_MAP = {
    "local & personal services": "Local & Personal Services",
    "digital marketing & media": "Digital Marketing & Media",
    "retail & e-commerce": "Retail & E-Commerce",
    "education & coaching": "Education & Coaching",
    "sports & entertainment": "Sports & Entertainment",
    "finance & accounting": "Finance & Accounting",
    "tech, ai & sustainability": "Tech, AI & Sustainability",
    "yard & home": "Local & Personal Services",
    "pet care": "Local & Personal Services",
    "retail & local services": "Local & Personal Services",
    "food & hospitality": "Local & Personal Services",
    "transit & mobility": "Local & Personal Services",
    "community & civic": "Local & Personal Services",
    "local side hustles": "Local & Personal Services",
    "neighborhood fixes": "Local & Personal Services",
    "rides & getting around": "Local & Personal Services",
    "helping local shops": "Digital Marketing & Media",
    "local business saas": "Digital Marketing & Media",
    "buying & selling": "Retail & E-Commerce",
    "marketplace": "Retail & E-Commerce",
    "school & tutoring": "Education & Coaching",
    "education & youth": "Education & Coaching",
    "sports & gear": "Sports & Entertainment",
    "outdoors & recreation": "Sports & Entertainment",
    "local events & hangouts": "Sports & Entertainment",
    "community directory": "Sports & Entertainment",
    "tech help": "Tech, AI & Sustainability",
    "tech & software": "Tech, AI & Sustainability",
    "civic tech": "Tech, AI & Sustainability",
}


def normalize_category(raw: Optional[str]) -> str:
    clean = (raw or "").strip()
    if clean in STANDARD_CATEGORIES:
        return clean
    return LEGACY_CATEGORY_MAP.get(clean.lower(), "Local & Personal Services")


DEFAULT_DATA = {
    "locations": [
        "Austin, TX",
        "Chicago, IL",
        "Denver, CO",
        "Seattle, WA",
    ],
    "problems": [
        {
            "id": "prob-1",
            "location": "Austin, TX",
            "title": "Seniors and busy families struggle to find patient, affordable help setting up smart TVs, Wi-Fi, and new phones",
            "description": "Big-box tech support visits cost over $120 and take weeks to book just to fix a router or set up a tablet.",
            "category": "Tech, AI & Sustainability",
            "votes": 24,
            "source": "r/Austin Community Discussion",
            "source_url": "https://www.reddit.com/r/Austin/search/?q=senior+tech+help+wifi+setup",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Offer a $30/hr weekend 'PorchTech' home setup and Wi-Fi troubleshooting service for neighbors.",
            "tech_stack": "Printed neighborhood flyers + basic toolkit",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": "prob-2",
            "location": "Austin, TX",
            "title": "Homeowners want reliable curbside trash-bin washing and quick weekend yard tidy-ups without monthly contracts",
            "description": "Austin heat makes outdoor trash cans smell fast, and most lawn companies refuse small one-off weekend jobs.",
            "category": "Local & Personal Services",
            "votes": 19,
            "source": "r/Austin Neighborhood Thread",
            "source_url": "https://www.reddit.com/r/Austin/search/?q=trash+can+cleaning+yard+help",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Run a $20/house Saturday morning trash-bin wash and branch cleanup route on your street.",
            "tech_stack": "Hose, eco-soap + door hangers",
            "software_fit_score": 10,
            "replies": [],
        },
        {
            "id": "prob-3",
            "location": "Chicago, IL",
            "title": "Parents with busy work schedules need trustworthy neighborhood dog walkers and snow-shoveling help",
            "description": "App-based pet sitters charge high fees, and elderly neighbors need dependable teens to clear sidewalks right after snowfall.",
            "category": "Local & Personal Services",
            "votes": 31,
            "source": "r/chicago Neighborhood Discussion",
            "source_url": "https://www.reddit.com/r/chicago/search/?q=dog+walker+snow+shoveling+neighborhood",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Start an after-school dog-walking and winter sidewalk-clearing subscription for 8–10 families on your block.",
            "tech_stack": "Snow shovel + leashes + parent text schedule",
            "software_fit_score": 10,
            "replies": [],
        },
        {
            "id": "prob-4",
            "location": "Chicago, IL",
            "title": "Elementary and middle school parents want affordable 1-on-1 after-school homework tutoring",
            "description": "Private tutoring centers charge $75+/hour, while younger kids focus better with relatable high school mentors.",
            "category": "Education & Coaching",
            "votes": 22,
            "source": "r/chicago Education & Youth Thread",
            "source_url": "https://www.reddit.com/r/chicago/search/?q=after+school+tutoring+students",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Host $25/hour library homework and math study sessions for younger neighborhood kids.",
            "tech_stack": "Study worksheets + local library table",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": "prob-5",
            "location": "Denver, CO",
            "title": "Parents spend hundreds every season on kids' cleats, skis, and bikes that get outgrown in months",
            "description": "Youth sports and outdoor gear piles up in garages while families dread buying brand-new equipment every semester.",
            "category": "Sports & Entertainment",
            "votes": 27,
            "source": "r/Denver Family & Outdoors Thread",
            "source_url": "https://www.reddit.com/r/Denver/search/?q=youth+sports+gear+swap+used",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Organize a weekend youth sports gear swap & basic bike tune-up pop-up at local parks.",
            "tech_stack": "Bike pump, basic tools + folding table",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": "prob-6",
            "location": "Seattle, WA",
            "title": "Independent neighborhood cafes and shops struggle to keep up with Instagram Reels and local promotion",
            "description": "Small family-owned shops are too busy running the register to film short videos or make fresh window flyers.",
            "category": "Digital Marketing & Media",
            "votes": 18,
            "source": "r/Seattle Small Business Thread",
            "source_url": "https://www.reddit.com/r/Seattle/search/?q=small+business+social+media+help",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Offer a $75/month '4 Short Videos' starter package filmed on your phone after school.",
            "tech_stack": "Smartphone camera + CapCut",
            "software_fit_score": 9,
            "replies": [],
        },
    ],
    "ideas": [
        {
            "id": "idea-1",
            "location": "Austin, TX",
            "category": "Tech, AI & Sustainability",
            "title": "PorchTech — Weekend Wi-Fi, Smart TV & Phone Setup",
            "summary": "Help seniors and busy families set up new phones, printers, and smart TVs for $30/hour on weekends—starting with flyers in your neighborhood.",
            "estimated_cost": "$15–$25 (printed flyers)",
            "target_student_fit": "Patient high schooler who knows how to set up phones and Wi-Fi",
            "solves_problem": "Seniors and busy families struggle to find patient, affordable help setting up smart TVs, Wi-Fi, and new phones",
            "is_static_seed": True,
            "sources": ["r/Austin Community Discussion"],
            "helpful_count": 14,
            "not_helpful_count": 1,
        },
        {
            "id": "idea-2",
            "location": "Austin, TX",
            "category": "Local & Personal Services",
            "title": "Saturday Curbside Bin Wash & Yard Tidy",
            "summary": "Charge $20 per house to scrub and deodorize smelly outdoor trash bins and bag fallen branches on Saturday mornings.",
            "estimated_cost": "$20–$40 (brush, eco-soap, flyers)",
            "target_student_fit": "High school founder looking for fast weekend cash",
            "solves_problem": "Homeowners want reliable curbside trash-bin washing and quick weekend yard tidy-ups without monthly contracts",
            "is_static_seed": True,
            "sources": ["r/Austin Neighborhood Thread"],
            "helpful_count": 11,
            "not_helpful_count": 2,
        },
        {
            "id": "idea-3",
            "location": "Chicago, IL",
            "category": "Local & Personal Services",
            "title": "After-School Dog Walk & Snow Shovel Club",
            "summary": "Offer daily 3:30 PM dog walks ($15/walk) and guaranteed morning snow shoveling for neighbors within 4 blocks of your house.",
            "estimated_cost": "$15–$30 (snow shovel + extra leashes)",
            "target_student_fit": "Reliable student who walks home through the neighborhood",
            "solves_problem": "Parents with busy work schedules need trustworthy neighborhood dog walkers and snow-shoveling help",
            "is_static_seed": True,
            "sources": ["r/chicago Neighborhood Discussion"],
            "helpful_count": 18,
            "not_helpful_count": 0,
        },
        {
            "id": "idea-4",
            "location": "Denver, CO",
            "category": "Sports & Entertainment",
            "title": "CleatCycle — Weekend Sports Gear Swap & Bike Tune-Up",
            "summary": "Buy, trade, or consign outgrown kids' cleats and offer $20 basic bike tire/chain tune-ups outside weekend youth games.",
            "estimated_cost": "$30–$60 (bike pump, chain lube, table)",
            "target_student_fit": "Student athlete or bike enthusiast",
            "solves_problem": "Parents spend hundreds every season on kids' cleats, skis, and bikes that get outgrown in months",
            "is_static_seed": True,
            "sources": ["r/Denver Family & Outdoors Thread"],
            "helpful_count": 15,
            "not_helpful_count": 1,
        },
        {
            "id": "idea-5",
            "location": "Seattle, WA",
            "category": "Digital Marketing & Media",
            "title": "Main Street Reels — Short Video Packs for Local Cafes",
            "summary": "Visit 10 local cafes and bakeries after school and offer to film and edit 4 Instagram/TikTok videos a month for $75.",
            "estimated_cost": "$0 (phone + free CapCut app)",
            "target_student_fit": "Creative student who enjoys filming short videos",
            "solves_problem": "Independent neighborhood cafes and shops struggle to keep up with Instagram Reels and local promotion",
            "is_static_seed": True,
            "sources": ["r/Seattle Small Business Thread"],
            "helpful_count": 12,
            "not_helpful_count": 1,
        },
    ],
    "saved_idea_ids": ["idea-1"],
    "ratings": {},
    "users": [],
    "cofounder_posts": [
        {
            "id": "cf-1",
            "location": "Austin, TX",
            "author_name": "Maya R. (11th Grade)",
            "idea_title": "PorchTech — Weekend Wi-Fi, Smart TV & Phone Setup",
            "skills": ["Tech Setup", "Patient with Seniors"],
            "looking_for": ["Graphic Design", "Flyer Distribution"],
            "note": "We visit local seniors and busy families on weekends to set up smart TVs, printers, and Wi-Fi routers for $30/hr—way cheaper and friendlier than big-box tech support.\n\nRole Split: Already have 2 neighbors booked for Saturday—looking for someone to design clean door hangers and split routes!",
            "created_at": "2026-12-10",
        },
        {
            "id": "cf-2",
            "location": "Chicago, IL",
            "author_name": "Devon B. (12th Grade)",
            "idea_title": "After-School Dog Walk & Snow Shovel Club",
            "skills": ["Good with Pets", "Early Riser"],
            "looking_for": ["Parent Outreach", "Scheduling"],
            "note": "A reliable after-school dog walking ($15/walk) and early-morning snow shoveling route for busy families within 4 blocks of Lincoln Park.\n\nRole Split: Looking for a classmate to help manage our shared Google Calendar, parent texts, and split afternoon routes.",
            "created_at": "2026-12-11",
        },
    ],
    "achievements": [
        {
            "id": "ach-1",
            "user_email": "guest",
            "badge_key": "first_saved",
            "title": "Idea Scout",
            "description": "Bookmarked your first local business idea on Patch.",
            "unlocked": True,
            "unlocked_at": "2026-12-10",
        },
        {
            "id": "ach-2",
            "user_email": "guest",
            "badge_key": "talked_5",
            "title": "Neighborhood Listener",
            "description": "Talked to 5 neighbors about a problem they want solved.",
            "unlocked": False,
            "unlocked_at": None,
        },
        {
            "id": "ach-3",
            "user_email": "guest",
            "badge_key": "printed_flyers",
            "title": "Street Team Ready",
            "description": "Generated and printed your first weekend neighborhood flyers.",
            "unlocked": False,
            "unlocked_at": None,
        },
        {
            "id": "ach-4",
            "user_email": "guest",
            "badge_key": "first_20",
            "title": "First $20 Earned",
            "description": "Completed your first paid customer job in your neighborhood.",
            "unlocked": False,
            "unlocked_at": None,
        },
        {
            "id": "ach-5",
            "user_email": "guest",
            "badge_key": "first_100",
            "title": "First $100 Club",
            "description": "Hit $100 in real customer revenue from your local venture.",
            "unlocked": False,
            "unlocked_at": None,
        },
        {
            "id": "ach-6",
            "user_email": "guest",
            "badge_key": "teamed_up",
            "title": "Co-Founder Match",
            "description": "Posted or teamed up with a student co-founder on Patch.",
            "unlocked": False,
            "unlocked_at": None,
        },
        {
            "id": "ach-7",
            "user_email": "guest",
            "badge_key": "pitch_pro",
            "title": "Pitch Pro",
            "description": "Scored 8/10 or higher in an AI Customer Pitch Practice session.",
            "unlocked": False,
            "unlocked_at": None,
        },
    ],
}


def load_store() -> dict:
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            removed = {"Pune, MH", "Bengaluru, KA"}
            data["locations"] = [loc for loc in data.get("locations", []) if loc not in removed] or list(
                DEFAULT_DATA["locations"]
            )
            data["problems"] = [p for p in data.get("problems", []) if p.get("location") not in removed]
            problem_category_map = {}
            for prob in data["problems"]:
                prob["category"] = normalize_category(prob.get("category"))
                prob.setdefault("votes", 1)
                prob.setdefault("replies", [])
                prob.setdefault("software_solvable", True)
                prob.setdefault("software_angle", "")
                prob.setdefault("tech_stack", "")
                prob.setdefault("software_fit_score", 8)
                prob.setdefault("source_url", "")
                problem_category_map[prob.get("title", "")] = prob["category"]

            data["ideas"] = [i for i in data.get("ideas", []) if i.get("location") not in removed]
            for idea in data["ideas"]:
                raw_cat = idea.get("category") or problem_category_map.get(idea.get("solves_problem", ""), "")
                idea["category"] = normalize_category(raw_cat)

            data.setdefault("users", [])
            data.setdefault("cofounder_posts", list(DEFAULT_DATA["cofounder_posts"]))
            data.setdefault("achievements", json.loads(json.dumps(DEFAULT_DATA["achievements"])))
            return data
        except json.JSONDecodeError:
            pass
    save_store(DEFAULT_DATA)
    return json.loads(json.dumps(DEFAULT_DATA))


def save_store(data: dict) -> None:
    DATA_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def anonymize_label(raw_text: str) -> str:
    digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:8].upper()
    return f"ANON-{digest}"


def _ensure_user_achievements(store: dict, user_email: str) -> list[dict]:
    email_key = (user_email or "guest").strip().lower() or "guest"
    all_ach = store.setdefault("achievements", [])
    user_items = [a for a in all_ach if a.get("user_email") == email_key]
    existing_keys = {a.get("badge_key") for a in user_items}
    changed = False
    for template in DEFAULT_DATA["achievements"]:
        if template["badge_key"] not in existing_keys:
            item = {
                **template,
                "id": f"ach-{email_key}-{template['badge_key']}",
                "user_email": email_key,
            }
            all_ach.append(item)
            user_items.append(item)
            changed = True
    if changed:
        save_store(store)
    return user_items


# --- Pydantic Models ---


class FeedbackCreate(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    category: str = Field(default="Local & Personal Services", min_length=2, max_length=50)
    title: str = Field(..., min_length=4, max_length=140)
    description: str = Field(..., min_length=6, max_length=600)
    contributor_note: Optional[str] = Field(default=None, max_length=100)


class CustomIdeaCreate(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    category: str = Field(default="Local & Personal Services", min_length=2, max_length=50)
    title: str = Field(..., min_length=3, max_length=140)
    summary: str = Field(..., min_length=3, max_length=1200)
    estimated_cost: str = Field(default="Flexible / Custom", max_length=80)
    solves_problem: str = Field(default="Custom business concept evaluated in Patch AI Mentor", max_length=240)


class SyncProblemsRequest(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)


class EvaluateRequest(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    idea: str = Field(..., min_length=3, max_length=2500)
    message: Optional[str] = Field(default=None, max_length=2500)
    history: list[dict] = Field(default_factory=list)


class AgentTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=6000)


class AgentRequest(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[AgentTurn] = Field(default_factory=list, max_length=12)


class SaveIdeaRequest(BaseModel):
    idea_id: str


class RateRequest(BaseModel):
    item_id: str
    item_type: Literal["idea", "evaluation"]
    helpful: bool


class UpvoteProblemRequest(BaseModel):
    problem_id: str
    delta: Literal[1, -1] = 1


class ProblemReplyRequest(BaseModel):
    problem_id: str
    author: Optional[str] = Field(default=None, max_length=60)
    text: str = Field(..., min_length=2, max_length=400)


class LaunchKitRequest(BaseModel):
    idea_id: Optional[str] = None
    location: str = Field(..., min_length=2, max_length=80)
    title: str = Field(..., min_length=2, max_length=160)
    summary: str = Field(..., min_length=2, max_length=1200)
    estimated_cost: str = Field(default="$20–$40", max_length=80)


class CofounderPostCreate(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    author_name: str = Field(..., min_length=2, max_length=60)
    idea_title: str = Field(..., min_length=2, max_length=140)
    skills: list[str] = Field(default_factory=list, max_length=8)
    looking_for: list[str] = Field(default_factory=list, max_length=8)
    note: str = Field(..., min_length=4, max_length=1000)


class AchievementToggleRequest(BaseModel):
    badge_key: str = Field(..., min_length=2, max_length=60)
    unlocked: bool = True


class PitchTurnRequest(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    idea_title: str = Field(..., min_length=2, max_length=160)
    idea_summary: str = Field(default="", max_length=1200)
    persona: Literal["neighbor", "parent", "shop_owner"] = "neighbor"
    difficulty: Literal["friendly", "realistic", "tough"] = "realistic"
    message: Optional[str] = Field(default=None, max_length=1500)
    history: list[dict] = Field(default_factory=list, max_length=20)


class PitchGradeRequest(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    idea_title: str = Field(..., min_length=2, max_length=160)
    persona: str = "neighbor"
    history: list[dict] = Field(default_factory=list, max_length=20)


# --- HTML Frontend Component Routes ---

def _safe_file_response(primary_name: str, fallback_name: Optional[str] = None) -> HTMLResponse:
    target = BASE_DIR / primary_name
    if not target.exists() and fallback_name:
        target = BASE_DIR / fallback_name
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"{primary_name} not found in {BASE_DIR}")
    content = target.read_text(encoding="utf-8")
    public_key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY", "")
    config = json.dumps(
        {"url": os.getenv("SUPABASE_URL", ""), "key": public_key}
    ).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    auth_scripts = f"""
      <style>html.patch-auth-pending body {{ visibility: hidden; }}</style>
      <script>
        document.documentElement.classList.add("patch-auth-pending");
        window.PATCH_SUPABASE_CONFIG = {config};
      </script>
      <script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2"></script>
      <script src="/auth.js?v=1"></script>
    """
    if "</head>" not in content:
        raise HTTPException(status_code=500, detail=f"{primary_name} is missing its closing head tag.")
    content = content.replace("</head>", f"{auth_scripts}</head>", 1)
    return HTMLResponse(content, headers=NO_CACHE)


@app.get("/", include_in_schema=False)
def serve_root():
    return RedirectResponse("/signin.html?next=%2Fdiscover.html")


@app.get("/landing.html")
def serve_landing():
    return _safe_file_response("landing.html")


@app.get("/signin.html")
def serve_signin():
    return _safe_file_response("signin.html")


@app.get("/profile.html")
def serve_profile():
    return _safe_file_response("profile.html")


@app.get("/discover.html")
def serve_discover():
    return _safe_file_response("index.html")


@app.get("/saved.html")
def serve_saved():
    return _safe_file_response("saved.html")


@app.get("/milestones.html")
def serve_milestones():
    return _safe_file_response("milestones.html")


@app.get("/pitch.html")
def serve_pitch():
    return _safe_file_response("pitch.html")


@app.get("/eval.html")
def serve_eval():
    return _safe_file_response("eval.html")


@app.get("/sidebar.html")
def serve_sidebar():
    return _safe_file_response("sidebar.html")


def _static_file_response(filename: str, media_type: str) -> FileResponse:
    target = BASE_DIR / filename
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"{filename} not found in {BASE_DIR}")
    return FileResponse(target, media_type=media_type, headers=NO_CACHE)


@app.get("/auth.js")
def serve_auth_script():
    return _static_file_response("auth.js", "application/javascript")


@app.get("/layout.css")
def serve_layout_styles():
    return _static_file_response("layout.css", "text/css")


@app.get("/formatting.js")
def serve_text_formatting():
    return _static_file_response("formatting.js", "application/javascript")


@app.get("/map-picker.js")
def serve_map_picker():
    return _static_file_response("map-picker.js", "application/javascript")


@app.get("/landing.js")
def serve_landing_script():
    return _static_file_response("landing.js", "application/javascript")


@app.get("/features.js")
def serve_features_script():
    return _static_file_response("features.js", "application/javascript")


# --- REST API Endpoints ---

@app.get("/api/state")
def get_state(location: Optional[str] = None):
    store = load_store()
    selected_location = (location or store["locations"][0]).strip()
    if selected_location not in store["locations"]:
        store["locations"].append(selected_location)
        seeded_problems, seeded_ideas, _ = fetch_software_solvable_problems(
            selected_location,
            next_prob_num=len(store["problems"]) + 1,
            next_idea_num=len(store["ideas"]) + 1,
        )
        for p in seeded_problems:
            p["category"] = normalize_category(p.get("category"))
        for i in seeded_ideas:
            i["category"] = normalize_category(i.get("category"))
        store["problems"].extend(seeded_problems)
        store["ideas"].extend(seeded_ideas)
        save_store(store)

    problems = [p for p in store["problems"] if p["location"] == selected_location]
    ideas = [i for i in store["ideas"] if i["location"] == selected_location]
    cofounders = [c for c in store.get("cofounder_posts", []) if c["location"] == selected_location]

    return {
        "locations": store["locations"],
        "selected_location": selected_location,
        "problems": problems,
        "ideas": ideas,
        "saved_idea_ids": store["saved_idea_ids"],
        "all_ideas": store["ideas"],
        "ratings": store["ratings"],
        "cofounder_posts": cofounders,
        "llm_env_detected": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
    }


@app.post("/api/ideas/custom")
def create_and_save_custom_idea(payload: CustomIdeaCreate):
    store = load_store()
    location = payload.location.strip()
    if location not in store["locations"]:
        store["locations"].append(location)

    new_id = f"idea-custom-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    new_idea = {
        "id": new_id,
        "location": location,
        "category": normalize_category(payload.category),
        "title": payload.title.strip(),
        "summary": payload.summary.strip(),
        "estimated_cost": payload.estimated_cost.strip() or "Flexible / Custom",
        "target_student_fit": "Custom idea evaluated in Patch AI Mentor",
        "solves_problem": payload.solves_problem.strip(),
        "is_static_seed": False,
        "sources": ["Patch AI Mentor Session"],
        "helpful_count": 1,
        "not_helpful_count": 0,
    }

    store["ideas"].insert(0, new_idea)
    if new_id not in store["saved_idea_ids"]:
        store["saved_idea_ids"].insert(0, new_id)
    save_store(store)

    return {
        "status": "ok",
        "idea": new_idea,
        "saved_idea_ids": store["saved_idea_ids"],
    }


@app.post("/api/problems/sync")
def sync_live_software_problems(payload: SyncProblemsRequest):
    store = load_store()
    location = payload.location.strip()
    if location not in store["locations"]:
        store["locations"].append(location)

    existing_loc_titles = [
        p["title"].strip()
        for p in store["problems"]
        if p.get("location", "").lower() == location.lower()
    ]

    new_probs, new_ideas, stats = fetch_software_solvable_problems(
        location,
        next_prob_num=len(store["problems"]) + 1,
        next_idea_num=len(store["ideas"]) + 1,
        exclude_titles=existing_loc_titles,
    )

    if stats.get("source_mode", "").startswith("gemini_google_search_") and new_probs:
        store["problems"] = [
            p for p in store["problems"]
            if not (p.get("location", "").lower() == location.lower() and p.get("is_static_seed"))
        ]
        store["ideas"] = [
            i for i in store["ideas"]
            if not (i.get("location", "").lower() == location.lower() and i.get("is_static_seed"))
        ]

    existing_titles = {
        p["title"].strip().lower()
        for p in store["problems"]
        if p.get("location", "").lower() == location.lower()
    }

    added_probs = 0
    for prob in new_probs:
        title_key = prob["title"].strip().lower()
        if title_key in existing_titles:
            continue
        existing_titles.add(title_key)
        prob["category"] = normalize_category(prob.get("category"))
        store["problems"].insert(0, prob)
        added_probs += 1

    existing_idea_titles = {
        i["title"].strip().lower()
        for i in store["ideas"]
        if i.get("location", "").lower() == location.lower()
    }
    added_ideas = 0
    for idea in new_ideas:
        i_key = idea["title"].strip().lower()
        if i_key in existing_idea_titles:
            continue
        existing_idea_titles.add(i_key)
        idea["category"] = normalize_category(idea.get("category"))
        store["ideas"].insert(0, idea)
        added_ideas += 1

    save_store(store)
    return {
        "status": "ok",
        "location": location,
        "added_problems": added_probs,
        "added_ideas": added_ideas,
        **stats,
    }


@app.post("/api/feedback")
def submit_feedback(payload: FeedbackCreate):
    store = load_store()
    if payload.location not in store["locations"]:
        store["locations"].append(payload.location)

    clean_category = normalize_category(payload.category)
    anon_id = anonymize_label(
        f"{payload.title}|{payload.contributor_note or 'anonymous'}|{datetime.now(timezone.utc).isoformat()}"
    )

    new_problem = {
        "id": f"prob-{len(store['problems']) + 1}",
        "location": payload.location,
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "category": clean_category,
        "votes": 1,
        "source": f"Patch Feedback Form ({anon_id}, anonymized)",
        "source_url": "",
        "is_static_seed": False,
        "software_solvable": True,
        "software_angle": "",
        "tech_stack": "",
        "software_fit_score": 8,
        "replies": [],
    }
    store["problems"].insert(0, new_problem)

    new_idea = generate_idea_from_feedback(
        location=payload.location,
        category=clean_category,
        title=payload.title.strip(),
        description=payload.description.strip(),
        anon_id=anon_id,
        next_idea_id=f"idea-{len(store['ideas']) + 1}",
    )
    new_idea["category"] = clean_category
    store["ideas"].insert(0, new_idea)
    save_store(store)

    return {"status": "ok", "problem": new_problem, "generated_idea": new_idea}


@app.post("/api/problems/upvote")
def upvote_problem(payload: UpvoteProblemRequest):
    store = load_store()
    for problem in store["problems"]:
        if problem["id"] == payload.problem_id:
            problem["votes"] = max(0, problem.get("votes", 0) + payload.delta)
            save_store(store)
            return {"problem_id": problem["id"], "votes": problem["votes"]}
    raise HTTPException(status_code=404, detail="Problem not found")


@app.post("/api/problems/reply")
def reply_to_problem(payload: ProblemReplyRequest):
    store = load_store()
    for problem in store["problems"]:
        if problem["id"] == payload.problem_id:
            replies = problem.setdefault("replies", [])
            anon = anonymize_label(f"{payload.author or 'student'}|{datetime.now(timezone.utc).isoformat()}")
            replies.append({
                "id": f"rep-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
                "author": f"Community Builder ({anon})",
                "text": payload.text.strip(),
                "created_at": datetime.now(timezone.utc).strftime("%b %d, %Y"),
            })
            save_store(store)
            return {"problem_id": problem["id"], "replies": replies}
    raise HTTPException(status_code=404, detail="Problem not found")


@app.delete("/api/problems/{problem_id}/replies/{reply_id}")
def delete_problem_reply(problem_id: str, reply_id: str):
    store = load_store()
    for problem in store["problems"]:
        if problem["id"] == problem_id:
            replies = problem.get("replies", [])
            updated = [r for r in replies if r.get("id") != reply_id]
            if len(updated) == len(replies):
                raise HTTPException(status_code=404, detail="Comment not found")
            problem["replies"] = updated
            save_store(store)
            return {"problem_id": problem_id, "replies": updated}
    raise HTTPException(status_code=404, detail="Problem not found")


@app.post("/api/evaluate")
def evaluate_idea(payload: EvaluateRequest):
    store = load_store()
    prompt_text = payload.message.strip() if payload.message else payload.idea.strip()
    updated_history = list(payload.history) + [{"role": "user", "content": prompt_text}]
    try:
        result = evaluate_idea_with_ai(payload.idea.strip(), payload.location, updated_history, store)
    except GeminiRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    updated_history.append({"role": "assistant", "content": result["reply"]})
    return {**result, "history": updated_history}


@app.post("/api/agent")
def ask_agent(payload: AgentRequest):
    store = load_store()
    history = [turn.model_dump() for turn in payload.history]
    try:
        result = chat_with_agent(payload.message, payload.location, history, store)
    except GeminiNotConfiguredError:
        raise HTTPException(
            status_code=503,
            detail="Gemini is not configured. Add GEMINI_API_KEY to the local .env file and restart the server.",
        ) from None
    except GeminiRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None

    updated_history = history + [
        {"role": "user", "content": payload.message},
        {"role": "assistant", "content": result["reply"]},
    ]
    return {**result, "history": updated_history[-12:]}


@app.post("/api/saved")
def toggle_saved_idea(payload: SaveIdeaRequest):
    store = load_store()
    saved = store["saved_idea_ids"]
    if payload.idea_id in saved:
        saved.remove(payload.idea_id)
        is_saved = False
    else:
        saved.append(payload.idea_id)
        is_saved = True
    save_store(store)
    return {"idea_id": payload.idea_id, "saved": is_saved, "saved_idea_ids": saved}


@app.post("/api/rate")
def rate_item(payload: RateRequest):
    store = load_store()
    if payload.item_type == "idea":
        for idea in store["ideas"]:
            if idea["id"] == payload.item_id:
                if payload.helpful:
                    idea["helpful_count"] += 1
                else:
                    idea["not_helpful_count"] += 1
                save_store(store)
                return {
                    "item_id": payload.item_id,
                    "helpful_count": idea["helpful_count"],
                    "not_helpful_count": idea["not_helpful_count"],
                }
        raise HTTPException(status_code=404, detail="Idea not found")

    key = f"eval:{payload.item_id}"
    current = store["ratings"].get(key, {"helpful": 0, "not_helpful": 0})
    if payload.helpful:
        current["helpful"] += 1
    else:
        current["not_helpful"] += 1
    store["ratings"][key] = current
    save_store(store)
    return {"item_id": payload.item_id, **current}


# --- AI Customer Pitch Practice Endpoints ---

@app.post("/api/pitch/turn")
def pitch_roleplay_turn(payload: PitchTurnRequest):
    store = load_store()
    updated_history = list(payload.history)
    if payload.message and payload.message.strip():
        updated_history.append({"role": "user", "content": payload.message.strip()})

    try:
        result = roleplay_customer_pitch(
            idea_title=payload.idea_title.strip(),
            idea_summary=payload.idea_summary.strip(),
            location=payload.location.strip(),
            persona=payload.persona,
            difficulty=payload.difficulty,
            history=updated_history,
            store=store,
        )
    except GeminiRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None

    updated_history.append({"role": "assistant", "content": result["reply"]})
    return {**result, "history": updated_history}


@app.post("/api/pitch/grade")
def pitch_roleplay_grade(payload: PitchGradeRequest, request: Request):
    scorecard = grade_pitch_session(
        idea_title=payload.idea_title.strip(),
        location=payload.location.strip(),
        persona=payload.persona,
        history=payload.history,
    )

    badge_unlocked = False
    if scorecard.get("overall_score", 0) >= 8:
        user = request.state.auth_user
        user_email = str(user.get("email") or user["id"]).strip().lower()
        store = load_store()
        items = _ensure_user_achievements(store, user_email)
        for item in items:
            if item["badge_key"] == "pitch_pro" and not item["unlocked"]:
                item["unlocked"] = True
                item["unlocked_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                save_store(store)
                badge_unlocked = True
                break

    return {"status": "ok", "scorecard": scorecard, "badge_unlocked": badge_unlocked}


# --- High School Founder Endpoints ---

@app.post("/api/launch-kit")
def generate_launch_kit(payload: LaunchKitRequest):
    title = payload.title.strip()
    location = payload.location.strip()
    summary = payload.summary.strip()
    cost = payload.estimated_cost.strip()

    flyer = {
        "headline": f"NEED HELP WITH {title.upper()}?",
        "subheadline": f"Reliable, Local High School Student Service in {location}",
        "bullets": [
            summary,
            "Fast weekend & after-school scheduling — no long-term contracts",
            f"Transparent student rates (Startup kit: {cost})",
        ],
        "call_to_action": "Text or Call [Your Number] to book your spot this Saturday!",
    }

    neighbor_message = (
        f"Hi neighbors! I'm a local high school student in {location} starting {title} to save for college and gain real business experience. "
        f"{summary} "
        f"I have 4 openings this Saturday—reply here or text me if you'd like me to swing by!"
    )

    checklist = [
        {"step": "1. Prep Your Kit", "detail": f"Gather basic supplies ({cost}) and ask a parent/guardian to review your pricing and safety boundaries."},
        {"step": "2. Print 25 Flyers", "detail": "Print half-page flyers at your school or local library and drop them on 25 porches within 3 blocks."},
        {"step": "3. Post on Nextdoor / Parent Group", "detail": "Have a parent share your 3-sentence intro message in your neighborhood Facebook or Nextdoor group."},
        {"step": "4. Lock In First 5 Customers", "detail": "Offer your first 3 neighbors a $5 'Founding Neighbor' discount in exchange for a quick review."},
        {"step": "5. Unlock Your Achievement", "detail": "Check off your milestone on your Patch Profile page after landing your first customer."},
    ]

    return {
        "status": "ok",
        "title": title,
        "location": location,
        "flyer": flyer,
        "neighbor_message": neighbor_message,
        "checklist": checklist,
    }


@app.get("/api/cofounders")
def list_cofounders(location: Optional[str] = None):
    store = load_store()
    posts = store.get("cofounder_posts", [])
    if location:
        posts = [p for p in posts if p.get("location", "").lower() == location.strip().lower()]
    return {"posts": posts}


@app.post("/api/cofounders")
def create_cofounder_post(payload: CofounderPostCreate):
    store = load_store()
    post = {
        "id": f"cf-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "location": payload.location.strip(),
        "author_name": payload.author_name.strip(),
        "idea_title": payload.idea_title.strip(),
        "skills": [s.strip() for s in payload.skills if s.strip()],
        "looking_for": [s.strip() for s in payload.looking_for if s.strip()],
        "note": payload.note.strip(),
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }
    store.setdefault("cofounder_posts", []).insert(0, post)
    save_store(store)
    return {"status": "ok", "post": post}


@app.delete("/api/cofounders/{post_id}")
def delete_cofounder_post(post_id: str):
    store = load_store()
    posts = store.get("cofounder_posts", [])
    updated = [p for p in posts if p.get("id") != post_id]
    if len(updated) == len(posts):
        raise HTTPException(status_code=404, detail="Co-founder listing not found")
    store["cofounder_posts"] = updated
    save_store(store)
    return {"status": "ok", "deleted_id": post_id}


@app.get("/api/achievements")
def get_achievements(request: Request):
    user = request.state.auth_user
    user_email = str(user.get("email") or user["id"]).strip().lower()
    store = load_store()
    items = _ensure_user_achievements(store, user_email)
    return {"user_email": user_email, "achievements": items}


@app.post("/api/achievements/toggle")
def toggle_achievement(payload: AchievementToggleRequest, request: Request):
    user = request.state.auth_user
    user_email = str(user.get("email") or user["id"]).strip().lower()
    store = load_store()
    items = _ensure_user_achievements(store, user_email)
    for item in items:
        if item["badge_key"] == payload.badge_key:
            item["unlocked"] = payload.unlocked
            item["unlocked_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d") if payload.unlocked else None
            save_store(store)
            return {"status": "ok", "achievements": items}
    raise HTTPException(status_code=404, detail="Achievement not found")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
    )