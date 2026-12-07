# ResumeAI — Vercel Build Log

- **Date:** 2026-12-07
- **Source:** `anubhav9369/resume-ai-chatbot` (main, commit `8f7c948`),
  cloned to `/tmp/resume-ai-audit`. Built with the user's explicit
  approval (2026-12-07 16:38 IST) after an automated safety check had
  flagged the source.
- **Plan followed:** `~/workspace/streamlit-to-vercel/audits/resume-ai.md` §7.
- **Status:** Built and verified locally. **NOT deployed, NOT pushed.**
  Deploy is blocked on a Groq API key + a Vercel project (see §4).

## 1. Files created

```
resume-ai-vercel/
├── app/
│   ├── layout.tsx          # metadata + font/CSS shell
│   ├── page.tsx            # full UI: upload → dashboard (chat + interview tabs)
│   └── globals.css         # dark theme ported from Streamlit app.py CSS
├── api/
│   ├── analyze.py          # POST /api/analyze (PDF multipart/raw/base64, or JSON text)
│   ├── chat.py             # POST /api/chat (stateless, history in request)
│   ├── interview.py        # POST /api/interview
│   ├── requirements.txt    # pinned: openai==1.102.0, httpx==0.29.0,
│   │                       #   tiktoken==0.11.0, PyMuPDF==1.26.5
│   └── _lib/
│       ├── prompts.py      # VERBATIM copy of src/prompts.py (diff: identical)
│       ├── loader.py       # src/loader.py + from_text() factory only
│       ├── chatbot.py      # stateless refactor (history passed to chat())
│       ├── analytics.py    # near-verbatim; generic error feedback;
│       │                   #   robust JSON extraction (fences + prose span)
│       └── http.py         # shared request/response + multipart helpers
├── public/sample_resume.txt  # "Try a sample resume" button (data/sample_resume.txt)
├── data/sample_resume.txt
├── tests/test_smoke.py     # 17 tests, mocked Groq client, no key needed
├── package.json / tsconfig.json / next.config.js
├── vercel.json             # api/*.py maxDuration 60
├── .env.example            # GROQ_API_KEY placeholder only
├── .gitignore
├── README.md
└── BUILD_LOG.md            # this file
```

## 2. Decisions / deviations from the audit plan

- **prompts.py is byte-identical** to the original (`diff` clean).
  loader.py differs only by the added `from_text()` classmethod.
- **chatbot.py is stateless:** `ResumeChatbot(resume_text=..., strategy=...)`,
  `chat(question, history=[...])` returns `(answer, CallLog)`. The
  `/tmp/uploaded_resume.txt` hack is gone. Model, temperatures,
  max_tokens (chat 0.1/500, analysis 0.2/800, interview 0.4/1000),
  4000-token history budget and the cost formula are unchanged.
- **Cost labelled "estimated"** in the API (`cost_estimated: true`) and
  the UI ("Total Cost (est.)" + footnote). The formula still uses the
  original GPT-4o-mini rates — it is not Groq pricing.
- **analytics.py:** `_extract_json()` now also finds the first `{...}` /
  `[...]` span when the model wraps JSON in prose (strict improvement,
  happy path unchanged). `get_resume_analysis()` fallback no longer
  leaks `str(e)` into `ats_feedback`.
- **Dead code dropped:** `src/functions.py` (hard-coded `gpt-4o-mini`).
  `pandas` / `rich` / `pytest` / `streamlit` / `python-dotenv` dropped
  from the serverless bundle. Python dep footprint ≈ 75 MB installed
  (PyMuPDF 60 MB is the bulk) — well under Vercel's 250 MB limit.
- **Groq client hardening (found by testing):** the sandbox's proxy env
  vars make httpx raise `InvalidURL` at client construction (it chokes
  on bracketed IPv6 in `NO_PROXY`). `make_groq_client()` now builds the
  client with `httpx.Client(trust_env=False, timeout=30.0)`, and all
  three handlers catch any client-construction exception → clean 500
  instead of a dropped connection.
- **Frontend:** single `page.tsx` (upload view + dashboard) rather than
  five separate component files — same UI, fewer moving parts. The 6
  suggested questions are now real clickable buttons (display-only divs
  in the original). The stray `git add .` navbar text was not copied.
  `messages.length / 2` fixed to `Math.floor(...)` (JS has no `//`).
- **PDF upload:** multipart parsing uses stdlib `email` only (no extra
  dep). Also accepts raw `application/pdf` and base64 JSON.
- **No rate limiting / auth added yet** — flagged as a follow-up in the
  README (same exposure as the Streamlit app).

## 3. Test results (all local, 2026-12-07)

| Check | Result |
|---|---|
| `tests/test_smoke.py` (17 tests) | **PASS** — loader sections/context, prompts, stateless chat with fake Groq client (history injection order, model/temp/tokens, cost formula), analytics JSON extraction + generic fallback, interview Qs, PDF extraction via PyMuPDF, HTTP handlers over localhost (multipart PDF → 200, text → 200 with fallback analysis, empty text → 400, chat without live Groq → clean 502, interview fallback → `[]`) |
| `tsc --noEmit` | PASS |
| `npm run build` (Next 14.2.18) | PASS — `/` 5.22 kB, first load 92.3 kB |
| `python -m py_compile api/**/*.py` | PASS |
| `vercel.json` parses | PASS |
| No hardcoded keys in repo (grep) | PASS — only `GROQ_API_KEY` / `OPENAI_API_KEY` names + placeholder |
| No stray `git add .` | PASS |

**Not tested (needs a Groq key):** live Groq calls, end-to-end
PDF → analysis → chat → interview against the real API, cold-start
latency, Vercel bundle size at deploy time, and the 60 s `maxDuration`
behaviour (needs a Pro plan — Hobby caps at 10 s).

## 4. What is still needed to deploy

1. **Create the Vercel project** from this folder
   (`vercel deploy` / `vercel --prod`, or import the repo on GitHub
   first — the code has NOT been pushed anywhere).
2. **Set `GROQ_API_KEY`** in Vercel Project Settings → Environment
   Variables (Production + Preview). The key lives in the Streamlit
   app's secrets today; it must be copied by the user (never in chat).
   `OPENAI_API_KEY` works as a fallback name.
3. **Verify live, end-to-end:** real PDF upload, all 3 strategies,
   chat with history, interview generation, and a slow CoT call (watch
   the 10 s vs 60 s timeout — confirm the Vercel plan is Pro if
   `maxDuration: 60` is to apply).
4. **Only then** update the portfolio (`portfoli0` `project.html`
   `PROJECTS["resume-ai"]`): `visit` → new Vercel URL, `tech`
   `"Streamlit"` → `"Next.js"` / `"Vercel"`, fix the "How It Works"
   snippet (see README).
5. **Follow-ups (not blockers):** per-IP rate limiting on `/api/*`,
   Groq usage alert/limit, and deciding whether to keep the Streamlit
   app live as a fallback for a week after cutover.
