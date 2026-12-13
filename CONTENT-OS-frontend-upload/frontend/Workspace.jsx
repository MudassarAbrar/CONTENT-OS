import { useState } from "react";
import { agents } from "./RobotCircle.jsx";
import { BrandLogo, NavIcon, PlatformIcon } from "./Brand.jsx";
import "./Workspace.css";

const navItems = ["Workspace", "AI Crew", "Content Studio", "Publishing", "Analytics", "Settings"];
const quickStarts = [["LinkedIn", "Create a LinkedIn Post", "LinkedIn"], ["Instagram", "Plan an Instagram Campaign", "Instagram"], ["Calendar", "Build a Content Calendar", "Calendar"], ["Analytics", "Analyze My Performance", "Analytics"]];
const crewOrder = [4, 5, 6, 0, 1, 2, 3];
const crewDescriptions = { Manager: "Coordinates the content workflow", Researcher: "Finds trends and supporting evidence", "Hook Writer": "Develops attention-focused openings", "Script Writer": "Drafts structured content", Designer: "Plans visual direction", Publisher: "Prepares approved publishing plans", Analyst: "Reviews supplied performance data" };

export default function Workspace({ onBack }) {
  const [platform, setPlatform] = useState("LinkedIn");
  const [prompt, setPrompt] = useState("");
  const [notice, setNotice] = useState("");
  const previewGenerate = () => {
    if (!prompt.trim()) return setNotice("Add a content idea to preview the workflow.");
    setNotice(`${platform} brief saved in this preview. Content generation is not connected to the backend yet.`);
  };
  const chooseQuickStart = (label, targetPlatform) => {
    const ideas = { LinkedIn: "Write an insightful LinkedIn post about ", Instagram: "Plan a visual Instagram campaign about ", Calendar: "Build a one-week content calendar around ", Analytics: "Review the performance of my latest content campaign" };
    const platformSpecific = targetPlatform === "LinkedIn" || targetPlatform === "Instagram";
    if (prompt.trim() && platformSpecific && targetPlatform !== platform) {
      setNotice(`${label} is for ${targetPlatform}. Your ${platform} selection and current prompt were preserved. Switch platforms or start a new project first.`);
      return;
    }
    if (prompt.trim() && !window.confirm("Replace your current prompt with this Quick Start template?")) {
      setNotice("Quick Start cancelled. Your current prompt was preserved.");
      return;
    }
    setPrompt(ideas[targetPlatform]);
    if (platformSpecific) setPlatform(targetPlatform);
    setNotice(`${label} template loaded. This is a frontend preview.`);
  };
  const newProject = () => {
    if (prompt.trim() && !window.confirm("Start a new project? Your current prompt will be cleared.")) return;
    setPrompt("");
    setPlatform("LinkedIn");
    setNotice("New project started. Prompt cleared and platform reset to LinkedIn.");
  };
  const unavailable = (label) => setNotice(`${label} is not implemented in this frontend preview. You are still in Workspace.`);

  return (
    <main className="workspace-shell">
      <aside className="ws-sidebar">
        <button className="ws-logo" onClick={onBack} aria-label="Return to landing page"><BrandLogo tone="dark" /></button>
        <button className="new-project" onClick={newProject}><span>＋</span> New Project</button>
        <nav aria-label="Workspace navigation">
          {navItems.map((label) => <button key={label} className={label === "Workspace" ? "active" : ""} aria-current={label === "Workspace" ? "page" : undefined} onClick={() => label === "Workspace" ? setNotice("You are already in Workspace.") : unavailable(label)}><NavIcon name={label} />{label}{label !== "Workspace" && <small>Preview</small>}</button>)}
        </nav>
        <button className="crew-ready" onClick={() => document.querySelector(".crew-showcase")?.scrollIntoView({ behavior: "smooth" })}><span>ϟ</span><b>Meet your AI Crew<br /><small>Preview roster</small></b><i>→</i></button>
      </aside>

      <section className="ws-main">
        <header className="ws-header">
          <div><h1>Hey, <span>Creator!</span> <em>👋</em></h1><p>Turn your ideas into powerful content with your AI Crew.</p></div>
          <div className="ws-profile"><button aria-label="Notifications" onClick={() => unavailable("Notifications")}><NavIcon name="Bell" /><i /></button><span aria-hidden="true">C</span><b>Creator</b></div>
        </header>

        <div className="prompt-card">
          <label htmlFor="content-idea"><span>✦</span> What’s your content idea today?</label>
          <textarea id="content-idea" value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="e.g. Share five practical ways small brands can use AI..." />
          <div className="prompt-actions">
            <button className="attach" onClick={() => setNotice("Attachments are a preview interaction only.")} aria-label="Attach a file">⌕</button>
            <label className="platform-select"><PlatformIcon platform={platform} className="platform-icon" /><span className="sr-only">Platform</span><select value={platform} onChange={(event) => { setPlatform(event.target.value); setNotice(`${event.target.value} selected. Your prompt was preserved.`); }}><option value="LinkedIn">LinkedIn</option><option value="Instagram">Instagram</option></select><svg className="select-chevron" viewBox="0 0 12 8" aria-hidden="true"><path d="m1 1 5 5 5-5" /></svg></label>
            <button className="generate" onClick={previewGenerate}>✦ Generate Content</button>
          </div>
          <p className="preview-note" role="status">{notice || "Preview mode — content generation and publishing are not connected to the backend."}</p>
        </div>

        <section className="quick-section">
          <div className="section-heading"><div><p>GET MOVING FAST</p><h2>Quick Starts</h2></div><span>Choose a guided starting point</span></div>
          <div className="quick-grid">{quickStarts.map(([icon, label, targetPlatform], index) => <button key={label} onClick={() => chooseQuickStart(label, targetPlatform)} style={{ "--delay": `${index * 60}ms` }}>{icon === "LinkedIn" || icon === "Instagram" ? <PlatformIcon platform={icon} className="quick-platform-icon" /> : <NavIcon name={icon} className="quick-nav-icon" />}<b>{label}</b><span>Start with template →</span></button>)}</div>
        </section>

        <section className="crew-showcase">
          <div className="crew-heading"><div><p>MEET THE TEAM</p><h2>Your AI Crew</h2></div><button onClick={() => setNotice("All seven crew members are shown below.")}>View All <span>→</span></button></div>
          <div className="crew-line">{crewOrder.map((i) => <article key={agents[i].name} className={agents[i].name === "Manager" ? "manager" : ""} style={{ "--agent": agents[i].color }}>{agents[i].name === "Manager" && <small>CREW LEAD</small>}<img src={agents[i].img} alt={`${agents[i].name} robot`} /><b>{agents[i].name}</b><i /></article>)}</div>
        </section>
      </section>

      <aside className="status-panel">
        <div className="status-title"><div><p>FRONTEND PREVIEW</p><h2>AI Crew Roster</h2></div><span><i /> Offline</span></div>
        <p className="status-disclaimer">Agent status is unavailable until the workspace is connected to the backend.</p>
        <div className="status-list">{crewOrder.map((i) => <article key={agents[i].name}><div className="status-avatar" style={{ "--agent": agents[i].color }}><img src={agents[i].img} alt="" /></div><div><b>{agents[i].name}</b><p>{crewDescriptions[agents[i].name]}</p></div><span aria-label="Not connected">—</span></article>)}</div>
        <div className="status-foot"><span>○</span><div><b>Backend not connected</b><p>Roster shown for interface preview only</p></div></div>
      </aside>
    </main>
  );
}
