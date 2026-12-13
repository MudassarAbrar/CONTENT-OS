import { useState } from "react";
import { agents } from "./RobotCircle.jsx";
import { BrandLogo } from "./Brand.jsx";
import "./Landing.css";

// card order from the Electric Azure design (Manager in the middle)
const order = [4, 5, 6, 0, 1, 2, 3];
const icons = ["C", "✿", "➤", "▥", "⌕", "★", "≣"];

export default function Landing({ onReplay, onStart }) {
  const [note, setNote] = useState("");
  const soon = () => setNote("The workspace arrives in the next stage.");
  const toCrew = () => document.querySelector(".cards").scrollIntoView({ behavior: "smooth", block: "center" });

  return (
    <div className="landing">
      <nav className="top">
        <BrandLogo tone="light" />
        <div className="links">
          <button onClick={soon}>Product</button>
          <button onClick={toCrew}>AI Crew</button>
          <button onClick={soon}>How it Works</button>
          <button onClick={soon}>Use Cases</button>
        </div>
        <button className="ghost" onClick={soon}>Log in</button>
        <button className="solid" onClick={onStart}>Get Started ↗</button>
      </nav>

      <section className="hero">
        <div className="copy">
          <p className="badge">⚡ AI Content Creation Platform</p>
          <h2>Your ideas.<br /><span>Our AI <u>crew.</u></span></h2>
          <p>Seven specialized AI agents to research, write, design, publish and analyze content for LinkedIn &amp; Instagram.</p>
          <button className="solid" onClick={onStart}>Start Creating →</button>
          <button className="ghost" onClick={onReplay}>▶ Watch Demo</button>
          <p className="note" role="status">{note}</p>
        </div>

        <div className="side">
          <p className="sticky">Create<br />Plan<br />Publish<br />Analyze</p>
          <ul className="cards">
            {order.map((i) => (
              <li key={i} className={`card card-${i}`} style={{ "--c": agents[i].color }}>
                <img src={agents[i].img} alt={agents[i].name + " robot"} />
                <i aria-hidden="true">{icons[i]}</i>
                <span>{agents[i].name}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <button className="again" onClick={onReplay}>↻ Replay Crew Intro</button>
    </div>
  );
}
