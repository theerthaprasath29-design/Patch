import os
import re
from pathlib import Path
import time
from typing import Any, Optional
import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent / ".env")

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
# Per-call HTTP timeout so a stuck Gemini call fails fast instead of hanging the chat.
GEMINI_TIMEOUT_MS = int(os.getenv("GEMINI_TIMEOUT_SECONDS", "30")) * 1000
# Hard cap on total time spent across retries/fallbacks for one request.
GEMINI_TOTAL_BUDGET_SECONDS = float(os.getenv("GEMINI_TOTAL_BUDGET_SECONDS", "55"))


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

    deadline = time.monotonic() + GEMINI_TOTAL_BUDGET_SECONDS
    last_error = None
    for model in models:
        request["model"] = model
        for attempt in range(2):
            if time.monotonic() >= deadline:
                break
            try:
                return client.models.generate_content(**request), model
            except Exception as exc:
                last_error = exc
                status = getattr(exc, "code", None)
                timed_out = "timeout" in type(exc).__name__.lower() or "timed out" in str(exc).lower()
                if status not in transient_statuses and not timed_out:
                    raise
                # A timeout means the model is overloaded: move to the fallback instead of waiting again.
                if timed_out:
                    break
                if attempt == 0:
                    time.sleep(1)

    if last_error:
        raise last_error
    raise GeminiRequestError("Gemini did not return a response in time.", status_code=504)


def _safe_gemini_error_message(exc: Exception) -> str:
    status = getattr(exc, "code", None)
    if "timeout" in type(exc).__name__.lower() or "timed out" in str(exc).lower():
        return "Gemini took too long to answer. Please try a shorter question or try again."
    if status in {429, 500, 502, 503, 504}:
        return "Gemini is temporarily busy. Please try again in a moment."
    if status in {400, 401, 403}:
        return "Gemini rejected the request. Check the API key and model access, then try again."
    return "Gemini could not complete the request. Please try again."


def _response_hit_output_limit(response: Any) -> bool:
    candidates = getattr(response, "candidates", None) or []
    return bool(
        candidates
        and getattr(candidates[0], "finish_reason", None) == types.FinishReason.MAX_TOKENS
    )


class GeneratedBusinessIdea(BaseModel):
    title: str = Field(..., description="Short, catchy name for a realistic, low-budget business a high school student can start")
    category: str = Field(..., description="Short 2-3 word plain-English category that a high schooler with zero business knowledge easily understands (e.g. 'Pet Care', 'Yard & Home', 'School & Tutoring', 'Sports & Gear', 'Food & Snacks', 'Tech Help', 'Local Events')")
    summary: str = Field(..., description="2-sentence actionable plan to launch and get first local customers on a weekend or after school")
    estimated_cost: str = Field(..., description="Realistic student startup cost range under $150, e.g. '$0-$30 (flyers + basic supplies)'")
    target_student_fit: str = Field(..., description="Why this fits a high schooler's schedule and skills (no coding required unless it is a simple website)")


class SeededProblem(BaseModel):
    title: str = Field(..., description="Realistic everyday local community problem or inconvenience in this town")
    description: str = Field(..., description="1-2 sentence explanation of what neighbors, families, or students struggle with")
    category: str = Field(..., description="Short 2-3 word plain-English category matching the topic (e.g. 'Pet Care', 'Yard & Home', 'School & Tutoring', 'Sports & Gear', 'Food & Snacks', 'Tech Help', 'Local Events', 'Rides & Errands')")
    software_angle: str = Field(..., description="Concrete business or service idea a high schooler could start to solve this problem")
    tech_stack: str = Field(..., description="What is needed to run it, e.g. 'Flyers + Nextdoor post', 'Basic lawn tools', or 'Simple booking page'")
    software_fit_score: int = Field(..., description="Integer from 7 to 10 indicating how practical this is for a student entrepreneur")


class SeededIdea(BaseModel):
    title: str = Field(..., description="Low-budget student business or side-hustle name")
    category: str = Field(..., description="Short 2-3 word plain-English category matching the problem")
    summary: str = Field(..., description="2-sentence actionable plan to start and test locally with neighbors or students")
    estimated_cost: str = Field(..., description="Realistic starter budget in USD under $150, e.g. '$15-$40 (supplies + flyers)'")
    target_student_fit: str = Field(..., description="Best fit for a high school student founder")
    solves_problem: str = Field(..., description="Exact title of one of the seeded problems it solves")


class SeededLocationBundle(BaseModel):
    problems: list[SeededProblem]
    ideas: list[SeededIdea]


class FilteredSoftwareProblem(BaseModel):
    is_software_solvable: bool = Field(
        ...,
        description="True if a high school student could realistically start a small local service, pop-up, rental, tutoring, or simple digital business around this problem.",
    )
    clean_title: str = Field(..., description="Clear, specific summary of the real community problem found in search")
    clean_description: str = Field(..., description="2-sentence objective summary of what residents, parents, or local shops are struggling with")
    category: str = Field(..., description="Invent a natural, plain-English 2-3 word category label that a high schooler with zero business knowledge understands (e.g. 'Yard & Home', 'Pet Care', 'School & Tutoring', 'Sports & Gear', 'Food & Snacks', 'Tech Help', 'Local Events', 'Helping Local Shops', 'Rides & Errands'). Never use jargon like SaaS, B2B, or Marketplace.")
    software_angle: str = Field(..., description="Specific, practical business or service idea a high schooler could launch in a weekend (can be hands-on local service, pop-up, tutoring, resale, or a simple website/tool)")
    tech_stack: str = Field(..., description="Simple tools or supplies needed to start (e.g. 'Printed flyers + text booking', 'Cleaning kit', or 'Simple website')")
    software_fit_score: int = Field(..., description="Integer from 1 to 10 indicating how realistic and profitable this is for a high school student")
    community_source_label: str = Field(..., description="Where this discussion came from, e.g. 'r/Austin Reddit Discussion' or 'Local Forum Thread'")
    source_url: str = Field(default="", description="Exact URL from the search results if available, otherwise empty string")
    mvp_idea_title: str = Field(..., description="Catchy, approachable name for a student-run local business solving this")
    mvp_idea_summary: str = Field(..., description="2-sentence plan to launch this business and get the first 5-10 paying local customers")
    mvp_estimated_cost: str = Field(..., description="Realistic student startup budget under $150, e.g. '$20-$50 (basic supplies + flyers)'")


class SoftwareSolvableBatch(BaseModel):
    evaluated_posts: list[FilteredSoftwareProblem]


class PitchScorecard(BaseModel):
    overall_score: int = Field(..., description="Score from 1 to 10 on how persuasive, clear, and trustworthy the student's pitch was")
    clarity_score: int = Field(..., description="Score from 1 to 10 on clearly explaining what the service is and what it costs")
    objection_handling_score: int = Field(..., description="Score from 1 to 10 on staying polite, confident, and addressing the customer's concern")
    what_went_well: str = Field(..., description="1-2 specific things the student did great")
    one_thing_to_improve: str = Field(..., description="1 concrete tweak to land more customers this weekend")
    upgraded_opening_line: str = Field(..., description="A natural, high-converting 2-sentence opening line the student can use word-for-word")


SEARCH_ANGLES = [
    "busy parents needing babysitting, after-school tutoring, pet sitting, dog walking, or senior tech setup help",
    "homeowners needing lawn care, snow shoveling, leaf cleanup, trash bin washing, garage organizing, or moving help",
    "youth sports gear swaps, bike repairs, local weekend events, car detailing, and neighborhood errands",
    "local cafes, food trucks, and small neighborhood shops needing social media help, flyers, or weekend pop-up support",
]


def _get_client() -> Optional[genai.Client]:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return None
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
    )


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

    try:
        search_prompt = (
            f"Use Google Search to find real Reddit threads and local community forum discussions "
            f"from residents of {location} about: {focus_angle}.\n\n"
            f"Identify 4 distinct, specific everyday frustrations or service shortages in {location} where residents, "
            "parents, or local shop owners complain about unreliable help, high prices, or missing neighborhood services.\n"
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

    try:
        if used_search:
            links_context = "\n".join(
                f"- {item['title']}: {item['uri']}" for item in grounding_links[:10]
            ) or "No direct URLs returned."
            filter_prompt = (
                f"Convert the live community search findings below for {location} into 4 structured local problems "
                "and matching student-friendly business ideas (under $150 startup cost, mostly hands-on neighborhood services, "
                "tutoring, rentals, events, or simple digital help—NOT all tech/coding apps). "
                "Give each item a natural, plain-English 2-3 word category that a high schooler with zero business knowledge understands.\n"
                f"VERIFIED SEARCH SOURCES:\n{links_context}\n\n"
                f"LIVE COMMUNITY SEARCH FINDINGS:\n{grounded_notes}"
            )
        else:
            source_label_suffix = f"Gemini Local Synthesis ({DEFAULT_MODEL})"
            filter_prompt = (
                f"Generate 4 realistic, hyper-local community problems in {location} specifically focused on: {focus_angle}.\n"
                f"Each problem must reflect real neighborhood life, families, youth activities, or independent shops in {location}, "
                "and must inspire a practical, low-cost business a high school student can start after school or on weekends "
                "(under $150 budget—focus on real-world local services, pop-ups, rentals, tutoring, or simple local help, not just apps). "
                "Assign each item a natural, plain-English 2-3 word category that a high schooler easily understands.\n"
                f"{avoid_block}\n"
                "Leave source_url empty if no verified URL is provided."
            )

        structured_response, filter_model = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=filter_prompt,
            config=types.GenerateContentConfig(
                system_instruction="You extract real, hyper-local community problems into practical, beginner-friendly business ideas for high schoolers using plain-English categories without business jargon.",
                response_mime_type="application/json",
                response_schema=SoftwareSolvableBatch,
                temperature=0.65,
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
                    "category": item.category.strip() or "Neighborhood Help",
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
                    "category": item.category.strip() or "Neighborhood Help",
                    "title": item.mvp_idea_title.strip(),
                    "summary": item.mvp_idea_summary.strip(),
                    "estimated_cost": item.mvp_estimated_cost.strip(),
                    "target_student_fit": f"High school founder ({item.tech_stack.strip()})",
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
            raise ValueError("All extracted posts scored below 6 for student fit.")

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
        f"(Business Angle: {p.get('software_angle', 'Local service or starter venture')} | Tools: {p.get('tech_stack', 'Basic starter kit')} | Votes: {p.get('votes', 0)})"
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
        f"LOCAL COMMUNITY PROBLEMS:\n{problems_text}\n\n"
        f"EXISTING LOCAL BUSINESS IDEAS & COMMUNITY RATINGS:\n{ideas_text}\n\n"
        f"PAST EVALUATION RATINGS IN {location}: {eval_stats['helpful']} helpful, {eval_stats['not_helpful']} not helpful."
    )


def _clip(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _format_chat_context(location: str, store: dict, message: str, max_items: int = 6) -> str:
    """Compact local context for chat: only the most relevant problems and ideas, with clipped text."""
    words = {w for w in re.findall(r"[a-z]{4,}", (message or "").lower())}

    def relevance(item: dict) -> tuple[int, int]:
        blob = " ".join(str(item.get(k, "")) for k in ("title", "description", "summary", "category")).lower()
        hits = sum(1 for w in words if w in blob)
        return hits, int(item.get("votes", 0) or item.get("helpful_count", 0) or 0)

    def pick(key: str) -> list[dict]:
        items = [i for i in store.get(key, []) if str(i.get("location", "")).lower() == location.lower()]
        return sorted(items, key=relevance, reverse=True)[:max_items]

    problems_text = "\n".join(
        f"- [{p.get('category', 'General')}] {_clip(p.get('title'), 90)}: {_clip(p.get('description'), 160)}"
        for p in pick("problems")
    ) or "None recorded yet."
    ideas_text = "\n".join(
        f"- [{i.get('category', 'General')}] {_clip(i.get('title'), 90)} (Cost: {_clip(i.get('estimated_cost'), 40)})"
        for i in pick("ideas")
    ) or "None recorded yet."
    return (
        f"TARGET COMMUNITY: {location}\n"
        f"TOP LOCAL COMMUNITY PROBLEMS:\n{problems_text}\n\n"
        f"TOP EXISTING LOCAL BUSINESS IDEAS:\n{ideas_text}"
    )


def _fallback_idea_evaluation(idea_text: str, location: str, history: list[dict], store: dict) -> dict:
    loc_problems = [p for p in store.get("problems", []) if p.get("location", "").lower() == location.lower()]
    top_problem_titles = [p["title"] for p in loc_problems[:2]]
    context_note = (
        f"Matched against {len(loc_problems)} local community problem(s) in {location}"
        + (f" (including: {', '.join(top_problem_titles)})." if top_problem_titles else ".")
    )

    cost_estimate = "$15–$50 (flyers, basic supplies, and free social/text booking)"
    feasibility = "High for a high school student — start small on weekends with 3–5 neighbors before spending extra money."
    refinement = (
        f"Offer a clear, fixed-price starter package in {location} and share a simple flyer or post in local "
        "neighborhood groups to land your first 5 paying customers."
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
            f"Patch Community Problem Pool ({location})",
            "High School Founder Feasibility Heuristic (Fallback)",
        ],
    }


def evaluate_idea_with_ai(idea_text: str, location: str, history: list[dict], store: dict) -> dict:
    client = _get_client()
    if not client:
        return _fallback_idea_evaluation(idea_text, location, history, store)

    local_context = _format_local_context(location, store)
    system_instruction = (
        "You are Patch AI, a supportive, practical startup mentor for high school students launching low-budget "
        "local businesses ($0–$150 startup budget). Explain everything in plain, encouraging language with zero confusing business jargon.\n\n"
        "Rules:\n"
        "1. Ground your evaluation in the provided local community problems for the selected town.\n"
        "2. Suggest realistic pricing, simple supplies/tools needed, and a weekend launch plan to get the first 5 customers.\n"
        "3. Never invent fake statistics. Cite the recorded local problem titles when relevant.\n\n"
        f"{local_context}"
    )

    contents: list[types.Content] = []
    for turn in history:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = turn.get("content", "").strip()
        if text:
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))

    if not contents:
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=f"Evaluate this student business idea for {location}: {idea_text}")],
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
                f"Patch Community Problem Pool ({location})",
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


# ---------------------------------------------------------------------------
# Groq (fast chat). Model list is checked against Groq's live /models endpoint so a
# decommissioned model never breaks the chat. Override with GROQ_MODEL.
# ---------------------------------------------------------------------------
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS", "20"))
GROQ_MODEL_PREFERENCE = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]
_groq_models_cache: dict[str, Any] = {"at": 0.0, "ids": None}


def _groq_key() -> Optional[str]:
    return os.getenv("GROQ_API_KEY") or None


def _groq_candidate_models(api_key: str) -> list[str]:
    forced = os.getenv("GROQ_MODEL")
    ordered = ([forced] if forced else []) + [m for m in GROQ_MODEL_PREFERENCE if m != forced]
    now = time.monotonic()
    if _groq_models_cache["ids"] is None or now - _groq_models_cache["at"] > 3600:
        try:
            resp = httpx.get(
                f"{GROQ_BASE_URL}/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=8.0,
            )
            resp.raise_for_status()
            _groq_models_cache["ids"] = {m["id"] for m in resp.json().get("data", []) if m.get("active", True)}
            _groq_models_cache["at"] = now
        except Exception as exc:
            print(f"[ai.py] Could not list Groq models ({type(exc).__name__}); using preference order.")
            return ordered
    live = _groq_models_cache["ids"] or set()
    available = [m for m in ordered if m in live]
    return available or ordered


def _groq_chat(system_instruction: str, turns: list[dict], model_override: Optional[str] = None) -> tuple[str, str]:
    api_key = _groq_key()
    if not api_key:
        raise GeminiNotConfiguredError("Groq is not configured.")
    messages = [{"role": "system", "content": system_instruction}] + turns
    deadline = time.monotonic() + GROQ_TIMEOUT_SECONDS * 2
    last_error: Optional[Exception] = None

    for model in _groq_candidate_models(api_key):
        if time.monotonic() >= deadline:
            break
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.6,
            "max_completion_tokens": 2048,
        }
        if model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"
        for attempt in range(2):
            try:
                resp = httpx.post(
                    f"{GROQ_BASE_URL}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=body,
                    timeout=GROQ_TIMEOUT_SECONDS,
                )
                if resp.status_code == 400 and "reasoning_effort" in body:
                    body.pop("reasoning_effort")  # model does not accept this option
                    continue
                if resp.status_code in {400, 404}:
                    last_error = RuntimeError(f"Groq model {model} unavailable ({resp.status_code}).")
                    break  # decommissioned or unknown: try the next model
                if resp.status_code in {429, 500, 502, 503}:
                    last_error = RuntimeError(f"Groq busy ({resp.status_code}).")
                    if attempt == 0:
                        time.sleep(1)
                        continue
                    break
                resp.raise_for_status()
                text = (resp.json()["choices"][0]["message"].get("content") or "").strip()
                if not text:
                    last_error = RuntimeError("Empty Groq response.")
                    break
                return text, model
            except httpx.TimeoutException as exc:
                last_error = exc
                break
            except Exception as exc:
                last_error = exc
                break
    print(f"[ai.py] Groq chat failed ({type(last_error).__name__ if last_error else 'no model'}).")
    raise GeminiRequestError("Groq could not answer right now.", status_code=503)


MAX_CHAT_TURNS = 6
MAX_TURN_CHARS = 1500


def chat_with_agent(message: str, location: str, history: list[dict], store: dict) -> dict:
    client = _get_client()
    if not client and not _groq_key():
        raise GeminiNotConfiguredError("No AI provider is configured. Set GROQ_API_KEY or GEMINI_API_KEY.")

    contents: list[types.Content] = []
    for turn in history[-MAX_CHAT_TURNS:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = _clip(turn.get("content", ""), MAX_TURN_CHARS)
        if text:
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))
    # Gemini requires the conversation to start with a user turn.
    while contents and contents[0].role != "user":
        contents.pop(0)
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message.strip())]))

    system_instruction = (
        "You are Patch Agent, a helpful entrepreneurship mentor for high school students. Help students turn "
        "real neighborhood problems into practical, low-cost local businesses or simple tools they can run after school "
        "or on weekends. Use plain English without business jargon, use Markdown for readable formatting, and never invent "
        "fake local facts. Keep responses concise (under about 350 words unless asked for more) and proportional to the "
        "question. Always finish your sentences and close any Markdown formatting.\n\n"
        f"{_format_chat_context(location, store, message)}"
    )

    # Fast path: Groq. Falls back to Gemini if Groq is unavailable.
    if _groq_key():
        groq_turns = [
            {"role": "assistant" if t.role == "model" else "user", "content": t.parts[0].text}
            for t in contents
        ]
        try:
            reply, groq_model = _groq_chat(system_instruction, groq_turns)
            return {"reply": reply, "engine": "Groq", "model": groq_model}
        except GeminiRequestError:
            if not client:
                raise

    def build_config(low_thinking: bool) -> types.GenerateContentConfig:
        kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": 0.6,
            "max_output_tokens": 4096,
        }
        if low_thinking:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="low")
        return types.GenerateContentConfig(**kwargs)

    try:
        try:
            response, model_used = _generate_content_with_retry(
                client, model=DEFAULT_MODEL, contents=contents, config=build_config(True)
            )
        except Exception as exc:
            # Some models reject the thinking setting: retry once without it.
            if getattr(exc, "code", None) == 400 and "thinking" in str(exc).lower():
                response, model_used = _generate_content_with_retry(
                    client, model=DEFAULT_MODEL, contents=contents, config=build_config(False)
                )
            else:
                raise
        reply_text = (response.text or "").strip()
        if not reply_text:
            raise ValueError("Empty Gemini response")
        if _response_hit_output_limit(response):
            # Return the partial answer instead of failing the whole chat turn.
            reply_text += "\n\n*(Answer was cut short. Ask me to continue.)*"
    except GeminiRequestError:
        raise
    except Exception as exc:
        status = getattr(exc, "code", "unknown")
        print(f"[ai.py] Gemini Agent failed ({type(exc).__name__}, status={status}).")
        timed_out = "timeout" in type(exc).__name__.lower() or "timed out" in str(exc).lower()
        transient = getattr(exc, "code", None) in {429, 500, 502, 503, 504}
        raise GeminiRequestError(
            _safe_gemini_error_message(exc),
            status_code=504 if timed_out else (503 if transient else 502),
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
    client = _get_client()
    clean_category = category.strip() or "Neighborhood Help"

    fallback_idea = {
        "id": next_idea_id,
        "location": location,
        "category": clean_category,
        "title": f"Local Service for: {title[:55]}",
        "summary": f"A weekend student-run service or local helper addressing '{title}' for neighbors in {location}.",
        "estimated_cost": "$15–$40 (basic supplies + flyers)",
        "target_student_fit": "High school founder looking for a flexible weekend side hustle",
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
        "Design a realistic, low-budget ($0–$150) business or neighborhood service that a high school student could start to solve this problem."
    )

    try:
        response, model_used = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="You design practical, low-cost student businesses based on real neighborhood needs using simple, jargon-free categories.",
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


def roleplay_customer_pitch(
    idea_title: str,
    idea_summary: str,
    location: str,
    persona: str,
    difficulty: str,
    history: list[dict],
    store: dict,
) -> dict:
    """Simulates a real local customer hearing a student's pitch."""
    client = _get_client()
    if not client:
        return {
            "reply": "Hi there! I'm pretty busy right now—how much do you charge and how do I know you'll show up on time?",
            "engine": "fallback",
        }

    persona_descriptions = {
        "neighbor": f"a homeowner in {location} answering their front door on a Saturday morning",
        "parent": f"a busy working parent in {location} juggling kids' schedules and tight budgets",
        "shop_owner": f"an independent cafe or shop owner in {location} who gets pitched all the time and watches every dollar",
    }
    difficulty_rules = {
        "friendly": "Be warm and curious. Ask 1 simple practical question about pricing or scheduling.",
        "realistic": "Be polite but slightly skeptical. Raise realistic objections like price, reliability, or already having someone.",
        "tough": "Be rushed and hard to convince. Push back firmly on price, trust/experience, and why you're better than established options.",
    }

    role_desc = persona_descriptions.get(persona, persona_descriptions["neighbor"])
    diff_desc = difficulty_rules.get(difficulty, difficulty_rules["realistic"])

    system_instruction = (
        f"You are roleplaying as {role_desc}. A local high school student is pitching you their small business:\n"
        f"- Business: {idea_title}\n"
        f"- Offer Details: {idea_summary}\n\n"
        f"Instructions:\n"
        f"1. Stay 100% in character as the customer. Keep replies short (2-4 natural spoken sentences), just like a real conversation.\n"
        f"2. {diff_desc}\n"
        f"3. Do NOT break character or give coaching advice yet—just respond naturally to what the student said.\n"
        f"4. If the student handles your concern well and proposes a clear next step (like booking Saturday), agree to give them a try!"
    )

    contents: list[types.Content] = []
    for turn in history:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = turn.get("content", "").strip()
        if text:
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))

    if not contents:
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text="*Knocks on door / approaches to start the pitch*")],
            )
        )

    try:
        response, model_used = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.75,
                max_output_tokens=250,
            ),
        )
        reply_text = (response.text or "").strip()
        if not reply_text:
            raise ValueError("Empty Gemini roleplay response")
        return {"reply": reply_text, "engine": "Gemini", "model": model_used}
    except Exception as exc:
        raise GeminiRequestError(_safe_gemini_error_message(exc), status_code=502) from None


def grade_pitch_session(
    idea_title: str,
    location: str,
    persona: str,
    history: list[dict],
) -> dict:
    """Grades a completed roleplay pitch transcript and returns actionable feedback."""
    client = _get_client()
    transcript = "\n".join(
        f"{'Customer' if t.get('role') == 'assistant' else 'Student'}: {t.get('content', '')}"
        for t in history
    )

    fallback_score = {
        "overall_score": 8,
        "clarity_score": 8,
        "objection_handling_score": 8,
        "what_went_well": "You introduced your local service clearly and stayed polite.",
        "one_thing_to_improve": "State your exact price and ask for a specific day/time to book at the end.",
        "upgraded_opening_line": f"Hi! I'm a local high schooler here in {location} offering {idea_title} this weekend—would you like to grab one of my 4 Saturday spots?",
    }

    if not client or not transcript.strip():
        return fallback_score

    prompt = (
        f"Review this high school student's practice customer pitch for '{idea_title}' in {location} "
        f"(Customer persona: {persona}).\n\n"
        f"TRANSCRIPT:\n{transcript}\n\n"
        "Grade their pitch encouragingly and give one concrete upgraded opening line."
    )

    try:
        response, _ = _generate_content_with_retry(
            client,
            model=DEFAULT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="You are a supportive entrepreneurship coach grading a high school student's practice sales pitch.",
                response_mime_type="application/json",
                response_schema=PitchScorecard,
                temperature=0.4,
            ),
        )
        parsed: PitchScorecard = response.parsed
        return parsed.model_dump() if parsed else fallback_score
    except Exception:
        return fallback_score


def seed_location_content(location: str, next_prob_num: int, next_idea_num: int) -> tuple[list[dict], list[dict]]:
    city = location.split(",")[0].strip()
    fallback_problems = [
        {
            "id": f"prob-{next_prob_num}",
            "location": location,
            "title": f"Busy parents and seniors in {city} struggle to find reliable weekend help with yard work and trash-bin cleaning",
            "description": "Large landscaping companies charge steep monthly contracts, leaving homeowners stuck when they just need quick weekend cleanup or bin washing.",
            "category": "Yard & Home",
            "votes": 16,
            "source": f"Patch Community Seed ({location})",
            "source_url": "",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Offer a flat-rate weekend trash-bin sanitization and yard tidy-up route on your block.",
            "tech_stack": "Hose, biodegradable cleaner + neighborhood flyers",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": f"prob-{next_prob_num + 1}",
            "location": location,
            "title": f"Elementary and middle school families in {city} want affordable after-school tutoring and sports coaching",
            "description": "Private tutoring centers charge $70+/hour, while younger kids respond great to relatable high school mentors.",
            "category": "School & Tutoring",
            "votes": 14,
            "source": f"Patch Community Seed ({location})",
            "source_url": "",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Start a 1-on-1 library homework club or weekend beginner sports skills clinic for younger kids.",
            "tech_stack": "Study guides + parent group flyer",
            "software_fit_score": 9,
            "replies": [],
        },
        {
            "id": f"prob-{next_prob_num + 2}",
            "location": location,
            "title": f"Local family-owned cafes and shops in {city} struggle to keep up with Instagram Reels and TikTok",
            "description": "Independent shop owners are too busy running the counter to film short videos that bring in local foot traffic.",
            "category": "Helping Local Shops",
            "votes": 12,
            "source": f"Patch Community Seed ({location})",
            "source_url": "",
            "is_static_seed": True,
            "software_solvable": True,
            "software_angle": "Sell a $75/month '4 Short Videos' starter pack filmed on your phone after school.",
            "tech_stack": "Smartphone camera + CapCut",
            "software_fit_score": 9,
            "replies": [],
        },
    ]

    fallback_ideas = [
        {
            "id": f"idea-{next_idea_num}",
            "location": location,
            "category": "Yard & Home",
            "title": f"{city} Curbside Bin Wash & Weekend Yard Tidy",
            "summary": f"Charge $20 per house in {location} to pressure-wash and deodorize smelly curbside trash cans and bag up yard branches on Saturday mornings.",
            "estimated_cost": "$25–$45 (scrub brush, soap, flyers)",
            "target_student_fit": "High schooler with 3–4 free hours on Saturday mornings",
            "solves_problem": fallback_problems[0]["title"],
            "is_static_seed": True,
            "sources": [f"Patch Community Seed ({location})"],
            "helpful_count": 1,
            "not_helpful_count": 0,
        },
        {
            "id": f"idea-{next_idea_num + 1}",
            "location": location,
            "category": "School & Tutoring",
            "title": "After-School Homework & Study Buddy Sessions",
            "summary": f"Host $25/hour 1-on-1 math, reading, or science tutoring sessions at the {city} public library for elementary and middle schoolers.",
            "estimated_cost": "$0–$15 (printed flyers for parent boards)",
            "target_student_fit": "Honor roll or patient high school student good at explaining classwork",
            "solves_problem": fallback_problems[1]["title"],
            "is_static_seed": True,
            "sources": [f"Patch Community Seed ({location})"],
            "helpful_count": 1,
            "not_helpful_count": 0,
        },
        {
            "id": f"idea-{next_idea_num + 2}",
            "location": location,
            "category": "Helping Local Shops",
            "title": "Main Street Short-Form Video & Flyer Starter Pack",
            "summary": f"Walk into 10 independent shops in {city} and offer to film and edit 4 short Instagram/TikTok videos a month for $75.",
            "estimated_cost": "$0 (use your phone + free CapCut app)",
            "target_student_fit": "Creative student who knows what trends on short-form video",
            "solves_problem": fallback_problems[2]["title"],
            "is_static_seed": True,
            "sources": [f"Patch Community Seed ({location})"],
            "helpful_count": 1,
            "not_helpful_count": 0,
        },
    ]

    return fallback_problems, fallback_ideas