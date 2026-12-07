# ResumeAI — Vercel version

Intelligent Resume Analyzer: upload a PDF resume (or paste text), pick an
AI strategy, get an ATS score, strengths/gaps, best-fit roles, a chat
interface over the resume, and generated interview questions.

Model: **LLaMA 3.1 8B Instant via Groq** (`llama-3.1-8b-instant`).
Ported from the Streamlit app in
[`anubhav9369/resume-ai-chatbot`](https://github.com/anubhav9369/resume-ai-chatbot)
— same prompts, same section parser, same model/temperatures/token caps.
See `BUILD_LOG.md` for the full porting notes and test results.

## Architecture

- **Frontend** — Next.js 14 (App Router, TypeScript) in `app/`. Dark theme
  ported from the Streamlit app's CSS. All state lives in the browser
  (React state); the server is stateless.
- **API** — Vercel Python serverless functions in `api/`:
  - `POST /api/analyze` — PDF upload (multipart / raw PDF / base64 JSON)
    or `{text, strategy}` → `{resume_text, word_count, strategy, analysis}`
  - `POST /api/chat` — `{resume_text, strategy, history, question}` →
    `{answer, meta}` (tokens in/out, latency, estimated cost)
  - `POST /api/interview` — `{resume_text, role}` → `{questions}`
  - Shared logic in `api/_lib/`: `prompts.py` (verbatim copy of the
    original), `loader.py` (+ `from_text` factory), `chatbot.py`
    (stateless refactor), `analytics.py`, `http.py` (request helpers).
- **Limits** — PDFs ≤ 4 MB (Vercel request bodies cap at ~4.5 MB);
  resume text ≤ 50,000 chars; questions ≤ 1,000 chars.
  `vercel.json` sets `maxDuration: 60` for the API functions (a
  Chain-of-Thought call took 8.5 s in the original benchmark, so the
  Hobby 10 s limit is too tight — this needs a Pro plan).

## Environment variables

Set in Vercel Project Settings → Environment Variables (Production +
Preview). Never in code.

| Variable | Value |
|---|---|
| `GROQ_API_KEY` | Your Groq API key (the original app read the same key from a variable named `OPENAI_API_KEY`; that name still works as a fallback) |

## Local development

```bash
# Frontend
npm install
npm run dev          # http://localhost:3000

# Python API tests (no key needed — Groq is mocked)
python3 -m venv /tmp/resume-ai-venv
/tmp/resume-ai-venv/bin/pip install -r api/requirements.txt
/tmp/resume-ai-venv/bin/python tests/test_smoke.py
```

To test the API routes against live Groq locally, set `GROQ_API_KEY` and
run the handler files with any WSGI-free HTTP server, or deploy a preview
(see below). Live Groq calls were **not** tested in this build (no key in
the build environment).

## Deploy

```bash
vercel deploy        # preview
vercel --prod        # production
```

Then, only after verifying the live Vercel URL end-to-end (real PDF,
all 3 strategies, chat + interview), update the portfolio
(`portfoli0` repo, `project.html` `PROJECTS["resume-ai"]`): change
`visit` to the new Vercel URL, replace `"Streamlit"` in `tech` with
`"Next.js"` / `"Vercel"`, and fix the "How It Works" snippet — the
current one invents `score_ats()` / `best_fit_roles()` functions that
don't exist (ATS/roles come from the LLM JSON in `get_resume_analysis`).

## Known notes (carried over from the audit)

- **Cost figures are estimates, not Groq prices.** The original cost
  formula uses GPT-4o-mini rates ($0.15/$0.60 per 1M tokens) for a Groq
  LLaMA model. The UI labels every cost "est." — do not present the
  numbers as Groq costs.
- **No auth / rate limiting yet.** Anyone with the URL can spend Groq
  quota. Add per-IP rate limiting before publicising the link, and set
  a usage alert/limit in the Groq dashboard.
- The section parser matches headers by exact line only (e.g. "Work
  Experience" won't section) — same behaviour as the original.
- `src/functions.py` from the original was dropped (dead code that
  hard-coded `gpt-4o-mini`, which doesn't exist on Groq).
- The stray literal `git add .` text in the original navbar was not
  copied over.
