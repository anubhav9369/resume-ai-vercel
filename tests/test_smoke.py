"""Smoke tests for the ResumeAI Vercel port. No network, no real key.

Run:  /tmp/resume-ai-venv/bin/python -m pytest tests/test_smoke.py -q
   or /tmp/resume-ai-venv/bin/python tests/test_smoke.py
Covers: loader.from_text + section parsing, prompts (verbatim behaviour),
stateless chatbot with a fake LLM client, analytics JSON extraction +
fallback, PDF text extraction, and the HTTP handlers' validation paths.
Live Groq calls are NOT tested here (no key in this environment).
"""
import base64
import io
import json
import os
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

from _lib.analytics import _extract_json, get_interview_questions, get_resume_analysis
from _lib.chatbot import ResumeChatbot
from _lib.http import extract_pdf_text
from _lib.loader import ResumeLoader
from _lib.prompts import STRATEGIES, STRATEGY_INFO

SAMPLE = open(os.path.join(os.path.dirname(__file__), "..", "data", "sample_resume.txt")).read()


class FakeUsage:
    completion_tokens = 42


class FakeChoice:
    def __init__(self, content):
        self.message = type("M", (), {"content": content})()


class FakeResponse:
    def __init__(self, content):
        self.choices = [FakeChoice(content)]
        self.usage = FakeUsage()


class FakeCompletions:
    def __init__(self, content):
        self._content = content
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return FakeResponse(self._content)


class FakeClient:
    """Stands in for openai.OpenAI pointed at Groq."""

    def __init__(self, content):
        self.chat = type("C", (), {"completions": FakeCompletions(content)})()


def make_pdf_bytes(text: str) -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


class TestLoader(unittest.TestCase):
    def test_from_text_sections(self):
        loader = ResumeLoader.from_text(SAMPLE)
        self.assertEqual(
            list(loader.sections.keys()),
            ["header", "summary", "experience", "education", "skills"],
        )
        self.assertIn("TechCorp", loader.get_section("experience"))

    def test_context_selector(self):
        loader = ResumeLoader.from_text(SAMPLE)
        ctx = loader.get_context_for_question("What skills does the candidate have?")
        self.assertIn("Python", ctx)
        self.assertIn("John Doe", ctx)  # header always included


class TestPrompts(unittest.TestCase):
    def test_strategies(self):
        self.assertEqual(set(STRATEGIES), {"zero_shot", "few_shot", "chain_of_thought"})
        self.assertEqual(STRATEGY_INFO["few_shot"]["color"], "#3b82f6")
        msgs = STRATEGIES["few_shot"]("ctx", "What skills?")
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("<resume>", msgs[1]["content"])


class TestChatbot(unittest.TestCase):
    def test_chat_stateless_with_history(self):
        client = FakeClient("The candidate knows Python.")
        bot = ResumeChatbot(resume_text=SAMPLE, strategy="few_shot", client=client)
        answer, log = bot.chat(
            "What skills?",
            history=[{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}],
        )
        self.assertEqual(answer, "The candidate knows Python.")
        self.assertEqual(log.tokens_out, 42)
        self.assertGreater(log.tokens_in, 0)
        self.assertGreater(log.latency_ms, 0)
        # Cost formula at Gemini 2.5 Flash-Lite rates ($0.10 in / $0.40 out).
        self.assertAlmostEqual(
            log.cost_usd, log.tokens_in * 0.10 / 1_000_000 + 42 * 0.40 / 1_000_000
        )
        call = client.chat.completions.calls[0]
        self.assertEqual(call["model"], "gemini-2.5-flash-lite")
        self.assertEqual(call["temperature"], 0.1)
        self.assertEqual(call["max_tokens"], 500)
        # History was injected between system and user messages.
        roles = [m["role"] for m in call["messages"]]
        self.assertEqual(roles, ["system", "user", "assistant", "user"])

    def test_chat_no_history(self):
        client = FakeClient("Answer.")
        bot = ResumeChatbot(resume_text=SAMPLE, strategy="zero_shot", client=client)
        answer, _ = bot.chat("Summarize.")
        self.assertEqual(answer, "Answer.")


class TestAnalytics(unittest.TestCase):
    ANALYSIS_JSON = json.dumps({
        "headline": "Data Scientist",
        "summary": "Three years of ML experience.",
        "top_strengths": ["Python", "NLP", "PyTorch"],
        "areas_for_improvement": ["Cloud", "Leadership", "MLOps"],
        "best_fit_roles": ["Data Scientist", "ML Engineer", "NLP Engineer"],
        "ats_score": 82,
        "ats_feedback": "Strong technical profile.",
    })

    def test_extract_json_fences_and_prose(self):
        self.assertEqual(_extract_json("```json\n" + self.ANALYSIS_JSON + "\n```")["ats_score"], 82)
        self.assertEqual(
            _extract_json("Here is the analysis: " + self.ANALYSIS_JSON + " Hope that helps.")["ats_score"],
            82,
        )

    def test_get_resume_analysis(self):
        out = get_resume_analysis(SAMPLE, FakeClient(self.ANALYSIS_JSON))
        self.assertEqual(out["ats_score"], 82)
        self.assertEqual(len(out["best_fit_roles"]), 3)

    def test_get_resume_analysis_fallback_is_generic(self):
        out = get_resume_analysis(SAMPLE, FakeClient("not json at all {{{"))
        self.assertEqual(out["ats_score"], 0)
        self.assertEqual(out["headline"], "Analysis unavailable")
        # Original leaked str(e) into ats_feedback; the port must not.
        self.assertNotIn("JSON", out["ats_feedback"])
        self.assertNotIn("Traceback", out["ats_feedback"])

    def test_get_interview_questions(self):
        qs = get_interview_questions(
            SAMPLE, "AI Engineer",
            FakeClient('[{"question": "Q1?", "reason": "R", "strong_answer_hints": "H"}]'),
        )
        self.assertEqual(len(qs), 1)
        self.assertEqual(qs[0]["question"], "Q1?")

    def test_get_interview_questions_failure_returns_empty(self):
        self.assertEqual(get_interview_questions(SAMPLE, "AI Engineer", FakeClient("garbage")), [])


class TestPdf(unittest.TestCase):
    def test_extract_pdf_text(self):
        pdf = make_pdf_bytes("John Doe\nData Scientist")
        text = extract_pdf_text(pdf)
        self.assertIn("John Doe", text)


class TestHandlers(unittest.TestCase):
    """Spin up the real handler classes on localhost. Groq calls fail
    (dummy key, no network to api.groq.com in this sandbox) so /api/analyze
    exercises the generic-fallback path; validation paths are exact."""

    @classmethod
    def setUpClass(cls):
        os.environ["GEMINI_API_KEY"] = "dummy-key-for-local-test"
        import analyze
        import chat
        import interview

        cls.servers = []
        for handler_cls, port in ((analyze.handler, 18711), (chat.handler, 18712), (interview.handler, 18713)):
            srv = ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            cls.servers.append(srv)

    @classmethod
    def tearDownClass(cls):
        for srv in cls.servers:
            srv.shutdown()
            srv.server_close()

    def _post(self, port, path, body, ctype="application/json"):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=body, method="POST",
            headers={"Content-Type": ctype},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_analyze_text_fallback(self):
        status, data = self._post(18711, "/", json.dumps({"text": SAMPLE, "strategy": "few_shot"}).encode())
        self.assertEqual(status, 200)
        self.assertEqual(data["word_count"], len(SAMPLE.split()))
        self.assertEqual(data["analysis"]["headline"], "Analysis unavailable")

    def test_analyze_pdf_multipart_fallback(self):
        pdf = make_pdf_bytes("John Doe\nData Scientist")
        boundary = "----testboundary"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"strategy\"\r\n\r\nfew_shot\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"pdf\"; filename=\"r.pdf\"\r\n"
            f"Content-Type: application/pdf\r\n\r\n"
        ).encode() + pdf + f"\r\n--{boundary}--\r\n".encode()
        status, data = self._post(18711, "/", body, f"multipart/form-data; boundary={boundary}")
        self.assertEqual(status, 200)
        self.assertIn("John Doe", data["resume_text"])

    def test_analyze_empty_rejected(self):
        status, data = self._post(18711, "/", json.dumps({"text": "  "}).encode())
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_chat_missing_key_path(self):
        # No valid key + no network: handler must return a clean 502,
        # never a traceback.
        status, data = self._post(
            18712, "/", json.dumps({"resume_text": SAMPLE, "question": "What skills?"}).encode()
        )
        self.assertEqual(status, 502)
        self.assertIn("error", data)

    def test_chat_validation(self):
        status, _ = self._post(18712, "/", json.dumps({"resume_text": SAMPLE, "question": ""}).encode())
        self.assertEqual(status, 400)

    def test_interview_fallback_empty(self):
        status, data = self._post(
            18713, "/", json.dumps({"resume_text": SAMPLE, "role": "AI Engineer"}).encode()
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["questions"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
