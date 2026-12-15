import { useEffect, useMemo, useState } from "react";
import { BrandLogo, NavIcon, PlatformIcon } from "./Brand.jsx";
import { agents } from "./RobotCircle.jsx";
import "./Publishing.css";

const API = "";

const navItems = ["Workspace", "AI Crew", "Content Studio", "Publishing", "Analytics", "Settings"];
const publisher = agents.find((agent) => agent.name === "Publisher");
const fallbackCaption = "Preview caption: final approved content will appear here after Content Studio is connected to the publishing API.";
const samples = [
  { id: "awaiting", title: "Behind the scenes: how CONTENT OS creates content", platform: "Instagram", status: "Awaiting Approval", thumb: "document" },
  { id: "mock", title: "Mock run: from idea to content in minutes", platform: "LinkedIn", status: "Mock Published", thumb: "play" },
  { id: "export", title: "Export your content for any channel", platform: "LinkedIn", status: "Exported", thumb: "layers" },
  { id: "attention", title: "Update the campaign brief and regenerate", platform: "Instagram", status: "Needs Attention", thumb: "alert" },
];

export default function Publishing({ campaign, campaignId, sse, studioSession, onBack, onWorkspace, onAICrew, onContentStudio }) {
  const liveEvents = sse?.events || [];
  const isStreaming = sse?.isStreaming || false;

  // Pull live publishing state from SSE snapshot events
  const liveState = useMemo(() => {
    const snap = liveEvents.findLast(e => e.type === "snapshot" || (e.type === "status" && e.data?.updates?.publishing_status));
    return snap?.data?.updates || snap?.data || {};
  }, [liveEvents]);

  const livePublishStatus = liveState.publishing_status || liveState.terminal_state || null;
  const liveReceipt       = liveState.receipt || null;
  const liveKey           = liveState.idempotency_key || null;

  // Build real items — active campaign first, then sample previews
  const activeTitle = campaign.prompt?.trim() || "Plan content faster with an autonomous AI team";
  const activeStatus = livePublishStatus
    ? (livePublishStatus === "simulated" ? "Mock Published" : livePublishStatus === "published" ? "Published" : livePublishStatus === "rejected" ? "Rejected" : livePublishStatus === "needs_review" ? "Needs Attention" : "Ready to Publish")
    : (campaignId ? "Ready to Publish" : "No Campaign");
  const activeItem = { id: "active", title: activeTitle, platform: campaign.platform, status: activeStatus, thumb: "publisher" };
  const items = useMemo(() => [activeItem, ...samples], [activeTitle, campaign.platform, activeStatus]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("All");
  const [selectedId, setSelectedId] = useState("active");
  const [mode, setMode] = useState("mock");
  const [notice, setNotice] = useState(campaignId ? "Live campaign connected." : "No campaign running — use Workspace → Generate Content first.");
  const filtered = items.filter((item) => (filter === "All" || item.status === filter) && item.title.toLowerCase().includes(query.trim().toLowerCase()));
  const selected = items.find((item) => item.id === selectedId) || activeItem;
  useEffect(() => { if (filtered.length && !filtered.some((item) => item.id === selectedId)) setSelectedId(filtered[0].id); }, [filter, query]);

  const caption = selected.id === "active" ? (studioSession.caption || fallbackCaption) : fallbackCaption;
  const hashtags = selected.id === "active" && studioSession.hashtags ? studioSession.hashtags.split(/\s+/).filter(Boolean) : ["#ContentOS", "#AIContent", "#ContentWorkflow"];
  function navigate(label) {
    if (label === "Workspace") return onWorkspace();
    if (label === "AI Crew") return onAICrew();
    if (label === "Content Studio") return onContentStudio();
    setNotice(label === "Publishing" ? "You are already in Publishing." : `${label} remains available as a future destination.`);
  }
  function attemptOperation() {
    setNotice(mode === "mock" ? "Mock publishing is unavailable until the React approval and publishing endpoints are connected. Nothing was posted and no receipt was created." : "Export is unavailable until the React publishing endpoint is connected. No files were created.");
  }

  return <main className="publishing-shell">
    <aside className="publishing-sidebar"><button className="publishing-logo" onClick={onBack} aria-label="Return to landing page"><BrandLogo tone="dark" /></button><nav aria-label="Main navigation">{navItems.map((label) => <button key={label} className={label === "Publishing" ? "active" : ""} aria-current={label === "Publishing" ? "page" : undefined} onClick={() => navigate(label)}><NavIcon name={label}/>{label}</button>)}</nav></aside>
    <section className="publishing-main">
      <header className="publishing-header"><div><h1>Publishing</h1><p>Manage reviewed content, controlled publishing, exports, and receipts.</p></div><img src={publisher.img} alt="Publisher robot"/></header>
      <div className="publishing-toolbar"><label className="queue-search"><span aria-hidden="true">⌕</span><span className="sr-only">Search content</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search content…"/></label><label className="status-filter"><span className="sr-only">Filter by publishing status</span><select value={filter} onChange={(event) => setFilter(event.target.value)}><option>All</option><option>Awaiting Approval</option><option>Ready to Publish</option><option>Mock Published</option><option>Exported</option><option>Needs Attention</option></select><span>⌄</span></label></div>
      <div className="publishing-workspace">
        <section className="queue-pane"><div className="queue-heading"><h2>Content Queue</h2><span>Preview data</span></div><div className="queue-items">{filtered.length ? filtered.map((item) => <button key={item.id} className={`queue-item${selected.id === item.id ? " selected" : ""}`} onClick={() => setSelectedId(item.id)} aria-pressed={selected.id === item.id}><Thumbnail type={item.thumb}/><div><b>{item.title}</b><span><PlatformIcon platform={item.platform}/><small className={`queue-status status-${item.status.toLowerCase().replaceAll(" ", "-")}`}>{item.status}{item.status === "Mock Published" ? " · simulated" : ""}</small></span></div></button>) : <div className="queue-empty"><b>No matching content</b><p>Try another search or status.</p><button onClick={() => { setQuery(""); setFilter("All"); }}>Clear filters</button></div>}</div></section>
        <section className="publish-preview" aria-label="Selected content preview">
          <div className="publish-title"><div><PlatformIcon platform={selected.platform}/><h2>{selected.title}</h2></div><span>{selected.status}</span></div>
          <div className="final-content"><div className="final-visual"><span>PREVIEW VISUAL</span>{selected.thumb === "publisher" ? <img src={publisher.img} alt="Publisher robot in reviewed visual preview"/> : <Thumbnail type={selected.thumb}/>}<b>{selected.platform} content</b></div><div className="final-copy"><h3>Final caption</h3><p>{caption}</p><div className="publish-hashtags">{hashtags.slice(0,4).map((tag) => <span key={tag}>{tag}</span>)}</div><dl><dt>Platform</dt><dd><PlatformIcon platform={selected.platform}/>{selected.platform}</dd><dt>Visual</dt><dd>Illustrative preview data · no generated asset confirmed</dd></dl></div></div>
          <div className="publishing-controls"><div className="mode-row"><b>Publishing mode</b><div className="mode-selector" role="radiogroup" aria-label="Publishing mode"><button role="radio" aria-checked={mode === "mock"} className={mode === "mock" ? "active" : ""} onClick={() => setMode("mock")}>Mock Publish</button><button role="radio" aria-checked={mode === "export"} className={mode === "export" ? "active" : ""} onClick={() => setMode("export")}>Export</button></div></div><p className="mode-note">{mode === "mock" ? "Mock publishing creates a local simulated receipt. Nothing is posted to social media." : "Export will create a local content package when the publishing endpoint is connected."}</p><p className="unavailable-note">Real social publishing and scheduling are not configured.</p><div className="publish-actions"><button className="publish-primary" aria-disabled="true" onClick={attemptOperation}>{mode === "mock" ? "Mock Publish" : "Export Content"}</button><button className="return-studio" onClick={onContentStudio}>← Return to Content Studio</button></div></div>
          <details className="publish-details"><summary>Approval, destination & receipt <span>⌄</span></summary><div><dl><dt>Approval</dt><dd>No backend approval record is connected.</dd><dt>Destination</dt><dd>{selected.platform} · preview destination only</dd><dt>Publisher state</dt><dd>React publishing endpoint unavailable</dd><dt>Receipt</dt><dd>No receipt. A receipt appears only after an actual backend operation completes.</dd></dl></div></details>
          <p className="publishing-notice" role="status">{notice}</p>
        </section>
      </div>
    </section>
  </main>;
}

function Thumbnail({ type }) { return <span className={`content-thumb thumb-${type}`} aria-hidden="true"><i>{type === "document" ? "≡" : type === "play" ? "▶" : type === "layers" ? "▱" : type === "alert" ? "!" : "∞"}</i></span>; }
