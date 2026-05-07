from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import List, Optional
from pathlib import Path
import random
from uuid import uuid4
import os
import json
import hashlib
import urllib.parse
import urllib.request
import google.generativeai as genai
from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from database import engine, get_db, Base
from models import User, DuoQuestSession

# Load environment variables
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

# Create the database tables
Base.metadata.create_all(bind=engine)


def ensure_sqlite_user_columns():
    """Add new columns to SQLite `users` if the DB was created before they existed."""
    try:
        insp = inspect(engine)
        if "users" not in insp.get_table_names():
            return
        cols = {c["name"] for c in insp.get_columns("users")}
        with engine.begin() as conn:
            if "display_name" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN display_name VARCHAR"))
            if "password_hash" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR"))
    except Exception:
        pass


def hash_password(raw: str) -> str:
    return hashlib.sha256(f"novaquest::{raw}".encode("utf-8")).hexdigest()


ensure_sqlite_user_columns()

app = FastAPI(
    title="Nova Quest Backend API",
    description="Backend for the Gamified AI-driven Learning Platform",
    version="0.1.0"
)

# Enable CORS for all origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_text_gemini_model_name():
    """Return the first available Gemini model name that supports text generation."""
    try:
        models = [
            m.name for m in genai.list_models()
            if hasattr(m, "supported_generation_methods")
            and "generateContent" in m.supported_generation_methods
            and "tts" not in m.name.lower()
            and "audio" not in m.name.lower()
        ]
        return models[0] if models else None
    except Exception:
        return None

class YouTubeSearchRequest(BaseModel):
    query: str
    prefer_channel: bool = Field(default=False, description="Search for a video first, then fallback to channels if no video is found.")

class ClassesSearchRequest(BaseModel):
    # Backwards/UX-friendly compatibility with other endpoints that send {subject, mode}.
    query: str | None = None
    subject: str | None = None
    mode: str | None = None
    prefer_channel: bool = Field(default=False, description="Prefer a channel when available.")

class YouTubeRedirectResponse(BaseModel):
    redirect_url: str
    result_type: str
    title: str | None = None


def normalize_text(text: str) -> str:
    return " ".join(
        part for part in ''.join(ch.lower() if ch.isalnum() or ch.isspace() else ' ' for ch in text).split()
    )


def fetch_json(url: str):
    with urllib.request.urlopen(url) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_youtube_redirect_for_query(raw_query: str, prefer_channel: bool = False):
    if not YOUTUBE_API_KEY:
        raise HTTPException(status_code=500, detail="YOUTUBE_API_KEY not configured in .env file.")

    query = urllib.parse.quote_plus(raw_query)
    channel_info = None
    video_info = None

    try:
        channel_search_url = (
            f"https://www.googleapis.com/youtube/v3/search?part=snippet&q={query}&type=channel&maxResults=1&key={YOUTUBE_API_KEY}"
        )
        channel_data = fetch_json(channel_search_url)
        if channel_data.get("items"):
            item = channel_data["items"][0]
            channel_id = item["id"].get("channelId")
            title = item["snippet"].get("title")
            if channel_id:
                channel_info = {
                    "url": f"https://www.youtube.com/channel/{channel_id}",
                    "title": title,
                    "type": "channel"
                }
    except Exception:
        pass

    try:
        video_search_url = (
            f"https://www.googleapis.com/youtube/v3/search?part=snippet&q={query}&type=video&maxResults=1&key={YOUTUBE_API_KEY}"
        )
        video_data = fetch_json(video_search_url)
        if video_data.get("items"):
            item = video_data["items"][0]
            video_id = item["id"].get("videoId")
            title = item["snippet"].get("title")
            if video_id:
                video_info = {
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                    "title": title,
                    "type": "video"
                }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"YouTube search failed: {e}")

    if channel_info and (prefer_channel or looks_like_channel_query(raw_query, channel_info["title"])):
        return channel_info

    if video_info:
        return video_info

    return {
        "url": f"https://www.youtube.com/results?search_query={query}",
        "title": None,
        "type": "search"
    }

def looks_like_channel_query(query: str, channel_title: str) -> bool:
    norm_query = normalize_text(query)
    norm_title = normalize_text(channel_title)
    return (
        norm_query and norm_title and (
            norm_query == norm_title or
            norm_query in norm_title or
            norm_title in norm_query
        )
    )

@app.post("/api/classes/search", response_model=YouTubeRedirectResponse, tags=["Classes"])
async def search_youtube_class(request: ClassesSearchRequest):
    """
    Searches YouTube for a channel or video based on the subject or channel name.
    Returns a redirect URL that the frontend can open.
    """
    raw_query = (request.query or request.subject or "").strip()
    if not raw_query:
        raise HTTPException(status_code=422, detail="Provide 'query' (or 'subject') in request body.")

    if not YOUTUBE_API_KEY:
        query = urllib.parse.quote_plus(raw_query or "learning")
        return YouTubeRedirectResponse(
            redirect_url=f"https://www.youtube.com/results?search_query={query}",
            result_type="search",
            title="YouTube search (API key missing)"
        )

    result = get_youtube_redirect_for_query(raw_query, prefer_channel=request.prefer_channel)
    return YouTubeRedirectResponse(
        redirect_url=result["url"],
        result_type=result["type"],
        title=result["title"]
    )

# ==========================================
# 1. Lore-Based Learning Models & Endpoints
# ==========================================
class LoreTranslationRequest(BaseModel):
    concept: str
    hobby: str

class LoreTranslationResponse(BaseModel):
    original_concept: str
    metaphor: str
    explanation: str
    key_points: List[str] = Field(default_factory=list)
    example: str = ""
    common_misconceptions: List[str] = Field(default_factory=list)
    quick_check: List[str] = Field(default_factory=list)

@app.post("/api/lore/translate", response_model=LoreTranslationResponse, tags=["Lore-Based Learning"])
async def translate_concept_to_lore(request: LoreTranslationRequest):
    """
    Converts abstract academic concepts into metaphors based on a user's favorite hobbies.
    Falls back to a mock response if no compatible Gemini model is available.
    """
    def _rich_fallback() -> LoreTranslationResponse:
        concept = (request.concept or "this topic").strip()
        hobby = (request.hobby or "a familiar hobby").strip()
        return LoreTranslationResponse(
            original_concept=concept,
            metaphor=(
                f"Think of “{concept}” like mastering the core loop of “{hobby}”: "
                "you have inputs, constraints, a strategy, and feedback that improves your next attempt."
            ),
            explanation=(
                f"Here’s the bigger picture for “{concept}” using “{hobby}” as the story frame.\n\n"
                "1) What it is: Identify the main goal and the pieces involved.\n"
                "2) Why it matters: Explain what changes when the concept is applied.\n"
                "3) How it works: Describe the key steps or cause→effect chain.\n"
                "4) How to spot it: Give a simple rule of thumb for recognizing it in problems.\n\n"
                f"If you add `GEMINI_API_KEY` in `.env`, NovaQuest will generate a deeper, more personalized lore explanation."
            ),
            key_points=[
                "Start with the definition in your own words (one sentence).",
                "Name the moving parts (variables, actors, steps, assumptions).",
                "Explain the cause→effect chain (what changes what, and why).",
                "Test your understanding with one example and one counterexample.",
            ],
            example=(
                f"Example prompt you can try: “Explain {concept} like I’m learning {hobby}. "
                "Give a concrete scenario and walk through it step-by-step.”"
            ),
            common_misconceptions=[
                "Confusing the label of the concept with what it actually does in a process.",
                "Memorizing a definition without being able to use it in an example.",
                "Assuming the concept always applies the same way in every context.",
            ],
            quick_check=[
                f"Can you explain {concept} in one sentence without jargon?",
                f"Can you give one real example and say why it is an example of {concept}?",
                f"What would make an example *not* count as {concept}?",
            ],
        )

    if not os.getenv("GEMINI_API_KEY"):
        return _rich_fallback()

    def _extract_first_json_object(text: str) -> str | None:
        # Gemini sometimes returns prose + JSON, or wraps JSON in ```json fences.
        cleaned = (text or "").strip()
        cleaned = cleaned.replace("```json", "```").strip()
        if "```" in cleaned:
            parts = cleaned.split("```")
            for p in parts:
                p = p.strip()
                if p.startswith("{") and p.endswith("}"):
                    return p
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            return cleaned[start : end + 1]
        return None

    prompt = f"""
    You are an imaginative learning coach. Transform this concept into a detailed lore-based explanation for a student who loves {request.hobby}.

    Return ONE JSON object (no markdown) with keys:
    - original_concept (string): exactly the concept as given
    - metaphor (string): a vivid analogy tied to the hobby
    - explanation (string): a *detailed* explanation (aim 250-500 words) that teaches the concept, includes a step-by-step walkthrough, and ends with a short summary
    - key_points (array of 4-7 strings): high-signal takeaways
    - example (string): one concrete example that applies the concept
    - common_misconceptions (array of 2-5 strings): common mistakes learners make
    - quick_check (array of 2-4 strings): short questions to self-test understanding

    Concept: {request.concept}
    """

    try:
        available_models = [
            m.name for m in genai.list_models()
            if hasattr(m, "supported_generation_methods")
            and "generateContent" in m.supported_generation_methods
            and "tts" not in m.name.lower()
            and "audio" not in m.name.lower()
        ]

        import json

        last_error: Exception | None = None
        for model_name in available_models:
            try:
                model = genai.GenerativeModel(model_name)
                response = model.generate_content(prompt)
                response_text = (getattr(response, "text", None) or "").strip()
                json_text = _extract_first_json_object(response_text)
                if not json_text:
                    raise ValueError("Model did not return a JSON object.")
                result = json.loads(json_text)
                original_concept = result.get("original_concept", request.concept)
                if not isinstance(original_concept, str) or "exactly as given" in original_concept.lower():
                    original_concept = request.concept
                metaphor = result.get(
                    "metaphor",
                    f"Understanding '{request.concept}' is exactly like the core mechanics of '{request.hobby}'.",
                )
                explanation = result.get(
                    "explanation",
                    f"In {request.hobby}, you have to manage resources and timing, much like how {request.concept} works in practice.",
                )
                key_points = result.get("key_points") if isinstance(result.get("key_points"), list) else []
                common_misconceptions = (
                    result.get("common_misconceptions") if isinstance(result.get("common_misconceptions"), list) else []
                )
                quick_check = result.get("quick_check") if isinstance(result.get("quick_check"), list) else []
                example = result.get("example", "")

                return LoreTranslationResponse(
                    original_concept=original_concept,
                    metaphor=str(metaphor),
                    explanation=str(explanation),
                    key_points=[str(x) for x in key_points if x],
                    example=str(example or ""),
                    common_misconceptions=[str(x) for x in common_misconceptions if x],
                    quick_check=[str(x) for x in quick_check if x],
                )
            except Exception as inner_e:
                last_error = inner_e
                lowered = str(inner_e).lower()
                if "api_key_invalid" in lowered or "api key not valid" in lowered:
                    break
                if "quota" in lowered or "429" in lowered:
                    continue
                continue
    except Exception:
        pass

    return _rich_fallback()


# ==========================================
# 2. Socratic Boss Battles Models & Endpoints
# ==========================================
class BossBattleArgument(BaseModel):
    user_id: str
    boss_id: str
    topic: str = Field(default="", description="Subject of the Socratic duel; the boss keeps the debate on this topic.")
    argument: str
    history: List[dict] = Field(default_factory=list, description="List of previous messages: [{'role': 'user'|'boss', 'text': '...'}, ...]")

class BossBattleResponse(BaseModel):
    boss_rebuttal: str
    boss_health_impact: int
    user_health_impact: int
    is_defeated: bool
    xp_gained: int
    total_xp: int
    current_level: int
    rank_title: str
    leveled_up: bool

@app.post("/api/socratic/battle", response_model=BossBattleResponse, tags=["Socratic Boss Battles"])
async def process_boss_battle_turn(turn: BossBattleArgument, db: Session = Depends(get_db)):
    """
    Evaluates the logical argument against the AI boss. Users must 'defeat' the boss using logic.
    """
    def _fallback_response(reason: str, rebuttal_override: str = None) -> BossBattleResponse:
        # Graceful fallback so the endpoint still works without a valid LLM key.
        # Heuristic scoring: longer/more detailed arguments score higher.
        argument_strength = max(1, min(10, (len((turn.argument or "").strip()) // 30) + 1))
        topic_note = (turn.topic or "").strip()
        topic_hint = f" On “{topic_note}”," if topic_note else ""
        rebuttal = rebuttal_override or (
            f"AI judge unavailable ({reason}).{topic_hint} "
            "Clarify your claim, define your terms, and give one concrete example or evidence."
        )

        boss_damage = argument_strength * 3 if argument_strength > 6 else 0
        user_damage = 0 if argument_strength > 6 else (10 - argument_strength) * 3

        user_record = db.query(User).filter(User.user_id == turn.user_id).first()
        xp_gained = argument_strength * 5
        leveled_up = False

        if user_record:
            user_record.experience_points += xp_gained
            xp_needed_for_next = user_record.level * 100

            if user_record.experience_points >= xp_needed_for_next:
                user_record.level += 1
                leveled_up = True

                if user_record.level < 5:
                    user_record.rank_title = "Initiate"
                elif user_record.level < 10:
                    user_record.rank_title = "Scholar"
                elif user_record.level < 15:
                    user_record.rank_title = "Adept"
                elif user_record.level < 20:
                    user_record.rank_title = "Master"
                elif user_record.level < 30:
                    user_record.rank_title = "Grandmaster"
                elif user_record.level < 50:
                    user_record.rank_title = "Sage"
                else:
                    user_record.rank_title = "Luminary"

            db.commit()
            total_xp = user_record.experience_points
            current_level = user_record.level
            rank_title = user_record.rank_title
        else:
            total_xp = xp_gained
            current_level = 1
            rank_title = "Initiate"

        return BossBattleResponse(
            boss_rebuttal=rebuttal,
            boss_health_impact=-boss_damage,
            user_health_impact=-user_damage,
            is_defeated=boss_damage > 25,
            xp_gained=xp_gained,
            total_xp=total_xp,
            current_level=current_level,
            rank_title=rank_title,
            leveled_up=leveled_up,
        )

    if not os.getenv("GEMINI_API_KEY"):
        return _fallback_response("missing GEMINI_API_KEY")
        
    try:
        # List available models and find one that supports generate_content
        available_models = [
            m.name for m in genai.list_models()
            if hasattr(m, "supported_generation_methods")
            and "generateContent" in m.supported_generation_methods
            and "tts" not in m.name.lower()
            and "audio" not in m.name.lower()
        ]
        
        if not available_models:
            return _fallback_response("no Gemini models available")

        topic_ctx = (turn.topic or "").strip()
        topic_block = (
            f"The student chose this topic for the duel: \"{topic_ctx}\". "
            "Every evaluation and rebuttal must stay grounded in this topic."
            if topic_ctx
            else "Infer the main topic from the student's statement and evaluate their reasoning about it."
        )
        
        history_block = ""
        if turn.history:
            history_text = "\n".join([f"{msg.get('role', 'user').upper()}: {msg.get('text', '')}" for msg in turn.history[-10:]])
            history_block = f"\n--- Previous Conversation History ---\n{history_text}\n-----------------------------------\n"

        prompt = f"""
        You are a strict Socratic AI teacher acting as a 'Boss' in an educational game.
        {topic_block}
        {history_block}
        The student's latest argument or answer: '{turn.argument}'.

        Evaluate the logical strength, clarity, and factual soundness of what they said with respect to the topic and the conversation history.
        Return ONLY a JSON response matching exactly this format (do not use markdown formatting or code blocks):
        {{
            "score": <integer between 1 and 10>,
            "rebuttal": "<a 1-2 sentence Socratic challenge or concession; reference the topic explicitly if one was given>"
        }}
        """
        
        response = None
        last_error = None
        good_models = ["gemini-2.5-flash", "gemini-1.5-flash", "gemini-1.5-pro"]
        for model_name in good_models:
            try:
                model = genai.GenerativeModel(model_name)
                response = model.generate_content(prompt)
                break
            except Exception as inner_e:
                last_error = inner_e
                error_text = str(inner_e).lower()
                if "quota" in error_text or "429" in error_text:
                    return _fallback_response("quota", rebuttal_override="The Boss is currently overwhelmed (API Rate Limit Exceeded). Please wait 30 seconds and submit your argument again.")
                if "response modalities" in error_text or "not supported" in error_text:
                    continue
                # If it's another error, keep trying other models
                continue
        
        if response is None:
            return _fallback_response(
                "AI evaluation unavailable"
                + (f": {last_error}" if last_error else "")
            )

        import json

        try:
            raw_text = (getattr(response, "text", None) or "").strip()
            start = raw_text.find("{")
            end = raw_text.rfind("}")
            if start != -1 and end != -1 and end > start:
                response_text = raw_text[start:end+1]
            else:
                response_text = raw_text
            result = json.loads(response_text)
        except Exception as e:
            return _fallback_response(f"unparseable AI response ({str(e)}). Raw text: {raw_text}")

        try:
            argument_strength = int(result.get("score", 5))
        except (TypeError, ValueError):
            argument_strength = 5
        rebuttal = result.get("rebuttal", "Interesting point. Tell me more.")
        if not isinstance(rebuttal, str):
            rebuttal = "Interesting point. Tell me more."
        
        if argument_strength > 6:
            boss_damage = argument_strength * 3
            user_damage = 0
        else:
            boss_damage = 0
            user_damage = (10 - argument_strength) * 3
            
        # Mature Progression & XP Logic
        user_record = db.query(User).filter(User.user_id == turn.user_id).first()
        xp_gained = argument_strength * 5
        leveled_up = False
        
        if user_record:
            user_record.experience_points += xp_gained
            xp_needed_for_next = user_record.level * 100
            
            if user_record.experience_points >= xp_needed_for_next:
                user_record.level += 1
                leveled_up = True
                
                # Update Mature Rank
                if user_record.level < 5:
                    user_record.rank_title = "Initiate"
                elif user_record.level < 10:
                    user_record.rank_title = "Scholar"
                elif user_record.level < 15:
                    user_record.rank_title = "Adept"
                elif user_record.level < 20:
                    user_record.rank_title = "Master"
                elif user_record.level < 30:
                    user_record.rank_title = "Grandmaster"
                elif user_record.level < 50:
                    user_record.rank_title = "Sage"
                else:
                    user_record.rank_title = "Luminary"
                    
            db.commit()
            total_xp = user_record.experience_points
            current_level = user_record.level
            rank_title = user_record.rank_title
        else:
            # Fallback if testing with an unregistered user_id
            total_xp = xp_gained
            current_level = 1
            rank_title = "Initiate"

        return BossBattleResponse(
            boss_rebuttal=rebuttal,
            boss_health_impact=-boss_damage,
            user_health_impact=-user_damage,
            is_defeated=boss_damage > 25,
            xp_gained=xp_gained,
            total_xp=total_xp,
            current_level=current_level,
            rank_title=rank_title,
            leveled_up=leveled_up
        )
    except Exception as e:
        error_text = str(e)
        lowered = error_text.lower()
        if "api_key_invalid" in lowered or "api key not valid" in lowered:
            return _fallback_response("invalid GEMINI_API_KEY")
        return _fallback_response("AI evaluation failed")


# ==========================================
# 3. Neuro-Adaptive Sprints Models & Endpoints
# ==========================================
class SprintTask(BaseModel):
    task_description: str
    complexity: int

class MicroQuest(BaseModel):
    id: str
    title: str
    description: str
    estimated_minutes: int
    visual_layout_mode: str 

class NeuroAdaptiveResponse(BaseModel):
    quests: List[MicroQuest]
    suggested_break_intervals: int

@app.post("/api/neuro-adaptive/breakdown", response_model=NeuroAdaptiveResponse, tags=["Neuro-Adaptive Sprints"])
async def breakdown_task_into_sprints(task: SprintTask):
    """
    Automatically breaks down a large task into 'Micro-Quests' and adapts the visual layout 
    to support focus for neurodivergent learners.
    """
    model_name = get_text_gemini_model_name()
    if model_name:
        prompt = f"""
        You are a neuro-adaptive learning coach. Break down this task into a strict chronological sequence of focused micro-quests
        that are easy to follow for a learner who benefits from structured, low-distraction work.
        Task description: "{task.task_description}"
        Use the provided complexity score of {task.complexity} to determine the number of steps and the pacing.
        Return ONLY valid JSON with keys: quests and suggested_break_intervals.
        quests should be a list of objects with id, title, description, estimated_minutes, and visual_layout_mode.
        CRITICAL: The quests MUST be in logical, chronological order. Prefix each 'title' with its step number (e.g., 'Step 1: [Title]', 'Step 2: [Title]').
        Make each description VERY actionable: start with a verb, include what to produce/check (a deliverable),
        and a short “how to do it” hint in the same description.
        suggested_break_intervals should be an integer number of minutes between focus segments.
        """
        try:
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(prompt)
            import json
            raw = (getattr(response, "text", None) or "").strip()
            
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end != -1 and end > start:
                response_text = raw[start:end+1]
            else:
                response_text = raw.strip()
                
                
            result = json.loads(response_text)
            quests = []
            for q in result.get("quests", []):
                if not isinstance(q, dict):
                    continue
                try:
                    em = int(q.get("estimated_minutes", 15))
                except (TypeError, ValueError):
                    em = 15
                quests.append(
                    MicroQuest(
                        id=str(q.get("id", "mq_1")),
                        title=str(q.get("title", "Focus step")),
                        description=str(q.get("description", "Complete this small, manageable step.")),
                        estimated_minutes=em,
                        visual_layout_mode=str(q.get("visual_layout_mode", "minimal_focus_mode")),
                    )
                )
            try:
                suggested_break_intervals = int(result.get("suggested_break_intervals", 25))
            except (TypeError, ValueError):
                suggested_break_intervals = 25
            if quests:
                return NeuroAdaptiveResponse(
                    quests=quests,
                    suggested_break_intervals=suggested_break_intervals,
                )
        except Exception as e:
            error_text = str(e).lower()
            if "quota" in error_text or "429" in error_text:
                return NeuroAdaptiveResponse(
                    quests=[MicroQuest(
                        id="mq_error",
                        title="API Rate Limit Exceeded",
                        description="Please wait about 30 seconds for the free tier quota to reset, then click 'Break It Down' again.",
                        estimated_minutes=1,
                        visual_layout_mode="minimal_focus_mode"
                    )],
                    suggested_break_intervals=0
                )
            pass

    # Generic fallback
    num_quests = max(2, task.complexity // 2)
    quests = []
    
    for i in range(num_quests):
        quests.append(
            MicroQuest(
                id=f"mq_{i+1}",
                title=f"Part {i+1} of your task",
                description=f"Focus solely on step {i+1} to build momentum. Don't worry about the rest yet.",
                estimated_minutes=15,
                visual_layout_mode="minimal_focus_mode" # Suggests frontend to hide clutter
            )
        )
        
    return NeuroAdaptiveResponse(
        quests=quests,
        suggested_break_intervals=25 # e.g., 25 mins work, 5 mins break
    )


# ==========================================
# 4. Duo-Quest Matchmaking Models & Endpoints
# ==========================================
class StudentProfile(BaseModel):
    user_id: str
    strong_topics: List[str]
    weak_topics: List[str]
    current_availability: bool
    cognitive_state: str = Field(default="neutral", description="E.g., 'focused', 'fatigued', 'flow_state'")

class MatchmakingResponse(BaseModel):
    matched_user_id: str
    shared_mission: str
    teaching_topic: str
    learning_topic: str
    match_score: int


class DuoSessionCreateRequest(BaseModel):
    user_a_id: str
    user_b_id: str
    shared_mission: str
    teaching_topic: str
    learning_topic: str


class DuoQuestion(BaseModel):
    round: int
    question: str
    options: List[str]


class DuoSessionStateResponse(BaseModel):
    session_id: str
    user_a_id: str
    user_b_id: str
    status: str
    shared_mission: str
    teaching_topic: str
    learning_topic: str
    score_a: int
    score_b: int
    current_question: Optional[DuoQuestion] = None
    last_feedback: str = ""


class DuoAnswerRequest(BaseModel):
    user_id: str
    selected_option: str


class DuoJoinRequest(BaseModel):
    user_id: str

class UserRegistrationResponse(BaseModel):
    message: str
    user_id: str


class AuthSignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=4, max_length=200)


class AuthLoginRequest(BaseModel):
    email: str
    password: str


class AuthUserResponse(BaseModel):
    user_id: str
    display_name: Optional[str] = None
    level: int
    experience_points: int
    rank_title: str
    strong_topics: List[str] = Field(default_factory=list)
    weak_topics: List[str] = Field(default_factory=list)


def _user_to_auth_response(u: User) -> AuthUserResponse:
    strong = [s.strip() for s in (u.strong_topics or "").split(",") if s.strip()]
    weak = [s.strip() for s in (u.weak_topics or "").split(",") if s.strip()]
    return AuthUserResponse(
        user_id=u.user_id,
        display_name=u.display_name,
        level=u.level,
        experience_points=u.experience_points,
        rank_title=u.rank_title,
        strong_topics=strong,
        weak_topics=weak,
    )


@app.post("/api/auth/signup", response_model=AuthUserResponse, tags=["Authentication"])
async def auth_signup(body: AuthSignupRequest, db: Session = Depends(get_db)):
    email_key = body.email.strip().lower()
    if not email_key or "@" not in email_key:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    if db.query(User).filter(User.user_id == email_key).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists.")
    db_user = User(
        user_id=email_key,
        display_name=body.name.strip(),
        password_hash=hash_password(body.password),
        strong_topics="Algorithms,Reading",
        weak_topics="Physics,Calculus",
        current_availability=True,
        cognitive_state="focused",
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return _user_to_auth_response(db_user)


@app.post("/api/auth/login", response_model=AuthUserResponse, tags=["Authentication"])
async def auth_login(body: AuthLoginRequest, db: Session = Depends(get_db)):
    email_key = body.email.strip().lower()
    user = db.query(User).filter(User.user_id == email_key).first()
    if not user or not user.password_hash or user.password_hash != hash_password(body.password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    return _user_to_auth_response(user)


@app.post("/api/users/register", response_model=UserRegistrationResponse, tags=["User Management"])
async def register_user(profile: StudentProfile, db: Session = Depends(get_db)):
    """
    Registers a new user on the platform, saving their strengths, weaknesses, and initial state.
    """
    # Check if user already exists
    existing_user = db.query(User).filter(User.user_id == profile.user_id).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="User ID already exists.")
        
    # Add to database
    db_user = User(
        user_id=profile.user_id,
        strong_topics=",".join(profile.strong_topics),
        weak_topics=",".join(profile.weak_topics),
        current_availability=profile.current_availability,
        cognitive_state=profile.cognitive_state
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    
    return UserRegistrationResponse(
        message="User registered successfully!",
        user_id=profile.user_id
    )

@app.post("/api/duo-quest/match", response_model=MatchmakingResponse, tags=["Duo-Quest Matchmaking"])
async def find_duo_match(profile: StudentProfile, db: Session = Depends(get_db)):
    """
    Collaboration engine that pairs students with complementary skills for peer-to-peer teaching missions,
    factoring in their cognitive state to ensure productive sessions.
    """
    if not profile.current_availability:
        raise HTTPException(status_code=400, detail="User is not currently available for matchmaking.")
        
    # Query database for available users
    available_users = db.query(User).filter(
        User.current_availability == True,
        User.user_id != profile.user_id
    ).all()
        
    best_match = None
    highest_score = -1
    
    for db_match in available_users:
        # Convert DB models back to StudentProfile structure for logic
        potential_match = StudentProfile(
            user_id=db_match.user_id,
            strong_topics=db_match.strong_topics.split(",") if db_match.strong_topics else [],
            weak_topics=db_match.weak_topics.split(",") if db_match.weak_topics else [],
            current_availability=db_match.current_availability,
            cognitive_state=db_match.cognitive_state
        )
        if potential_match.user_id == profile.user_id:
            continue
            
        score = 0
        
        # 1. Match Strengths and Weaknesses (Complementary)
        teaching_synergy = set(potential_match.strong_topics).intersection(set(profile.weak_topics))
        if teaching_synergy:
            score += 10 * len(teaching_synergy)
            
        learning_synergy = set(profile.strong_topics).intersection(set(potential_match.weak_topics))
        if learning_synergy:
            score += 10 * len(learning_synergy)
            
        # 2. Cognitive State Compatibility
        # Pair a 'fatigued' user with a 'focused' user for motivation, or two 'focused' users for high-intensity work.
        if profile.cognitive_state == "fatigued" and potential_match.cognitive_state in ["focused", "flow_state"]:
            score += 5  # Supportive pairing
        elif profile.cognitive_state in ["focused", "flow_state"] and potential_match.cognitive_state in ["focused", "flow_state"]:
            score += 8  # Power session
        elif profile.cognitive_state == "fatigued" and potential_match.cognitive_state == "fatigued":
            score -= 5  # Might not be productive
            
        if score > highest_score:
            highest_score = score
            best_match = potential_match

    if not best_match or highest_score <= 0:
        raise HTTPException(status_code=404, detail="No available users found for matchmaking. Try challenging a friend directly!")
    else:
        matched_id = best_match.user_id
        shared_learning = list(set(best_match.strong_topics).intersection(set(profile.weak_topics)))
        shared_teaching = list(set(profile.strong_topics).intersection(set(best_match.weak_topics)))
        
        learning_topic = shared_learning[0] if shared_learning else (profile.weak_topics[0] if profile.weak_topics else "Advanced Topics")
        teaching_topic = shared_teaching[0] if shared_teaching else (profile.strong_topics[0] if profile.strong_topics else "General Knowledge")
        shared_mission = f"The Great Exchange of {teaching_topic} & {learning_topic}"

        # Use Gemini to improve mission copy if available
        model_name = get_text_gemini_model_name()
        if model_name:
            try:
                model = genai.GenerativeModel(model_name)
                prompt = f"""
                You are a collaborative learning designer. Two learners are matched for peer teaching:
                Learner A: {profile.user_id}
                - Strong topics: {profile.strong_topics}
                - Weak topics: {profile.weak_topics}
                - Cognitive state: {profile.cognitive_state}

                Learner B: {best_match.user_id}
                - Strong topics: {best_match.strong_topics}
                - Weak topics: {best_match.weak_topics}
                - Cognitive state: {best_match.cognitive_state}

                Create a concise shared mission title, a teaching topic for A to lead, and a learning topic for A to improve.
                Return valid JSON with keys: shared_mission, teaching_topic, learning_topic, match_score.
                """
                response = model.generate_content(prompt)
                raw = (getattr(response, "text", None) or "").strip()
                response_text = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                import json
                ai_result = json.loads(response_text)

                shared_mission = ai_result.get("shared_mission", shared_mission)
                teaching_topic = ai_result.get("teaching_topic", teaching_topic)
                learning_topic = ai_result.get("learning_topic", learning_topic)
                try:
                    highest_score = int(ai_result.get("match_score", highest_score))
                except (TypeError, ValueError):
                    pass
            except Exception:
                pass

    return MatchmakingResponse(
        matched_user_id=matched_id,
        shared_mission=shared_mission,
        teaching_topic=teaching_topic,
        learning_topic=learning_topic,
        match_score=highest_score
    )


def _duo_make_question(topic: str, round_num: int) -> tuple[str, List[str], str]:
    """Return (question, options, correct_option). Pure fallback (no LLM)."""
    t = (topic or "the topic").strip()
    bank = [
        (
            f"Which option best describes the goal of learning {t}?",
            [
                f"To understand and apply {t} in problems",
                f"To memorize words about {t} without using it",
                "To avoid practicing and rely on guesses",
                "To skip feedback and keep repeating the same mistakes",
            ],
            0,
        ),
        (
            f"Which is the best first step when solving a question about {t}?",
            [
                f"Restate what the question is asking in your own words about {t}",
                "Jump straight to the final answer without reasoning",
                "Ignore the constraints and assumptions",
                "Use a random formula and hope it matches",
            ],
            0,
        ),
        (
            f"Which is a strong self-check for {t}?",
            [
                f"Give one example where {t} applies and one where it doesn't",
                "Only read the definition once",
                "Avoid examples because they are confusing",
                "Assume any result is correct if it looks neat",
            ],
            0,
        ),
        (
            f"When you get stuck on {t}, what is the most helpful move?",
            [
                "Try a smaller example and track each step",
                "Stop immediately and never revisit it",
                "Hide the mistake so you don't see it",
                "Change the question to something else entirely",
            ],
            0,
        ),
    ]
    q, opts, correct_idx = bank[round_num % len(bank)]
    zipped = list(zip(opts, range(len(opts))))
    rng = random.SystemRandom()
    rng.shuffle(zipped)
    options = [o for o, _ in zipped]
    new_correct_idx = [j for j, (_, old) in enumerate(zipped) if old == correct_idx][0]
    return q, options, options[new_correct_idx]


def _duo_get_state_payload(s: DuoQuestSession) -> dict:
    try:
        payload = json.loads(s.last_feedback or "{}")
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _duo_set_state_payload(s: DuoQuestSession, payload: dict) -> None:
    s.last_feedback = json.dumps(payload, ensure_ascii=False)


def _duo_build_state_response(s: DuoQuestSession, feedback_override: str | None = None) -> DuoSessionStateResponse:
    state = _duo_get_state_payload(s)
    current_question = None
    if s.status == "active" and state.get("question") and state.get("options"):
        current_question = DuoQuestion(
            round=int(state.get("round", 1)),
            question=str(state.get("question", "")),
            options=list(state.get("options", [])),
        )
    last_feedback = feedback_override if feedback_override is not None else str(state.get("last_feedback") or "")
    return DuoSessionStateResponse(
        session_id=s.session_id,
        user_a_id=s.user_a_id,
        user_b_id=s.user_b_id,
        status=s.status,
        shared_mission=s.shared_mission,
        teaching_topic=s.teaching_topic,
        learning_topic=s.learning_topic,
        score_a=s.score_a,
        score_b=s.score_b,
        current_question=current_question,
        last_feedback=last_feedback,
    )


@app.post("/api/duo-quest/session/create", response_model=DuoSessionStateResponse, tags=["Duo-Quest Sessions"])
async def duo_create_session(body: DuoSessionCreateRequest, db: Session = Depends(get_db)):
    session_id = str(uuid4())
    s = DuoQuestSession(
        session_id=session_id,
        user_a_id=body.user_a_id,
        user_b_id=body.user_b_id,
        shared_mission=body.shared_mission,
        teaching_topic=body.teaching_topic,
        learning_topic=body.learning_topic,
        status="active",
        score_a=0,
        score_b=0,
    )

    q, options, correct = _duo_make_question(body.learning_topic, round_num=1)
    _duo_set_state_payload(
        s,
        {
            "round": 1,
            "question": q,
            "options": options,
            "correct": correct,
            "max_rounds": 5,
            "joined": {body.user_a_id: True, body.user_b_id: False},
            "answers": {},
            "last_feedback": "Waiting for the invited player to join this session.",
        },
    )

    db.add(s)
    db.commit()
    db.refresh(s)

    return _duo_build_state_response(s)


@app.post("/api/duo-quest/session/{session_id}/join", response_model=DuoSessionStateResponse, tags=["Duo-Quest Sessions"])
async def duo_join_session(session_id: str, body: DuoJoinRequest, db: Session = Depends(get_db)):
    s = db.query(DuoQuestSession).filter(DuoQuestSession.session_id == session_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Session not found.")
    if s.status != "active":
        raise HTTPException(status_code=400, detail="Session is not active.")

    if body.user_id not in [s.user_a_id, s.user_b_id]:
        raise HTTPException(status_code=403, detail="You are not a participant in this session.")

    state = _duo_get_state_payload(s)
    joined = state.get("joined") if isinstance(state.get("joined"), dict) else {}
    joined[str(body.user_id)] = True
    state["joined"] = joined

    if joined.get(s.user_a_id) and joined.get(s.user_b_id):
        state["last_feedback"] = "Both players joined. Answer the question to earn points."
    else:
        state["last_feedback"] = "Joined. Waiting for the other player."

    _duo_set_state_payload(s, state)
    db.commit()
    db.refresh(s)
    return _duo_build_state_response(s)


@app.get("/api/duo-quest/session/{session_id}", response_model=DuoSessionStateResponse, tags=["Duo-Quest Sessions"])
async def duo_get_session(session_id: str, db: Session = Depends(get_db)):
    s = db.query(DuoQuestSession).filter(DuoQuestSession.session_id == session_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Session not found.")
    return _duo_build_state_response(s)


@app.post("/api/duo-quest/session/{session_id}/answer", response_model=DuoSessionStateResponse, tags=["Duo-Quest Sessions"])
async def duo_answer(session_id: str, body: DuoAnswerRequest, db: Session = Depends(get_db)):
    s = db.query(DuoQuestSession).filter(DuoQuestSession.session_id == session_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Session not found.")
    if s.status != "active":
        raise HTTPException(status_code=400, detail="Session is not active.")

    if body.user_id not in [s.user_a_id, s.user_b_id]:
        raise HTTPException(status_code=403, detail="You are not a participant in this session.")

    state = _duo_get_state_payload(s)
    round_num = int(state.get("round", 1))
    max_rounds = int(state.get("max_rounds", 5))
    correct = str(state.get("correct", ""))
    selected = (body.selected_option or "").strip()

    joined = state.get("joined") if isinstance(state.get("joined"), dict) else {}
    if not (joined.get(s.user_a_id) and joined.get(s.user_b_id)):
        state["last_feedback"] = "Both players must join before answering."
        _duo_set_state_payload(s, state)
        db.commit()
        db.refresh(s)
        return _duo_build_state_response(s)

    answers = state.get("answers") if isinstance(state.get("answers"), dict) else {}
    answers[str(body.user_id)] = selected
    state["answers"] = answers

    # If only one player answered, store and wait.
    if not (answers.get(s.user_a_id) and answers.get(s.user_b_id)):
        state["last_feedback"] = "Answer submitted. Waiting for the other player…"
        _duo_set_state_payload(s, state)
        db.commit()
        db.refresh(s)
        return _duo_build_state_response(s)

    # Both answered: score and advance.
    a_sel = str(answers.get(s.user_a_id, "")).strip()
    b_sel = str(answers.get(s.user_b_id, "")).strip()
    delta_a = 10 if a_sel and a_sel == correct else 0
    delta_b = 10 if b_sel and b_sel == correct else 0
    s.score_a = int(s.score_a or 0) + delta_a
    s.score_b = int(s.score_b or 0) + delta_b

    feedback = (
        f"{s.user_a_id}: {'+10' if delta_a else '+0'} · "
        f"{s.user_b_id}: {'+10' if delta_b else '+0'}. "
    )
    feedback += f"Correct answer: {correct}"

    # Next round
    if round_num >= max_rounds:
        s.status = "completed"
        state = {
            "round": round_num,
            "max_rounds": max_rounds,
            "completed": True,
            "joined": joined,
            "answers": {},
            "last_feedback": f"Session completed. {feedback}",
        }
        _duo_set_state_payload(s, state)
    else:
        next_round = round_num + 1
        q, options, next_correct = _duo_make_question(s.learning_topic, round_num=next_round)
        state = {
            "round": next_round,
            "question": q,
            "options": options,
            "correct": next_correct,
            "max_rounds": max_rounds,
            "joined": joined,
            "answers": {},
            "last_feedback": feedback,
        }
        _duo_set_state_payload(s, state)

    db.commit()
    db.refresh(s)
    return _duo_build_state_response(s)


SITE_DIR = Path(__file__).resolve().parent.parent / "FrontEnd"
if not SITE_DIR.is_dir():
    raise RuntimeError(
        f"FrontEnd folder not found at {SITE_DIR}. Expected NovaQuest/FrontEnd next to Backend/."
    )
app.mount("/", StaticFiles(directory=str(SITE_DIR), html=True), name="site")


if __name__ == "__main__":
    import uvicorn
    # To run this, install dependencies: pip install fastapi uvicorn pydantic
    # Then run: python nova.py
    uvicorn.run(app, host="0.0.0.0", port=8000)