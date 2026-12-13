import { useEffect, useRef } from "react";
import gsap from "gsap";

/**
 * Aurora Deck motion hook (design §4.4 reference implementation).
 * - 3 aurora blobs drift with sine.inOut yoyo (42 / 53 / 64 s).
 * - The whole parallax wrapper follows the pointer with quickTo
 *   (±10 px x, ±8 px y, 0.9 s, power3.out).
 * - Pauses on document.hidden (GSAP global timeline + the dust loop).
 */
export function useAuroraMotion(ref: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce || !ref.current) return;

    let onMove: ((e: PointerEvent) => void) | undefined;

    const ctx = gsap.context(() => {
      const targets = gsap.utils.toArray<HTMLElement>(".cos-bg__aurora");
      targets.forEach((el, i) => {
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

      onMove = (e: PointerEvent) => {
        xTo((e.clientX / window.innerWidth - 0.5) * 20);
        yTo((e.clientY / window.innerHeight - 0.5) * 16);
      };
      window.addEventListener("pointermove", onMove, { passive: true });
    }, ref);

    const onVisibility = () => {
      if (document.hidden) {
        gsap.globalTimeline?.pause();
      } else {
        gsap.globalTimeline?.play();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      if (onMove) window.removeEventListener("pointermove", onMove);
      document.removeEventListener("visibilitychange", onVisibility);
      ctx.revert();
    };
  }, [ref]);
}
