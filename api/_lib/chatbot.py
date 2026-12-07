# api/_lib/chatbot.py — stateless port of src/chatbot.py
#
# Original: ResumeChatbot held a live ResumeLoader, an OpenAI client,
# a tiktoken encoder, self.history and self.logs in Streamlit
# session_state. Vercel serverless functions are stateless, so this
# version is constructed per request from resume TEXT (via
# ResumeLoader.from_text) and takes `history` as an argument to
# chat() instead of holding it across requests. All other logic —
# section-aware context, strategy prompts, history trimming, token
# counting, model / temperature / max_tokens, and the cost formula —
# is unchanged from the original.
import os
import time
from dataclasses import dataclass

import httpx
import tiktoken
import openai

from .loader import ResumeLoader
from .prompts import STRATEGIES

# tiktoken downloads its BPE encoding on first use; point the cache at
# the only writable directory on Vercel serverless.
os.environ.setdefault("TIKTOKEN_CACHE_DIR", "/tmp")


@dataclass
class CallLog:
    """Records metadata for every LLM call — used by benchmark harness."""
    strategy: str
    question: str
    answer: str
    tokens_in: int
    tokens_out: int
    latency_ms: float
    cost_usd: float

    def to_dict(self) -> dict:
        return {
            "strategy": self.strategy,
            "question": self.question,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "latency_ms": self.latency_ms,
            # NOTE: cost is an ESTIMATE at Gemini 2.5 Flash-Lite rates
            # (see below); the frontend labels it so.
            "cost_usd": self.cost_usd,
            "cost_estimated": True,
        }


def make_llm_client() -> openai.OpenAI:
    """OpenAI SDK pointed at Google's Gemini OpenAI-compatible endpoint.

    Key read server-side only from GEMINI_API_KEY — the same key the
    MediSimplify app uses. (Switched from Groq 2026-12-08: Groq retired
    llama-3.1-8b-instant on 2026-08-16, so every Groq call 404'd.)
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    # trust_env=False: the OpenAI client must not pick up host proxy
    # variables — a malformed NO_PROXY entry (e.g. bracketed IPv6) makes
    # httpx raise InvalidURL at client construction, which would drop
    # the request instead of returning a clean error.
    return openai.OpenAI(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key=api_key,
        http_client=httpx.Client(trust_env=False, timeout=30.0),
    )


make_groq_client = make_llm_client  # backwards-compat alias


class ResumeChatbot:
    """Multi-turn resume Q&A chatbot (stateless)."""

    # Cost constants: Gemini 2.5 Flash-Lite list prices
    # ($0.10 in / $0.40 out per 1M tokens). Every figure derived from
    # them is labelled "estimated" in the API response and the UI.
    PRICE_IN = 0.10 / 1_000_000   # $0.10 per 1M input tokens
    PRICE_OUT = 0.40 / 1_000_000  # $0.40 per 1M output tokens

    def __init__(
        self,
        resume_text: str,
        model: str = "gemini-2.5-flash-lite",
        strategy: str = "few_shot",
        max_context_tokens: int = 4000,
        client: openai.OpenAI | None = None,
    ):
        self.model = model
        self.strategy = strategy
        self.max_context_tokens = max_context_tokens
        self.resume = ResumeLoader.from_text(resume_text)
        self.client = client or make_groq_client()
        self.enc = tiktoken.get_encoding("cl100k_base")

    def count_tokens(self, text: str) -> int:
        """Count tokens in a string."""
        return len(self.enc.encode(text))

    def _trim_history(self, history: list[dict]) -> list[dict]:
        """Return a trimmed version of history that fits the token budget.

        Always keeps the most recent turns — drops oldest first.
        """
        if not history:
            return []

        kept = []
        token_count = 0
        budget = self.max_context_tokens - 800  # Reserve 800 for system + context

        for msg in reversed(history):
            msg_tokens = self.count_tokens(msg["content"])
            if token_count + msg_tokens > budget:
                break
            kept.insert(0, msg)
            token_count += msg_tokens

        return kept

    def chat(self, question: str, history: list[dict] | None = None) -> tuple[str, CallLog]:
        """Send a message and get a response. Returns (answer, log)."""
        history = history or []

        # Get smart context for this question
        context = self.resume.get_context_for_question(question)

        # Build prompt using the chosen strategy
        prompt_fn = STRATEGIES[self.strategy]
        messages = prompt_fn(context, question)

        # Inject trimmed conversation history AFTER system message
        trimmed_history = self._trim_history(history)
        if trimmed_history:
            messages = [messages[0]] + trimmed_history + [messages[-1]]

        # Count input tokens
        full_prompt = " ".join(m["content"] for m in messages)
        tokens_in = self.count_tokens(full_prompt)

        # Call the API
        start = time.perf_counter()
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.1,  # Low temperature = more consistent, factual
            max_tokens=500,
        )
        latency_ms = (time.perf_counter() - start) * 1000

        answer = response.choices[0].message.content
        tokens_out = response.usage.completion_tokens

        # Calculate cost (estimated — see PRICE_IN/PRICE_OUT note above)
        cost = (tokens_in * self.PRICE_IN) + (tokens_out * self.PRICE_OUT)

        log = CallLog(
            strategy=self.strategy,
            question=question,
            answer=answer,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            cost_usd=cost,
        )
        return answer, log
