import { useState, useEffect, useRef } from "react";
import { gsap } from "gsap";
import { BrandLogo } from "./Brand.jsx";
import "./RobotCircle.css";
import manager from "./robots/manager.webp";
import managerBody from "./robots/manager-body.webp";
import managerArm from "./robots/manager-arm.webp";
import designer from "./robots/designer.webp";
import publisher from "./robots/publisher.webp";
import analyst from "./robots/analyst.webp";
import researcher from "./robots/researcher.webp";
import hook from "./robots/hook-writer.webp";
import script from "./robots/script-writer.webp";

import hookBody from "./robots/hook-writer-body.webp";
import hookArm from "./robots/hook-writer-arm.webp";
import scriptBody from "./robots/script-writer-body.webp";
import scriptArm from "./robots/script-writer-arm.webp";
import designerBody from "./robots/designer-body.webp";
import designerArm from "./robots/designer-arm.webp";
import publisherBody from "./robots/publisher-body.webp";
import publisherArm from "./robots/publisher-arm.webp";
import analystBody from "./robots/analyst-body.webp";
import analystArm from "./robots/analyst-arm.webp";

// layered robots: body + one moving arm (pivot = where the arm rotates)
const layers = {
  0: [managerBody, managerArm, "34.7% 55.8%"],
  5: [hookBody, hookArm, "69.2% 59.1%"],
  6: [scriptBody, scriptArm, "71.9% 55.7%"],
  1: [designerBody, designerArm, "31.3% 64.1%"],
  2: [publisherBody, publisherArm, "69.6% 54.9%"],
  3: [analystBody, analystArm, "68.0% 57.4%"],
};

// order = clockwise, starting from the back of the circle
export const agents = [
  { name: "Manager", img: manager, color: "#2f9bff" },
  { name: "Designer", img: designer, color: "#ff4fc3" },
  { name: "Publisher", img: publisher, color: "#a57bff" },
  { name: "Analyst", img: analyst, color: "#4d7dff" },
  { name: "Researcher", img: researcher, color: "#6fc3ff" },
  { name: "Hook Writer", img: hook, color: "#ffc53d" },
  { name: "Script Writer", img: script, color: "#22e6e0" },
];

// who gets an intro (index in the agents list)
const intros = [
  { i: 0, text: "I coordinate your AI crew." },
  { i: 4, text: "I uncover trends and insights." },
  { i: 5, text: "I create scroll-stopping hooks." },
  { i: 6, text: "I turn ideas into scripts." },
  { i: 1, text: "I bring your ideas to life." },
  { i: 2, text: "I schedule and publish content." },
  { i: 3, text: "I turn data into insights." },
];
// wider spacing than a perfect circle, so names don't collide
const angles = [-90, -42, 8, 62, 118, 172, 222];

export default function RobotCircle({ onDone }) {
  const [picked, setPicked] = useState(null);
  const [small, setSmall] = useState(window.innerWidth < 640);
  const [width, setWidth] = useState(0);
  const [status, setStatus] = useState("idle"); // idle, playing, paused, done
  const stage = useRef(null);
  const tl = useRef(null);
  const saved = useRef(null); // keeps our place if the window is resized
  const [ready, setReady] = useState(false);
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {
    const imgs = [...stage.current.querySelectorAll("img")];
    Promise.all(imgs.map((img) => img.decode().catch(() => {}))).then(() => setReady(true));
  }, []);

  // autoplay once, 0.3s after everything is ready
  useEffect(() => {
    if (!ready || reduced) return;
    const timer = setTimeout(() => {
      if (tl.current && tl.current.time() === 0) {
        tl.current.play();
        setStatus("playing");
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [ready]);

  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    ro.observe(stage.current);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    const check = () => setSmall(window.innerWidth < 640);
    window.addEventListener("resize", check);
    return () => window.removeEventListener("resize", check);
  }, []);

  // all numbers are in "% of stage width"
  const cy = small ? 66 : 39;
  const rx = small ? 36 : 40;
  const ry = small ? 40 : 18;
  const base = small ? 24 : 17;

  const spots = agents.map((a, i) => {
    const angle = (angles[i] * Math.PI) / 180;
    const depth = (Math.sin(angle) + 1) / 2; // 0 = back, 1 = front
    const size = base * (0.74 + 0.26 * depth) * (i === 0 ? 1.12 : 1);
    return { depth, size, x: 50 + rx * Math.cos(angle), y: cy + ry * Math.sin(angle) };
  });

  // one master timeline for all intros. rebuilt if the stage size changes
  useEffect(() => {
    if (!width) return;
    const ctx = gsap.context(() => {
      const t = gsap.timeline({ paused: true, onComplete: () => onDone(false) });
      const unit = width / 100;

      // timing per robot (seconds)
      const TRAVEL = reduced ? 0.01 : 0.6;
      const GESTURE = reduced ? 1.6 : 1.2;

      // only animate things that really exist on this robot
      const exists = (selector) => stage.current.querySelector(selector) !== null;

      intros.forEach(({ i }, n) => {
        const bot = `.bot-${i}`;
        const act = `${bot} .act`;
        const arm = `${bot} .arm`;
        const fx = `${bot} .fx`;
        const bits = `${bot} .fx i`;
        const s = spots[i];
        const big = small ? 42 : 25;
        const move = reduced
          ? { duration: TRAVEL }
          : { x: (50 - s.x) * unit, y: (cy + (small ? 10 : 9) - s.y) * unit, scale: big / s.size, duration: TRAVEL, ease: "power2.inOut" };

        // two waddle steps that last exactly as long as the walk
        const waddle = () => {
          const w = gsap.timeline();
          if (reduced) return w;
          const step = TRAVEL / 4;
          [-7, 7].forEach((tilt) => {
            w.to(act, { yPercent: -10, rotation: tilt, scaleY: 1.05, scaleX: 0.96, duration: step, ease: "sine.out" })
              .to(act, { yPercent: 0, rotation: 0, scaleY: 0.95, scaleX: 1.04, duration: step, ease: "sine.in" });
          });
          return w.to(act, { scaleX: 1, scaleY: 1, duration: 0.1 });
        };
        const wiggle = (deg, time, times) =>
          gsap.fromTo(arm, { rotation: 0 }, { rotation: deg, duration: time, yoyo: true, repeat: times * 2 - 1, ease: "sine.inOut" });

        // Manager: wave the arm layer
        const wave = (a) =>
          a.add(wiggle(-18, 0.18, 3), 0).to(act, { yPercent: -6, duration: 0.27, yoyo: true, repeat: 3 }, 0);

        // Researcher: tilt and scan with the lens (no arm layer)
        const scan = (a) =>
          a.to(act, { rotation: -9, duration: 0.25, ease: "back.out(2)" }, 0)
            .to(".scan", { autoAlpha: 1, duration: 0.1 }, 0)
            .fromTo(".scanline", { yPercent: -45 }, { yPercent: 45, duration: 0.27, yoyo: true, repeat: 3, ease: "sine.inOut" }, 0)
            .to(act, { rotation: 9, duration: 0.5, ease: "sine.inOut" }, 0.35)
            .to(act, { rotation: 0, duration: 0.25 }, 0.9)
            .to(".scan", { autoAlpha: 0, duration: 0.1 }, 1.08);

        // the other five have an arm layer plus effects
        const effects = {
          5: (a) =>
            a.to(act, { yPercent: -20, scaleY: 1.08, duration: 0.28, yoyo: true, repeat: 1, ease: "power2.out" }, 0)
              .fromTo(bits, { scale: 0, rotation: -30 }, { scale: 1, rotation: 10, duration: 0.25, stagger: 0.1, ease: "back.out(3)" }, 0.1)
              .add(wiggle(-9, 0.15, 2), 0.55),
          6: (a) =>
            a.add(wiggle(9, 0.12, 5), 0)
              .fromTo(bits, { scaleX: 0 }, { scaleX: 1, duration: 0.4, stagger: 0.25, ease: "none" }, 0.1)
              .to(act, { rotation: -5, duration: 0.6, yoyo: true, repeat: 1, ease: "sine.inOut" }, 0),
          1: (a) =>
            a.add(wiggle(10, 0.3, 2), 0)
              .fromTo(bits, { scale: 0, y: 30 }, { scale: 1, y: -25, rotation: 180, duration: 0.95, stagger: 0.04, ease: "power1.out" }, 0)
              .to(act, { rotation: 8, duration: 0.3, yoyo: true, repeat: 3, ease: "sine.inOut" }, 0),
          2: (a) =>
            a.to(act, { scale: 1.07, duration: 0.25, ease: "back.out(2)" }, 0)
              .add(wiggle(-8, 0.2, 2), 0)
              .fromTo(bits, { x: 0, y: 0, rotation: -10, scale: 0.4 }, { x: -10 * unit, y: -8 * unit, rotation: -30, scale: 1.2, duration: 1, ease: "power1.in" }, 0.1)
              .to(act, { scale: 1, duration: 0.25 }, 0.9),
          3: (a) => {
            a.add(wiggle(7, 0.3, 2), 0)
              .fromTo(bits, { scaleY: 0 }, { scaleY: 1, duration: 0.35, stagger: 0.12, ease: "back.out(1.7)" }, 0.1);
            if (exists(`${fx} path`)) {
              a.fromTo(`${fx} path`, { strokeDashoffset: 100 }, { strokeDashoffset: 0, duration: 0.65, ease: "none" }, 0.35);
            }
          },
        };

        const action = () => {
          const a = gsap.timeline();
          a.to({}, { duration: GESTURE }, 0); // every gesture lasts the same
          if (reduced) return a;
          if (i === 0 && exists(arm)) wave(a);
          if (i === 4 && exists(".scan")) scan(a);
          if (effects[i] && exists(arm) && exists(fx)) {
            a.to(fx, { autoAlpha: 1, duration: 0.1 }, 0);
            effects[i](a);
            a.to(fx, { autoAlpha: 0, duration: 0.15 }, GESTURE - 0.15);
          }
          return a;
        };

        // the others stay dim between turns, so the stage doesn't flash
        const others = gsap.utils.toArray(".bot .dim").filter((el) => !el.closest(bot));
        const back = reduced ? { x: 0, y: 0, scale: 1, duration: TRAVEL } : { x: 0, y: 0, scale: 1, duration: TRAVEL, ease: "power2.inOut" };
        const leave = TRAVEL + GESTURE;

        t.addLabel(`intro${n}`)
          .set(bot, { zIndex: 50, transformOrigin: `50% ${s.size * 0.9375 * unit}px` })
          .to(others, { filter: "brightness(0.42) saturate(0.7)", duration: 0.2 }, `intro${n}`)
          .to(`${bot} .dim`, { filter: "brightness(1) saturate(1)", duration: 0.2 }, `intro${n}`)
          .to(`.spot-${i}`, { autoAlpha: 1, duration: 0.2 }, `intro${n}`)
          .to(bot, move, `intro${n}`)
          .add(waddle(), `intro${n}`)
          .to(`.say-${i}`, { autoAlpha: 1, scale: 1, duration: 0.25, ease: "back.out(2)" }, `intro${n}+=0.1`)
          .add(action(), `intro${n}+=${TRAVEL}`)
          .to(bot, back, `intro${n}+=${leave}`)
          .add(waddle(), `intro${n}+=${leave}`)
          .to(`.say-${i}`, { autoAlpha: 0, scale: 0.8, duration: 0.2 }, `intro${n}+=${leave + 0.25}`)
          .to(`.spot-${i}`, { autoAlpha: 0, duration: 0.2 }, `intro${n}+=${leave + TRAVEL - 0.2}`)
          .set(bot, { zIndex: 10 + Math.round(s.depth * 10) }, `intro${n}+=${leave + Math.max(TRAVEL, 0.45)}`);
      });

      t.to(".bot .dim", { filter: "brightness(1) saturate(1)", duration: 0.2 });
      t.to({}, { duration: 0.5 }); // whole crew together for a moment
      tl.current = t;
      if (saved.current) {
        t.time(saved.current.time);
        if (saved.current.playing) t.play();
      }
    }, stage);
    return () => {
      const t = tl.current;
      saved.current = { time: t.time(), playing: !t.paused() && t.progress() < 1 };
      ctx.revert();
    };
  }, [width, small]);

  function playPause() {
    const t = tl.current;
    setPicked(null);
    if (status === "playing") {
      t.pause();
      setStatus("paused");
    } else {
      status === "done" ? t.restart() : t.play();
      setStatus("playing");
    }
  }

  // jump to the next robot (after the last one, show the full crew)
  function nextAgent() {
    const t = tl.current;
    const next = intros.findIndex((_, n) => t.labels[`intro${n}`] > t.time() + 0.05);
    if (next === -1) t.play(t.duration() - 0.5);
    else t.play(`intro${next}`);
    setStatus("playing");
  }

  // skip everything and go straight to the landing page
  function skipIntro() {
    tl.current.pause();
    onDone(true);
  }

  function replay() {
    setPicked(null);
    tl.current.restart();
    setStatus("playing");
  }

  return (
    <main className="page">
      <header>
        <BrandLogo tone="light" compact />
        <h1>Your ideas. <span>Our AI crew.</span></h1>
      </header>

      <div className="wrap">
        <div ref={stage} className={"stage" + (picked !== null ? " has-pick" : "")}
          style={{ "--glow": picked !== null ? agents[picked].color : "#12c8ff" }}>
          <div className="platform" style={{
            left: 50 - rx - 6 + "cqw", top: cy - ry - 5 + "cqw",
            width: 2 * rx + 12 + "cqw", height: 2 * ry + 12 + "cqw",
          }}>
            <div className="ring" />
            <div className="inner" />
          </div>

          {intros.map(({ i, text }) => (
            <div key={i} style={{ "--c": agents[i].color }}>
              <div className={`spot spot-${i}`} />
              <div className="say-pos"><p className={`say say-${i}`}><b>{agents[i].name}</b>{text}</p></div>
            </div>
          ))}

          {agents.map((a, i) => {
            const { depth, size, x, y } = spots[i];
            return (
              <button
                key={a.name}
                className={`bot bot-${i}` + (picked === i ? " picked" : "")}
                aria-pressed={picked === i}
                disabled={status === "playing" || status === "paused"}
                onClick={() => setPicked(picked === i ? null : i)}
                style={{
                  left: x - size / 2 + "cqw",
                  top: y - size * 0.9375 + "cqw", // puts the feet on the ring
                  width: size + "cqw",
                  zIndex: 10 + Math.round(depth * 10),
                  "--c": a.color,
                  "--time": 3.2 + (i % 3) * 0.6 + "s",
                  "--delay": -i * 0.7 + "s",
                }}
              >
                <span className="shadow" />
                <span className="dim">
                  <span className="act">
                    <span className="float">
                      {layers[i] ? (
                        <>
                          <img src={layers[i][0]} alt="" draggable="false" />
                          <img src={layers[i][1]} className="arm" style={{ transformOrigin: layers[i][2] }} alt="" draggable="false" />
                        </>
                      ) : (
                        <img src={a.img} alt="" draggable="false" />
                      )}
                      {i === 4 && <span className="scan"><span className="scanline" /></span>}
                      {[1, 2, 3, 5, 6].includes(i) && (
                        <span className={`fx fx-${i}`}>
                          {Array.from({ length: { 1: 6, 2: 1, 3: 4, 5: 3, 6: 3 }[i] }, (_, k) => <i key={k} />)}
                          {i === 3 && <svg viewBox="0 0 100 40"><path pathLength="100" d="M2 36 L28 22 L48 28 L72 10 L98 3" /></svg>}
                        </span>
                      )}
                    </span>
                  </span>
                </span>
                <span className="name">{a.name}</span>
              </button>
            );
          })}
        </div>
      </div>

      <nav>
        <button onClick={playPause}>{status === "playing" ? "Pause" : "Play"}</button>
        <button onClick={nextAgent}>Next Agent</button>
        <button onClick={skipIntro}>Skip Intro</button>
        <button onClick={replay}>Replay</button>
      </nav>
    </main>
  );
}
