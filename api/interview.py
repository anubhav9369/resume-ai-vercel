# api/interview.py — POST /api/interview
# Body: {resume_text, role}
# Returns: {questions: [{question, reason, strong_answer_hints}]}
# One Gemini call.
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from http.server import BaseHTTPRequestHandler

from _lib.analytics import get_interview_questions, make_groq_client
from _lib.http import read_json, send_error, send_json, validate_resume_text


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        data = read_json(self)
        resume_text = data.get("resume_text", "")
        role = data.get("role", "AI Engineer")
        if not isinstance(role, str) or not role.strip():
            role = "AI Engineer"
        role = role.strip()[:100]

        err = validate_resume_text(resume_text)
        if err:
            send_error(self, 400, err)
            return

        try:
            client = make_groq_client()
        except Exception:
            send_error(self, 500, "The AI service is not configured.")
            return

        questions = get_interview_questions(resume_text, role, client)
        send_json(self, 200, {"questions": questions, "role": role})

    def do_GET(self):
        send_json(self, 200, {"ok": True, "endpoint": "interview"})
