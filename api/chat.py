# api/chat.py — POST /api/chat
# Body: {resume_text, strategy, history: [{role, content}], question}
# Returns: {answer, meta: {tokens_in, tokens_out, latency_ms,
#   cost_usd (estimated), cost_estimated, strategy}}
# One Gemini call. Stateless: history arrives with every request.
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from http.server import BaseHTTPRequestHandler

from _lib.chatbot import ResumeChatbot
from _lib.http import (
    MAX_QUESTION_CHARS,
    read_json,
    send_error,
    send_json,
    validate_resume_text,
    VALID_STRATEGIES,
)


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        data = read_json(self)
        resume_text = data.get("resume_text", "")
        strategy = data.get("strategy", "few_shot")
        question = data.get("question", "")
        history = data.get("history", [])

        if strategy not in VALID_STRATEGIES:
            strategy = "few_shot"

        err = validate_resume_text(resume_text)
        if err:
            send_error(self, 400, err)
            return
        if not isinstance(question, str) or not question.strip():
            send_error(self, 400, "No question provided.")
            return
        if len(question) > MAX_QUESTION_CHARS:
            send_error(self, 400, "Question is too long (max 1,000 characters).")
            return
        if not isinstance(history, list):
            history = []
        # Only keep well-formed turns, cap at the last 20 (10 exchanges).
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in history[-20:]
            if isinstance(m, dict)
            and m.get("role") in ("user", "assistant")
            and isinstance(m.get("content"), str)
        ]

        try:
            bot = ResumeChatbot(resume_text=resume_text, strategy=strategy)
        except Exception:
            send_error(self, 500, "The AI service is not configured.")
            return

        try:
            answer, log = bot.chat(question, history=history)
        except Exception:
            send_error(self, 502, "The AI service did not respond. Please try again.")
            return

        send_json(self, 200, {"answer": answer, "meta": log.to_dict()})

    def do_GET(self):
        send_json(self, 200, {"ok": True, "endpoint": "chat"})
