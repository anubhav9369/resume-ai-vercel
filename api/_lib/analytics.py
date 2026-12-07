# api/_lib/analytics.py — near-verbatim port of src/analytics.py
#
# Changes vs the original (all flagged in the audit):
# 1. make_llm_client() moved here from chatbot.py's copy; reads
#    GEMINI_API_KEY (switched from Groq 2026-12-08, see chatbot.py).
# 2. get_resume_analysis() no longer leaks the raw exception text into
#    ats_feedback (original returned str(e) to the UI). It now returns
#    a generic message. The fallback dict shape is unchanged.
# 3. JSON extraction is more robust: after stripping code fences it
#    also looks for the first {...} / [...] span, so prose around the
#    JSON no longer forces the fallback. Happy-path behaviour is
#    unchanged.
import json

import openai

from .prompts import resume_summary_prompt, interview_questions_prompt
from .chatbot import make_llm_client as make_groq_client

__all__ = ["get_resume_analysis", "get_interview_questions", "make_groq_client"]


def _extract_json(raw: str):
    """Parse LLM output as JSON, tolerating fences and surrounding prose."""
    raw = raw.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Fall back to the first {...} or [...] span in the text.
    for opener, closer in (("{", "}"), ("[", "]")):
        start = raw.find(opener)
        end = raw.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("No JSON object found in model output")


def get_resume_analysis(resume_text: str, client: openai.OpenAI) -> dict:
    """
    Run full resume analysis — summary, ATS score, strengths, gaps, roles.
    Returns structured dict. Falls back to empty dict on any error.
    """
    try:
        messages = resume_summary_prompt(resume_text)
        response = client.chat.completions.create(
            model="gemini-3.5-flash-lite",
            messages=messages,
            temperature=0.2,
            max_tokens=800,
        )
        raw = response.choices[0].message.content.strip()
        return _extract_json(raw)
    except Exception:
        return {
            "headline": "Analysis unavailable",
            "summary": "",
            "top_strengths": [],
            "areas_for_improvement": [],
            "best_fit_roles": [],
            "ats_score": 0,
            "ats_feedback": "The analysis could not be completed. Please try again.",
        }


def get_interview_questions(resume_text: str, role: str, client: openai.OpenAI) -> list:
    """Generate targeted interview questions for a given role."""
    try:
        messages = interview_questions_prompt(resume_text, role)
        response = client.chat.completions.create(
            model="gemini-3.5-flash-lite",
            messages=messages,
            temperature=0.4,
            max_tokens=1000,
        )
        raw = response.choices[0].message.content.strip()
        result = _extract_json(raw)
        return result if isinstance(result, list) else []
    except Exception:
        return []
