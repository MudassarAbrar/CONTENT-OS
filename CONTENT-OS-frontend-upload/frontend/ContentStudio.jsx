import { useEffect, useMemo, useRef, useState } from "react";
import { agents } from "./RobotCircle.jsx";
import { BrandLogo, NavIcon, PlatformIcon } from "./Brand.jsx";
import "./ContentStudio.css";

const API = "";

const navItems = ["Workspace", "AI Crew", "Content Studio", "Publishing", "Analytics", "Settings"];
const tabs = ["Research", "Hooks", "Caption", "Visual", "Review"];
const crewOrder = [0, 4, 5, 6, 1, 2, 3];
const requirements = {
  LinkedIn: ["Professional, informative tone", "Hook: 8–20 words", "Body: 100–250 words", "Hashtags: 3–5", "Maximum 2 emojis", "Image: 1200 × 1200"],
  Instagram: ["Conversational, engaging tone", "Hook: 3–12 words", "Body: 50–150 words", "Hashtags: 3–5", "Maximum 5 emojis", "Image: 1080 × 1350"],
};
const previewHooks = {
  LinkedIn: [
    "Plan content faster with an autonomous AI team — here’s how it gives marketers an edge.",
    "What if your marketing team could plan a week’s content in a fraction of the time?",
    "Autonomous AI teams are changing how marketing teams plan content. Here’s what’s possible.",
  ],
  Instagram: [
    "Plan a week of content, faster ✨",
    "Your AI content crew is ready.",
    "Less content chaos. More creative momentum.",
  ],
};
const previewCaptions = {
  LinkedIn: "Marketing teams are under constant pressure to create more content across more channels.\n\nPreview draft: autonomous AI teams can help coordinate research, drafting, design, and review while keeping creators in control.\n\nWhat part of your content workflow takes the most time?",
  Instagram: "A smoother content workflow starts with the right crew. ✨\n\nPreview draft: coordinate ideas, copy, visuals, and review while keeping the creator in control.\n\nSave this for your next planning session.",
};
const previewHashtags = { LinkedIn: "#AIteams #ContentPlanning #MarketingWorkflow", Instagram: "#AIContent #ContentCreator #CreativeWorkflow" };
const agentCopy = {
  Manager: ["Needs Review", "A campaign brief is ready for backend orchestration."],
  Researcher: ["Waiting", "Waiting for a connected research workflow."],
  "Hook Writer": ["Waiting", "Will create hook options after research is approved."],
  "Script Writer": ["Waiting", "Will draft the caption from the selected hook."],
  Designer: ["Waiting", "Will prepare a platform-sized visual concept."],
  Publisher: ["Awaiting Approval", "Cannot prepare publishing until creator approval."],
  Analyst: ["Awaiting Metrics", "Will analyze supplied metrics after publishing."],
};

export default function ContentStudio({ campaign, campaignId, sse, studioSession, onStudioSessionChange, onCampaignChange, onWorkspace, onAICrew, onPublishing, onBack }) {
  const [tab, setTab] = useState("Hooks");
  const [conversationOpen, setConversationOpen] = useState(true);
  const [activityOpen, setActivityOpen] = useState(true);
  const [message, setMessage] = useState("");
  const [toolsOpen, setToolsOpen] = useState(false);
  const [hasUnsavedEdits, setHasUnsavedEdits] = useState(false);
  const [pendingPlatform, setPendingPlatform] = useState(null);
  const [generatedMedia, setGeneratedMedia] = useState(null);

  // ── Derive live data from SSE events ──────────────────────────────────────
  const liveEvents   = sse?.events || [];
  const stageStatus  = sse?.stageStatus || {};
  const isStreaming  = sse?.isStreaming || false;
  const awaitingApproval = sse?.awaitingApproval || null;

  // Extract real hook candidates from SSE events
  const liveHooks = useMemo(() => {
    const hookEvent = liveEvents.findLast(
      (e) => e.type === "status" && e.data?.updates?.hook_candidates
    );
    return hookEvent?.data?.updates?.hook_candidates || null;
  }, [liveEvents]);

  // Extract real caption from SSE events
  const liveCaption = useMemo(() => {
    const captionEvent = liveEvents.findLast(
      (e) => e.type === "status" && e.data?.updates?.generated_content
    );
    return captionEvent?.data?.updates?.generated_content || null;
  }, [liveEvents]);

  // Extract real research from SSE events
  const liveResearch = useMemo(() => {
    const researchEvent = liveEvents.findLast(
      (e) => e.type === "status" && e.data?.updates?.research_artifact
    );
    return researchEvent?.data?.updates?.research_artifact || null;
  }, [liveEvents]);

  const hasLiveData = Boolean(liveHooks || liveCaption || liveResearch);

  // Hooks to display: live data first, then session, then preview
  const displayHooks = useMemo(() => {
    if (liveHooks && Array.isArray(liveHooks)) {
      return liveHooks.map((h) => (typeof h === "string" ? h : h.text || JSON.stringify(h)));
    }
    return previewHooks[campaign.platform];
  }, [liveHooks, campaign.platform]);

  const selectedHook = studioSession.selectedHook ?? 0;

  // Caption: live > session > preview
  const caption = liveCaption?.body
    || studioSession.caption
    || previewCaptions[campaign.platform];

  const hashtags = (liveCaption?.hashtags?.join(" "))
    || studioSession.hashtags
    || previewHashtags[campaign.platform];

  // Build conversation from SSE events + user messages
  const baseConversation = useMemo(() => {
    const msgs = [{ who: "You", text: campaign.prompt || "No prompt was supplied.", tag: "Original prompt" }];
    if (hasLiveData) {
      msgs.push({ who: "AI Crew", text: "Pipeline complete. Real output is shown below.", tag: "Live" });
    } else if (campaignId) {
      msgs.push({ who: "AI Crew", text: "Campaign created. Pipeline is running — results will appear in each tab.", tag: "Live" });
    } else {
      msgs.push({ who: "AI Crew", text: "Campaign brief received. Sample content is shown for preview; click Generate Content to run the real pipeline.", tag: "Preview" });
    }
    return msgs;
  }, [campaign.prompt, hasLiveData, campaignId]);

  const conversation = studioSession.conversation || baseConversation;

  const [notice, setNotice] = useState(
    campaignId ? "Pipeline connected — live output appears as it arrives." : "No campaign running. Use Workspace → Generate Content to start."
  );

  // Update notice when streaming state changes
  useEffect(() => {
    if (isStreaming) setNotice("Pipeline is running — live output loading…");
    else if (hasLiveData) setNotice("Live pipeline output is shown below.");
    else if (campaignId) setNotice("Campaign created. Waiting for pipeline output…");
  }, [isStreaming, hasLiveData, campaignId]);

  const title = useMemo(() => campaign.prompt || "Your content idea", [campaign.prompt]);
  const updateSession = (updates) => onStudioSessionChange((current) => ({ ...current, ...updates }));

  function resetPreviewForPlatform(next) {
    updateSession({ caption: previewCaptions[next], hashtags: previewHashtags[next], selectedHook: 0, conversation: null });
    setHasUnsavedEdits(false);
  }
  function applyPlatformChange(next) {
    onCampaignChange({ ...campaign, platform: next });
    resetPreviewForPlatform(next);
    setGeneratedMedia(null);
    setPendingPlatform(null);
    setNotice(`Platform changed to ${next}.`);
  }
  function changePlatform(next) {
    if (next === campaign.platform) return;
    if (hasUnsavedEdits) setPendingPlatform(next);
    else applyPlatformChange(next);
  }
  function sendMessage(event) {
    event.preventDefault();
    if (!message.trim()) return;
    updateSession({ conversation: [...conversation, { who: "You", text: message.trim(), tag: "Revision" }, { who: "AI Crew", text: "Revision request noted. Reconnect the pipeline to apply it.", tag: "Preview" }] });
    setHasUnsavedEdits(true);
    setMessage("");
  }
  async function handleApprovalAction(label) {
    if (!campaignId) { setNotice("No active campaign to approve."); return; }
    try {
      const res = await fetch(`${API}/api/campaigns/${campaignId}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: label.toLowerCase(), reason: "" }),
      });
      const data = await res.json();
      if (sse?.setAwaitingApproval) sse.setAwaitingApproval(null);
      setNotice(`${label} sent to pipeline. Terminal state: ${data.terminal_state || "pending"}`);
    } catch {
      setNotice("Could not reach the approval API.");
    }
  }

  // Active agent = last running stage
  const activeStage = Object.entries(stageStatus).find(([, v]) => v === "running")?.[0]
    || Object.keys(stageStatus).at(-1)
    || "manager";
  const STAGE_TO_NAME = { manager: "Manager", research: "Researcher", hook: "Hook Writer", script: "Script Writer", design: "Designer", approval: "Publisher", publish: "Publisher", analytics: "Analyst" };
  const activeAgentName = STAGE_TO_NAME[activeStage] || "Manager";
  const activeAgent = agents.find((a) => a.name === activeAgentName) || agents[0];

  const statusForAgent = (name) => {
    const stageKey = Object.keys(STAGE_TO_NAME).find((k) => STAGE_TO_NAME[k] === name);
    const s = stageKey ? stageStatus[stageKey] : null;
    if (!s) return "Waiting";
    if (s === "ok") return "Done";
    if (s === "needs_review") return "Needs Review";
    if (s === "running") return "Running";
    return "Waiting";
  };

  // If no campaign is running, show a clear call-to-action instead of preview
  if (!campaignId && !hasLiveData) {
    return <main className="studio-shell">
      <aside className="studio-sidebar">
        <button className="studio-logo" onClick={onBack} aria-label="Return to landing page"><BrandLogo tone="dark" /></button>
        <nav aria-label="Main navigation">{navItems.map((label) => <button key={label} className={label === "Content Studio" ? "active" : ""} aria-current={label === "Content Studio" ? "page" : undefined} onClick={() => label === "Workspace" ? onWorkspace() : label === "AI Crew" ? onAICrew() : label === "Publishing" ? onPublishing() : null}><NavIcon name={label} />{label}</button>)}</nav>
      </aside>
      <section className="studio-main" style={{ display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div style={{ textAlign: "center", maxWidth: 480, padding: "40px 24px" }}>
          <div style={{ fontSize: 48, marginBottom: 16 }}>🎬</div>
          <h2 style={{ fontFamily: "'Plus Jakarta Sans', sans-serif", fontSize: 24, fontWeight: 800, color: "#0F172A", margin: "0 0 10px" }}>No campaign running</h2>
          <p style={{ color: "#475569", fontSize: 15, lineHeight: 1.6, margin: "0 0 24px" }}>
            Content Studio shows real output from the AI pipeline.<br/>
            Go to Workspace, type your content idea, and click <strong>+ Generate Content</strong> to start the pipeline.
          </p>
          <button
            onClick={onWorkspace}
            style={{ background: "linear-gradient(90deg,#2596F3,#4F56F1)", color: "#fff", border: "none", borderRadius: 99, height: 44, padding: "0 28px", fontFamily: "inherit", fontWeight: 700, fontSize: 14, cursor: "pointer" }}
          >
            ← Go to Workspace
          </button>
          {campaign.prompt && (
            <p style={{ marginTop: 16, fontSize: 12, color: "#64748B" }}>
              Your last brief: <em>"{campaign.prompt.slice(0, 80)}"</em>
            </p>
          )}
        </div>
      </section>
    </main>;
  }

  return <main className={`studio-shell${!conversationOpen ? " conversation-collapsed" : ""}${!activityOpen ? " activity-collapsed" : ""}`}>
    <aside className="studio-sidebar">
      <button className="studio-logo" onClick={onBack} aria-label="Return to landing page"><BrandLogo tone="dark" /></button>
      <nav aria-label="Main navigation">{navItems.map((label) => <button key={label} className={label === "Content Studio" ? "active" : ""} aria-current={label === "Content Studio" ? "page" : undefined} onClick={() => label === "Workspace" ? onWorkspace() : label === "AI Crew" ? onAICrew() : label === "Publishing" ? onPublishing() : setNotice(label === "Content Studio" ? "You are already in Content Studio." : `${label} remains available as a future destination.`)}><NavIcon name={label} />{label}</button>)}</nav>
    </aside>

    <section className="studio-main">
      <header className="studio-topbar"><div><h1>Content Studio</h1><p>Create, refine, and review platform-ready content with your AI crew.</p></div><label className="studio-platform"><PlatformIcon platform={campaign.platform} /><span className="sr-only">Campaign platform</span><select value={campaign.platform} onChange={(e) => changePlatform(e.target.value)}><option>LinkedIn</option><option>Instagram</option></select><span>⌄</span></label><button className="top-icon" aria-label="Notifications"><NavIcon name="Bell" /></button><span className="profile-dot" aria-label="Creator profile">C</span></header>

      <div className="studio-grid">
        <section className="studio-panel conversation-panel">
          <div className="panel-heading"><div><h2>Creator Conversation</h2><p>Prompt, feedback, and revision requests.</p></div><button onClick={() => setConversationOpen(false)} aria-label="Collapse creator conversation">‹</button></div>
          <div className="conversation-list">{conversation.map((item, i) => <article key={`${item.who}-${i}`} className={item.who === "You" ? "creator-message" : "crew-message"}><span>{item.who === "You" ? "C" : "∞"}</span><div><b>{item.who}</b><p>{item.text}</p><small>{i === 0 ? "Original prompt" : "Preview"}</small></div></article>)}</div>
          <form className="conversation-form" onSubmit={sendMessage}><label className="sr-only" htmlFor="crew-message">Message the AI crew</label><input id="crew-message" value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Add a follow-up or revision…"/><button aria-label="Send message">➤</button></form>
        </section>
        {!conversationOpen && <button className="panel-restore conversation-restore" onClick={() => setConversationOpen(true)} aria-label="Expand creator conversation">Conversation <span>›</span></button>}

        <section className="studio-panel production-panel">
          <div className="panel-heading production-heading"><div><h2>Content Production</h2><p>Preview workspace for “{title.length > 54 ? `${title.slice(0, 54)}…` : title}”</p></div><span className="preview-badge">PREVIEW DATA</span></div>
          <div className="tab-list" role="tablist">{tabs.map((name) => <button key={name} role="tab" aria-selected={tab === name} className={tab === name ? "active" : ""} onClick={() => setTab(name)}>{name}</button>)}</div>
          <div className="tab-content" role="tabpanel">
            {tab === "Research" && <ResearchTab prompt={title} />}
            {tab === "Hooks" && <HooksTab hooks={previewHooks[campaign.platform]} selected={selectedHook} setSelected={(value) => updateSession({ selectedHook: typeof value === "function" ? value(selectedHook) : value })} setTab={setTab} />}
            {tab === "Caption" && <CaptionTab caption={caption} setCaption={(value) => updateSession({ caption: value })} hashtags={hashtags} setHashtags={(value) => updateSession({ hashtags: value })} onEdit={() => setHasUnsavedEdits(true)} setTab={setTab} />}
            {tab === "Visual" && <VisualTab platform={campaign.platform} title={title} caption={caption} media={generatedMedia} setMedia={setGeneratedMedia} setTab={setTab} />}
            {tab === "Review" && <ReviewTab platform={campaign.platform} hook={previewHooks[campaign.platform][selectedHook]} caption={caption} media={generatedMedia} onAction={action} />}
          </div>
          <Validation platform={campaign.platform} />
          <p className="studio-notice" role="status">{notice}</p>
        </section>

        <section className="studio-panel activity-panel">
          <div className="panel-heading"><div><h2>Live AI Activity</h2><p>Future backend events and workflow state.</p></div><button onClick={() => setActivityOpen(false)} aria-label="Collapse live AI activity">›</button></div>
          <div className="current-agent"><img src={agents[0].img} alt="Manager robot"/><div><b>Manager</b><p>No live execution is connected.</p></div><Status value="Needs Review" /></div>
          <h3>Workflow progress</h3>
          <div className="workflow-list">{crewOrder.map((index) => { const agent = agents[index]; const [status, copy] = agentCopy[agent.name]; return <article key={agent.name}><img src={agent.img} alt={`${agent.name} robot`}/><div><b>{agent.name}</b><p>{copy}</p></div><Status value={status}/></article>; })}</div>
          <button className="tool-toggle" aria-expanded={toolsOpen} onClick={() => setToolsOpen(!toolsOpen)}><span>Tool activity</span><small>{toolsOpen ? "Hide" : "Expand"} future events</small><b>{toolsOpen ? "−" : "+"}</b></button>
          {toolsOpen && <div className="tool-empty"><b>No tool events yet</b><p>Research sources, validation calls, render jobs, and publishing receipts will appear here when the backend event stream is connected.</p></div>}
        </section>
        {!activityOpen && <button className="panel-restore activity-restore" onClick={() => setActivityOpen(true)} aria-label="Expand live AI activity"><span>‹</span> Activity</button>}
      </div>
    </section>
    {pendingPlatform && <PlatformSwitchModal from={campaign.platform} to={pendingPlatform} hasUnsavedEdits={hasUnsavedEdits} onCancel={() => setPendingPlatform(null)} onConfirm={() => applyPlatformChange(pendingPlatform)} />}
  </main>;
}

function Status({ value }) { return <span className={`status status-${value.toLowerCase().replaceAll(" ", "-")}`}>{value}</span>; }
function Validation({ platform }) { return <div className="validation"><div><PlatformIcon platform={platform}/><b>{platform}<br/>requirements</b></div><ul>{requirements[platform].map((item) => <li key={item}>○ {item}</li>)}</ul><span>Not validated</span></div>; }
function ResearchTab({ prompt }) { return <div className="tab-stack"><div className="empty-state"><span>⌕</span><h3>Research has not started</h3><p>The brief is preserved: “{prompt}”. A connected orchestration API is required before sources, findings, or citations can appear here.</p></div><button className="secondary-button" disabled>Start research when connected</button></div>; }
function HooksTab({ hooks, selected, setSelected, setTab }) { return <div className="tab-stack"><div><h3>Hook options</h3><p className="tab-intro">Choose sample preview copy to explore the editing workflow.</p></div><div className="hook-list">{hooks.map((hook, i) => <label key={hook} className={selected === i ? "selected" : ""}><input type="radio" name="hook" checked={selected === i} onChange={() => setSelected(i)}/><span>{hook}</span></label>)}</div><div className="explanation"><b>✦ Why this hook?</b><p>Sample explanation only. A future Hook Writer result will include grounded reasoning and gate feedback.</p></div><div className="tab-actions"><button className="secondary-button" onClick={() => setSelected((selected + 1) % hooks.length)}>↻ Revise selection</button><button className="primary-button" onClick={() => setTab("Caption")}>Continue to Caption →</button></div></div>; }
function CaptionTab({ caption, setCaption, hashtags, setHashtags, onEdit, setTab }) { return <div className="tab-stack"><div><h3>Caption editor</h3><p className="tab-intro">Editable sample copy — changes remain local to this preview.</p></div><label className="editor-label">Caption<textarea value={caption} onChange={(e) => { setCaption(e.target.value); onEdit(); }}/></label><label className="editor-label">Hashtags<input value={hashtags} onChange={(e) => { setHashtags(e.target.value); onEdit(); }}/></label><div className="tab-actions"><button className="secondary-button" onClick={() => setTab("Hooks")}>← Back to Hooks</button><button className="primary-button" onClick={() => setTab("Visual")}>Continue to Visual →</button></div></div>; }
function VisualTab({ platform, title, caption, media, setMedia, setTab }) {
  const defaultPrompt = [title, caption].filter(Boolean).join("\n\n").slice(0, 2000);
  const [prompt, setPrompt] = useState(defaultPrompt);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setPrompt(defaultPrompt);
  }, [defaultPrompt]);

  async function generateAssets() {
    setLoading(true);
    setError("");
    setMedia(null);
    try {
      const response = await fetch(`${API}/api/media/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt, platform: platform.toLowerCase(), duration_seconds: 4 }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(typeof result.detail === "string" ? result.detail : `Media API returned ${response.status}.`);
      }
      setMedia(result);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not generate media.");
    } finally {
      setLoading(false);
    }
  }

  const format = platform === "LinkedIn" ? "1200 × 1200" : "1080 × 1350";
  return <div className="visual-generation">
    <div className={`visual-preview ${platform.toLowerCase()}`}>
      {media?.thumbnail?.url
        ? <img className="generated-thumbnail" src={media.thumbnail.url} alt={`Generated ${platform} thumbnail`} />
        : <><span>PREVIEW CONCEPT</span><b>Your content.<br/>One coordinated<br/><em>AI crew.</em></b><div className="mini-bots">{agents.slice(0, 4).map((agent) => <img key={agent.name} src={agent.img} alt="" />)}</div></>}
    </div>
    <div className="visual-copy">
      <h3>Generate visual assets</h3>
      <p>Generate a platform-sized thumbnail and a four-second video only when you request them. Assets are previews and are not published automatically.</p>
      <label className="editor-label">Image and video direction
        <textarea maxLength={2000} value={prompt} onChange={(event) => setPrompt(event.target.value)} />
      </label>
      <dl>
        <dt>Format</dt><dd>{format}</dd>
        {media?.thumbnail && <><dt>Image by</dt><dd>{media.thumbnail.provider}</dd></>}
        {media?.video && <><dt>Video by</dt><dd>{media.video.provider}</dd></>}
      </dl>
      <button className="primary-button" disabled={loading || !prompt.trim()} onClick={generateAssets}>
        {loading ? "Generating assets…" : "Generate thumbnail + short video"}
      </button>
      {loading && <p className="media-status" role="status">This may take a few minutes while providers generate the assets.</p>}
      {error && <p className="media-error" role="alert">{error}</p>}
      {media?.status === "partial" && <p className="media-error" role="alert">Some media could not be generated: {Object.values(media.errors || {}).join(" ")}</p>}
      {media?.video?.url && <video className="generated-video" controls preload="metadata" src={media.video.url}>Your browser does not support video playback.</video>}
      <button className="secondary-button visual-continue" onClick={() => setTab("Review")}>Continue to Review →</button>
    </div>
  </div>;
}
function ReviewTab({ platform, hook, caption, media, onAction }) { return <div className="review-tab"><div className="review-banner"><span>!</span><div><b>Awaiting creator review</b><p>Preview content has not run through backend validation.</p></div></div><div className="review-columns"><div><label>Selected hook<input value={hook} readOnly/></label><label>Edited {platform} caption<textarea value={caption} readOnly/></label></div><div><div className="review-visual">{media?.thumbnail?.url ? <img className="review-generated-image" src={media.thumbnail.url} alt={`Generated ${platform} thumbnail`} /> : <><b>Visual preview</b><p>Placeholder concept — no generated asset or confirmed dimensions.</p></>}</div><h4>Validation state</h4><p className="not-validated">○ Not validated by the backend</p></div></div><div className="review-actions"><button onClick={() => onAction("Revision request")}>Request Revision</button><button className="reject" onClick={() => onAction("Rejection")}>Reject</button><button className="approve" onClick={() => onAction("Approval")}>Approve when connected</button></div></div>; }

function PlatformSwitchModal({ from, to, hasUnsavedEdits, onCancel, onConfirm }) {
  const cancelRef = useRef(null);
  useEffect(() => {
    const previouslyFocused = document.activeElement;
    cancelRef.current?.focus();
    const handleKeyDown = (event) => {
      if (event.key === "Escape") onCancel();
      if (event.key === "Tab") {
        const buttons = [...event.currentTarget.querySelectorAll(".platform-modal button")];
        const first = buttons[0];
        const last = buttons.at(-1);
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => { document.removeEventListener("keydown", handleKeyDown); previouslyFocused?.focus(); };
  }, [onCancel]);
  return <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onCancel()}>
    <section className="platform-modal" role="alertdialog" aria-modal="true" aria-labelledby="platform-modal-title" aria-describedby="platform-modal-description">
      <div className="modal-icon" aria-hidden="true">↔</div>
      <h2 id="platform-modal-title">Switch to {to}?</h2>
      <p id="platform-modal-description">Switching from {from} will refresh platform-specific preview copy and requirements.{hasUnsavedEdits ? " Your unsaved caption, hashtags, or revision notes will be replaced." : " The active campaign state may need to be restarted or revalidated."}</p>
      <p className="modal-prompt-note">Your original creator prompt will be preserved.</p>
      <div className="modal-actions"><button ref={cancelRef} onClick={onCancel}>Cancel</button><button className="modal-confirm" onClick={onConfirm}>Switch Platform</button></div>
    </section>
  </div>;
}
