import { useState, useRef, useLayoutEffect } from "react";
import { gsap } from "gsap";
import RobotCircle, { agents } from "./RobotCircle.jsx";
import Landing from "./Landing.jsx";
import Workspace from "./Workspace.jsx";

// the full intro only plays on the first visit of a browser session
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

export default function App() {
  const [view, setView] = useState(firstView); // intro, moving, landing
  const [run, setRun] = useState(0);
  const fast = useRef(false);
  const root = useRef(null);

  function finish(skipped) {
    fast.current = skipped;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo(0, 0);
    setView(reduced ? "landing" : "moving");
  }

  function replayIntro() {
    window.scrollTo(0, 0);
    setRun(run + 1);
    setView("intro");
  }

  function openWorkspace() {
    window.scrollTo(0, 0);
    setView("workspace");
  }

  function openLanding() {
    window.scrollTo(0, 0);
    setView("landing");
  }

  // fly each robot from its spot on the circle into its card
  useLayoutEffect(() => {
    if (view !== "moving") return;
    const time = fast.current ? 0.5 : 0.9;
    const flyers = [];
    const ctx = gsap.context(() => {
      const t = gsap.timeline({ onComplete: () => setView("landing") });
      agents.forEach((a, i) => {
        const from = root.current.querySelector(`.bot-${i} .float`).getBoundingClientRect();
        const to = root.current.querySelector(`.card-${i} img`).getBoundingClientRect();
        const img = document.createElement("img");
        img.src = a.img;
        img.alt = "";
        img.className = "flyer";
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
    return () => {
      ctx.revert();
      flyers.forEach((f) => f.remove());
    };
  }, [view]);

  return (
    <div ref={root} className="app">
      {view !== "landing" && view !== "workspace" && (
        <div className={"intro" + (view === "moving" ? " leaving" : "")}>
          <RobotCircle key={run} onDone={finish} />
        </div>
      )}
      {view !== "intro" && view !== "workspace" && (
        <Landing onReplay={replayIntro} onStart={openWorkspace} />
      )}
      {view === "workspace" && <Workspace onBack={openLanding} />}
    </div>
  );
}
