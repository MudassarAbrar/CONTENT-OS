import { useEffect, useRef } from "react";
import { useAuroraMotion } from "../motion/useAurora";
import { startDust } from "../motion/dust";

// Aurora Deck markup (design §13) - mounted once in the app shell.
export function AuroraDeck() {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useAuroraMotion(wrapRef);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const handle = startDust(canvas, 72);
    return () => handle.stop();
  }, []);

  return (
    <div className="cos-bg" aria-hidden="true">
      <div className="cos-bg__parallax" ref={wrapRef}>
        <div className="cos-bg__layer">
          <div className="cos-bg__aurora cos-bg__aurora--a" />
          <div className="cos-bg__aurora cos-bg__aurora--b" />
          <div className="cos-bg__aurora cos-bg__aurora--c" />
        </div>
        <div className="cos-bg__grid" />
        <canvas className="cos-bg__dust" ref={canvasRef} />
      </div>
      <div className="cos-bg__vignette" />
    </div>
  );
}
