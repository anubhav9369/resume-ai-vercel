"use client";

import { useRef, useState } from "react";

// Strategy info — same labels, colours and copy as src/prompts.py
// STRATEGY_INFO in the original Streamlit app.
const STRATEGY_INFO: Record<
  string,
  { label: string; short: string; desc: string; badge: string; color: string }
> = {
  zero_shot: {
    label: "⚡ Zero-Shot",
    short: "Fast & Direct",
    desc: "Asks the question directly. Fastest and cheapest. Best for simple factual questions like 'What skills does this candidate have?'",
    badge: "Fastest • Cheapest",
    color: "#10b981",
  },
  few_shot: {
    label: "🎯 Few-Shot",
    short: "Balanced (Recommended)",
    desc: "Shows the AI 3 example answers first so it knows exactly what format and depth you expect. Best for most use cases.",
    badge: "Best Balance • Recommended",
    color: "#3b82f6",
  },
  chain_of_thought: {
    label: "🧩 Chain-of-Thought",
    short: "Deep & Detailed",
    desc: "Forces deep reasoning before answering. Best for complex questions like 'Is this candidate ready for a senior ML role?' or 'What skills are missing for this job?'",
    badge: "Most Thorough • Slightly Slower",
    color: "#8b5cf6",
  },
};

const SUGGESTED_QUESTIONS = [
  "Summarize this candidate's profile in 3 bullet points.",
  "What are the candidate's strongest technical skills?",
  "Would this candidate suit a senior AI/ML engineer role?",
  "What's missing from this resume for a data science role?",
  "Has the candidate worked on any NLP or GenAI projects?",
  "What is their highest level of education?",
];

const FEATURES = [
  ["📄", "PDF Upload", "Drop any resume PDF"],
  ["⚡", "3 AI Strategies", "Zero-shot to Chain-of-Thought"],
  ["📊", "ATS Scoring", "Resume quality analysis"],
  ["💬", "Deep Q&A", "Ask anything about the candidate"],
] as const;

type Analysis = {
  headline?: string;
  summary?: string;
  top_strengths?: string[];
  areas_for_improvement?: string[];
  best_fit_roles?: string[];
  ats_score?: number;
  ats_feedback?: string;
};

type ChatMeta = {
  tokens_in: number;
  tokens_out: number;
  latency_ms: number;
  cost_usd: number;
  cost_estimated?: boolean;
  strategy: string;
};

type ChatMsg = { role: "user" | "assistant"; content: string; meta?: ChatMeta };

type InterviewQ = {
  question: string;
  reason: string;
  strong_answer_hints: string;
};

function atsColor(score: number): string {
  if (score >= 75) return "#22c55e";
  if (score >= 50) return "#f59e0b";
  return "#ef4444";
}

function atsLabel(score: number): string {
  if (score >= 75) return "Strong";
  if (score >= 50) return "Average";
  return "Needs Work";
}

export default function Home() {
  const [inputMethod, setInputMethod] = useState<"pdf" | "text">("pdf");
  const [resumeText, setResumeText] = useState("");
  const [pdfName, setPdfName] = useState("");
  const [strategy, setStrategy] = useState("few_shot");
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState("");
  const [initialized, setInitialized] = useState(false);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [tab, setTab] = useState<"chat" | "interview">("chat");
  const [targetRole, setTargetRole] = useState("AI Engineer");
  const [interviewQs, setInterviewQs] = useState<InterviewQ[]>([]);
  const [interviewBusy, setInterviewBusy] = useState(false);
  const [stats, setStats] = useState({ calls: 0, tokensIn: 0, tokensOut: 0, latencyTotal: 0, costTotal: 0 });
  const fileRef = useRef<HTMLInputElement>(null);

  const info = STRATEGY_INFO[strategy];

  async function analyze(text: string, strat: string) {
    setAnalyzing(true);
    setError("");
    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, strategy: strat }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Analysis failed.");
      setResumeText(data.resume_text);
      setAnalysis(data.analysis);
      setMessages([]);
      setInterviewQs([]);
      setStats({ calls: 0, tokensIn: 0, tokensOut: 0, latencyTotal: 0, costTotal: 0 });
      setInitialized(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  }

  async function handlePdf(file: File) {
    if (file.size > 4 * 1024 * 1024) {
      setError("PDF is too large (max 4 MB).");
      return;
    }
    setError("");
    setPdfName(file.name);
    const form = new FormData();
    form.append("pdf", file);
    form.append("strategy", strategy);
    setAnalyzing(true);
    try {
      const res = await fetch("/api/analyze", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Analysis failed.");
      setResumeText(data.resume_text);
      setAnalysis(data.analysis);
      setMessages([]);
      setInterviewQs([]);
      setStats({ calls: 0, tokensIn: 0, tokensOut: 0, latencyTotal: 0, costTotal: 0 });
      setInitialized(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  }

  async function loadSample() {
    try {
      const res = await fetch("/sample_resume.txt");
      const text = await res.text();
      setInputMethod("text");
      setResumeText(text);
      setError("");
    } catch {
      setError("Could not load the sample resume.");
    }
  }

  async function askQuestion(question: string) {
    const q = question.trim();
    if (!q || chatBusy) return;
    const history = messages.map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, { role: "user", content: q }]);
    setChatInput("");
    setChatBusy(true);
    setError("");
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ resume_text: resumeText, strategy, history, question: q }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "The AI service did not respond.");
      setMessages((prev) => [...prev, { role: "assistant", content: data.answer, meta: data.meta }]);
      setStats((s) => ({
        calls: s.calls + 1,
        tokensIn: s.tokensIn + (data.meta?.tokens_in ?? 0),
        tokensOut: s.tokensOut + (data.meta?.tokens_out ?? 0),
        latencyTotal: s.latencyTotal + (data.meta?.latency_ms ?? 0),
        costTotal: s.costTotal + (data.meta?.cost_usd ?? 0),
      }));
    } catch (e) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: e instanceof Error ? e.message : "The AI service did not respond." },
      ]);
    } finally {
      setChatBusy(false);
    }
  }

  async function generateInterview() {
    setInterviewBusy(true);
    setError("");
    try {
      const res = await fetch("/api/interview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ resume_text: resumeText, role: targetRole }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not generate questions.");
      setInterviewQs(data.questions ?? []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate questions.");
    } finally {
      setInterviewBusy(false);
    }
  }

  function resetAll() {
    setInitialized(false);
    setAnalysis(null);
    setMessages([]);
    setInterviewQs([]);
    setResumeText("");
    setPdfName("");
    setError("");
    setStats({ calls: 0, tokensIn: 0, tokensOut: 0, latencyTotal: 0, costTotal: 0 });
  }

  const ats = analysis?.ats_score ?? 0;
  const atsC = atsColor(ats);

  return (
    <div>
      <div className="navbar">
        <div className="nav-logo">
          <span style={{ fontSize: 22 }}>🧠</span>
          <span>
            Resume<span style={{ color: "#3b82f6" }}>AI</span>
          </span>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <span className="nav-badge">Gemini 3.5 Flash-Lite</span>
        </div>
      </div>

      <div style={{ maxWidth: 1100, margin: "0 auto", padding: "24px 24px 64px" }}>
        {!initialized ? (
          <>
            <div style={{ textAlign: "center", padding: "24px 0 32px" }}>
              <div style={{ fontSize: 13, color: "#3b82f6", fontWeight: 600, letterSpacing: 2, textTransform: "uppercase", marginBottom: 12 }}>
                AI-Powered Resume Intelligence
              </div>
              <h1 style={{ fontSize: 42, fontWeight: 700, color: "#f1f5f9", margin: "0 0 12px", lineHeight: 1.2, letterSpacing: "-0.5px" }}>
                Understand Any Resume
                <br />
                <span style={{ background: "linear-gradient(135deg,#3b82f6,#8b5cf6)", WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent" }}>
                  Instantly
                </span>
              </h1>
              <p style={{ color: "#64748b", fontSize: 16, maxWidth: 480, margin: "0 auto" }}>
                Upload a PDF resume, choose your AI strategy, and get deep insights about any candidate in seconds.
              </p>
            </div>

            <div style={{ maxWidth: 640, margin: "0 auto" }}>
              <span className="section-label">📄 Resume Input</span>
              <div style={{ display: "flex", gap: 16, marginBottom: 12 }}>
                <label style={{ color: "#94a3b8", fontSize: 13, cursor: "pointer" }}>
                  <input type="radio" checked={inputMethod === "pdf"} onChange={() => setInputMethod("pdf")} /> 📎 Upload PDF
                </label>
                <label style={{ color: "#94a3b8", fontSize: 13, cursor: "pointer" }}>
                  <input type="radio" checked={inputMethod === "text"} onChange={() => setInputMethod("text")} /> ✏️ Paste Text
                </label>
                <button
                  type="button"
                  onClick={loadSample}
                  style={{ marginLeft: "auto", background: "none", border: "none", color: "#60a5fa", fontSize: 13, cursor: "pointer" }}
                >
                  Try a sample resume
                </button>
              </div>

              {inputMethod === "pdf" ? (
                <div className="upload-zone">
                  <input
                    ref={fileRef}
                    type="file"
                    accept=".pdf"
                    style={{ display: "none" }}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handlePdf(f);
                      e.target.value = "";
                    }}
                  />
                  <div style={{ fontSize: 32, marginBottom: 8 }}>📄</div>
                  <p style={{ color: "#94a3b8", fontSize: 14, margin: "0 0 16px" }}>
                    {pdfName ? `Selected: ${pdfName}` : "Drop a resume PDF here, or click to choose one (max 4 MB)."}
                  </p>
                  <button type="button" className="btn-secondary" style={{ width: "auto" }} onClick={() => fileRef.current?.click()}>
                    Choose PDF
                  </button>
                </div>
              ) : (
                <textarea
                  value={resumeText}
                  onChange={(e) => setResumeText(e.target.value)}
                  rows={8}
                  placeholder="Paste resume plain text here..."
                />
              )}

              <div style={{ height: 16 }} />
              <span className="section-label">🎯 AI Strategy</span>
              <select value={strategy} onChange={(e) => setStrategy(e.target.value)}>
                {Object.entries(STRATEGY_INFO).map(([key, v]) => (
                  <option key={key} value={key}>
                    {v.label} — {v.short}
                  </option>
                ))}
              </select>
              <div
                style={{
                  background: "#0a0f1e",
                  border: "1px solid #1e2d4a",
                  borderLeft: `3px solid ${info.color}`,
                  borderRadius: 8,
                  padding: "12px 16px",
                  margin: "8px 0 20px",
                }}
              >
                <div style={{ fontSize: 11, fontWeight: 700, color: info.color, letterSpacing: "0.8px", marginBottom: 4 }}>
                  {info.badge}
                </div>
                <div style={{ fontSize: 13, color: "#94a3b8", lineHeight: 1.5 }}>{info.desc}</div>
              </div>

              {error && (
                <div className="banner-error" style={{ marginBottom: 12 }}>
                  {error}
                </div>
              )}
              <button
                type="button"
                className="btn-primary"
                disabled={analyzing || !resumeText.trim()}
                onClick={() => void analyze(resumeText, strategy)}
              >
                {analyzing ? "Running AI analysis…" : "🚀 Analyze Resume"}
              </button>
            </div>

            <div style={{ height: 40 }} />
            <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 12 }}>
              {FEATURES.map(([icon, title, desc]) => (
                <div key={title} className="card" style={{ textAlign: "center", padding: 20 }}>
                  <div style={{ fontSize: 26, marginBottom: 8 }}>{icon}</div>
                  <div style={{ fontWeight: 600, color: "#e2e8f0", fontSize: 14, marginBottom: 4 }}>{title}</div>
                  <div style={{ color: "#475569", fontSize: 12 }}>{desc}</div>
                </div>
              ))}
            </div>
          </>
        ) : (
          <>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16 }}>
              <div style={{ fontSize: 20, fontWeight: 700, color: "#f1f5f9", padding: "4px 0 16px" }}>
                {analysis?.headline ?? "Candidate Resume"}
              </div>
              <button type="button" className="btn-secondary" style={{ width: "auto" }} onClick={resetAll}>
                ↩ New Resume
              </button>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "3fr 1fr", gap: 16 }}>
              <div>
                {analysis?.summary && (
                  <div className="card-accent" style={{ marginBottom: 16 }}>
                    <span className="section-label">Professional Summary</span>
                    <p style={{ color: "#cbd5e1", fontSize: 14, lineHeight: 1.7, margin: 0 }}>{analysis.summary}</p>
                  </div>
                )}
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
                  <div>
                    <span className="section-label">✅ Top Strengths</span>
                    {(analysis?.top_strengths ?? []).map((s) => (
                      <div key={s} className="strength-item">
                        ✓ {s}
                      </div>
                    ))}
                  </div>
                  <div>
                    <span className="section-label">⚠ Areas to Improve</span>
                    {(analysis?.areas_for_improvement ?? []).map((w) => (
                      <div key={w} className="weakness-item">
                        → {w}
                      </div>
                    ))}
                  </div>
                </div>
                {(analysis?.best_fit_roles?.length ?? 0) > 0 && (
                  <div style={{ marginTop: 12 }}>
                    <span className="section-label">🎯 Best-Fit Roles</span>
                    {(analysis?.best_fit_roles ?? []).map((r) => (
                      <span key={r} className="role-tag">
                        {r}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <div className="card" style={{ textAlign: "center", padding: "28px 16px" }}>
                  <span className="section-label">ATS Score</span>
                  <div
                    className="ats-ring"
                    style={{ background: `conic-gradient(${atsC} ${ats * 3.6}deg, #1e2d4a 0deg)` }}
                  >
                    <div
                      style={{
                        width: 76,
                        height: 76,
                        background: "#0f1520",
                        borderRadius: "50%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        flexDirection: "column",
                      }}
                    >
                      <span style={{ fontSize: 22, fontWeight: 800, color: atsC }}>{ats}</span>
                      <span style={{ fontSize: 9, color: "#475569" }}>/100</span>
                    </div>
                  </div>
                  <div style={{ color: atsC, fontWeight: 700, fontSize: 14, marginBottom: 8 }}>{atsLabel(ats)}</div>
                  <div style={{ fontSize: 12, color: "#475569", lineHeight: 1.5 }}>
                    {(analysis?.ats_feedback ?? "").slice(0, 120)}
                  </div>
                </div>

                {stats.calls > 0 && (
                  <div style={{ marginTop: 12 }}>
                    <span className="section-label">Session Stats</span>
                    <div style={{ display: "grid", gap: 8 }}>
                      <div className="metric">
                        <div className="metric-label">Queries</div>
                        <div className="metric-value">{stats.calls}</div>
                      </div>
                      <div className="metric">
                        <div className="metric-label">Avg Speed</div>
                        <div className="metric-value">{Math.round(stats.latencyTotal / stats.calls)}ms</div>
                      </div>
                      <div className="metric">
                        <div className="metric-label">Total Cost (est.)</div>
                        <div className="metric-value">${stats.costTotal.toFixed(5)}</div>
                      </div>
                    </div>
                    <p style={{ fontSize: 11, color: "#475569", lineHeight: 1.5 }}>
                      Cost is an estimate at Gemini 3.5 Flash-Lite rates.
                    </p>
                  </div>
                )}
              </div>
            </div>

            <hr style={{ borderColor: "#1e2d4a", margin: "20px 0" }} />

            <div className="tabs">
              <button type="button" className={tab === "chat" ? "active" : ""} onClick={() => setTab("chat")}>
                💬 Chat with Resume
              </button>
              <button type="button" className={tab === "interview" ? "active" : ""} onClick={() => setTab("interview")}>
                🎤 Interview Prep
              </button>
            </div>

            {tab === "chat" ? (
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "8px 0 16px" }}>
                  <span style={{ color: "#475569", fontSize: 13 }}>{`${Math.floor(messages.length / 2)} questions asked`}</span>
                  <span className="strategy-pill">
                    Strategy: <strong style={{ color: info.color }}>{info.label}</strong>
                  </span>
                </div>

                {messages.length === 0 && (
                  <>
                    <span className="section-label">💡 Suggested Questions</span>
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 4 }}>
                      {SUGGESTED_QUESTIONS.map((q) => (
                        <button key={q} type="button" className="q-suggestion" onClick={() => void askQuestion(q)}>
                          💬 {q}
                        </button>
                      ))}
                    </div>
                    <div style={{ height: 16 }} />
                  </>
                )}

                {messages.map((m, i) => (
                  <div key={i}>
                    <div style={{ fontSize: 12, color: "#64748b", marginBottom: 4 }}>
                      {m.role === "user" ? "🧑‍💻 You" : "🧠 ResumeAI"}
                    </div>
                    <div className={`chat-msg ${m.role === "user" ? "user" : ""}`}>{m.content}</div>
                    {m.role === "assistant" && m.meta && (
                      <details className="meta">
                        <summary>📊 Query metadata</summary>
                        <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 8, marginTop: 8 }}>
                          <div className="metric">
                            <div className="metric-label">Tokens In</div>
                            <div className="metric-value" style={{ fontSize: 16 }}>{m.meta.tokens_in}</div>
                          </div>
                          <div className="metric">
                            <div className="metric-label">Tokens Out</div>
                            <div className="metric-value" style={{ fontSize: 16 }}>{m.meta.tokens_out}</div>
                          </div>
                          <div className="metric">
                            <div className="metric-label">Latency</div>
                            <div className="metric-value" style={{ fontSize: 16 }}>{Math.round(m.meta.latency_ms)}ms</div>
                          </div>
                          <div className="metric">
                            <div className="metric-label">Cost (est.)</div>
                            <div className="metric-value" style={{ fontSize: 16 }}>${m.meta.cost_usd.toFixed(6)}</div>
                          </div>
                        </div>
                      </details>
                    )}
                  </div>
                ))}

                {error && (
                  <div className="banner-error" style={{ marginBottom: 12 }}>
                    {error}
                  </div>
                )}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void askQuestion(chatInput);
                  }}
                  style={{ display: "flex", gap: 8, marginTop: 8 }}
                >
                  <input
                    type="text"
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    placeholder="Ask anything about the candidate..."
                    disabled={chatBusy}
                  />
                  <button type="submit" className="btn-primary" style={{ width: "auto" }} disabled={chatBusy || !chatInput.trim()}>
                    {chatBusy ? "Analyzing…" : "Ask"}
                  </button>
                </form>
                {messages.length > 0 && (
                  <div style={{ height: 8 }} />
                )}
                {messages.length > 0 && (
                  <button type="button" className="btn-secondary" onClick={() => setMessages([])}>
                    🗑 Clear Chat
                  </button>
                )}
              </div>
            ) : (
              <div>
                <div style={{ display: "flex", gap: 12, alignItems: "flex-end" }}>
                  <div style={{ flex: 3 }}>
                    <label style={{ color: "#94a3b8", fontSize: 13, display: "block", marginBottom: 6 }}>Target Role</label>
                    <input
                      type="text"
                      value={targetRole}
                      onChange={(e) => setTargetRole(e.target.value)}
                      placeholder="e.g. Senior Data Scientist, ML Engineer, GenAI Engineer"
                    />
                  </div>
                  <div style={{ flex: 1 }}>
                    <button type="button" className="btn-primary" disabled={interviewBusy} onClick={() => void generateInterview()}>
                      {interviewBusy ? "Generating…" : "Generate Questions"}
                    </button>
                  </div>
                </div>

                {error && (
                  <div className="banner-error" style={{ marginTop: 12 }}>
                    {error}
                  </div>
                )}

                {interviewQs.length > 0 && (
                  <div style={{ margin: "16px 0 8px" }}>
                    <span className="section-label">
                      {interviewQs.length} Interview Questions for {targetRole}
                    </span>
                    {interviewQs.map((q, i) => (
                      <details key={i} className="meta">
                        <summary>
                          Q{i + 1}: {q.question?.slice(0, 80)}…
                        </summary>
                        <div className="iq-card">
                          <div style={{ fontSize: 15, fontWeight: 600, color: "#e2e8f0", marginBottom: 12 }}>{q.question}</div>
                          <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b", letterSpacing: "0.8px", marginBottom: 4 }}>
                            WHY WE ASK
                          </div>
                          <div style={{ fontSize: 13, color: "#94a3b8", lineHeight: 1.6, marginBottom: 12 }}>{q.reason}</div>
                          <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b", letterSpacing: "0.8px", marginBottom: 4 }}>
                            STRONG ANSWER INCLUDES
                          </div>
                          <div style={{ fontSize: 13, color: "#94a3b8", lineHeight: 1.6 }}>{q.strong_answer_hints}</div>
                        </div>
                      </details>
                    ))}
                  </div>
                )}
                {interviewQs.length === 0 && !interviewBusy && (
                  <p style={{ textAlign: "center", color: "#475569", fontSize: 14, marginTop: 32 }}>
                    🎤 Enter a target role and click Generate Questions
                  </p>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
