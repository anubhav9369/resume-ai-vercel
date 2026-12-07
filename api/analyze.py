# api/analyze.py — POST /api/analyze
# Body: multipart PDF upload, raw application/pdf, or JSON
#   {text, strategy} / {pdf_base64, strategy}
# Returns: {resume_text, word_count, strategy, analysis}
# One Gemini call (analysis). Same model/temperature/tokens as Streamlit.
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from http.server import BaseHTTPRequestHandler

from _lib.analytics import get_resume_analysis, make_groq_client
from _lib.http import (
    decode_pdf_input,
    extract_pdf_text,
    parse_multipart_pdf,
    read_body,
    read_json,
    send_error,
    send_json,
    validate_resume_text,
    VALID_STRATEGIES,
)


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        content_type = self.headers.get("Content-Type", "")
        strategy = "few_shot"
        resume_text = None

        if content_type.startswith("multipart/"):
            body = read_body(self)
            pdf_bytes, fields = parse_multipart_pdf(self, body)
            strategy = fields.get("strategy", "few_shot")
            if pdf_bytes is None:
                send_error(self, 400, "No PDF file found in the upload.")
                return
            if len(pdf_bytes) > 4 * 1024 * 1024:
                send_error(self, 400, "PDF is too large (max 4 MB).")
                return
            try:
                resume_text = extract_pdf_text(pdf_bytes)
            except Exception:
                send_error(self, 400, "Could not read that PDF file.")
                return
        elif content_type.startswith("application/pdf"):
            pdf_bytes, err = decode_pdf_input(self)
            if err:
                send_error(self, 400, err)
                return
            try:
                resume_text = extract_pdf_text(pdf_bytes)
            except Exception:
                send_error(self, 400, "Could not read that PDF file.")
                return
        else:
            data = read_json(self)
            strategy = data.get("strategy", "few_shot")
            if data.get("pdf_base64"):
                # Body was already consumed by read_json above; decode
                # the base64 PDF from the parsed JSON directly.
                import base64

                try:
                    pdf_bytes = base64.b64decode(data["pdf_base64"], validate=True)
                except Exception:
                    send_error(self, 400, "Invalid base64 PDF data.")
                    return
                if len(pdf_bytes) > 4 * 1024 * 1024:
                    send_error(self, 400, "PDF is too large (max 4 MB).")
                    return
                try:
                    resume_text = extract_pdf_text(pdf_bytes)
                except Exception:
                    send_error(self, 400, "Could not read that PDF file.")
                    return
            else:
                resume_text = data.get("text", "")

        if strategy not in VALID_STRATEGIES:
            strategy = "few_shot"

        err = validate_resume_text(resume_text)
        if err:
            send_error(self, 400, err)
            return

        try:
            client = make_groq_client()
        except Exception:
            send_error(self, 500, "The AI service is not configured.")
            return

        analysis = get_resume_analysis(resume_text, client)
        send_json(self, 200, {
            "resume_text": resume_text,
            "word_count": len(resume_text.split()),
            "strategy": strategy,
            "analysis": analysis,
        })

    def do_GET(self):
        send_json(self, 200, {"ok": True, "endpoint": "analyze"})
