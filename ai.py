import os
from pathlib import Path
import time
from typing import Any, Optional
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent / ".env")

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")


class GeminiRequestError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class GeminiNotConfiguredError(GeminiRequestError):
    pass


def _generate_content_with_retry(client: genai.Client, **request: Any) -> tuple[Any, str]:
    transient_statuses = {404, 429, 500, 502, 503, 504}
    primary_model = request.get("model", DEFAULT_MODEL)
    fallback_model = "gemini-3.5-flash-lite"
    models = [primary_model]
    if primary_model != fallback_model:
        models.append(fallback_model)

    last_error = None
    for model in models:
        request["model"] = model
        for attempt in range(2):
            try:
                return client.models.generate_content(**request), model
            except Exception as exc:
                last_error = exc
                if getattr(exc, "code", None) not in transient_statuses:
                    raise
                if attempt == 0:
                    time.sleep(1)

    if last_error:
        raise last_error
    raise GeminiRequestError("Gemini did not return a response.")


def _safe_gemini_error_message(exc: Exception) -> str:
    status = getattr(exc, "code", None)
    if status in {429, 500, 502, 503, 504}:
        return "Gemini is temporarily busy. Please try again in a moment."
    if status in {400, 401, 403}:
        return "Gemini rejected the request. Check the API key and model access, then try again."
    return "Gemini could not complete the request. Please try again."


class GeneratedBusinessIdea(BaseModel):
    title: str = Field(..., description="Short, catchy name for a low-budget student software pilot")
    category: str = Field(..., description="Short category such as Civic Tech, EdTech, Local Business SaaS, Automation, or Community Directory")
    summary: str = Field(..., description="2-sentence actionable plan to build and launch a lightweight software MVP")
    estimated_cost: str = Field(..., description="Realistic student startup cost range like '$0-$25 (free hosting + domain)'")
    target_student_fit: str = Field(..., description="Skills or stack fit for a student developer")


class SeededProblem(BaseModel):
    title: str = Field(..., description="Realistic local community problem solvable via software development")
    description: str = Field(..., description="1-2 sentence explanation of the workflow gap or resident frustration")
    category: str = Field(..., description="Short category like Civic Tech, EdTech, Local Business SaaS, Transit & Alerts, or Community Directory")
    software_angle: str = Field(..., description="Concrete software product or automation that solves this problem")
    tech_stack: str = Field(..., description="Lightweight student developer stack, e.g. 'Next.js + Supabase' or 'Python + SMS/Email Alerts'")
    software_fit_score: int = Field(..., description="Integer from 7 to 10 indicating how strongly this can be solved by software")


class SeededIdea(BaseModel):
    title: str = Field(..., description="Low-budget student software MVP name")
    category: str = Field(..., description="Short category matching the software domain")
    summary: str = Field(..., description="2-sentence actionable plan to ship and test locally")
    estimated_cost: str = Field(..., description="Realistic starter budget in USD equivalent, e.g. '$0-$25 (free tier hosting)'")
    target_student_fit: str = Field(..., description="Best fit for a student software developer")
    solves_problem: str = Field(..., description="Exact title of one of the seeded problems it solves")


class SeededLocationBundle(BaseModel):
    problems: list[SeededProblem]
    ideas: list[SeededIdea]


class FilteredSoftwareProblem(BaseModel):
    is_software_solvable: bool = Field(
        ...,
        description="True if the problem can be solved or automated with a web app, mobile app, alert bot, directory, extension, or SaaS tool.",
    )
    clean_title: str = Field(..., description="Clear, specific summary of the real community problem found in search")
    clean_description: str = Field(..., description="2-sentence objective summary of what residents or local businesses are struggling with")
    category: str = Field(..., description="One of: Civic Tech, Local Business SaaS, EdTech, Transit & Alerts, Marketplace, or Community Directory")
    software_angle: str = Field(..., description="Specific software solution a student developer could build in 1-2 weeks")
    tech_stack: str = Field(..., description="Practical low-cost tech stack (e.g. 'React + Firebase', 'Python + FastAPI + SMS', 'Chrome Extension')")
    software_fit_score: int = Field(..., description="Integer from 1 to 10 indicating how directly software solves this problem")
    community_source_label: str = Field(..., description="Where this discussion came from, e.g. 'r/Austin Reddit Discussion' or 'Local Forum Thread'")
    source_url: str = Field(default="", description="Exact URL from the search results if available, otherwise empty string")
    mvp_idea_title: str = Field(..., description="Catchy name for a student software MVP solving this")
    mvp_idea_summary: str = Field(..., description="2-sentence plan to build and validate the MVP with local users")
    mvp_estimated_cost: str = Field(..., description="Realistic student hosting/API budget, e.g. '$0-$20/mo (Vercel/Supabase free tiers)'")


class SoftwareSolvableBatch(BaseModel):
    evaluated_posts: list[FilteredSoftwareProblem]


SEARCH_ANGLES = [
    "housing, roommate finding, parking permits, neighborhood safety/lighting alerts, and local service directories",
    "public transit delays, bike lane/trail conditions, city 311 ticketing, and municipal portal frustrations",
    "local restaurants, food trucks, farmers markets, waitlist/reservation friction, and small shop visibility",
    "university/college student life, study spaces, free tutoring, local events, and volunteer coordination",
]


def _get_client() -> Optional[genai.Client]:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return None
    return genai.Client(api_key=api_key)


def _extract_grounding_links(response: Any) -> list[dict]:
    """Extracts verified web source titles and URLs from Gemini Google Search grounding metadata."""
    links: list[dict] = []
    seen: set[str] = set()
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        meta = getattr(cand, "grounding_metadata", None)
        chunks = getattr(meta, "grounding_chunks", None) or []
        for chunk in chunks:
            web = getattr(chunk, "web", None)
            uri = getattr(web, "uri", None) or ""
            title = getattr(web, "title", None) or "Community Web Source"
            if uri and uri not in seen:
                seen.add(uri)
                links.append({"title": title, "uri": uri})
    return links


def fetch_software_solvable_problems(
    location: str,
    next_prob_num: int,
    next_idea_num: int,
    exclude_titles: Optional[list[str]] = None,
) -> tuple[list[dict], list[dict], dict]:
    """
    Fetches software-solvable community problems and MVP ideas for `location`.
    Tries Gemini with Google Search Grounding first; if Search Grounding hits 429 quota,
    automatically falls back to a single standard Gemini structured-output call.
    """
    client = _get_client()
    if not client:
        probs, ideas = seed_location_content(location, next_prob_num, next_idea_num)
        return probs, ideas, {
            "fetched_raw_count": 0,
            "filtered_software_count": len(probs),
            "source_mode": "offline_fallback_no_api_key",
            "error_detail": "GEMINI_API_KEY not found in .env",
        }

    angle_idx = len(exclude_titles or []) % len(SEARCH_ANGLES)
    focus_angle = SEARCH_ANGLES[angle_idx]

    avoid_block = ""
    if exclude_titles:
        sample_existing = "\n".join(f"- {t}" for t in exclude_titles[:15])
        avoid_block = (
            "\nDO NOT repeat or rephrase any of these already-listed problems:\n"
            f"{sample_existing}\n"
        )

    grounded_notes = ""
    grounding_links: list[dict] = []
    source_label_suffix = ""
    used_search = False

    # Step 1: Attempt Google Search Grounding (single call without retry loop to save quota on 429)
    try:
        search_prompt = (
            f"Use Google Search to find real Reddit threads and local community forum discussions "
            f"from residents of {location} about: {focus_angle}.\n\n"
            f"Identify 4 distinct, specific everyday complaints or workflow bottlenecks in {location} where people "
            "complain about broken websites, scattered information, manual scheduling, missing alerts, or outdated local listings.\n"
            f"{avoid_block}"
        )
        grounded_response = client.models.generate_content(
            model=DEFAULT_MODEL,
            contents=search_prompt,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
                temperature=1.0,
            ),
        )
        grounded_notes = (grounded_response.text or "").strip()
        grounding_links = _extract_grounding_links(grounded_response)
        if grounded_notes:
            used_search = True
            source_label_suffix = f"Live Search ({DEFAULT_MODEL})"
    except Exception as search_exc:
        print(f"[ai.py] Search Grounding skipped ({type(search_exc).__name__}); using direct Gemini generation.")

    # Step 2: Structured generation (uses grounded notes if available, or direct local knowledge if Search hit 429)
    try:
        if used_search:
            links_context = "\n".join(
                f"- {item['title']}: {item['uri']}" for item in grounding_links[:10]
            ) or "No direct URLs returned."
            filter_prompt = (
                f"Convert the live community search findings below for {location} into 4 structured software-solvable problems "
                "and matching student MVP ideas.\n"
                f"VERIFIED SEARCH SOURCES:\n{links_context}\n\n"
                f"LIVE COMMUNITY SEARCH FINDINGS:\n{grounded_notes}"
            )
        else:
            source_label_suffix = f"Gemini Local Synthesis ({DEFAULT_MODEL})"
            filter_prompt = (
                f"Generate 4 realistic, hyper-local community problems in {location} specifically focused on: {focus_angle}.\n"
                "Each problem must reflect real neighborhood/city infrastructure, local transit, campus life, or independent "
                f"small-business workflows specific to {location}, and must be directly solvable by a student developer building "
                "a web app, mobile app, alert bot, directory, or automation tool (score 7-10).\n"
                f"{avoid_block}\n"
                "Leave source_url empty if no verified URL is provided."
            )

        structured_response, filter_model = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=filter_prompt,
            config=types.GenerateContentConfig(
                system_instruction="You extract real, hyper-local community problems into clean, non-duplicate software-solvable items.",
                response_mime_type="application/json",
                response_schema=SoftwareSolvableBatch,
                temperature=0.6,
            ),
        )
        parsed: SoftwareSolvableBatch = structured_response.parsed
        if not parsed or not parsed.evaluated_posts:
            raise ValueError("Structured parser returned 0 items.")

        filtered_probs: list[dict] = []
        filtered_ideas: list[dict] = []

        for idx, item in enumerate(parsed.evaluated_posts):
            score = max(1, min(10, int(item.software_fit_score)))
            if not item.is_software_solvable or score < 6:
                continue

            p_id = f"prob-{next_prob_num + len(filtered_probs)}"
            i_id = f"idea-{next_idea_num + len(filtered_ideas)}"
            clean_title = item.clean_title.strip()
            best_url = item.source_url.strip() if used_search else ""
            if used_search and not best_url and idx < len(grounding_links):
                best_url = grounding_links[idx]["uri"]

            filtered_probs.append(
                {
                    "id": p_id,
                    "location": location,
                    "title": clean_title,
                    "description": item.clean_description.strip(),
                    "category": item.category.strip() or "Civic Tech",
                    "votes": max(8, 26 - len(filtered_probs) * 3),
                    "source": f"{item.community_source_label.strip()} • {source_label_suffix}",
                    "source_url": best_url,
                    "is_static_seed": False,
                    "software_solvable": True,
                    "software_angle": item.software_angle.strip(),
                    "tech_stack": item.tech_stack.strip(),
                    "software_fit_score": score,
                    "replies": [],
                }
            )

            filtered_ideas.append(
                {
                    "id": i_id,
                    "location": location,
                    "category": item.category.strip() or "Civic Tech",
                    "title": item.mvp_idea_title.strip(),
                    "summary": item.mvp_idea_summary.strip(),
                    "estimated_cost": item.mvp_estimated_cost.strip(),
                    "target_student_fit": f"Student developer ({item.tech_stack.strip()})",
                    "solves_problem": clean_title,
                    "is_static_seed": False,
                    "sources": [
                        item.community_source_label.strip(),
                        f"Gemini ({filter_model})",
                    ],
                    "helpful_count": 1,
                    "not_helpful_count": 0,
                }
            )

        if not filtered_probs:
            raise ValueError("All extracted posts scored below 6 for software fit.")

        return filtered_probs, filtered_ideas, {
            "fetched_raw_count": len(parsed.evaluated_posts),
            "filtered_software_count": len(filtered_probs),
            "source_mode": f"gemini_google_search_{filter_model}" if used_search else f"gemini_direct_{filter_model}",
            "search_angle": focus_angle,
        }
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        print(f"[ai.py] Gemini generation failed ({err_msg}); falling back.")
        probs, ideas = seed_location_content(location, next_prob_num, next_idea_num)
        return probs, ideas, {
            "fetched_raw_count": 0,
            "filtered_software_count": len(probs),
            "source_mode": "curated_fallback",
            "error_detail": err_msg,
        }


def _format_local_context(location: str, store: dict) -> str:
    loc_problems = [p for p in store.get("problems", []) if p.get("location", "").lower() == location.lower()]
    loc_ideas = [i for i in store.get("ideas", []) if i.get("location", "").lower() == location.lower()]

    problems_text = "\n".join(
        f"- [{p['category']}] {p['title']}: {p['description']} "
        f"(Software Angle: {p.get('software_angle', 'Web/Automation MVP')} | Stack: {p.get('tech_stack', 'Full-stack web')} | Votes: {p.get('votes', 0)})"
        for p in loc_problems
    ) or "None recorded yet."

    ideas_text = "\n".join(
        f"- [{i.get('category', 'General')}] {i['title']} (Cost: {i['estimated_cost']}) | Helpful: {i.get('helpful_count', 0)}, Not Helpful: {i.get('not_helpful_count', 0)}"
        for i in loc_ideas
    ) or "None recorded yet."

    rating_key = f"eval:{location}"
    eval_stats = store.get("ratings", {}).get(rating_key, {"helpful": 0, "not_helpful": 0})

    return (
        f"TARGET COMMUNITY: {location}\n"
        f"SOFTWARE-SOLVABLE COMMUNITY PROBLEMS:\n{problems_text}\n\n"
        f"EXISTING LOCAL SOFTWARE IDEAS & COMMUNITY RATINGS:\n{ideas_text}\n\n"
        f"PAST EVALUATION RATINGS IN {location}: {eval_stats['helpful']} helpful, {eval_stats['not_helpful']} not helpful."
    )


def _fallback_idea_evaluation(idea_text: str, location: str, history: list[dict], store: dict) -> dict:
    loc_problems = [p for p in store.get("problems", []) if p.get("location", "").lower() == location.lower()]
    top_problem_titles = [p["title"] for p in loc_problems[:2]]
    context_note = (
        f"Matched against {len(loc_problems)} software-solvable community item(s) in {location}"
        + (f" (including: {', '.join(top_problem_titles)})." if top_problem_titles else ".")
    )

    cost_estimate = "$0–$25/mo (free tiers on Vercel/Render + Supabase + optional domain)"
    feasibility = "High for a student developer — keep v1 scoped to one core workflow so you can ship in a weekend."
    refinement = (
        f"Build a single-purpose web tool or automated alert bot for {location}, and share it directly in the "
        "local community thread to get your first 10 real users."
    )

    reply = (
        f"**Feasibility:** {feasibility}\n\n"
        f"**Estimated Student Budget:** {cost_estimate}\n\n"
        f"**How to Refine It:** {refinement}\n\n"
        f"**Data & Sources:** {context_note}"
    )

    return {
        "reply": reply,
        "feasibility": feasibility,
        "estimated_cost": cost_estimate,
        "refinement": refinement,
        "engine": "fallback",
        "sources": [
            f"Patch Software Problem Pool ({location})",
            "Student Software Feasibility Heuristic (Fallback)",
        ],
    }


def evaluate_idea_with_ai(idea_text: str, location: str, history: list[dict], store: dict) -> dict:
    """Evaluates a student software idea using Gemini with local community context and multi-turn memory."""
    client = _get_client()
    if not client:
        return _fallback_idea_evaluation(idea_text, location, history, store)

    local_context = _format_local_context(location, store)
    system_instruction = (
        "You are Patch AI, a practical software product mentor for student developers building low-budget "
        "local software solutions ($0–$50 startup budget). Evaluate ideas honestly and concisely.\n\n"
        "Rules:\n"
        "1. Ground your evaluation in the provided software-solvable community problems for the selected city.\n"
        "2. Suggest a concrete, lightweight tech stack and weekend MVP scope.\n"
        "3. Never invent fake statistics. Cite the recorded local problem titles when relevant.\n\n"
        f"{local_context}"
    )

    contents: list[types.Content] = []
    for turn in history:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = turn.get("content", "").strip()
        if text:
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=text)],
                )
            )

    if not contents:
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=f"Evaluate this student software idea for {location}: {idea_text}")],
            )
        )

    try:
        response, model_used = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.5,
                max_output_tokens=650,
            ),
        )
        reply_text = (response.text or "").strip()
        if not reply_text:
            raise ValueError("Empty Gemini response")

        return {
            "reply": reply_text,
            "engine": "Gemini",
            "model": model_used,
            "sources": [
                f"Patch Software Problem Pool ({location})",
                f"Gemini ({model_used})",
            ],
        }
    except Exception as exc:
        status = getattr(exc, "code", "unknown")
        print(f"[ai.py] Gemini evaluation failed ({type(exc).__name__}, status={status}).")
        transient = getattr(exc, "code", None) in {429, 500, 502, 503, 504}
        raise GeminiRequestError(
            _safe_gemini_error_message(exc),
            status_code=503 if transient else 502,
        ) from None


def chat_with_agent(message: str, location: str, history: list[dict], store: dict) -> dict:
    """Answers a general user query with Gemini and relevant local software problem context."""
    client = _get_client()
    if not client:
        raise GeminiNotConfiguredError("Gemini is not configured.")

    contents: list[types.Content] = []
    for turn in history:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = turn.get("content", "").strip()
        if text:
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=text)],
                )
            )
    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=message.strip())],
        )
    )

    system_instruction = (
        "You are Patch Agent, a helpful software engineering mentor and local problem-solver. Help students turn "
        "real community problems into shippable software MVPs (web apps, automations, extensions, APIs). Use Markdown "
        "for readable formatting, recommend concrete tech stacks, and never invent fake local facts.\n\n"
        f"{_format_local_context(location, store)}"
    )

    try:
        response, model_used = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.6,
                max_output_tokens=900,
            ),
        )
        reply_text = (response.text or "").strip()
        if not reply_text:
            raise ValueError("Empty Gemini response")
    except Exception as exc:
        status = getattr(exc, "code", "unknown")
        print(f"[ai.py] Gemini Agent failed ({type(exc).__name__}, status={status}).")
        transient = getattr(exc, "code", None) in {429, 500, 502, 503, 504}
        raise GeminiRequestError(
            _safe_gemini_error_message(exc),
            status_code=503 if transient else 502,
        ) from None

    return {"reply": reply_text, "engine": "Gemini", "model": model_used}


def generate_idea_from_feedback(
    location: str,
    category: str,
    title: str,
    description: str,
    anon_id: str,
    next_idea_id: str,
) -> dict:
    """Uses Gemini structured outputs to turn newly submitted community feedback into a software MVP idea."""
    client = _get_client()
    clean_category = category.strip() or "Civic Tech"

    fallback_idea = {
        "id": next_idea_id,
        "location": location,
        "category": clean_category,
        "title": f"Software MVP for: {title[:55]}",
        "summary": f"Lightweight web app or automated alert tool addressing '{title}' for residents in {location}.",
        "estimated_cost": "$0–$25 (free cloud hosting + optional domain)",
        "target_student_fit": "Student developer comfortable with full-stack web or automation scripts",
        "solves_problem": title,
        "is_static_seed": False,
        "sources": [f"Patch Feedback Form ({anon_id})"],
        "helpful_count": 0,
        "not_helpful_count": 0,
    }

    if not client:
        return fallback_idea

    prompt = (
        f"A community member in {location} reported the following local problem:\n"
        f"- Category: {clean_category}\n"
        f"- Problem Title: {title}\n"
        f"- Details: {description}\n\n"
        "Design a realistic, low-budget ($0–$50) software development MVP (web app, Chrome extension, scraper/alert bot, or booking portal) that solves this problem."
    )

    try:
        response, model_used = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="You design practical, low-cost student software MVPs based on real neighborhood needs.",
                response_mime_type="application/json",
                response_schema=GeneratedBusinessIdea,
                temperature=0.4,
            ),
        )
        parsed: GeneratedBusinessIdea = response.parsed
        if not parsed:
            raise ValueError("Failed to parse structured idea output")

        return {
            "id": next_idea_id,
            "location": location,
            "category": parsed.category.strip() or clean_category,
            "title": parsed.title.strip(),
            "summary": parsed.summary.strip(),
            "estimated_cost": parsed.estimated_cost.strip(),
            "target_student_fit": parsed.target_student_fit.strip(),
            "solves_problem": title,
            "is_static_seed": False,
            "sources": [f"Patch Feedback Form ({anon_id})", f"Gemini ({model_used})"],
            "helpful_count": 0,
            "not_helpful_count": 0,
        }
    except Exception as exc:
        status = getattr(exc, "code", "unknown")
        print(f"[ai.py] Gemini idea generation failed ({type(exc).__name__}, status={status}); using fallback.")
        return fallback_idea


def seed_location_content(location: str, next_prob_num: int, next_idea_num: int) -> tuple[list[dict], list[dict]]:
    """Fallback generator when Gemini Search Grounding is unavailable."""
    city = location.split(",")[0].strip()
    fallback_problems = [
        {
            "id": f"prob-{next_prob_num}",
            "location": location,
            "title": f"Residents in {city} struggle to track real-time public library room & community court availability",
            "description": "Booking slots are buried across clunky municipal pages with no unified search or cancellation alerts.",
            "category": "Civic Tech",
            "votes": 14,
            "source": f"Patch Software Problem Seed ({location})",
            "source_url": "",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Build a unified availability aggregator with instant email/SMS slot-opening notifications.",
            "tech_stack": "Python + FastAPI + React + Cron Scraper",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": f"prob-{next_prob_num + 1}",
            "location": location,
            "title": f"Independent local shops in {city} lack live inventory, hours, and waitlist visibility online",
            "description": "Customers frequently arrive to outdated hours or sold-out items because small shops don't update their sites.",
            "category": "Local Business SaaS",
            "votes": 11,
            "source": f"Patch Software Problem Seed ({location})",
            "source_url": "",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Create a one-tap SMS-to-web status updater so shop owners can update hours/stock via text message.",
            "tech_stack": "Next.js + Supabase + Twilio SMS Webhook",
            "software_fit_score": 9,
            "replies": [],
        },
    ]

    fallback_ideas = [
        {
            "id": f"idea-{next_idea_num}",
            "location": location,
            "category": "Civic Tech",
            "title": f"{city} Open-Slot Finder & Alert Bot",
            "summary": f"Scrape public booking calendars in {location} into one fast mobile-friendly search page with instant cancellation alerts.",
            "estimated_cost": "$0–$15/mo (free tier hosting + domain)",
            "target_student_fit": "Student developer familiar with Python scrapers and lightweight web frontends",
            "solves_problem": fallback_problems[0]["title"],
            "is_static_seed": True,
            "sources": [f"Patch Software Problem Seed ({location})"],
            "helpful_count": 1,
            "not_helpful_count": 0,
        },
        {
            "id": f"idea-{next_idea_num + 1}",
            "location": location,
            "category": "Local Business SaaS",
            "title": "Text-to-Update Storefront Status Widget",
            "summary": f"Give independent cafes and shops in {location} a simple link and SMS command that updates their live hours and daily specials automatically.",
            "estimated_cost": "$0–$20/mo (Vercel/Supabase free tier + SMS webhook)",
            "target_student_fit": "Full-stack web developer looking for B2B SaaS validation",
            "solves_problem": fallback_problems[1]["title"],
            "is_static_seed": True,
            "sources": [f"Patch Software Problem Seed ({location})"],
            "helpful_count": 1,
            "not_helpful_count": 0,
        },
    ]

    return fallback_problems, fallback_ideas