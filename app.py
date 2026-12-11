from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ai import (
    GeminiNotConfiguredError,
    GeminiRequestError,
    chat_with_agent,
    evaluate_idea_with_ai,
    fetch_software_solvable_problems,
    generate_idea_from_feedback,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "patch_data.json"
NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}

app = FastAPI(title="Patch — Real Community Problems & Local Business Ideas")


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
            "title": "Residents struggle to find open public library study rooms and rec-center slots without checking 10 separate pages",
            "description": "Austin public branch calendars are fragmented across clunky pages with no cancellation alerts when a room opens up.",
            "category": "Community & Civic",
            "votes": 24,
            "source": "r/Austin Community Discussion",
            "source_url": "https://www.reddit.com/r/Austin/search/?q=library+room+booking+website",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Build a unified room/court availability aggregator or neighborhood coworking pass.",
            "tech_stack": "Web App + SMS Alerts",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": "prob-2",
            "location": "Austin, TX",
            "title": "Independent neighborhood cafes and food trucks have outdated hours and sold-out menu items",
            "description": "Customers show up to closed food trucks or sold-out specials because small owners hate logging into multiple dashboards.",
            "category": "Food & Hospitality",
            "votes": 19,
            "source": "r/Austin Food & Local Business Thread",
            "source_url": "https://www.reddit.com/r/Austin/search/?q=food+truck+hours+outdated+online",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Offer a one-tap SMS status updater or shared neighborhood commissary/pop-up hub.",
            "tech_stack": "SMS Webhook + Live Status Page",
            "software_fit_score": 10,
            "replies": [],
        },
        {
            "id": "prob-3",
            "location": "Chicago, IL",
            "title": "Commuters want hyper-local ghost-bus and delayed-train alerts before walking to CTA stops in winter",
            "description": "Standard transit boards often show scheduled times rather than whether a bus has actually left the terminal.",
            "category": "Transit & Mobility",
            "votes": 31,
            "source": "r/chicago Transit Discussion",
            "source_url": "https://www.reddit.com/r/chicago/search/?q=ghost+bus+tracker+alert",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Use the public CTA Bus Tracker API to detect stalled vehicles or run a warm coffee-cart kiosk at major transfer hubs.",
            "tech_stack": "Python + CTA API / Pop-up Kiosk",
            "software_fit_score": 10,
            "replies": [],
        },
        {
            "id": "prob-4",
            "location": "Chicago, IL",
            "title": "High school and college students lack accessible after-school tutoring and quiet late-night study spaces",
            "description": "Information on free neighborhood homework help is scattered, and most cafes close before 8 PM.",
            "category": "Education & Youth",
            "votes": 22,
            "source": "r/chicago Education & Youth Thread",
            "source_url": "https://www.reddit.com/r/chicago/search/?q=free+tutoring+library+students",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Launch a searchable tutoring directory or a late-night student study cafe & peer tutoring club.",
            "tech_stack": "Directory + Local Study Membership",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": "prob-5",
            "location": "Denver, CO",
            "title": "Hikers and dog owners lack real-time trailhead parking fullness and weekend gear rental options",
            "description": "Drivers waste 45 minutes driving to foothills trailheads only to find full lots or forgotten microspikes.",
            "category": "Outdoors & Recreation",
            "votes": 27,
            "source": "r/Denver Outdoors Thread",
            "source_url": "https://www.reddit.com/r/Denver/search/?q=trailhead+parking+full+status",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Crowdsourced trailhead lot check-in app paired with weekend trailhead shuttle or locker rentals.",
            "tech_stack": "Mobile PWA + Geolocation",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": "prob-6",
            "location": "Seattle, WA",
            "title": "Neighborhood restaurants and shops lose customers to broken mobile menus and slow local delivery",
            "description": "Many local spots still upload multi-megabyte PDF menus that break on phones or pay steep third-party delivery commissions.",
            "category": "Retail & Local Services",
            "votes": 18,
            "source": "r/Seattle Small Business Thread",
            "source_url": "https://www.reddit.com/r/Seattle/search/?q=restaurant+pdf+menu+website",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Instant mobile menu + QR setup service or neighborhood bike-courier co-op for independent shops.",
            "tech_stack": "Web Menu Builder + Local Courier",
            "software_fit_score": 9,
            "replies": [],
        },
    ],
    "ideas": [
        {
            "id": "idea-1",
            "location": "Austin, TX",
            "category": "Community & Civic",
            "title": "Austin Open-Room & Court Cancellation Alert Bot",
            "summary": "Aggregate public library study room and city court calendars into one search page with instant cancellation alerts.",
            "estimated_cost": "$0–$15/mo",
            "target_student_fit": "Student founder or developer familiar with lightweight web tools",
            "solves_problem": "Residents struggle to find open public library study rooms and rec-center slots without checking 10 separate pages",
            "is_static_seed": True,
            "sources": ["r/Austin Community Discussion"],
            "helpful_count": 14,
            "not_helpful_count": 1,
        },
        {
            "id": "idea-2",
            "location": "Austin, TX",
            "category": "Food & Hospitality",
            "title": "Text-to-Web Live Status & Pop-Up Schedule for Food Trucks",
            "summary": "Let local owners text a single keyword to update their live open/closed status and sold-out items across Google and social links.",
            "estimated_cost": "$0–$20/mo",
            "target_student_fit": "Builder interested in local hospitality & food trucks",
            "solves_problem": "Independent neighborhood cafes and food trucks have outdated hours and sold-out menu items",
            "is_static_seed": True,
            "sources": ["r/Austin Food & Local Business Thread"],
            "helpful_count": 11,
            "not_helpful_count": 2,
        },
        {
            "id": "idea-3",
            "location": "Chicago, IL",
            "category": "Transit & Mobility",
            "title": "CTA Real-Departure Commute Ping & Warm-Up Kiosk",
            "summary": "Monitor live CTA GPS telemetry to alert riders only when a bus physically departs the terminal rather than relying on static schedules.",
            "estimated_cost": "$0–$10/mo",
            "target_student_fit": "Student builder comfortable with APIs or campus transit tools",
            "solves_problem": "Commuters want hyper-local ghost-bus and delayed-train alerts before walking to CTA stops in winter",
            "is_static_seed": True,
            "sources": ["r/chicago Transit Discussion"],
            "helpful_count": 18,
            "not_helpful_count": 0,
        },
        {
            "id": "idea-4",
            "location": "Denver, CO",
            "category": "Outdoors & Recreation",
            "title": "TrailLot Live — Crowdsourced Trailhead Parking & Gear Drop",
            "summary": "A zero-signup mobile web app where arriving hikers tap one button to broadcast real-time lot capacity for popular foothills trailheads.",
            "estimated_cost": "$0–$15/mo",
            "target_student_fit": "Outdoor-focused student entrepreneur",
            "solves_problem": "Hikers and dog owners lack real-time trailhead parking fullness and weekend gear rental options",
            "is_static_seed": True,
            "sources": ["r/Denver Outdoors Thread"],
            "helpful_count": 15,
            "not_helpful_count": 1,
        },
        {
            "id": "idea-5",
            "location": "Seattle, WA",
            "category": "Retail & Local Services",
            "title": "1-Click Mobile Menu & Neighborhood QR Setup Service",
            "summary": "Turn clunky restaurant PDFs into fast mobile pages with custom table QR stands for independent cafes and shops.",
            "estimated_cost": "$0–$25/mo",
            "target_student_fit": "Hands-on student entrepreneur working directly with local shops",
            "solves_problem": "Neighborhood restaurants and shops lose customers to broken mobile menus and slow local delivery",
            "is_static_seed": True,
            "sources": ["r/Seattle Small Business Thread"],
            "helpful_count": 12,
            "not_helpful_count": 1,
        },
    ],
    "saved_idea_ids": ["idea-1"],
    "ratings": {},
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
                prob.setdefault("votes", 1)
                prob.setdefault("replies", [])
                prob.setdefault("software_solvable", True)
                prob.setdefault("software_angle", "")
                prob.setdefault("tech_stack", "")
                prob.setdefault("software_fit_score", 8)
                prob.setdefault("source_url", "")
                problem_category_map[prob.get("title", "")] = prob.get("category", "Local Business")

            data["ideas"] = [i for i in data.get("ideas", []) if i.get("location") not in removed]
            for idea in data["ideas"]:
                if not idea.get("category"):
                    idea["category"] = problem_category_map.get(idea.get("solves_problem", ""), "Local Business")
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


class FeedbackCreate(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    category: str = Field(default="Local Business", min_length=2, max_length=50)
    title: str = Field(..., min_length=4, max_length=140)
    description: str = Field(..., min_length=6, max_length=600)
    contributor_note: Optional[str] = Field(default=None, max_length=100)


class CustomIdeaCreate(BaseModel):
    location: str = Field(..., min_length=2, max_length=80)
    category: str = Field(default="Custom Venture", min_length=2, max_length=50)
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


# --- HTML Frontend Component Routes ---

@app.get("/")
@app.get("/landing.html")
def serve_landing():
    return FileResponse(BASE_DIR / "landing.html", headers=NO_CACHE)


@app.get("/discover.html")
def serve_discover():
    return FileResponse(BASE_DIR / "index.html", headers=NO_CACHE)


@app.get("/saved.html")
def serve_saved():
    return FileResponse(BASE_DIR / "saved.html", headers=NO_CACHE)


@app.get("/eval.html")
def serve_eval():
    return FileResponse(BASE_DIR / "eval.html", headers=NO_CACHE)


@app.get("/feedback.html")
def serve_feedback():
    return FileResponse(BASE_DIR / "feedback.html", headers=NO_CACHE)


@app.get("/sidebar.html")
def serve_sidebar():
    return FileResponse(BASE_DIR / "sidebar.html", headers=NO_CACHE)


@app.get("/layout.css")
def serve_layout_styles():
    return FileResponse(BASE_DIR / "layout.css", headers=NO_CACHE)


@app.get("/formatting.js")
def serve_text_formatting():
    return FileResponse(BASE_DIR / "formatting.js", headers=NO_CACHE)


@app.get("/map-picker.js")
def serve_map_picker():
    return FileResponse(BASE_DIR / "map-picker.js", headers=NO_CACHE)


@app.get("/landing.js")
def serve_landing_script():
    return FileResponse(BASE_DIR / "landing.js", headers=NO_CACHE)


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
        store["problems"].extend(seeded_problems)
        store["ideas"].extend(seeded_ideas)
        save_store(store)

    problems = [p for p in store["problems"] if p["location"] == selected_location]
    ideas = [i for i in store["ideas"] if i["location"] == selected_location]

    return {
        "locations": store["locations"],
        "selected_location": selected_location,
        "problems": problems,
        "ideas": ideas,
        "saved_idea_ids": store["saved_idea_ids"],
        "all_ideas": store["ideas"],
        "ratings": store["ratings"],
        "llm_env_detected": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
    }


@app.post("/api/ideas/custom")
def create_and_save_custom_idea(payload: CustomIdeaCreate):
    """Creates a business idea from the Evaluate AI Mentor chat and bookmarks it in Saved Ideas."""
    store = load_store()
    location = payload.location.strip()
    if location not in store["locations"]:
        store["locations"].append(location)

    new_id = f"idea-custom-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    new_idea = {
        "id": new_id,
        "location": location,
        "category": payload.category.strip() or "Custom Venture",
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

    anon_id = anonymize_label(
        f"{payload.title}|{payload.contributor_note or 'anonymous'}|{datetime.now(timezone.utc).isoformat()}"
    )

    new_problem = {
        "id": f"prob-{len(store['problems']) + 1}",
        "location": payload.location,
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "category": payload.category.strip(),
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
        category=payload.category.strip(),
        title=payload.title.strip(),
        description=payload.description.strip(),
        anon_id=anon_id,
        next_idea_id=f"idea-{len(store['ideas']) + 1}",
    )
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
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from None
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
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from None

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


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
    )