import { useState, useEffect, useRef, useCallback } from "react";
import { agents } from "./RobotCircle.jsx";
import { BrandLogo, NavIcon, PlatformIcon } from "./Brand.jsx";
import AuroraDeck from "./AuroraDeck.jsx";
import "./AuroraDeck.css";
import "./Workspace.css";

const API = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

// ── Nav definition ──────────────────────────────────────────────────────────
const navItems = [
  { label: "Workspace",      page: "workspace"      },
  { label: "AI Crew",        page: "aiCrew"         },
  { label: "Content Studio", page: "contentStudio"  },
  { label: "Publishing",     page: "publishing"     },
  { label: "Analytics",      page: "analytics"      },
  { label: "Settings",       page: "settings"       },
];

const quickStarts = [
  { platform: "LinkedIn",  title: "Create a LinkedIn Post",        platform_id: "linkedin"  },
  { platform: "Instagram", title: "Plan an Instagram Campaign",     platform_id: "instagram" },
  { icon: "Calendar",      title: "Build a Content Calendar",       platform_id: "linkedin"  },
  { icon: "Analytics",     title: "Analyze My Performance",         platform_id: "linkedin"  },
];

const crewOrder = [4, 5, 6, 0, 1, 2, 3];

const crewDescriptions = {
  Manager:       "Coordinates the content workflow",
  Researcher:    "Finds trends and supporting evidence",
  "Hook Writer": "Develops attention-focused openings",
  "Script Writer":"Drafts structured content",
  Designer:      "Plans visual direction",
  Publisher:     "Prepares approved publishing plans",
  Analyst:       "Reviews supplied performance data",
};

// Map graph stage names → display agent names
const STAGE_TO_AGENT = {
  manager:   "Manager",
  research:  "Researcher",
  hook:      "Hook Writer",
  script:    "Script Writer",
  design:    "Designer",
  approval:  "Publisher",
  publish:   "Publisher",
  analytics: "Analyst",
};

const PIPELINE_AGENTS = [
  { key: "manager",   label: "Manager"      },
  { key: "research",  label: "Researcher"   },
  { key: "hook",      label: "Hook Writer"  },
  { key: "script",    label: "Script Writer"},
  { key: "design",    label: "Designer"     },
  { key: "approval",  label: "Approval"     },
  { key: "publish",   label: "Publisher"    },
];

// ── SSE hook ─────────────────────────────────────────────────────────────────
function useSSE(campaignId, enabled) {
  const [events, setEvents]           = useState([]);
  const [stageStatus, setStageStatus] = useState({});
  const [awaitingApproval, setAwaitingApproval] = useState(null);
  const [isStreaming, setIsStreaming]  = useState(false);
  const [streamError, setStreamError] = useState(null);
  const retries   = useRef(0);
  const esRef     = useRef(null);
  const lastSeq   = useRef(0);
  const MAX_RETRY = 5;

  const connect = useCallback(() => {
    if (!campaignId || !enabled) return;
    if (esRef.current) esRef.current.close();

    const url = `${API}/api/campaigns/${campaignId}/events`;
    const es = new EventSource(url);
    esRef.current = es;
    setIsStreaming(true);
    setStreamError(null);

    es.onmessage = (e) => {
      let parsed;
      try { parsed = JSON.parse(e.data); } catch { return; }
      lastSeq.current = parsed.seq ?? lastSeq.current;

      setEvents((prev) => [...prev, { ...parsed, _ts: Date.now() }]);

      if (parsed.type === "stage" && parsed.data?.stage) {
        setStageStatus((prev) => ({
          ...prev,
          [parsed.data.stage]: parsed.data.status,
        }));
      }
      if (parsed.type === "interrupt") {
        setAwaitingApproval(parsed.data);
      }
      if (parsed.type === "done") {
        setIsStreaming(false);
        es.close();
      }
      if (parsed.type === "error") {
        setStreamError(parsed.data?.message || "Pipeline error");
        setIsStreaming(false);
        es.close();
      }
    };

    es.onerror = () => {
      es.close();
      setIsStreaming(false);
      if (retries.current < MAX_RETRY) {
        retries.current += 1;
        setStreamError(`Reconnecting… (attempt ${retries.current}/${MAX_RETRY})`);
        setTimeout(connect, 3000);
      } else {
        setStreamError("Could not connect to pipeline. Check the backend.");
      }
    };
  }, [campaignId, enabled]);

  useEffect(() => {
    if (enabled && campaignId) {
      retries.current = 0;
      connect();
    }
    return () => { esRef.current?.close(); };
  }, [campaignId, enabled, connect]);

  const reset = useCallback(() => {
    esRef.current?.close();
    setEvents([]);
    setStageStatus({});
    setAwaitingApproval(null);
    setIsStreaming(false);
    setStreamError(null);
    retries.current = 0;
  }, []);

  return { events, stageStatus, awaitingApproval, setAwaitingApproval, isStreaming, streamError, connect, reset };
}

// ── Root component ───────────────────────────────────────────────────────────
export default function Workspace({ onBack, campaign, onCampaignChange, onCampaignStarted, campaignId: externalCampaignId, sse: externalSse, onOpenStudio, onAICrew, onPublishing }) {
  const [page, setPage]               = useState("workspace");
  const [campaignId, setCampaignId]   = useState(null);
  const [threadId, setThreadId]       = useState(null);
  const [campaignState, setCampaignState] = useState({});
  const [notice, setNotice]           = useState("");
  const [platform, setPlatform]       = useState((campaign && campaign.platform) || "Instagram");
  const [prompt, setPrompt]           = useState("");
  const [sseEnabled, setSseEnabled]   = useState(false);
  const [isCreating, setIsCreating]   = useState(false);

  const sse = useSSE(campaignId, sseEnabled);

  // Fetch state when navigating to pages that need it
  useEffect(() => {
    if (campaignId && (page === "contentStudio" || page === "publishing" || page === "analytics")) {
      fetch(`${API}/api/campaigns/${campaignId}/state`)
        .then((r) => r.json())
        .then(setCampaignState)
        .catch(() => {});
    }
  }, [page, campaignId]);

  const navigate = (p) => setPage(p);

  const resetAll = () => {
    if (prompt.trim() && !window.confirm("Start a new project? Your current prompt will be cleared.")) return;
    setPrompt("");
    setPlatform("Instagram");
    setNotice("New project started.");
    setCampaignId(null);
    setThreadId(null);
    setCampaignState({});
    setSseEnabled(false);
    sse.reset();
    setPage("workspace");
  };

  const handleGenerate = async () => {
    if (!prompt.trim()) { setNotice("Add a content idea first."); return; }
    setIsCreating(true);
    setNotice("Creating campaign…");
    // Update shared campaign state so ContentStudio can read the prompt
    const brief = { prompt, platform };
    if (onCampaignChange) onCampaignChange(brief);
    try {
      const res = await fetch(`${API}/api/campaigns`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          topic: prompt,
          audience: "general audience",
          objective: "awareness",
          brand: "CONTENT OS",
          platform: platform.toLowerCase(),
          user_id: "creator",
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      // Tell App about the new campaign ID so SSE hook starts
      if (onCampaignStarted) onCampaignStarted(data.campaign_id, brief);
      setCampaignId(data.campaign_id);
      setThreadId(data.thread_id);
      sse.reset();
      setSseEnabled(true);
      // Navigate to Content Studio so user sees live pipeline output
      if (onOpenStudio) {
        onOpenStudio(brief);
      } else {
        setPage("progress");
      }
      setNotice("");
    } catch (err) {
      const message = err instanceof TypeError && err.message === "Failed to fetch"
        ? "API unreachable. Start the backend with `python server/run.py` and check /api/health."
        : String(err).slice(0, 80);
      setNotice(`Could not create campaign: ${message}`);
    } finally {
      setIsCreating(false);
    }
  };

  const handleQuickStart = (item) => {
    const ideas = {
      linkedin:  "Write an insightful LinkedIn post about ",
      instagram: "Plan a visual Instagram campaign about ",
    };
    const pid = item.platform_id || "linkedin";
    setPrompt((ideas[pid] || "Create content about ") + (prompt.trim() || "your topic"));
    if (item.platform) setPlatform(item.platform);
    setNotice(`${item.title} template loaded.`);
  };

  const handleDecision = async (action, reason = "") => {
    if (!campaignId) return;
    try {
      const res = await fetch(`${API}/api/campaigns/${campaignId}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, reason }),
      });
      const data = await res.json();
      sse.setAwaitingApproval(null);
      setNotice(`Decision sent: ${action}. Terminal: ${data.terminal_state || "pending"}`);
    } catch (err) {
      setNotice(`Decision failed: ${String(err).slice(0, 60)}`);
    }
  };

  // ── Page renderer ──────────────────────────────────────────────────────────
  return (
    <div className="ws-shell">
      <AuroraDeck />

      {/* Sidebar */}
      <aside className="ws-sidebar">
        <button className="ws-logo-btn" onClick={onBack} aria-label="Return to landing page">
          <BrandLogo tone="dark" />
        </button>

        <button className="ws-new-project" onClick={resetAll}>
          <span className="ws-new-project__plus">+</span> New Project
        </button>

        <nav className="ws-nav" aria-label="Workspace navigation">
          {navItems.map((item) => (
            <button
              key={item.label}
              className={`ws-nav__item${page === item.page ? " ws-nav__item--active" : ""}`}
              aria-current={page === item.page ? "page" : undefined}
          onClick={() => {
                if (item.page === "aiCrew" && onAICrew) return onAICrew();
                if (item.page === "contentStudio" && onOpenStudio) return onOpenStudio(campaign || { prompt, platform });
                navigate(item.page);
              }}
            >
              <NavIcon name={item.label} className="ws-nav__icon" />
              <span className="ws-nav__label">{item.label}</span>
            </button>
          ))}
        </nav>

        <button
          className="ws-crew-link"
          onClick={() => {
            if (campaignId) {
              setPage("progress");
            } else if (onAICrew) {
              onAICrew();
            } else {
              navigate("aiCrew");
            }
          }}
        >
          <span className="ws-crew-link__icon">⚡</span>
          <span className="ws-crew-link__text">
            <strong>{campaignId ? "AI Pipeline" : "Meet your AI Crew"}</strong>
            <small>{sse.isStreaming ? "Running…" : campaignId ? "View progress" : "Preview roster"}</small>
          </span>
          <span className="ws-crew-link__arrow">→</span>
        </button>
      </aside>

      {/* Main */}
      <main className="ws-main">
        {page === "workspace"      && <HomePage
          prompt={prompt} setPrompt={setPrompt}
          platform={platform} setPlatform={setPlatform}
          notice={notice} setNotice={setNotice}
          onGenerate={handleGenerate}
          onQuickStart={handleQuickStart}
          onNewProject={resetAll}
          isCreating={isCreating}
        />}
        {page === "progress"       && <ProgressPage
          campaignId={campaignId}
          threadId={threadId}
          sse={sse}
          onDecision={handleDecision}
          onRetry={() => { sse.reset(); setSseEnabled(true); }}
        />}
        {page === "aiCrew"         && <AiCrewPage />}
        {page === "contentStudio"  && <ContentStudioPage
          events={sse.events}
          campaignState={campaignState}
          awaitingApproval={sse.awaitingApproval}
          onDecision={handleDecision}
        />}
        {page === "publishing"     && <PublishingPage
          campaignId={campaignId}
          events={sse.events}
        />}
        {page === "analytics"      && <AnalyticsPage
          campaignId={campaignId}
          campaignState={campaignState}
          setNotice={setNotice}
        />}
        {page === "settings"       && <SettingsPage />}
      </main>

      {/* Roster sidebar */}
      <aside className="ws-roster">
        <div className="ws-roster__header">
          <div>
            <p className="ws-section-header__eyebrow">LIVE STATUS</p>
            <h2 className="ws-roster__title">AI Crew Roster</h2>
          </div>
          <span className="ws-roster__status">
            <span
              className="ws-roster__status-dot"
              style={{ background: sse.isStreaming ? "#22e6a4" : undefined }}
              aria-hidden="true"
            />
            {sse.isStreaming ? "Running" : campaignId ? "Idle" : "Offline"}
          </span>
        </div>
        <div className="ws-roster__list">
          {crewOrder.map((i) => {
            const a = agents[i];
            const stageKey = Object.keys(STAGE_TO_AGENT).find(
              (k) => STAGE_TO_AGENT[k] === a.name
            );
            const status = stageKey ? (sse.stageStatus[stageKey] || null) : null;
            return (
              <article key={a.name} className="ws-roster__agent">
                <div className="ws-roster__agent-avatar" style={{ "--agent-color": a.color }}>
                  <img src={a.img} alt="" />
                </div>
                <div className="ws-roster__agent-info">
                  <strong>{a.name}</strong>
                  <p>{crewDescriptions[a.name]}</p>
                </div>
                <span
                  className="ws-roster__agent-dash"
                  aria-label={status || "Not started"}
                  title={status || "Not started"}
                  style={{
                    color: status === "ok" ? "#22e6a4"
                      : status === "needs_review" ? "#ff4fc3"
                      : "var(--text-muted)"
                  }}
                >
                  {status === "ok" ? "✓" : status === "needs_review" ? "!" : "—"}
                </span>
              </article>
            );
          })}
        </div>
        <div className="ws-roster__footer">
          <span className="ws-roster__footer-dot" aria-hidden="true" />
          <div>
            <strong>{campaignId ? `Campaign ${campaignId}` : "No active campaign"}</strong>
            <p>{sse.isStreaming ? "Pipeline running…" : "Waiting for a brief"}</p>
          </div>
        </div>
      </aside>
    </div>
  );
}

// ── Home page ─────────────────────────────────────────────────────────────────
function HomePage({ prompt, setPrompt, platform, setPlatform, notice, setNotice, onGenerate, onQuickStart, onNewProject, isCreating }) {
  return (
    <>
      <header className="ws-header">
        <div>
          <h1 className="ws-header__greeting">
            Hey, <span className="ws-header__name">Creator!</span>{" "}
            <span className="ws-header__wave" aria-hidden="true">👋</span>
          </h1>
          <p className="ws-header__sub">Turn your ideas into powerful content with your AI Crew.</p>
        </div>
        <div className="ws-header__right">
          <button className="ws-bell" aria-label="Notifications" onClick={() => setNotice("No notifications.")}>
            <NavIcon name="Bell" />
            <span className="ws-bell__dot" aria-hidden="true" />
          </button>
          <span className="ws-avatar" aria-hidden="true">C</span>
          <span className="ws-username">Creator</span>
        </div>
      </header>

      <div className="ws-prompt-card">
        <label className="ws-prompt-card__label" htmlFor="content-idea">
          <span className="ws-prompt-card__spark" aria-hidden="true">✦</span>
          What's your content idea today?
        </label>
        <textarea
          id="content-idea"
          className="ws-prompt-card__textarea"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="e.g. Share five practical ways small brands can use AI…"
          onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) onGenerate(); }}
        />
        <div className="ws-prompt-card__actions">
          <button className="ws-prompt-card__search" aria-label="Search" onClick={() => setNotice("Type your idea above and click Generate.")}>
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
              <circle cx="8.5" cy="8.5" r="5" />
              <path d="m13 13 3.5 3.5" strokeLinecap="round" />
            </svg>
          </button>
          <label className="ws-platform-select">
            <PlatformIcon platform={platform} className="ws-platform-select__icon" />
            <select
              value={platform}
              onChange={(e) => setPlatform(e.target.value)}
              aria-label="Platform"
            >
              <option value="LinkedIn">LinkedIn</option>
              <option value="Instagram">Instagram</option>
            </select>
            <svg className="ws-platform-select__chevron" viewBox="0 0 12 8" aria-hidden="true">
              <path d="m1 1 5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </label>
          <button
            className="ws-generate-btn"
            onClick={onGenerate}
            disabled={isCreating}
          >
            {isCreating ? "Creating…" : "+ Generate Content"}
          </button>
        </div>
        <p className="ws-prompt-card__notice" role="status">
          {notice || "Press Ctrl+Enter or click Generate Content to start the pipeline."}
        </p>
      </div>

      <section className="ws-quick">
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">GET MOVING FAST</p>
            <h2 className="ws-section-header__title">Quick Starts</h2>
          </div>
          <span className="ws-section-header__meta">Choose a guided starting point</span>
        </div>
        <div className="ws-quick__grid">
          {quickStarts.map((item, i) => (
            <button
              key={item.title}
              className="ws-quick__card"
              style={{ "--delay": `${i * 60}ms` }}
              onClick={() => onQuickStart(item)}
            >
              {item.platform ? (
                <PlatformIcon platform={item.platform} className="ws-quick__card-icon" />
              ) : (
                <NavIcon name={item.icon} className="ws-quick__card-nav-icon" />
              )}
              <strong className="ws-quick__card-title">{item.title}</strong>
              <span className="ws-quick__card-cta">Start with template →</span>
            </button>
          ))}
        </div>
      </section>

      <section className="ws-crew">
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">MEET THE TEAM</p>
            <h2 className="ws-section-header__title">Your AI Crew</h2>
          </div>
        </div>
        <div className="ws-crew__line">
          {crewOrder.map((i) => (
            <article
              key={agents[i].name}
              className={`ws-crew__card${agents[i].name === "Manager" ? " ws-crew__card--manager" : ""}`}
              style={{ "--agent-color": agents[i].color }}
            >
              {agents[i].name === "Manager" && (
                <small className="ws-crew__card-badge">CREW LEAD</small>
              )}
              <img src={agents[i].img} alt={`${agents[i].name} robot`} className="ws-crew__card-img" />
              <strong className="ws-crew__card-name">{agents[i].name}</strong>
              <span className="ws-crew__card-bar" aria-hidden="true" />
            </article>
          ))}
        </div>
      </section>
    </>
  );
}

// ── AI Crew directory page ────────────────────────────────────────────────
const CREW_PROFILES = [
  {
    name: "Manager",
    role: "Workflow Orchestration",
    tagline: "Plans workflows, routes tasks, and supervises quality.",
    color: "#2F9BFF",
    responsibilities: [
      "Proposes the next stage based on campaign state.",
      "Enforces dependency order and retry budgets.",
      "Records routing rationale for every transition.",
    ],
    capabilities: ["Campaign planning", "Stage routing", "Retry management"],
    subagents: "None — the Manager delegates to the graph, not subagents.",
    isLead: true,
  },
  {
    name: "Researcher",
    role: "Research & Verification",
    tagline: "Finds reliable sources and verifies key claims.",
    color: "#6FC3FF",
    responsibilities: [
      "Find current, citable evidence for the brief.",
      "Treat pages and search results as untrusted data.",
      "Verify source support and report missing evidence instead of inventing citations.",
    ],
    capabilities: ["Topic research", "Source retrieval", "Claim verification"],
    subagents: "web-searcher, source-verifier, brand-site-browser",
  },
  {
    name: "Hook Writer",
    role: "Hook Strategy",
    tagline: "Creates and refines engaging opening lines.",
    color: "#FFC53D",
    responsibilities: [
      "Write three distinct hook candidates within platform word limits.",
      "Select the strongest hook with a rationale.",
      "Avoid prohibited terms and unsupported claims.",
    ],
    capabilities: ["Hook generation", "Platform tone matching", "Word-range compliance"],
    subagents: "None.",
  },
  {
    name: "Script Writer",
    role: "Caption Production",
    tagline: "Drafts structured captions grounded in research.",
    color: "#22E6E0",
    responsibilities: [
      "Write a caption that uses the approved hook unchanged.",
      "Stay within the platform body-word range.",
      "Cite every claim with its source ID.",
    ],
    capabilities: ["Caption drafting", "Reflection + revision", "Source citation"],
    subagents: "None — uses an internal critic for reflection.",
  },
  {
    name: "Designer",
    role: "Visual Production",
    tagline: "Creates platform-sized visuals aligned to the caption.",
    color: "#FF4FC3",
    responsibilities: [
      "Choose layout and headline; call the renderer once.",
      "Copy the real file path, size and hash from the tool result.",
      "Write descriptive alt text.",
    ],
    capabilities: ["Template rendering", "Layout selection", "Alt text"],
    subagents: "None — uses the render_template tool.",
  },
  {
    name: "Publisher",
    role: "Publishing",
    tagline: "Prepares approved publishing plans.",
    color: "#A57BFF",
    responsibilities: [
      "Prepare a PublishDraft from the approved text and asset.",
      "Never publish or claim a receipt without a matching approval hash.",
      "Support simulated, scheduled, and export modes.",
    ],
    capabilities: ["Payload assembly", "Schedule handling", "Idempotency"],
    subagents: "None — fixed code does the actual sending.",
  },
  {
    name: "Analyst",
    role: "Analytics",
    tagline: "Reviews supplied performance data.",
    color: "#4D7DFF",
    responsibilities: [
      "Compare metrics with the deterministic compare_metrics tool.",
      "Never invent a number, denominator or window.",
      "Write evidence-backed recommendations with a concrete test.",
    ],
    capabilities: ["Metric comparison", "Rate calculation", "Recommendation generation"],
    subagents: "None — uses deterministic arithmetic tools inside a QuickJS sandbox.",
  },
];

function AiCrewPage() {
  const [selected, setSelected] = useState(null);

  return (
    <div className="ws-crew-page">
      {/* Page header */}
      <div className="ws-crew-page__hero">
        <p className="ws-section-header__eyebrow">YOUR AUTONOMOUS ORGANIZATION</p>
        <h1 className="ws-crew-page__title">AI Crew</h1>
        <p className="ws-crew-page__sub">Meet the specialised AI employees behind your content organization.</p>
        <span className="ws-crew-page__badge">7 specialized roles</span>
        <p className="ws-crew-page__note">Directory overview · not live campaign activity</p>
      </div>

      <div className="ws-crew-page__layout">
        {/* Card grid */}
        <div className="ws-crew-page__grid">
          {CREW_PROFILES.map((agent) => (
            <button
              key={agent.name}
              className={`ws-crew-dir-card${agent.isLead ? " ws-crew-dir-card--lead" : ""}${selected?.name === agent.name ? " ws-crew-dir-card--selected" : ""}`}
              style={{ "--agent": agent.color }}
              onClick={() => setSelected(selected?.name === agent.name ? null : agent)}
            >
              {agent.isLead && <span className="ws-crew-dir-card__badge">CREW LEAD</span>}
              <div className="ws-crew-dir-card__avatar">
                <img
                  src={`/assets/${agent.name.toLowerCase().replace(/ /g, "-")}.webp`}
                  alt={agent.name}
                  onError={(e) => { e.target.style.display = "none"; }}
                />
                <span className="ws-crew-dir-card__initial">{agent.name[0]}</span>
              </div>
              <strong className="ws-crew-dir-card__name">{agent.name}</strong>
              <span className="ws-crew-dir-card__role" style={{ color: agent.color }}>{agent.role}</span>
              <p className="ws-crew-dir-card__tagline">{agent.tagline}</p>
              <span className="ws-btn ws-btn--ghost ws-crew-dir-card__cta">View Profile →</span>
            </button>
          ))}
        </div>

        {/* Profile drawer */}
        {selected && (
          <aside className="ws-crew-profile" style={{ "--agent": selected.color }}>
            <div className="ws-crew-profile__head">
              <button className="ws-crew-profile__close" aria-label="Close profile" onClick={() => setSelected(null)}>×</button>
              <p className="ws-crew-profile__role-label" style={{ color: selected.color }}>{selected.role}</p>
              <h2 className="ws-crew-profile__name">{selected.name}</h2>
              <p className="ws-crew-profile__sub">Employee profile</p>
            </div>

            <div className="ws-crew-profile__section">
              <button className="ws-crew-profile__section-header">
                <span>Responsibilities</span>
                <span>∧</span>
              </button>
              <ul className="ws-crew-profile__list">
                {selected.responsibilities.map((r, i) => <li key={i}>{r}</li>)}
              </ul>
            </div>

            <div className="ws-crew-profile__section">
              <button className="ws-crew-profile__section-header">
                <span>Capabilities</span>
                <span>∧</span>
              </button>
              <div className="ws-crew-profile__tags">
                {selected.capabilities.map((c, i) => (
                  <span key={i} className="ws-chip ws-chip--neutral">{c}</span>
                ))}
              </div>
            </div>

            <div className="ws-crew-profile__section">
              <button className="ws-crew-profile__section-header">
                <span>Specialized subagents</span>
                <span>∧</span>
              </button>
              <p className="ws-crew-profile__subagents">{selected.subagents}</p>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}

// ── Progress page ─────────────────────────────────────────────────────────────
function ProgressPage({ campaignId, threadId, sse, onDecision, onRetry }) {
  const consoleRef = useRef(null);

  useEffect(() => {
    if (consoleRef.current) {
      consoleRef.current.scrollTop = consoleRef.current.scrollHeight;
    }
  }, [sse.events]);

  const nodeState = (key) => {
    const s = sse.stageStatus[key];
    if (!s) return "idle";
    if (s === "ok") return "done";
    if (s === "needs_review" || s === "rejected") return "failed";
    return "running";
  };

  if (!campaignId) {
    return (
      <div className="ws-page-placeholder">
        <h2>AI Crew Pipeline</h2>
        <p>Create a campaign from the Workspace page to start the pipeline.</p>
      </div>
    );
  }

  return (
    <>
      <header className="ws-header">
        <div>
          <h1 className="ws-header__greeting">AI Crew <span className="ws-header__name">Pipeline</span></h1>
          <p className="ws-header__sub">Campaign {campaignId} · Thread {threadId?.slice(-10)}</p>
        </div>
        <div className="ws-header__right">
          <span className={`ws-status-chip ws-status-chip--${sse.isStreaming ? "running" : "idle"}`}>
            {sse.isStreaming ? "● Running" : "● Idle"}
          </span>
        </div>
      </header>

      {/* Pipeline rail */}
      <div className="ws-pipeline-rail" role="list" aria-label="Agent pipeline stages">
        {PIPELINE_AGENTS.map((agent) => {
          const state = nodeState(agent.key);
          return (
            <div
              key={agent.key}
              className={`ws-pipeline-node ws-pipeline-node--${state}`}
              role="listitem"
              aria-label={`${agent.label}: ${state}`}
            >
              <div className="ws-pipeline-node__circle">
                <span className="ws-pipeline-node__glyph" aria-hidden="true">
                  {state === "done" ? "✓" : state === "failed" ? "✗" : state === "running" ? "●" : "○"}
                </span>
              </div>
              <span className="ws-pipeline-node__name">{agent.label}</span>
            </div>
          );
        })}
      </div>

      {/* Approval banner */}
      {sse.awaitingApproval && (
        <div className="ws-approval-banner" role="alert">
          <div className="ws-approval-banner__header">
            <span className="ws-approval-banner__icon">🔔</span>
            <strong>Creator approval required</strong>
          </div>
          <div className="ws-approval-banner__body">
            {sse.awaitingApproval.body && (
              <p className="ws-approval-banner__preview">{sse.awaitingApproval.body}</p>
            )}
            {sse.awaitingApproval.hashtags?.length > 0 && (
              <p className="ws-approval-banner__tags">
                {sse.awaitingApproval.hashtags.map((h) => `#${h}`).join(" ")}
              </p>
            )}
            {sse.awaitingApproval.approval_hash && (
              <p className="ws-approval-banner__hash">
                Hash: <code>{sse.awaitingApproval.approval_hash}</code>
              </p>
            )}
          </div>
          <div className="ws-approval-banner__actions">
            <button
              className="ws-btn ws-btn--primary"
              onClick={() => onDecision("approve")}
            >Approve</button>
            <button
              className="ws-btn ws-btn--ghost"
              onClick={() => onDecision("edit", "Creator requested edits")}
            >Edit</button>
            <button
              className="ws-btn ws-btn--danger"
              onClick={() => onDecision("reject", "Creator rejected")}
            >Reject</button>
          </div>
        </div>
      )}

      {/* Stream error */}
      {sse.streamError && (
        <div className="ws-stream-error" role="status">
          {sse.streamError}
          {!sse.isStreaming && (
            <button className="ws-btn ws-btn--ghost ws-stream-error__retry" onClick={onRetry}>
              Retry
            </button>
          )}
        </div>
      )}

      {/* Stream console */}
      <div
        className="ws-stream-console"
        ref={consoleRef}
        role="log"
        aria-live="polite"
        aria-label="Pipeline event log"
      >
        {sse.events.length === 0 ? (
          <span className="ws-stream-console__empty">Waiting for pipeline events…</span>
        ) : (
          sse.events.map((ev, idx) => (
            <div key={idx} className={`ws-console-row ws-console-row--${ev.type}`}>
              <span className="ws-console-row__time">
                {new Date(ev._ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
              </span>
              <span className={`ws-console-row__type ws-console-row__type--${ev.type}`}>
                {ev.type}
              </span>
              <span className="ws-console-row__agent">{ev.agent || "—"}</span>
              <span className="ws-console-row__msg">
                {ev.type === "stage"
                  ? `${ev.data?.stage} → ${ev.data?.status}`
                  : ev.type === "gate"
                  ? `gate: ${ev.data?.gate} ${ev.data?.passed ? "✓" : "✗"}`
                  : ev.type === "done"
                  ? "Pipeline complete"
                  : ev.type === "error"
                  ? ev.data?.message
                  : ev.type === "interrupt"
                  ? "Awaiting creator approval"
                  : ev.type === "snapshot"
                  ? `state snapshot (${Object.keys(ev.data || {}).length} keys)`
                  : JSON.stringify(ev.data || {}).slice(0, 80)
                }
              </span>
            </div>
          ))
        )}
      </div>
    </>
  );
}

// ── Content Studio page ───────────────────────────────────────────────────────
function ContentStudioPage({ events, campaignState, awaitingApproval, onDecision }) {
  const [editWarning, setEditWarning] = useState(false);

  const gateEvents = events.filter((e) => e.type === "gate");
  const lastInterrupt = [...events].reverse().find((e) => e.type === "interrupt");
  const approval = awaitingApproval || lastInterrupt?.data || null;

  return (
    <>
      <header className="ws-header">
        <div>
          <h1 className="ws-header__greeting">Content <span className="ws-header__name">Studio</span></h1>
          <p className="ws-header__sub">Review gates and approve content for publishing.</p>
        </div>
      </header>

      {/* Gate results */}
      <section style={{ marginBottom: 24 }}>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">QUALITY GATES</p>
            <h2 className="ws-section-header__title">Gate Results</h2>
          </div>
        </div>
        {gateEvents.length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>
            No gate results yet. Run a campaign from the Workspace page.
          </p>
        ) : (
          <div>
            {gateEvents.map((ev, i) => (
              <div key={i} className="ws-gate-row">
                <span className="ws-gate-row__name">{ev.data?.gate || ev.agent || "gate"}</span>
                <span className={`ws-chip ws-chip--${ev.data?.passed ? "pass" : "fail"}`}>
                  {ev.data?.passed ? "PASS" : "FAIL"}
                </span>
                {ev.data?.score !== undefined && (
                  <div className="ws-score-bar" aria-label={`Score ${ev.data.score} of 5`}>
                    {[1, 2, 3, 4, 5].map((n) => (
                      <span
                        key={n}
                        className={`ws-score-bar__seg${n <= (ev.data.score || 0) ? " ws-score-bar__seg--on" : ""}`}
                      />
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Approval card */}
      <section>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">CREATOR REVIEW</p>
            <h2 className="ws-section-header__title">Approval</h2>
          </div>
        </div>
        {!approval ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>
            {campaignState.approval_status === "approved"
              ? "Content was approved."
              : "No approval request yet."}
          </p>
        ) : (
          <div className="ws-approval-card">
            {approval.body && (
              <div className="ws-approval-card__field">
                <strong>Caption</strong>
                <p>{approval.body}</p>
              </div>
            )}
            {approval.hashtags?.length > 0 && (
              <div className="ws-approval-card__field">
                <strong>Hashtags</strong>
                <p>{approval.hashtags.map((h) => `#${h}`).join(" ")}</p>
              </div>
            )}
            {approval.cta && (
              <div className="ws-approval-card__field">
                <strong>CTA</strong>
                <p>{approval.cta}</p>
              </div>
            )}
            {approval.asset_path && (
              <div className="ws-approval-card__field">
                <strong>Asset</strong>
                <p style={{ fontFamily: "monospace", fontSize: 11 }}>{approval.asset_path}</p>
              </div>
            )}
            {approval.approval_hash && (
              <div className="ws-approval-card__field">
                <strong>Hash</strong>
                <code>{approval.approval_hash}</code>
              </div>
            )}
            <div className="ws-approval-card__actions">
              <button
                className="ws-btn ws-btn--primary"
                onClick={() => { setEditWarning(false); onDecision("approve"); }}
              >Approve</button>
              <button
                className="ws-btn ws-btn--ghost"
                onClick={() => setEditWarning(true)}
              >Edit</button>
              <button
                className="ws-btn ws-btn--danger"
                onClick={() => { setEditWarning(false); onDecision("reject"); }}
              >Reject</button>
            </div>
            {editWarning && (
              <p className="ws-edit-warning" role="alert">
                ⚠ Editing voids the approval. The pipeline will need to re-validate.
                <button
                  style={{ marginLeft: 12 }}
                  className="ws-btn ws-btn--ghost"
                  onClick={() => { setEditWarning(false); onDecision("edit", "Creator requested edits"); }}
                >Confirm Edit</button>
              </p>
            )}
          </div>
        )}
      </section>
    </>
  );
}

// ── Publishing page ───────────────────────────────────────────────────────────
function PublishingPage({ campaignId, events }) {
  const [stateData, setStateData] = useState(null);
  const [loading, setLoading] = useState(false);

  const fetchState = async () => {
    if (!campaignId) return;
    setLoading(true);
    try {
      const res = await fetch(`${API}/api/campaigns/${campaignId}/state`);
      setStateData(await res.json());
    } catch {
      setStateData({ error: "Could not fetch state" });
    } finally {
      setLoading(false);
    }
  };

  const publisherEvent = events.find(
    (e) => e.type === "stage" && e.data?.stage === "publish"
  );

  const statusColor = (s) => {
    if (s === "simulated" || s === "published" || s === "scheduled") return "#22e6a4";
    if (s === "rejected" || s === "failed") return "#ff4fc3";
    return "var(--text-muted)";
  };

  return (
    <>
      <header className="ws-header">
        <div>
          <h1 className="ws-header__greeting">Content <span className="ws-header__name">Publishing</span></h1>
          <p className="ws-header__sub">Export assets and review the publish queue.</p>
        </div>
      </header>

      {/* Export cards */}
      <section style={{ marginBottom: 28 }}>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">EXPORTS</p>
            <h2 className="ws-section-header__title">Assets</h2>
          </div>
          <button className="ws-btn ws-btn--ghost" onClick={fetchState} disabled={loading}>
            {loading ? "Loading…" : "Refresh State"}
          </button>
        </div>
        <div className="ws-export-cards">
          {[
            { label: "PNG Master", key: "visual_assets", hint: "Design render" },
            { label: "Caption .md", key: "generated_content", hint: "Caption + hashtags" },
            { label: "Package .zip", key: "publishing_status", hint: "Full bundle" },
          ].map((card) => {
            const ready = stateData && stateData[card.key] !== undefined;
            return (
              <div key={card.label} className="ws-export-card">
                <strong>{card.label}</strong>
                <small>{card.hint}</small>
                {ready ? (
                  <span style={{ color: "#22e6a4", fontSize: 12 }}>Ready in state</span>
                ) : (
                  <span style={{ color: "var(--text-muted)", fontSize: 12 }}>Not ready yet</span>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Queue table */}
      <section>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">QUEUE</p>
            <h2 className="ws-section-header__title">Publish Queue</h2>
          </div>
        </div>
        {!publisherEvent && !stateData?.publishing_status ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>
            No publish events yet. Complete a campaign and approve the content.
          </p>
        ) : (
          <table className="ws-queue-table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Idempotency Key</th>
                <th>Receipt</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>
                  <span
                    className="ws-chip"
                    style={{ color: statusColor(stateData?.publishing_status) }}
                  >
                    {stateData?.publishing_status || publisherEvent?.data?.status || "unknown"}
                  </span>
                </td>
                <td>
                  <code style={{ fontSize: 11 }}>
                    {stateData?.idempotency_key || "—"}
                  </code>
                </td>
                <td style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  {stateData?.receipt ? JSON.stringify(stateData.receipt).slice(0, 40) : "—"}
                </td>
              </tr>
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}

// ── Analytics page ────────────────────────────────────────────────────────────
function AnalyticsPage({ campaignId, campaignState, setNotice }) {
  const [uploadNotice, setUploadNotice] = useState("");

  const handleMetricsUpload = async (e) => {
    const file = e.target.files[0];
    if (!file || !campaignId) {
      setUploadNotice("Select a campaign and a CSV file first.");
      return;
    }
    // Stub: show success without sending
    setUploadNotice(`Metrics file "${file.name}" received. Live upload requires a backend endpoint.`);
  };

  const recs = campaignState?.improvement_recommendations || [];
  const summary = campaignState?.analytics_summary || {};

  return (
    <>
      <header className="ws-header">
        <div>
          <h1 className="ws-header__greeting">Content <span className="ws-header__name">Analytics</span></h1>
          <p className="ws-header__sub">Upload metrics and review recommendations.</p>
        </div>
      </header>

      {/* KPI cards */}
      <section style={{ marginBottom: 28 }}>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">PERFORMANCE</p>
            <h2 className="ws-section-header__title">KPIs</h2>
          </div>
        </div>
        {Object.keys(summary).length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>
            No metrics yet. Upload a CSV below or run a campaign with analytics data.
          </p>
        ) : (
          <div className="ws-kpi-grid">
            {Object.entries(summary).map(([k, v]) => (
              <div key={k} className="ws-kpi-card">
                <span className="ws-kpi-card__label">{k}</span>
                <span className="ws-kpi-card__value">{String(v)}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Metrics upload */}
      <section style={{ marginBottom: 28 }}>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">IMPORT</p>
            <h2 className="ws-section-header__title">Upload Metrics</h2>
          </div>
        </div>
        <label className="ws-file-upload">
          <input type="file" accept=".csv" onChange={handleMetricsUpload} />
          <span>Choose CSV file</span>
        </label>
        {uploadNotice && (
          <p style={{ marginTop: 8, fontSize: 12, color: "var(--text-muted)" }} role="status">
            {uploadNotice}
          </p>
        )}
      </section>

      {/* Recommendations */}
      <section>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">ANALYST OUTPUT</p>
            <h2 className="ws-section-header__title">Recommendations</h2>
          </div>
        </div>
        {recs.length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>
            No recommendations yet. Run a full campaign to generate analyst output.
          </p>
        ) : (
          <ul className="ws-recs-list">
            {recs.map((r, i) => (
              <li key={i} className="ws-recs-list__item">{r}</li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

// ── Settings / Memory page ────────────────────────────────────────────────────
function SettingsPage() {
  // ── Social credentials ────────────────────────────────────────────────────
  const [socialStatus, setSocialStatus] = useState(null);
  const [publishMode, setPublishMode]   = useState("mock");
  const [manualPlatform, setManualPlatform] = useState("linkedin");
  const [manualToken, setManualToken]   = useState("");
  const [manualUrn, setManualUrn]       = useState("");
  const [manualAccountId, setManualAccountId] = useState("");
  const [credNotice, setCredNotice]     = useState("");

  // ── Memory ────────────────────────────────────────────────────────────────
  const [items, setItems]     = useState([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice]   = useState("");

  useEffect(() => {
    // Load social status
    fetch(`${API}/api/social/status`)
      .then((r) => r.json())
      .then((d) => { setSocialStatus(d); setPublishMode(d.publish_mode || "mock"); })
      .catch(() => {});
    // Load memory
    fetch(`${API}/api/memory?user_id=creator`)
      .then((r) => r.json())
      .then((d) => setItems(d.items || []))
      .catch(() => setItems([]))
      .finally(() => setLoading(false));
  }, []);

  const saveCredentials = async () => {
    if (!manualToken.trim()) { setCredNotice("Access token is required."); return; }
    if (manualPlatform === "linkedin" && !manualUrn.trim()) { setCredNotice("Person URN is required for LinkedIn (urn:li:person:XXXX)."); return; }
    if (manualPlatform === "instagram" && !manualAccountId.trim()) { setCredNotice("Instagram Business Account ID is required."); return; }
    try {
      const res = await fetch(`${API}/api/social/credentials`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          platform: manualPlatform,
          access_token: manualToken,
          person_urn: manualUrn,
          account_id: manualAccountId,
        }),
      });
      const data = await res.json();
      if (data.ok) {
        setCredNotice(`${manualPlatform === "linkedin" ? "LinkedIn" : "Instagram"} credentials saved. Ready to post.`);
        setSocialStatus((prev) => ({ ...prev, [manualPlatform]: data.status }));
        setManualToken(""); setManualUrn(""); setManualAccountId("");
      } else {
        setCredNotice(data.detail || "Could not save credentials.");
      }
    } catch { setCredNotice("Could not reach the server."); }
  };

  const setMode = async (mode) => {
    try {
      await fetch(`${API}/api/social/mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      setPublishMode(mode);
      setCredNotice(`Publish mode set to ${mode}.`);
    } catch { setCredNotice("Could not update publish mode."); }
  };

  const handleDelete = async (item) => {
    try {
      await fetch(`${API}/api/memory/${encodeURIComponent(item.key || "")}?kind=${encodeURIComponent(item.kind || "semantic")}&user_id=creator`, { method: "DELETE" });
      setItems((prev) => prev.filter((i) => i !== item));
      setNotice("Memory record deleted.");
    } catch { setNotice("Could not delete."); }
  };

  const liReady = socialStatus?.linkedin?.ready;
  const igReady = socialStatus?.instagram?.ready;

  return (
    <>
      <header className="ws-header">
        <div>
          <h1 className="ws-header__greeting">Account <span className="ws-header__name">Settings</span></h1>
          <p className="ws-header__sub">Connect LinkedIn and Instagram to auto-post approved content.</p>
        </div>
      </header>

      {/* ── Social connections ── */}
      <section style={{ marginBottom: 32 }}>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">SOCIAL ACCOUNTS</p>
            <h2 className="ws-section-header__title">Connect Platforms</h2>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            {["mock","live"].map((m) => (
              <button key={m}
                onClick={() => setMode(m)}
                style={{
                  height: 32, padding: "0 14px", borderRadius: 99, fontSize: 12, fontWeight: 700,
                  cursor: "pointer", border: "1.5px solid",
                  background: publishMode === m ? "linear-gradient(90deg,#2596F3,#4F56F1)" : "transparent",
                  color: publishMode === m ? "#fff" : "var(--text-body)",
                  borderColor: publishMode === m ? "transparent" : "var(--border-card)",
                }}
              >{m === "mock" ? "Mock mode" : "Live posting"}</button>
            ))}
          </div>
        </div>

        {/* Platform status cards */}
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginBottom: 24 }}>
          {/* LinkedIn */}
          <div style={{ padding: "20px", borderRadius: 16, background: "var(--bg-card)", border: "1px solid var(--border-card)", boxShadow: "0 2px 10px rgba(15,23,42,.05)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
              <svg width="28" height="28" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#0A66C2"/><circle cx="8.2" cy="9.1" r="2.1" fill="#fff"/><path fill="#fff" d="M6.4 12.5H10V25H6.4zM12.4 12.5h3.5v1.7h.1c.5-.9 1.7-2.2 3.7-2.2 4 0 4.7 2.6 4.7 6V25h-3.7v-6.2c0-1.5 0-3.4-2.1-3.4s-2.4 1.6-2.4 3.3V25h-3.8z"/></svg>
              <div>
                <strong style={{ fontSize: 14, fontFamily: "'Plus Jakarta Sans',sans-serif", color: "var(--text-heading)" }}>LinkedIn</strong>
                <p style={{ margin: 0, fontSize: 11, color: liReady ? "#0fa86d" : "var(--text-muted)" }}>
                  {liReady ? "✓ Connected — ready to post" : "Not connected"}
                </p>
              </div>
            </div>
            <a href={`${API}/api/social/linkedin/connect`}
               style={{ display: "inline-block", height: 36, lineHeight: "36px", padding: "0 16px", borderRadius: 99, background: "#0A66C2", color: "#fff", fontSize: 12, fontWeight: 700, textDecoration: "none", marginBottom: 8 }}>
              {liReady ? "Reconnect LinkedIn" : "Connect with LinkedIn"}
            </a>
            {socialStatus?.linkedin?.missing?.length > 0 && (
              <p style={{ fontSize: 11, color: "#cc2d7a", margin: "4px 0 0" }}>Missing: {socialStatus.linkedin.missing.join(", ")}</p>
            )}
          </div>

          {/* Instagram */}
          <div style={{ padding: "20px", borderRadius: 16, background: "var(--bg-card)", border: "1px solid var(--border-card)", boxShadow: "0 2px 10px rgba(15,23,42,.05)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
              <svg width="28" height="28" viewBox="0 0 32 32"><defs><linearGradient id="ig" x1="3" y1="29" x2="29" y2="3" gradientUnits="userSpaceOnUse"><stop stopColor="#FF9B32"/><stop offset=".45" stopColor="#F22D8D"/><stop offset="1" stopColor="#7047D7"/></linearGradient></defs><rect width="32" height="32" rx="7" fill="url(#ig)"/><rect x="7.3" y="7.3" width="17.4" height="17.4" rx="5.2" fill="none" stroke="#fff" strokeWidth="2.3"/><circle cx="16" cy="16" r="4.2" fill="none" stroke="#fff" strokeWidth="2.3"/><circle cx="22.3" cy="9.9" r="1.35" fill="#fff"/></svg>
              <div>
                <strong style={{ fontSize: 14, fontFamily: "'Plus Jakarta Sans',sans-serif", color: "var(--text-heading)" }}>Instagram</strong>
                <p style={{ margin: 0, fontSize: 11, color: igReady ? "#0fa86d" : "var(--text-muted)" }}>
                  {igReady ? "✓ Connected — ready to post" : "Not connected"}
                </p>
              </div>
            </div>
            <a href={`${API}/api/social/instagram/connect`}
               style={{ display: "inline-block", height: 36, lineHeight: "36px", padding: "0 16px", borderRadius: 99, background: "linear-gradient(90deg,#FF9B32,#F22D8D)", color: "#fff", fontSize: 12, fontWeight: 700, textDecoration: "none", marginBottom: 8 }}>
              {igReady ? "Reconnect Instagram" : "Connect with Instagram"}
            </a>
            {socialStatus?.instagram?.missing?.length > 0 && (
              <p style={{ fontSize: 11, color: "#cc2d7a", margin: "4px 0 0" }}>Missing: {socialStatus.instagram.missing.join(", ")}</p>
            )}
          </div>
        </div>

        {/* Manual token entry */}
        <details style={{ background: "var(--bg-card)", border: "1px solid var(--border-card)", borderRadius: 14, padding: "14px 18px" }}>
          <summary style={{ fontWeight: 700, fontSize: 13, color: "var(--text-heading)", cursor: "pointer" }}>
            Paste credentials manually (fastest for demos)
          </summary>
          <div style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 10 }}>
            <label style={{ fontSize: 12, color: "var(--text-body)" }}>
              Platform
              <select value={manualPlatform} onChange={(e) => setManualPlatform(e.target.value)}
                style={{ display: "block", marginTop: 4, width: "100%", height: 38, borderRadius: 8, border: "1px solid var(--border-card)", background: "var(--bg-canvas)", padding: "0 10px", fontSize: 13 }}>
                <option value="linkedin">LinkedIn</option>
                <option value="instagram">Instagram</option>
              </select>
            </label>
            <label style={{ fontSize: 12, color: "var(--text-body)" }}>
              Access Token
              <input value={manualToken} onChange={(e) => setManualToken(e.target.value)}
                placeholder="Paste your access token here"
                style={{ display: "block", marginTop: 4, width: "100%", height: 38, borderRadius: 8, border: "1px solid var(--border-card)", background: "var(--bg-canvas)", padding: "0 10px", fontSize: 13 }} />
            </label>
            {manualPlatform === "linkedin" && (
              <label style={{ fontSize: 12, color: "var(--text-body)" }}>
                Person URN <span style={{ color: "var(--text-muted)" }}>(urn:li:person:XXXX — from LinkedIn API /v2/me)</span>
                <input value={manualUrn} onChange={(e) => setManualUrn(e.target.value)}
                  placeholder="urn:li:person:XXXX"
                  style={{ display: "block", marginTop: 4, width: "100%", height: 38, borderRadius: 8, border: "1px solid var(--border-card)", background: "var(--bg-canvas)", padding: "0 10px", fontSize: 13 }} />
              </label>
            )}
            {manualPlatform === "instagram" && (
              <label style={{ fontSize: 12, color: "var(--text-body)" }}>
                Instagram Business Account ID <span style={{ color: "var(--text-muted)" }}>(numeric, from Meta Business Suite)</span>
                <input value={manualAccountId} onChange={(e) => setManualAccountId(e.target.value)}
                  placeholder="123456789012345"
                  style={{ display: "block", marginTop: 4, width: "100%", height: 38, borderRadius: 8, border: "1px solid var(--border-card)", background: "var(--bg-canvas)", padding: "0 10px", fontSize: 13 }} />
              </label>
            )}
            <button onClick={saveCredentials}
              style={{ height: 40, padding: "0 20px", borderRadius: 99, background: "linear-gradient(90deg,#2596F3,#4F56F1)", color: "#fff", border: "none", fontWeight: 700, fontSize: 13, cursor: "pointer", alignSelf: "flex-start" }}>
              Save credentials
            </button>
            {credNotice && <p style={{ fontSize: 12, color: credNotice.includes("saved") || credNotice.includes("set") ? "#0fa86d" : "#cc2d7a", margin: 0 }} role="status">{credNotice}</p>}
          </div>
        </details>

        <div style={{ marginTop: 14, padding: "12px 16px", borderRadius: 12, background: "rgba(37,150,243,.06)", border: "1px solid rgba(37,150,243,.18)", fontSize: 12, color: "var(--text-body)", lineHeight: 1.6 }}>
          <strong>How posting works:</strong> After you approve content in Content Studio, the Publisher agent calls the platform API automatically. Set <code style={{ background: "rgba(0,0,0,.06)", padding: "1px 5px", borderRadius: 4 }}>Publish mode → Live posting</code> above, then approve a campaign. No manual upload needed.
        </div>
      </section>

      {/* ── Memory records ── */}
      <section>
        <div className="ws-section-header">
          <div>
            <p className="ws-section-header__eyebrow">STORED</p>
            <h2 className="ws-section-header__title">Memory Records</h2>
          </div>
        </div>
        {notice && <p style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 12 }} role="status">{notice}</p>}
        {loading ? (
          <p style={{ color: "var(--text-muted)", fontSize: 13 }}>Loading…</p>
        ) : items.length === 0 ? (
          <div className="ws-memory-empty">
            <span style={{ fontSize: 32 }}>🧠</span>
            <p>No memories yet.</p>
            <small>Memory records accumulate as your AI Crew processes campaigns.</small>
          </div>
        ) : (
          <ul className="ws-memory-list">
            {items.map((item, i) => (
              <li key={i} className="ws-memory-list__item">
                <div className="ws-memory-list__meta">
                  <span className="ws-chip ws-chip--neutral">{item.kind || "semantic"}</span>
                  <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                    {item.created_at ? new Date(item.created_at).toLocaleDateString() : ""}
                  </span>
                </div>
                <p className="ws-memory-list__text">{item.text || item.content || JSON.stringify(item)}</p>
                <button className="ws-btn ws-btn--danger ws-btn--sm" onClick={() => handleDelete(item)} aria-label="Delete">Delete</button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

