// AuroraDeck.jsx - animated background, mounted once in workspace shell
import { useEffect, useRef } from "react";
import gsap from "gsap";
import "./AuroraDeck.css";

export default function AuroraDeck() {
  const ref = useRef(null);
  const canvasRef = useRef(null);
  const rafRef = useRef(null);

  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Canvas dust
    const canvas = canvasRef.current;
    if (canvas) {
      const ctx2d = canvas.getContext("2d");
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      let w, h, particles;

      function rng(seed) {
        return () => {
          seed = (seed * 1664525 + 1013904223) >>> 0;
          return seed / 4294967296;
        };
      }

      function resize() {
        w = canvas.clientWidth; h = canvas.clientHeight;
        canvas.width = w * dpr; canvas.height = h * dpr;
        ctx2d.scale(dpr, dpr);
        const rand = rng(42);
        const count = reduce ? 0 : (navigator.hardwareConcurrency <= 4 ? 30 : 60);
        particles = Array.from({ length: count }, () => ({
          x: rand() * w, y: rand() * h,
          size: 1 + rand(),
          speed: 6 + rand() * 8,
          phase: rand() * Math.PI * 2,
          twinkleSpeed: 0.5 + rand() * 1.5,
        }));
      }

      resize();
      const ro = new ResizeObserver(resize);
      ro.observe(canvas);

      let t = 0;
      function draw() {
        if (document.hidden) { rafRef.current = requestAnimationFrame(draw); return; }
        t += 1/60;
        ctx2d.clearRect(0, 0, w, h);
        particles.forEach(p => {
          p.y -= p.speed / 60;
          if (p.y < -2) p.y = h + 2;
          const alpha = 0.15 + 0.25 * Math.sin(t * p.twinkleSpeed + p.phase);
          ctx2d.fillStyle = `rgba(159,196,255,${alpha})`;
          ctx2d.beginPath();
          ctx2d.arc(p.x, p.y, p.size, 0, Math.PI * 2);
          ctx2d.fill();
        });
        rafRef.current = requestAnimationFrame(draw);
      }

      if (!reduce) draw();

      const onHidden = () => { if (document.hidden) cancelAnimationFrame(rafRef.current); else draw(); };
      document.addEventListener("visibilitychange", onHidden);

      return () => {
        cancelAnimationFrame(rafRef.current);
        ro.disconnect();
        document.removeEventListener("visibilitychange", onHidden);
      };
    }
  }, []);

  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce || !ref.current) return;

    const ctx = gsap.context(() => {
      const blobs = ref.current.querySelectorAll(".cos-bg__aurora");
      blobs.forEach((el, i) => {
        gsap.to(el, {
          xPercent: i % 2 ? 8 : -8,
          yPercent: i % 2 ? -6 : 7,
          scale: 1.08 + i * 0.02,
          duration: 42 + i * 11,
          ease: "sine.inOut",
          yoyo: true,
          repeat: -1,
          delay: i * 3,
        });
      });

      const xTo = gsap.quickTo(".cos-bg__parallax", "x", { duration: 0.9, ease: "power3.out" });
      const yTo = gsap.quickTo(".cos-bg__parallax", "y", { duration: 0.9, ease: "power3.out" });

      const onMove = (e) => {
        xTo((e.clientX / window.innerWidth - 0.5) * 20);
        yTo((e.clientY / window.innerHeight - 0.5) * 16);
      };
      window.addEventListener("pointermove", onMove, { passive: true });

      return () => window.removeEventListener("pointermove", onMove);
    }, ref);

    return () => ctx.revert();
  }, []);

  return (
    <div ref={ref} className="cos-bg" aria-hidden="true">
      <div className="cos-bg__parallax">
        <div className="cos-bg__layer">
          <div className="cos-bg__aurora cos-bg__aurora--a" />
          <div className="cos-bg__aurora cos-bg__aurora--b" />
          <div className="cos-bg__aurora cos-bg__aurora--c" />
        </div>
        <div className="cos-bg__grid" />
        <canvas ref={canvasRef} className="cos-bg__dust" />
      </div>
      <div className="cos-bg__vignette" />
    </div>
  );
}
