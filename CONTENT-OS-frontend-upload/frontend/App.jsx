import { useState, useRef, useLayoutEffect, useEffect, useCallback } from "react";
import { gsap } from "gsap";
import RobotCircle, { agents } from "./RobotCircle.jsx";
import Landing from "./Landing.jsx";
import Workspace from "./Workspace.jsx";
import ContentStudio from "./ContentStudio.jsx";
import AICrew from "./AICrew.jsx";
import Publishing from "./Publishing.jsx";

const API = "";

// ── Session storage for intro ────────────────────────────────────────────────
function alreadySeen() {
  try {
    const seen = sessionStorage.getItem("contentos-intro");
    sessionStorage.setItem("contentos-intro", "yes");
    return seen === "yes";
  } catch {
    return false;
  }
}
const firstView = alreadySeen() ? "landing" : "intro";

// ── Shared SSE hook — lives in App so every page shares the same stream ──────
function useCampaignSSE(campaignId) {
  const [events, setEvents]           = useState([]);
  const [stageStatus, setStageStatus] = useState({});
  const [awaitingApproval, setAwaitingApproval] = useState(null);
  const [isStreaming, setIsStreaming]  = useState(false);
  const [streamError, setStreamError] = useState(null);
  const [liveState, setLiveState]     = useState({});
  const esRef   = useRef(null);
  const retries = useRef(0);
  const MAX_RETRY = 5;

  const connect = useCallback(() => {
    if (!campaignId) return;
    if (esRef.current) esRef.current.close();
    const url = `${API}/api/campaigns/${campaignId}/events`;
    const es = new EventSource(url);
    esRef.current = es;
    setIsStreaming(true);
    setStreamError(null);

    es.onmessage = (e) => {
      let parsed;
      try { parsed = JSON.parse(e.data); } catch { return; }
      setEvents((prev) => [...prev, { ...parsed, _ts: Date.now() }]);
      if (parsed.type === "stage" && parsed.data?.stage) {
        setStageStatus((prev) => ({ ...prev, [parsed.data.stage]: parsed.data.status }));
      }
      if (parsed.type === "snapshot" || parsed.type === "status") {
        // Accumulate safe state updates
        if (parsed.data && typeof parsed.data === "object") {
          setLiveState((prev) => ({ ...prev, ...parsed.data }));
        }
      }
      if (parsed.type === "interrupt") setAwaitingApproval(parsed.data);
      if (parsed.type === "done")  { setIsStreaming(false); es.close(); }
      if (parsed.type === "error") { setStreamError(parsed.data?.message || "Pipeline error"); setIsStreaming(false); es.close(); }
    };
    es.onerror = () => {
      es.close();
      setIsStreaming(false);
      if (retries.current < MAX_RETRY) {
        retries.current += 1;
        setStreamError(`Reconnecting… (${retries.current}/${MAX_RETRY})`);
        setTimeout(connect, 3000);
      } else {
        setStreamError("Could not reach the pipeline server.");
      }
    };
  }, [campaignId]);

  useEffect(() => {
    if (campaignId) { retries.current = 0; connect(); }
    return () => esRef.current?.close();
  }, [campaignId, connect]);

  const reset = useCallback(() => {
    esRef.current?.close();
    setEvents([]); setStageStatus({}); setAwaitingApproval(null);
    setIsStreaming(false); setStreamError(null); setLiveState({});
    retries.current = 0;
  }, []);

  return { events, stageStatus, awaitingApproval, setAwaitingApproval,
           isStreaming, streamError, liveState, connect, reset };
}

// ── App ──────────────────────────────────────────────────────────────────────
export default function App() {
  const [view, setView]       = useState(firstView);
  const [run, setRun]         = useState(0);
  const [campaign, setCampaign]           = useState({ prompt: "", platform: "LinkedIn" });
  const [studioSession, setStudioSession] = useState({ selectedHook: 0, caption: "", hashtags: "", conversation: null });
  // Live campaign tracking shared across all pages
  const [campaignId, setCampaignId]       = useState(null);
  const fast = useRef(false);
  const root = useRef(null);

  const sse = useCampaignSSE(campaignId);

  // When a new campaign is started from Workspace, receive its id
  function onCampaignStarted(id, brief) {
    setCampaignId(id);
    if (brief) setCampaign(brief);
    sse.reset();
  }

  function finish(skipped) {
    fast.current = skipped;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo(0, 0);
    setView(reduced ? "landing" : "moving");
  }
  function replayIntro()   { window.scrollTo(0, 0); setRun(run + 1); setView("intro"); }
  function openWorkspace() { window.scrollTo(0, 0); setView("workspace"); }
  function openLanding()   { window.scrollTo(0, 0); setView("landing"); }
  function openStudio(brief) { if (brief) setCampaign(brief); window.scrollTo(0, 0); setView("studio"); }
  function openCrew()      { window.scrollTo(0, 0); setView("crew"); }
  function openPublishing(){ window.scrollTo(0, 0); setView("publishing"); }

  useLayoutEffect(() => {
    if (view !== "moving") return;
    const time = fast.current ? 0.5 : 0.9;
    const flyers = [];
    const ctx = gsap.context(() => {
      const t = gsap.timeline({ onComplete: () => setView("landing") });
      agents.forEach((a, i) => {
        const from = root.current.querySelector(`.bot-${i} .float`).getBoundingClientRect();
        const to   = root.current.querySelector(`.card-${i} img`).getBoundingClientRect();
        const img  = document.createElement("img");
        img.src = a.img; img.alt = ""; img.className = "flyer";
        document.body.appendChild(img);
        flyers.push(img);
        gsap.set(img, { left: from.left, top: from.top, width: from.width });
        t.to(img, { left: to.left, top: to.top, width: to.width, duration: time, ease: "power3.inOut" }, 0);
      });
      gsap.set(".card img", { opacity: 0 });
      gsap.set(".intro .float", { opacity: 0 });
      t.to(".intro", { opacity: 0, duration: time * 0.6 }, 0)
       .fromTo(".landing", { opacity: 0 }, { opacity: 1, duration: time * 0.8 }, time * 0.2);
    }, root);
    return () => { ctx.revert(); flyers.forEach((f) => f.remove()); };
  }, [view]);

  return (
    <div ref={root} className="app">
      {view !== "landing" && view !== "workspace" && view !== "studio" && view !== "crew" && view !== "publishing" && (
        <div className={"intro" + (view === "moving" ? " leaving" : "")}>
          <RobotCircle key={run} onDone={finish} />
        </div>
      )}
      {view !== "intro" && view !== "workspace" && view !== "studio" && view !== "crew" && view !== "publishing" && (
        <Landing onReplay={replayIntro} onStart={openWorkspace} />
      )}
      {view === "workspace" && (
        <Workspace
          campaign={campaign}
          onCampaignChange={setCampaign}
          onCampaignStarted={onCampaignStarted}
          campaignId={campaignId}
          sse={sse}
          onBack={openLanding}
          onOpenStudio={openStudio}
          onAICrew={openCrew}
          onPublishing={openPublishing}
        />
      )}
      {view === "studio" && (
        <ContentStudio
          campaign={campaign}
          campaignId={campaignId}
          sse={sse}
          studioSession={studioSession}
          onStudioSessionChange={setStudioSession}
          onCampaignChange={setCampaign}
          onWorkspace={openWorkspace}
          onAICrew={openCrew}
          onPublishing={openPublishing}
          onBack={openLanding}
        />
      )}
      {view === "crew" && (
        <AICrew
          onBack={openLanding}
          onWorkspace={openWorkspace}
          onContentStudio={() => openStudio()}
          onPublishing={openPublishing}
        />
      )}
      {view === "publishing" && (
        <Publishing
          campaign={campaign}
          campaignId={campaignId}
          sse={sse}
          studioSession={studioSession}
          onBack={openLanding}
          onWorkspace={openWorkspace}
          onAICrew={openCrew}
          onContentStudio={() => openStudio()}
        />
      )}
    </div>
  );
}
