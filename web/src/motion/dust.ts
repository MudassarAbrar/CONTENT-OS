// Seeded dust canvas (design §4.1 L3 and §4.4 "Dust, seeded so the page
// looks the same every reload"). 60-80 particles, 1-2 px, #9FC4FF,
// DPR capped at 2, moves up 6-14 px/s, gentle twinkle 4-8 s,
// pauses on document.hidden.

export function seededRng(seed: number): () => number {
  return () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

export interface DustHandle {
  stop: () => void;
}

export function startDust(canvas: HTMLCanvasElement, count: number = 72): DustHandle {
  const ctx = canvas.getContext("2d");
  if (!ctx) return { stop: () => undefined };

  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  let particles: Array<{ x: number; y: number; vx: number; phase: number; size: number }> = [];
  let raf = 0;
  let running = true;
  let w = 0;
  let h = 0;

  const seed = 20261213;
  const rand = seededRng(seed);
  const rebuild = () => {
    const rect = canvas.getBoundingClientRect();
    w = rect.width || window.innerWidth;
    h = rect.height || window.innerHeight;
    canvas.width = Math.max(1, Math.round(w * dpr));
    canvas.height = Math.max(1, Math.round(h * dpr));
    const ctx2 = canvas.getContext("2d");
    if (!ctx2) return;
    ctx2.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx2.clearRect(0, 0, w, h);
    particles = Array.from({ length: count }, () => ({
      x: rand() * w,
      y: rand() * h,
      vx: 6 + rand() * 8, // px/s upward speed (moves up)
      phase: rand() * Math.PI * 2,
      size: rand() < 0.5 ? 1 : 2,
    }));
  };

  const draw = (t: number) => {
    if (!running) return;
    ctx.clearRect(0, 0, w, h);
    for (const p of particles) {
      p.y -= p.vx * (t / 1000);
      if (p.y < -4) {
        p.y = h + 4;
        p.x = rand() * w;
      }
      const twinkle = 0.15 + 0.25 * (0.5 + 0.5 * Math.sin(t / 500 + p.phase));
      ctx.globalAlpha = twinkle;
      ctx.fillStyle = "#9FC4FF";
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    raf = requestAnimationFrame(draw);
  };

  rebuild();
  const ro = new ResizeObserver(() => rebuild());
  ro.observe(canvas);

  const onVisibility = () => {
    if (document.hidden) {
      running = false;
      cancelAnimationFrame(raf);
    } else if (running) {
      running = true;
      raf = requestAnimationFrame(draw);
    }
  };
  document.addEventListener("visibilitychange", onVisibility);

  raf = requestAnimationFrame(draw);

  return {
    stop: () => {
      running = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
    },
  };
}
