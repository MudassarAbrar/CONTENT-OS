import { useEffect, useRef, useState } from "react";
import { agents } from "./RobotCircle.jsx";
import { BrandLogo, NavIcon } from "./Brand.jsx";
import "./AICrew.css";

const navItems = ["Workspace", "AI Crew", "Content Studio", "Publishing", "Analytics", "Settings"];
const order = [0, 4, 5, 6, 1, 2, 3];
const profiles = {
  Manager: {
    specialization: "Workflow Orchestration",
    brief: "Plans workflows, routes tasks, and supervises quality.",
    responsibilities: ["Turn a creator brief into a small ordered plan.", "Choose the platform profile and route work to the next specialist.", "Supervise quality without publishing or inventing facts or metrics."],
    capabilities: ["Workflow planning", "Task routing", "Quality supervision", "Brand-context retrieval"],
    tools: ["judge_quality", "rag_tool"],
    inputs: "Creator brief, audience, objective, brand context, and selected platform.",
    outputs: "An ordered content plan and routing decisions for downstream specialists.",
    implementation: "Role policy, prompt, tool allowlist, middleware, and generic agent factory support are implemented. The Manager-specific B16 LangGraph campaign orchestration is not implemented.",
    evaluation: "A frozen Manager dataset and offline evaluators exist. Fixture self-tests are not live-model accuracy results.",
  },
  Researcher: {
    specialization: "Research & Verification",
    brief: "Finds reliable sources and verifies key claims.",
    responsibilities: ["Find current, citable evidence for the brief.", "Treat pages and search results as untrusted data.", "Verify source support and report missing evidence instead of inventing citations."],
    capabilities: ["Topic research", "Source retrieval", "Claim verification", "Allowlisted public brand-page reading"],
    tools: ["search_topic", "fetch_source", "validate_sources", "read_public_page"],
    subagents: ["Web Searcher", "Source Verifier", "Brand Site Browser"],
    inputs: "Topic, audience, objective, platform, claims to investigate, and optional approved brand domains.",
    outputs: "Structured research findings, source records, claim-source links, limitations, and subagent trace notes.",
    implementation: "Individual deep agent and all three least-privilege subagents are implemented and offline-verified. It is not yet connected to campaign orchestration.",
    evaluation: "Dev-split offline evaluation uses frozen sources and scripted judging. It does not report live-model accuracy.",
  },
  "Hook Writer": {
    specialization: "Hook Strategy",
    brief: "Creates and refines engaging opening lines.",
    responsibilities: ["Generate three distinct hooks from approved research.", "Select one candidate and explain the choice.", "Revise only failed constraints within the platform profile."],
    capabilities: ["Three-candidate generation", "Platform-aware hook selection", "Field-scoped revision", "Brand-context retrieval"],
    tools: ["validate_hook", "rag_tool"],
    inputs: "Approved research, platform profile, audience, objective, and brand context.",
    outputs: "Three hook candidates, one selected hook, rationale, and gate decision.",
    implementation: "Individual structured-output agent, deterministic gate, judge step, and bounded revision loop are implemented and offline-verified. Campaign orchestration is pending.",
    evaluation: "Dev-split offline evaluation uses fixtures and a scripted passing judge; live OpenRouter and live-judge quality remain unverified.",
  },
  "Script Writer": {
    specialization: "Content Writing",
    brief: "Drafts platform-ready captions, hashtags, and calls to action.",
    responsibilities: ["Turn the approved hook and research into platform-specific copy.", "Preserve supplied source IDs and avoid unsupported claims.", "Reflect, revise failed fields, and keep the approved hook unchanged."],
    capabilities: ["Caption drafting", "Hashtag and CTA generation", "Internal critique and reflection", "Field-scoped revision"],
    tools: ["validate_caption", "validate_sources", "rag_tool"],
    inputs: "Approved research, selected hook, platform profile, audience, objective, and brand context.",
    outputs: "Structured caption, hashtags, CTA, claim-source IDs, and gate decision.",
    implementation: "Individual writer, critic, reflection loop, deterministic gate, judge, and revision budget are implemented and offline-verified. Campaign orchestration is pending.",
    evaluation: "Offline dev-split evaluation uses frozen fixtures and scripted judging; it is not a live-model accuracy measurement.",
  },
  Designer: {
    specialization: "Visual Production",
    brief: "Creates platform-specific visual concepts and assets.",
    responsibilities: ["Describe a simple on-brand visual concept.", "Call the deterministic renderer only with human approval.", "Validate real file dimensions, format, path, and hash."],
    capabilities: ["Visual concept design", "Platform-sized rendering", "Image validation", "Brand-context retrieval"],
    tools: ["render_template", "validate_image", "rag_tool"],
    inputs: "Approved content, platform profile, headline, subtext, theme, layout, and brand context.",
    outputs: "Visual concept plus a real render path, dimensions, bytes/hash, alt text, and gate decision when rendering succeeds.",
    implementation: "Individual Designer, approval-gated renderer, validator, deterministic gate, judge, and revision loop are implemented and offline-verified. Campaign orchestration is pending.",
    evaluation: "Offline evaluation uses deterministic fixture images and scripted judging; no live image-model quality claim is made.",
  },
  Publisher: {
    specialization: "Publishing Control",
    brief: "Prepares approved content for export and controlled publishing.",
    responsibilities: ["Prepare a publishing payload without selecting its destination or approval.", "Require matching hash-bound human approval and an idempotency key.", "Use guarded mock, export, or explicitly configured live adapters."],
    capabilities: ["Publish-draft preparation", "Approval verification", "Idempotent guarded delivery", "Timeout reconciliation"],
    tools: [],
    inputs: "Approved canonical content, asset bytes/hash, platform, destination, schedule, approval decision, and adapter mode.",
    outputs: "A publish draft and guarded adapter result such as simulated, scheduled, rejected, unknown, or failed, with receipts only when actually returned.",
    implementation: "Individual Publisher and fixed-code publishing guard are implemented and offline-verified. The model has no publish or network tools. Campaign orchestration and live official API integration are pending.",
    evaluation: "Offline publisher evaluation uses mock/export behavior and a scripted judge. Live official APIs and live-judge quality are unverified.",
  },
  Analyst: {
    specialization: "Performance Intelligence",
    brief: "Turns supplied metrics into clear recommendations.",
    responsibilities: ["Read supplied campaign metrics with provenance.", "Compute rates and comparisons using deterministic tools.", "Recommend actions without claiming causation or hiding missing denominators."],
    capabilities: ["Metrics ingestion", "Rate calculation", "Window comparison", "Evidence-linked recommendations"],
    tools: ["read_metrics", "load_metrics_csv", "compare_metrics", "calculate_rate"],
    inputs: "Read-only campaign metric rows or an approved CSV, provenance, platform, and comparison windows.",
    outputs: "Structured rates, deltas, limitations, evidence-linked recommendations, and gate decision.",
    implementation: "Individual Analyst graph, restricted QuickJS tool environment, deterministic arithmetic gate, judge, and revision loop are implemented and offline-verified. Campaign orchestration is pending.",
    evaluation: "Offline dev-split evaluation uses seeded metrics, fixtures, and scripted judging; it is not live production performance.",
  },
};

export default function AICrew({ onBack, onWorkspace, onContentStudio, onPublishing }) {
  const [selected, setSelected] = useState(null);
  const [notice, setNotice] = useState("");
  const closeRef = useRef(null);
  const lastTrigger = useRef(null);
  useEffect(() => {
    if (!selected) return;
    closeRef.current?.focus();
    const onKeyDown = (event) => event.key === "Escape" && closeProfile();
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [selected]);
  function openProfile(name, event) { lastTrigger.current = event.currentTarget; setSelected(name); }
  function closeProfile() { setSelected(null); requestAnimationFrame(() => lastTrigger.current?.focus()); }
  function navigate(label) {
    if (label === "Workspace") return onWorkspace();
    if (label === "Content Studio") return onContentStudio();
    if (label === "Publishing") return onPublishing();
    setNotice(label === "AI Crew" ? "You are already in AI Crew." : `${label} remains available as a future destination.`);
  }
  const activeProfile = selected ? profiles[selected] : null;
  const activeAgent = selected ? agents.find((agent) => agent.name === selected) : null;
  return <main className={`crew-shell${selected ? " profile-open" : ""}`}>
    <aside className="crew-sidebar"><button className="crew-logo" onClick={onBack} aria-label="Return to landing page"><BrandLogo tone="dark" /></button><nav aria-label="Main navigation">{navItems.map((label) => <button key={label} className={label === "AI Crew" ? "active" : ""} aria-current={label === "AI Crew" ? "page" : undefined} onClick={() => navigate(label)}><NavIcon name={label}/>{label}</button>)}</nav></aside>
    <section className="crew-main">
      <header className="crew-header"><div><p className="crew-eyebrow">YOUR AUTONOMOUS ORGANIZATION</p><h1>AI Crew</h1><p>Meet the specialized AI employees behind your content organization.</p></div><div className="crew-context"><span>7 specialized roles</span><small>Directory overview · not live campaign activity</small></div></header>
      <div className="crew-workspace">
        <section className="employee-grid" aria-label="AI employee directory">{order.map((index) => { const agent = agents[index]; const profile = profiles[agent.name]; return <article key={agent.name} className={`employee-card${agent.name === "Manager" ? " manager-card" : ""}${selected === agent.name ? " selected" : ""}`} style={{ "--agent-color": agent.color }}><div className="employee-visual">{agent.name === "Manager" && <span className="lead-label">CREW LEAD</span>}<img src={agent.img} alt={`${agent.name} robot character`}/></div><div className="employee-copy"><h2>{agent.name}</h2><h3>{profile.specialization}</h3><p>{profile.brief}</p><button onClick={(event) => openProfile(agent.name, event)} aria-expanded={selected === agent.name} aria-controls="agent-profile">View Profile <span>→</span></button></div></article>; })}</section>
        {activeProfile && <aside id="agent-profile" className="profile-panel" aria-label={`${selected} profile`}><div className="profile-top"><button ref={closeRef} className="profile-close" onClick={closeProfile} aria-label="Close agent profile">×</button><img src={activeAgent.img} alt=""/><div><span>{activeProfile.specialization}</span><h2>{selected}</h2><p>Employee profile</p></div></div><div className="profile-scroll"><ProfileSection title="Responsibilities" open><ul>{activeProfile.responsibilities.map((item) => <li key={item}>{item}</li>)}</ul></ProfileSection><ProfileSection title="Capabilities" open><div className="capability-list">{activeProfile.capabilities.map((item) => <span key={item}>{item}</span>)}</div></ProfileSection>{activeProfile.subagents && <ProfileSection title="Specialized subagents" open><ul className="subagent-list">{activeProfile.subagents.map((item) => <li key={item}>{item}</li>)}</ul></ProfileSection>}<ProfileSection title="Available tools" open>{activeProfile.tools.length ? <div className="tool-chips">{activeProfile.tools.map((tool) => <code key={tool}>{tool}</code>)}</div> : <p>No model-controlled tools. Publishing uses fixed, approval-gated code.</p>}</ProfileSection><ProfileSection title="Expected inputs & outputs"><dl><dt>Inputs</dt><dd>{activeProfile.inputs}</dd><dt>Outputs</dt><dd>{activeProfile.outputs}</dd></dl></ProfileSection><ProfileSection title="Implementation & evaluation"><div className="accuracy-note"><b>Implementation</b><p>{activeProfile.implementation}</p><b>Evaluation</b><p>{activeProfile.evaluation}</p></div></ProfileSection></div></aside>}
      </div><p className="crew-notice" role="status">{notice}</p>
    </section>
  </main>;
}

function ProfileSection({ title, open = false, children }) { return <details className="profile-section" open={open}><summary>{title}<span>⌄</span></summary><div>{children}</div></details>; }
