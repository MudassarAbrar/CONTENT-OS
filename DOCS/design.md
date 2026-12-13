# CONTENT OS — Design Book

Version 1.0 · 2026-12-13
Companion to `DOCS/INTERFACE_PROMPT.md` and the living landing page at
`CONTENT-OS-frontend-upload/frontend/content-os-stage5.html`.

> The landing page is the source of truth. If a value in this book and the
> running page disagree, the page wins and this book gets fixed. Measured
> values below come from the built page, not from memory.

---

## 0. How to use this book

- Read sections 1–6 before writing any UI code.
- Take colours, type, spacing and motion from the tokens in §3 and §13.
  Do not invent a hex value, a shadow or a duration.
- Every new screen must pass the checklist in §12.
- **Must** means a requirement. **May** means optional.
- The product is one continuous space: the background never restarts when the
  route changes.

---

## 1. The idea

CONTENT OS is a calm control room for a noisy job. A creator writes one brief;
seven specialised agents research, write, design, publish and analyse. The
interface should feel like standing at a lit console at night: deep navy, a few
electric instruments, one clear signal.

**Metaphor:** a midnight-blue deck, azure instruments, one cyan signal.
**Feeling:** technical, optimistic, precise, a little playful.
**Not:** corporate grey SaaS, purple-gradient soup, crypto neon, dashboard clutter.

**Tagline:** *Your ideas. Our AI crew.*

**Voice:** agents speak in the first person ("I turn ideas into scripts."),
the product speaks to the creator in the second person ("Your ideas.").

---

## 2. Design principles

1. **One signal colour.** Cyan `#16D9FF` is the signal: action, focus, live
   state and the brand mark. Do not use it for large fills or random
   decoration.
2. **Agents own hues.** Each of the seven agents has one identity colour
   (§3.3). Status may borrow the mint/amber/magenta family, but a status is
   always icon + label in a narrow chip or border, never a large fill, and an
   agent hue never decides pass/fail on its own.
3. **Dark canvas, bright data.** The background recedes; content and numbers
   glow. Never put a light panel on the navy page.
4. **Motion explains.** Ambient motion sets the atmosphere; transitions show
   cause and effect. If an animation does not explain something, delete it.
5. **Human control is visible.** Approval, its hash and its consequences are on
   screen before anything can be sent.
6. **Calm under failure.** An error says what happened and what to do next.
   No raw stacks, no red walls.
7. **Nothing invented.** No fake metrics, receipts or engagement numbers.
   Empty states are honest and useful.

---

## 3. Foundations

### 3.1 Logo

- Wordmark: `CONTENT` in 700 (bold), then ` OS` (a space and "OS") at the same
  19 px. The landing renders it with a 28 px arc.
- Arc: inline SVG, `viewBox="0 0 32 32"`, path `M25 8 A12 12 0 1 0 25 24`,
  stroke `#16D9FF`, stroke-width 6, round caps, no fill.
- Meaning: an open circle — a crew forming around a brief.
- Clear space: at least the height of the `C` on every side.
- Minimum width: 96 px. Below that, show the arc alone.
- Never stretch, outline, add a drop shadow, or place the arc on a light fill.
- In the workspace (light surface), use the **dark** logo variant (`tone="dark"`,
  `color: #0d194f`). The light variant is for dark backgrounds only.

### 3.2 Typography

**Family:** `Plus Jakarta Sans` (Google Fonts), weights 600, 700, 800;
italic 800 is the display cut.
**Fallback:** `system-ui, -apple-system, "Segoe UI", sans-serif`.
**Mono:** `"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace`
for hashes, ids, JSON and event payloads.

| Token | Size / line | Weight | Use |
|---|---|---|---|
| `--type-display-l` | `clamp(36px, 4.4vw, 68px)` / 1.08 | 800 italic | Landing hero, section opener |
| `--type-display-m` | `clamp(28px, 3vw, 40px)` / 1.12 | 800 italic | Workspace page title |
| `--type-h3` | 20px / 1.3 | 700 | Panel titles |
| `--type-body` | 16px / 1.6 | 400–600 | Paragraphs, controls |
| `--type-small` | 14px / 1.5 | 600 | Labels, meta |
| `--type-micro` | 12px / 1.4 | 700 | Eyebrows, chips, table heads |
| `--type-mono` | 12–13px / 1.5 | 500 | Hashes, keys, ids |

Rules:

- Intro title: `clamp(24px, 3vw, 36px)`, italic 800. Keep it as built in the
  robot-circle stage.
- Display type is always italic 800, tracking `-0.02em`, with a cyan `<span>`
  on the last phrase: "Our AI **crew.**"
- The landing underlines the payoff word: `text-decoration-thickness: 5px;
  text-underline-offset: 8px`.
- Body copy is max 68 ch; the hero paragraph is max 40 ch.
- Eyebrows are 12 px, 700, uppercase, `letter-spacing: .12em`, colour
  `--text-3`.
- Use `font-variant-numeric: tabular-nums` for scores, counts, timers and
  metric tables.
- Never letterspace a sentence, never centre more than three lines, never use
  more than one italic display cut per screen.

### 3.3 Colour

The **workspace** uses a clean, airy SaaS palette of cool slate neutrals and
royal-blue accents (measured from the approved workspace screenshot,
2026-12-14). The **landing page** retains its own dark navy tokens (§13) and
those tokens must NOT be applied to workspace screens.

#### Workspace palette

**Surfaces**

| Token | Hex | RGB | Role |
|---|---|---|---|
| `--bg-canvas` | `#E8F1FA` | rgb(232,241,250) | Main page canvas — Ice Mist Blue |
| `--bg-sidebar` | `#EFF6FC` | rgb(239,246,252) | Sidebar surface — Soft Frost |
| `--bg-card` | `#F8FBFF` | rgb(248,251,255) | Card background — Crisp White / Pale Ice |
| `--border-card` | `#DCE7F5` | rgb(220,231,245) | Card borders and dividers — Cool Slate Tint |
| `--bg-nav-active` | `#DCEBFA` | rgb(220,235,250) | Active nav highlight — Pale Sky Tint |

**Brand and interactive accents**

| Token | Hex | RGB | Role |
|---|---|---|---|
| `--cta-start` | `#2596F3` | rgb(37,150,243) | CTA gradient start — Electric Sky Blue |
| `--cta-end` | `#4F56F1` | rgb(79,86,241) | CTA gradient end — Royal Indigo |
| `--accent-blue` | `#2B7FFF` | rgb(43,127,255) | Active links, badges, eyebrows — Vivid Cobalt |
| `--ig-pink` | `#E1306C` | rgb(225,48,108) | Instagram accent — Coral Magenta |

**Typography**

| Token | Hex | RGB | Role |
|---|---|---|---|
| `--text-heading` | `#0F172A` | rgb(15,23,42) | Primary headings — Deep Midnight Slate |
| `--text-body` | `#475569` | rgb(71,85,105) | Body copy and sub-headings — Cool Slate Gray |
| `--text-muted` | `#64748B` | rgb(100,116,139) | Muted labels and captions — Muted Steel |

**Usage rules**
- The CTA button gradient is always `linear-gradient(90deg, #2596F3, #4F56F1)` with **white** text.
- "Creator!" in the workspace greeting is `--accent-blue` (`#2B7FFF`).
- Eyebrow labels (GET MOVING FAST, MEET THE TEAM, FRONTEND PREVIEW) are `--accent-blue`.
- Active nav item: left-bar `--accent-blue`, fill `--bg-nav-active`, text `--accent-blue`.
- Status "Offline" chip: gray dot + muted text on a subtle gray fill — never a green dot.
- LinkedIn brand colour `#0A66C2` and Instagram `#E1306C` are only used inside platform icons/pickers.
- Agent identity colours (§3.3 original table) are retained for coloured bars and avatar rings.

#### Landing page palette (unchanged)

The landing page, intro and RobotCircle retain the original dark navy tokens
(`--ink-0: #030A22`, `--cyan-400: #16D9FF`, etc.) listed in §13. Those tokens
must not leak into workspace CSS.

**Agent identity** (unchanged — used for coloured accent bars and avatar rings in both themes)

| Agent | Hex | Glyph | Tagline |
|---|---|---|---|
| Manager | `#2F9BFF` | `C` | I coordinate your AI crew. |
| Researcher | `#6FC3FF` | `⌕` | I uncover trends and insights. |
| Hook Writer | `#FFC53D` | `★` | I create scroll-stopping hooks. |
| Script Writer | `#22E6E0` | `≣` | I turn ideas into scripts. |
| Designer | `#FF4FC3` | `✿` | I bring your ideas to life. |
| Analyst | `#4D7DFF` | `▥` | I turn data into insights. |
| Publisher | `#A57BFF` | `➤` | I schedule and publish content. |

**Status semantics** (icon + label always; never colour alone)

| State | Colour | Extras |
|---|---|---|
| `ok` / passed / published | `#22E6E0` mint | check icon + word |
| `running` / streaming | `#2B7FFF` cobalt | pulsing dot + word |
| `needs_review` / warning | `#FFC53D` amber | triangle + reason |
| `failed` / rejected | `#FF4FC3` magenta | cross + reason |
| `unknown` | `#64748B` muted | question mark + "reconcile" |
| neutral / idle / offline | `#64748B` muted | dot + word |
| `--ink-2` | `#07163D` | Elevated panel, card base |
| `--ink-3` | `#0B2260` | Control fill, nav pill |
| `--azure-700` | `#0D55D8` | Aurora edge, deep accent |
| `--azure-600` | `#1A6DFF` | Links on dark, active ring |
| `--azure-500` | `#2F9BFF` | Manager hue, selected border |
| `--azure-400` | `#6FC3FF` | Researcher hue, info |
| `--azure-300` | `#9FC4FF` | Secondary labels, meta |
| `--cyan-400` | `#16D9FF` | Signal: focus, live, primary accent |
| `--cyan-300` | `#6FE4FF` | Hover glow, highlight tick |
| `--cyan-500` | `#16E4FF` | CTA gradient start |
| `--blue-cta` | `#1596FF` | CTA gradient end |
| `--mint` | `#22E6E0` | Script Writer hue / "ok" |
| `--amber` | `#FFC53D` | Hook Writer hue / "needs review" |
| `--magenta` | `#FF4FC3` | Designer hue / "failed" |
| `--violet` | `#A57BFF` | Publisher hue |
| `--blue-analyst` | `#4D7DFF` | Analyst hue |
| `--text-1` | `#F2F7FF` | Primary text |
| `--text-2` | `#C7D7F5` | Body text |
| `--text-3` | `#9FC4FF` | Secondary text, links |
| `--text-4` | `#8FA6CC` | Muted, disabled, timestamps |

**Agent identity**

| Agent | Hex | Glyph | Tagline |
|---|---|---|---|
| Manager | `#2F9BFF` | `C` | I coordinate your AI crew. |
| Researcher | `#6FC3FF` | `⌕` | I uncover trends and insights. |
| Hook Writer | `#FFC53D` | `★` | I create scroll-stopping hooks. |
| Script Writer | `#22E6E0` | `≣` | I turn ideas into scripts. |
| Designer | `#FF4FC3` | `✿` | I bring your ideas to life. |
| Analyst | `#4D7DFF` | `▥` | I turn data into insights. |
| Publisher | `#A57BFF` | `➤` | I schedule and publish content. |

**Status semantics** (shared family, always icon + label; never used as a card
or page fill and never as agent identity)

| State | Token | Extras |
|---|---|---|
| `ok` / passed / published | `--mint` | check icon + word |
| `running` / streaming | `--cyan-400` | pulsing dot + word |
| `needs_review` / warning | `--amber` | triangle + reason |
| `failed` / rejected | `--magenta` | cross + reason |
| `unknown` | `--text-3` | question mark + "reconcile" |
| neutral / idle | `--text-4` | dot + word |

**Contrast, measured** (WCAG 2.1 ratio on the stated background)

| Pair | Ratio | Verdict |
|---|---|---|
| `#FFFFFF` on `#030A22` | 19.62:1 | AAA |
| `#C7D7F5` on `#030A22` | 13.52:1 | AAA |
| `#9FC4FF` on `#030A22` | 11.04:1 | AAA |
| `#8FA6CC` on `#030A22` | 7.94:1 | AAA |
| `#16D9FF` on `#030A22` | 11.59:1 | AAA |
| `#FFFFFF` on `#07163D` | 17.63:1 | AAA |
| `#22E6E0` on `#07163D` | 11.30:1 | AAA |
| `#FFC53D` on `#07163D` | 11.17:1 | AAA |
| `#6FC3FF` on `#07163D` | 9.17:1 | AAA |
| `#02102E` on `#16E4FF` | 12.16:1 | AAA (CTA start) |
| `#02102E` on `#1596FF` | 6.13:1 | AA (CTA end) |
| `#FF4FC3` on `#07163D` | 6.01:1 | AA |
| `#A57BFF` on `#07163D` | 5.77:1 | AA |
| `#4D7DFF` on `#07163D` | 4.78:1 | AA |

Never set body copy in `--magenta` or `--violet`; use them for accents, icons
and 2 px rules.

### 3.4 Surfaces, borders and glow

```css
--surface-page:   #030A22;
--surface-sunken: #061647;
--surface-panel:  linear-gradient(160deg, rgba(255,255,255,.06), rgba(7,22,61,.88));
--surface-card:   linear-gradient(rgba(255,255,255,.05), color-mix(in srgb, var(--agent) 30%, #07163D));
--surface-nav:    rgba(3,10,34,.72);

--line-1: rgba(159,196,255,.14);   /* default border */
--line-2: rgba(159,196,255,.24);   /* hover border */
--line-hot: rgba(22,217,255,.55);  /* focus / live */

--glow-cta:  0 0 20px rgba(22,191,255,.47);
--glow-cyan: 0 0 24px rgba(22,217,255,.35);
--glow-card: 0 0 16px -4px var(--agent);
--shadow-up: 0 24px 80px -24px rgba(0,0,0,.75);
```

- Panels use radius 24 px, a 1 px `--line-1` border, `backdrop-filter: blur(18px)`
  and an inset top highlight `inset 0 1px 0 rgba(255,255,255,.06)`.
- Cards use radius 18 px, a 1 px agent border and a soft agent glow, exactly
  like `.card` on the landing page.
- Elevation is navy-black plus a coloured glow. Never use a grey box-shadow.
- Dividers are 1 px `rgba(159,196,255,.10)`. No double rules.

### 3.5 Spacing, radii and layout

- Base unit 4 px. Scale: 4, 8, 12, 16, 24, 32, 48, 64, 96.
- Radii: `--r-xs: 6px`, `--r-sm: 12px`, `--r-md: 18px`, `--r-lg: 24px`,
  `--r-pill: 99px`, `--r-round: 50%`.
- App shell: left rail 248 px (collapsed 72 px), top bar 64 px, content max
  1280 px, gutters `clamp(16px, 3vw, 40px)`.
- Grid: 12 columns, 24 px gutter. Breakpoints: 640, 900, 1200, 1440.
- The landing hero uses `grid-template-columns: minmax(280px, 1fr) 2fr`,
  `min-height: 72vh`, and a full-width `clamp(16px, 4vw, 64px)` gutter.
- Stack z-index: background `0`, content `1`, sticky bar `40`, dropdown `60`,
  modal `100`, toast `120`.

### 3.6 Iconography

- Line icons only: 1.75 px stroke, round caps and joins, 20 or 24 px,
  `currentColor`.
- The seven agent glyphs are part of the identity. Keep the landing glyphs or
  replace them with a matching line set — never mix filled and outline icons.
- Status is always **icon + label + colour**, never colour alone.
- Do not use emoji in the workspace. They are allowed on the landing badge
  (`⚡`) and nowhere else.

---

## 4. The living background — "Aurora Deck"

The landing page ships a static radial gradient. That is the floor, not the
ceiling. The product background must be **animated**, slow and almost
subliminal: you notice it when you stop reading, never while you read.

### 4.1 Layers, back to front

| Layer | What it is | Motion | Opacity |
|---|---|---|---|
| L0 Base | flat `#030A22` | none | 100% |
| L1 Aurora | 3 large radial blobs: cyan top-right 70 vmax, azure bottom-left 80 vmax, violet centre 48 vmax | drift 42 s / 56 s / 64 s, sine in-out, yoyo | 28% / 40% / 18% |
| L2 Grid | 80 px line grid, 1 px `rgba(111,195,255,.055)`, masked by a radial ellipse at 50% 25% | translate Y 0 → 80 px over 70 s, linear | 100% of its 5.5% |
| L3 Dust | 60–80 particles, 1–2 px, `#9FC4FF`, seeded positions | rise 90–140 s, gentle twinkle 4–8 s | 15% / 40% |
| L4 Vignette | radial dark edge + top scrim `rgba(3,10,34,.0 → .55)` | none | 100% |
| L5 Grain | optional 3% SVG `feTurbulence` tile | **static** (animated noise flickers) | 3% |

The aurora uses `mix-blend-mode: screen` and a **static** blur of 70–80 px.
Animate `transform` and `opacity` only — never `filter`, `box-shadow` or
`background-position` on a blurred layer.

### 4.2 Motion spec

| Element | Property | Range | Duration | Ease |
|---|---|---|---|---|
| Aurora blob A | x, y, scale | ±7%, 1.00 → 1.10 | 42 s | `sine.inOut` |
| Aurora blob B | x, y, scale | ±9%, 1.00 → 1.12 | 56 s | `sine.inOut` |
| Aurora blob C | x, y | ±6% | 64 s | `sine.inOut` |
| Grid | translateY | 0 → 80 px (one cell) | 70 s | `none` |
| Dust | y, opacity | full height, .15 → .4 | 90–140 s | `none` |
| Pointer parallax | wrapper x, y | ±10 px / ±8 px | quickTo .9 s | `power3.out` |
| Route enter | opacity, translateY | 0 → 1, 16 px → 0 | 400 ms | `power2.out` |

### 4.3 Behaviour rules

1. **One background, many routes.** Mount `<AuroraDeck />` once in the app
   shell, `position: fixed; inset: 0`. Never remount it on navigation.
2. **It stays behind.** `pointer-events: none`, `z-index: 0`, and content sits
   on an opaque-enough scrim. Text contrast must hold over the brightest frame.
3. **Parallax is a garnish.** Pointer movement moves the whole deck by at most
   10 px. No tilt, no rotation, no scroll hijack.
4. **Pause when not visible.** On `document.hidden`, pause the GSAP timeline
   and the canvas loop. Resume on `visibilitychange`.
5. **Reduced motion.** If `prefers-reduced-motion: reduce`, render the static
   radial gradient from the landing page, keep the dust out, and keep only
   opacity transitions of 200 ms or less.
6. **Low power.** If `navigator.hardwareConcurrency <= 4` or
   `navigator.deviceMemory <= 4`, drop to 2 blobs and 30 particles. Still
   animate; just breathe less.
7. **Fallback.** If GSAP fails to load, CSS `@keyframes` drift takes over.
   If canvas is unsupported, the dust layer is simply absent.
8. **No flashing.** Nothing in the background may change faster than 3 Hz.

### 4.4 Reference implementation

CSS (drop into `theme/background.css`):

```css
.cos-bg {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
  isolation: isolate;
  background: #030a22;
}

.cos-bg__parallax,
.cos-bg__layer { position: absolute; inset: -12%; }

.cos-bg__aurora {
  position: absolute;
  border-radius: 50%;
  filter: blur(80px);
  mix-blend-mode: screen;
  will-change: transform;
  transform: translateZ(0);
}
.cos-bg__aurora--a {
  width: 70vmax; height: 70vmax; right: -18vmax; top: -22vmax;
  opacity: .28;
  background: radial-gradient(circle, #16d9ff 0%, rgba(22,217,255,0) 62%);
}
.cos-bg__aurora--b {
  width: 80vmax; height: 80vmax; left: -24vmax; bottom: -30vmax;
  opacity: .40;
  background: radial-gradient(circle, #0d55d8 0%, rgba(13,85,216,0) 64%);
}
.cos-bg__aurora--c {
  width: 48vmax; height: 48vmax; left: 34%; top: 24%;
  opacity: .18;
  background: radial-gradient(circle, #a57bff 0%, rgba(165,123,255,0) 66%);
}

.cos-bg__grid {
  position: absolute;
  inset: -20%;
  background-image:
    linear-gradient(rgba(111,195,255,.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(111,195,255,.055) 1px, transparent 1px);
  background-size: 80px 80px;
  -webkit-mask-image: radial-gradient(ellipse at 50% 25%, #000 0%, transparent 70%);
  mask-image: radial-gradient(ellipse at 50% 25%, #000 0%, transparent 70%);
  animation: cos-grid-drift 70s linear infinite;
  will-change: transform;
}

.cos-bg__dust { position: absolute; inset: 0; opacity: .7; }

.cos-bg__vignette {
  position: absolute;
  inset: 0;
  background:
    radial-gradient(ellipse at 50% 40%, transparent 30%, rgba(3,10,34,.55) 100%),
    linear-gradient(180deg, rgba(3,10,34,.80) 0%, transparent 22%);
}

@keyframes cos-grid-drift {
  to { transform: translateY(80px); }
}

@media (prefers-reduced-motion: reduce) {
  .cos-bg__grid { animation: none; }
  .cos-bg__aurora { transform: none !important; }
  .cos-bg__dust { display: none; }
}
```

GSAP drift and parallax (React hook):

```tsx
import { useEffect, useRef } from "react";
import gsap from "gsap";

export function useAuroraMotion(ref: React.RefObject<HTMLElement>) {
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce || !ref.current) return;

    let onMove: ((e: PointerEvent) => void) | undefined;

    const ctx = gsap.context(() => {
      gsap.utils.toArray<HTMLElement>(".cos-bg__aurora").forEach((el, i) => {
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

    return () => {
      if (onMove) window.removeEventListener("pointermove", onMove);
      ctx.revert();
    };
  }, [ref]);
}
```

Dust, seeded so the page looks the same every reload:

```ts
function rng(seed: number) {
  return () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}
```

The canvas loop:

- Size the canvas to `clientWidth × clientHeight × min(devicePixelRatio, 2)`.
- Draw 1–2 px circles in `rgba(159,196,255,.35)`.
- Move up by `6–14 px/s`, wrap at the top.
- Twinkle with `0.15 + 0.25 * sin(t * speed + phase)`.
- Pause with `cancelAnimationFrame` on `document.hidden`.
- Recompute on `ResizeObserver` only.

### 4.5 Performance budget

- At most **4** aurora blobs (3 is the default).
- Static blur, `will-change: transform`, `transform: translateZ(0)`.
- Dust canvas capped at DPR 2 and 80 particles.
- No shadow animation, no backdrop-filter on the background layers.
- Background JavaScript budget: **≤ 1 ms/frame**; whole page 60 fps on a
  2019 laptop integrated GPU.
- Respect `prefers-reduced-motion` and pause off-screen.
- The background must never trigger layout. Composited layers only.

### 4.6 Don'ts

- No static hero image or looping video as the page background.
- No rainbow gradient, no animated hue rotation, no starfield warp.
- No parallax on the text or cards; only the background wrapper.
- No pure-black fills; black is allowed only inside alpha shadows. No white
  flash between routes.
- No full-page grain that moves, no scanline over forms.
- No background that competes with the approval card or the stream console.

---

## 5. Components

### 5.1 Buttons

| Variant | Fill | Text | Border | Use |
|---|---|---|---|---|
| Primary | `linear-gradient(90deg, #16E4FF, #1596FF)` | `#02102E` | none | one per view |
| Ghost | transparent | `--text-1` | 1 px `#3A78D8` | secondary |
| Quiet | transparent | `--text-3` | none | tertiary, icon+label |
| Danger | transparent | `--magenta` | 1 px `rgba(255,79,195,.5)` | reject, delete |

- Radius `--r-pill`, height 44 px (48 px in the hero), padding `11px 22px`,
  14 px / 700.
- Primary glow: `--glow-cta`. Hover: `translateY(-1px)`, glow +20%.
  Press: `scale(.98)` 90 ms. Focus: 2 px cyan ring, 3 px offset.
- Disabled: 40% opacity, no transform, `cursor: default`.
- Loading: 16 px ring spinner replaces the label; label becomes "Working…".
- One primary action per decision. Repeating the same primary label in the nav
  and the hero is allowed; two different primary actions in one panel is not.
  Approval screen: **Approve** is primary, **Edit** is ghost, **Reject** is
  danger.

### 5.2 Top bar and rail

- Landing nav: logo left, four text links, ghost `Log in`, primary
  `Get Started ↗` (the `↗` is part of the label).
- Workspace top bar 64 px: breadcrumb left, thread status centre, avatar and
  help right. `background: rgba(3,10,34,.72)`, `backdrop-filter: blur(18px)`,
  1 px bottom `--line-1`.
- Left rail 248 px: `New campaign` primary, then Campaigns, Approvals,
  Reports, Memory. Active item: cyan 3 px left bar + `rgba(22,217,255,.08)`
  fill. Collapse to 72 px with tooltips.
- Mobile: bottom nav with four icons; the rail disappears below 900 px.

### 5.3 Badge and pill

- Height 28 px, radius 99, 1 px `#3A78D8`, 14 px text, optional leading glyph.
- The landing badge is `⚡ AI Content Creation Platform`; product badges are
  short (`LinkedIn`, `Instagram`, `Draft`, `Needs review`).
- Counter pills (unread events, revisions) use cyan fill and navy text.

### 5.4 Agent card and chip

- Card: radius 18, agent border, agent glow, glass fill, glyph in agent hue,
  name 700. The Manager card is 1.7× wide with a 2 px border and a stronger
  glow — it is the conductor.
- Chip: 28 px pill, 8 px dot in agent hue, name in `--text-2`. Used in stream
  rows, gate headers and timelines.
- Hover a card: `scale(1.04)`, `translateY(-2px)`, glow +30%. Never rotate on
  hover; the resting tilt belongs to the landing composition only.

### 5.5 Panels

- Panel header: 20 px title, optional eyebrow, right-aligned meta/actions.
- Padding 24 px (32 px on wide screens), gap 16 px.
- A panel may contain a scroll area. The scroll area gets a 24 px fade at the
  bottom; the panel itself never scrolls the page.
- Use panels for: gate results, stream console, approval preview, reports,
  memory, queue. Do not nest a panel inside a panel more than once.

### 5.6 Inputs

- Field: label 14/600 above, optional help 12/400 `--text-4` below.
- Control: 44 px, radius 12, fill `--ink-1`, 1 px `#1E3E7A`, 16 px text.
- Focus: border `--cyan-400`, ring `0 0 0 3px rgba(22,217,255,.18)`.
- Error: border `--magenta`, message with icon below; never colour alone.
- Textarea: min 120 px, resize vertical, same chrome.
- Select: native on mobile, custom listbox on desktop; options 40 px.
- Toggle: 44×24 track, cyan when on, 20 px thumb, 160 ms.
- Platform picker: two large cards (LinkedIn / Instagram) with the profile
  limits visible (body words, hashtags, emoji). Selection uses the platform
  hue: LinkedIn `#0A66C2`, Instagram `#E1306C` — these are the only two
  non-palette colours allowed, and only inside the picker.

### 5.7 Status and score

- Status chip: icon + word + optional reason. Height 24 px, radius 99.
- Judge score: a 5-segment bar. Filled segments use mint for 4–5, amber for 3,
  magenta for 1–2. Show the number (`4/5`) next to it.
- Criteria row: label left, bar right, reason below in `--text-3`, 13 px.
- Gate header: gate name, `passed` / `needs review` chip, attempts
  (`2 of 3`), and a link to the exact check that failed.

### 5.8 Pipeline rail

- Seven nodes in flow order: Manager → Researcher → Hook Writer → Script
  Writer → Designer → Publisher → Analyst. Analyst runs after publish so it can
  read the metrics; the report gate then returns control to the Manager for the
  next campaign.
- Each node: 32 px circle with agent glyph, name below (12 px), connector line.
- States: idle (line, `--text-4`), running (cyan ring + 1.2 s pulse),
  done (mint fill + check), failed (magenta border + cross), waiting for
  human (amber ring + pause).
- The rail is horizontal on wide screens, vertical at ≤ 900 px.
- Clicking a node scrolls to its gate card. It never navigates away.

### 5.9 Stream console

- Monospace 12–13 px, `--text-2`, line height 1.65, max 200 rows in view.
- Each row: time (`HH:MM:SS`, `--text-4`), agent chip, message.
- Tool calls: `→ validate_caption` in cyan; results: `← 6 checks passed` in
  mint; errors in magenta. Never print a hidden prompt or a key.
- Auto-scroll only while the user is within 80 px of the bottom. Otherwise
  show a "Jump to live" pill.
- The debug drawer holds a `<pre>` of allowlisted `values`; it is closed by
  default and labelled **Debug state**, never "prompt" or "chain of thought".

### 5.10 Dialog and drawer

- Approval uses a centred dialog (max 960 px) with a two-column preview.
- Destructive confirmations use a 480 px dialog.
- Radius 24, `--surface-panel`, `--shadow-up`, backdrop
  `rgba(1,6,20,.72)` + `blur(8px)`.
- Enter: fade + 12 px rise, 240 ms `power2.out`. Exit: 160 ms fade.
- Focus is trapped; `Esc` closes unless a publish is in flight.

### 5.11 Toast

- Bottom-right, max 420 px, radius 16, 1 px status border, icon + message +
  optional action.
- Success auto-dismisses in 4 s; errors stay until dismissed.
- Never use a toast for something that needs a decision. Decisions use dialogs.

### 5.12 Tables

- Header 12 px uppercase `--text-4`, row 56 px, divider `--line-1`.
- Hover row: `rgba(22,217,255,.04)`. Selected row: 2 px cyan left bar.
- Numeric columns right-aligned, tabular-nums.
- Status column uses status chips, never bare colour.
- On mobile, rows become stacked cards with label/value pairs.

### 5.13 Empty, loading and error states

- **Empty:** agent glyph in its hue, one sentence, one action. Example:
  "No campaigns yet. Start with a brief and the crew will take it from there."
- **Loading:** skeleton rows in `--ink-2` with a 1.6 s shimmer; never a blank
  panel and never a spinner alone for more than 400 ms.
- **Error:** short title, one sentence of cause, one next action, and a
  collapsible technical detail. No stack trace in the main view.
- **Needs review:** amber panel, the exact failed constraint, the revision
  count, and two actions: `Edit and retry`, `Send to review`.

### 5.14 Approval card

- Shows: platform frame with the exact caption, visual thumbnail (openable),
  alt text, hashtags, schedule in the creator's timezone plus UTC, and the
  approval hash (first 12 chars, monospace, copy button).
- Three actions: **Approve and schedule** (primary), **Edit** (ghost),
  **Reject** (danger).
- Edit warning, in amber, directly above the editor: *"Editing voids the
  approval. The script, visual and publish gates run again."*
- After approval: the hash is replaced by a locked chip with the timestamp and
  the status `approved`. The publish button is not available until the adapter
  returns a receipt.

---

## 6. Motion system

### 6.1 Tokens

| Token | Value | Use |
|---|---|---|
| `--dur-1` | 90 ms | press |
| `--dur-2` | 160 ms | hover, toggle, chip |
| `--dur-3` | 240 ms | dialog, drawer, toast |
| `--dur-4` | 320 ms | page/section enter |
| `--dur-5` | 600 ms | score bars, count-up |
| `--dur-ambient` | 42–70 s | aurora, grid |
| `--ease-out` | `cubic-bezier(.2,.8,.2,1)` | entrances |
| `--ease-pop` | `cubic-bezier(.34,1.56,.64,1)` | small pop, success |
| `--ease-inout` | `sine.inOut` | ambient loops |

### 6.2 Choreography

- A stage changing: the rail node fills first (160 ms), then the panel content
  fades in (240 ms), then the stream row arrives. Never everything at once.
- A gate result: checks stagger 40 ms each, then the score bars fill over
  600 ms. The judge score appears only after the code checks settle.
- Approval: preview first, then actions (60 ms later). The primary button
  never animates in before the hash is visible.
- Errors: no shake. A 1 px magenta border pulse once (300 ms) and the message
  appears.
- Numbers: count up over 600 ms with an ease-out; never spin a slot machine.

### 6.3 Reduced motion

- All decorative loops off (aurora, grid, dust, pulse).
- Transitions limited to opacity, ≤ 200 ms.
- The stream still appends text; no typewriter effect.
- The pipeline still updates; state changes are instant.
- Test with the OS setting, not a toggle in the app.

### 6.4 Streaming text

- Tokens append at the model's pace; no artificial typing delay.
- A 2 px cyan caret blinks at 1 s while the stream is open.
- If the user scrolls up, pin the view and show **Jump to live**.
- On reconnect, replay from the last event id; never duplicate a row.

---

## 7. Page blueprints

All workspace routes sit inside the app shell (rail, top bar, background).

### 7.1 Landing — `/`

- **Keep** the current composition: nav, badge, two-line hero with cyan
  underlined "crew.", paragraph, two buttons, the tilted cyan
  "Create / Plan / Publish / Analyze" note, the tilted agent cards around the
  wide Manager card, and the replay button.
- **Add** the Aurora Deck background behind the existing gradient and a
  12 px pointer parallax on the card row.
- **Keep** the intro sequence and its skip; it runs once per browser session.
- **Do not** redesign the type, the card tilt or the logo.
- Mobile: one column, cards wrap, Manager first at 62% width; hero centred.

### 7.2 Brief — `/new`

- **Goal:** turn a creator's idea into a validated campaign input.
- **Layout:** 7/5 split. Left: topic, audience, objective, tone, constraints.
  Right: a sticky "brief card" that updates live with a one-line summary and
  the platform limits.
- **Components:** labelled inputs, platform picker, brand selector, character
  counter, primary `Start campaign`.
- **Validation:** topic, audience and objective are required; lengths and
  allowed values mirror the Pydantic `Brief` contract. Inline errors on blur,
  summary on submit.
- **States:** empty (example brief), dirty, submitting, server error.
- **Copy:** "One brief. Seven agents. One post you can defend."

### 7.3 Brand — `/brand`

- **Goal:** upload the brand kit once and preview how it constrains output.
- **Layout:** drop zone left, extracted palette and type right.
- **Components:** drag-drop (PNG, JPG, SVG, PDF; size limit from the upload
  endpoint), logo preview, colour swatches with hex, font list, tone notes,
  `Save brand`.
- **States:** uploading, parsing, unsupported file, extracted with warnings.
- **Rule:** show provenance ("from `logo.svg`"), never invent a palette.
- **Copy:** "Your brand, not the model's guess."

### 7.4 Live progress — `/campaigns/:id`

- **Goal:** watch the crew work without staring at a spinner.
- **Layout:** pipeline rail on top, two columns below: stream console (left,
  2/3) and current stage card (right, 1/3) with elapsed time and token count.
- **Components:** rail, stream, stage card, debug drawer (closed), cancel.
- **States:** connecting, streaming, paused for approval, reconnecting,
  complete, failed.
- **Behaviour:** SSE reconnect with `Last-Event-ID`; show "Reconnecting…" for
  up to 10 s, then offer **Retry** and **Reload state**.
- **Copy:** "The crew is working. You can leave this tab; the thread keeps its
  place."

### 7.5 Gate results — `/campaigns/:id/gates`

- **Goal:** make the evaluator legible and fair.
- **Layout:** one panel per gate, newest first; a summary strip at the top
  with gates passed, revisions used, and the current decision.
- **Components:** check list (name, pass/fail, detail), judge score rows,
  retry history, `needs_review` panel.
- **Rules:** show code checks before judge scores; a judge error is a fail;
  show the exact failed field; never show a hidden prompt.
- **Copy:** "Six code checks pass before a judge is asked to score the work."

### 7.6 Approval — `/campaigns/:id/approval`

- **Goal:** one informed decision, bound to an exact artifact.
- **Layout:** dialog or full page with two columns: platform preview left,
  metadata and actions right.
- **Components:** caption frame, visual thumbnail, alt text, hashtags,
  schedule, approval hash, Approve / Edit / Reject, edit warning.
- **States:** pending, editing (approval void), approving, approved, rejected,
  expired schedule.
- **Rule:** the hash covers text, asset bytes, platform and destination. An
  edit clears it and reruns the gates.
- **Copy:** "Approve this exact version. Any edit starts a new version."

### 7.7 Export and queue — `/campaigns/:id/publish`

- **Goal:** get the files out and see the simulated publish state.
- **Layout:** export cards left, queue table right.
- **Components:** download PNG master, sRGB JPEG, caption `.md`, package
  `.zip`; queue rows with status chip, idempotency key (monospace), receipt,
  adapter, time.
- **Statuses:** `simulated`, `scheduled`, `published`, `rejected`, `unknown`,
  `failed`.
- **Rules:** unknown shows **Reconcile**, never **Repost**. Live mode is off
  unless an operator turns it on and confirms.
- **Copy:** "Mock by default. Nothing leaves this machine unless you say so."

### 7.8 Metrics — `/campaigns/:id/metrics`

- **Goal:** attach real performance data to a published post.
- **Layout:** upload card left, column mapping and 5-row preview right.
- **Components:** CSV drop, delimiter detection, mapping selects, validation
  list, `Save metrics`.
- **Rules:** never prefill numbers; missing columns are an error; the sample
  template is downloadable.
- **Copy:** "Real numbers only. The Analyst will not invent a baseline."

### 7.9 Reports — `/campaigns/:id/report`

- **Goal:** explain what happened and what to change next.
- **Layout:** four KPI cards, a trend line, "What worked / What to change",
  recommendations, `Plan next campaign`.
- **Components:** metric cards with delta arrows, chart, recommendation list,
  source note (which upload and window).
- **Rules:** every number traces to an uploaded row; a metric without data is
  shown as `—`, not zero.
- **Copy:** "What the numbers say, and what to do about it."

### 7.10 Memory — `/memory`

- **Goal:** see and correct what the system remembers.
- **Layout:** filter chips (all, brand, campaign, creator), list of memory
  cards, detail drawer.
- **Components:** memory text, scope, source, updated time, edit, delete,
  `Add memory`.
- **Rules:** deleting is confirmed; a memory never overrides a rule in the
  platform profile; no secrets are stored.
- **Copy:** "What the crew remembers about you. You can change it."

### 7.11 History — `/campaigns`

- **Goal:** return to any thread and resume exactly where it stopped.
- **Layout:** table on desktop, cards on mobile; filters by platform, status,
  date; search.
- **Components:** row with title, platform, status, stage, updated, `Open`.
- **Behaviour:** opening a thread loads its checkpoint and stream history, then
  subscribes to live events for that thread only.
- **Copy:** "Every campaign keeps its own thread."

### 7.12 Global shell

- Rail: logo mark, `New campaign`, Campaigns, Approvals, Reports, Memory,
  settings at the bottom.
- Top bar: breadcrumb, current thread status, help, avatar.
- Global: keyboard shortcuts (`g c` campaigns, `g n` new, `?` help), command
  palette may be added later. Toasts bottom-right. Error boundary with
  "Reload workspace" and a copyable incident id.

---

## 8. Content and voice

- Short sentences. One idea per line. Verbs first.
- Agent copy is first person and present tense: "I check every claim against
  a source."
- Product copy is second person: "Your brief", "You approve".
- Numbers always carry a unit and a source: "118 words (LinkedIn limit
  100–250)".
- Never say "AI-powered", "revolutionary", "seamless", "unleash".
- Errors: what happened, why, next action. Example: "The judge did not return
  a score. The draft was not published. Retry the gate or edit the caption."
- `needs_review` copy: "Two revisions did not satisfy `caption.body_words`.
  The draft is waiting for a human."
- Do not show internal jargon in the main flow (`state["gate_results"]` is for
  the debug drawer only).

---

## 9. Accessibility

- WCAG 2.1 AA minimum; the measured pairs in §3.3 are the baseline.
- Every interactive element is reachable by keyboard; focus ring is 2 px cyan
  with 3 px offset. Never `outline: none` without a replacement.
- Use real `<button>`, `<a>`, `<label>`, `<input>`, `<table>` semantics.
- The stream console is a `role="log"` with `aria-live="polite"`; do not
  announce every token — announce stage changes and errors.
- Status is never colour alone: icon + word, and `aria-label` where needed.
- Motion respects `prefers-reduced-motion`; no autoplay video with sound.
- Minimum target size 44×44 px. Text zoom to 200% must not clip.
- The approval dialog traps focus, restores it on close, and has a visible
  close button even when `Esc` works.
- Chart data has a table alternative.

---

## 10. Security in the UI

- The browser never holds API keys. All model, MCP, Tavily and image calls go
  through the server.
- The UI never renders a system prompt, hidden instruction, raw trace or
  chain-of-thought. The debug drawer shows an allowlisted state object only.
- Model output is rendered as text (`textContent` / React children), never as
  HTML. No `dangerouslySetInnerHTML` for agent output.
- Source excerpts are labelled as data ("Source · research-03") and never
  styled as instructions.
- The approval hash is displayed read-only and copied exactly; it is never
  editable in the client.
- Auth: same-origin session cookie; POSTs carry a CSRF token; SSE uses the
  same session. Local mode still requires an explicit operator.
- Do not log keys, cookies, prompts or full tool payloads to the console or to
  analytics.
- A publish action requires a server-side re-check; the button is never the
  authority.

---

## 11. Implementation notes

**Suggested structure**

```text
web/
  src/
    app/AppShell.tsx
    routes/Landing.tsx, Brief.tsx, Brand.tsx, Progress.tsx, Gates.tsx,
           Approval.tsx, Publish.tsx, Metrics.tsx, Report.tsx,
           Memory.tsx, Campaigns.tsx
    components/Button.tsx, Panel.tsx, AgentChip.tsx, PipelineRail.tsx,
               StreamConsole.tsx, ScoreBar.tsx, ApprovalCard.tsx, ...
    lib/api.ts, sse.ts, format.ts
    theme/tokens.css, base.css, background.css
    motion/useAuroraMotion.ts, dust.ts
server/
  api/main.py
  api/routes/campaigns.py, approvals.py, reports.py, memory.py
  api/sse.py
```

- Keep the existing landing components (`Landing.jsx`, `Landing.css`,
  `RobotCircle.jsx`, `RobotCircle.css`) and their robot assets. Move them under
  `web/src/landing/`; do not rewrite the composition.
- Frontend: React + Vite (TypeScript recommended), GSAP 3.12.x (already used
  by the landing), no second animation library.
- Backend: FastAPI + uvicorn as a thin bridge over the existing Python graph.
  The graph, gates and adapters stay where they are; the API only starts,
  resumes and streams.
- Transport: Server-Sent Events for one-way streams; plain JSON POST for
  decisions. WebSocket is unnecessary.
- Event envelope:

```json
{
  "id": "42",
  "type": "stage",
  "thread_id": "thread-...",
  "seq": 42,
  "agent": "researcher",
  "data": { "stage": "research", "status": "done" }
}
```

- Event types: `stage`, `token`, `gate`, `interrupt`, `status`, `error`,
  `done`. `values` is sent only when the debug flag is on and only with an
  allowlist.
- The server maps LangGraph output:
  `agent.astream(input, config, stream_mode=["updates", "messages", "values"],
  version="v2")`. `messages` becomes `token` rows; `updates` becomes `stage`
  and `gate`; an interrupt becomes `interrupt`; `values` is debug-only.
- On refresh: `GET /api/campaigns/:id/state` returns the checkpoint summary,
  then `GET /api/campaigns/:id/events?since=<seq>` replays and continues.
- Send an `Idempotency-Key` header on campaign creation and on approval
  decisions; the server stores it in SQLite before acting.
- Never trust the client for: approval hash, publish status, profile limits,
  gate pass/fail. All are recomputed server-side.

**Suggested endpoints**

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/campaigns` | start a campaign from a brief |
| `GET` | `/api/campaigns` | history list |
| `GET` | `/api/campaigns/:id/state` | checkpoint summary |
| `GET` | `/api/campaigns/:id/events` | SSE stream, `since` supported |
| `POST` | `/api/campaigns/:id/resume` | resume after interrupt |
| `POST` | `/api/campaigns/:id/decision` | approve / edit / reject |
| `GET` | `/api/campaigns/:id/report` | analyst report |
| `POST` | `/api/campaigns/:id/metrics` | upload metrics |
| `GET/POST/DELETE` | `/api/memory` | memory manager |
| `GET` | `/api/health` | readiness, no secrets |

---

## 12. Design QA checklist

Copy this list into the PR description and tick every line.

**Visual**

- [ ] Background animates on every workspace route and never remounts.
- [ ] The page reads correctly over the brightest aurora frame.
- [ ] Only palette tokens are used; the only exceptions are the LinkedIn and
      Instagram brand colours inside the platform picker.
- [ ] Display type is italic 800; body copy is ≤ 68 ch.
- [ ] Agent hues are used for agent identity; every status also has an icon
      and a word.
- [ ] Status is icon + label + colour.
- [ ] Buttons: one primary action per decision; all states designed.

**Motion**

- [ ] Hover 160 ms, dialog 240 ms, page 320 ms.
- [ ] Ambient loops are 42 s or slower.
- [ ] `prefers-reduced-motion` leaves a static, complete page.
- [ ] No layout shift caused by the background.
- [ ] The stream does not steal scroll while the user reads history.

**Behaviour**

- [ ] Refresh restores the thread and the last event.
- [ ] An edit clears the approval hash and reruns the gates.
- [ ] Unknown publish state offers reconcile, not repost.
- [ ] Duplicate submit with the same idempotency key creates one campaign.
- [ ] Every error names a next action.

**Security**

- [ ] No key, prompt or raw trace appears in the DOM, network or console.
- [ ] Agent output is rendered as text, never HTML.
- [ ] Approval and publish are re-checked on the server.

**Accessibility**

- [ ] Keyboard-only path from brief to approval.
- [ ] Focus visible everywhere; dialog traps and restores focus.
- [ ] Contrast meets AA for every text pair; scores have text labels.
- [ ] At 200% zoom no control is clipped.

**Performance**

- [ ] 60 fps on a 2019 laptop with the background running.
- [ ] Background JS ≤ 1 ms/frame.
- [ ] First contentful paint ≤ 2 s on the local network.
- [ ] No memory growth after 10 route changes (heap check).

---

## 13. Appendix — tokens and background markup

`theme/tokens.css`:

```css
:root {
  color-scheme: dark;

  --ink-0: #030a22;
  --ink-1: #061647;
  --ink-2: #07163d;
  --ink-3: #0b2260;

  --azure-700: #0d55d8;
  --azure-600: #1a6dff;
  --azure-500: #2f9bff;
  --azure-400: #6fc3ff;
  --azure-300: #9fc4ff;

  --cyan-500: #16e4ff;
  --cyan-400: #16d9ff;
  --cyan-300: #6fe4ff;
  --blue-cta: #1596ff;

  --mint: #22e6e0;
  --amber: #ffc53d;
  --magenta: #ff4fc3;
  --violet: #a57bff;
  --blue-analyst: #4d7dff;

  --text-1: #f2f7ff;
  --text-2: #c7d7f5;
  --text-3: #9fc4ff;
  --text-4: #8fa6cc;

  --line-1: rgba(159, 196, 255, 0.14);
  --line-2: rgba(159, 196, 255, 0.24);
  --line-hot: rgba(22, 217, 255, 0.55);

  --r-xs: 6px;
  --r-sm: 12px;
  --r-md: 18px;
  --r-lg: 24px;
  --r-pill: 99px;

  --dur-1: 90ms;
  --dur-2: 160ms;
  --dur-3: 240ms;
  --dur-4: 320ms;
  --dur-5: 600ms;

  --ease-out: cubic-bezier(0.2, 0.8, 0.2, 1);
  --ease-pop: cubic-bezier(0.34, 1.56, 0.64, 1);

  --glow-cta: 0 0 20px rgba(22, 191, 255, 0.47);
  --glow-cyan: 0 0 24px rgba(22, 217, 255, 0.35);
  --shadow-up: 0 24px 80px -24px rgba(0, 0, 0, 0.75);
}
```

Background markup (mount once, inside the app shell):

```tsx
<div className="cos-bg" aria-hidden="true">
  <div className="cos-bg__parallax">
    <div className="cos-bg__layer">
      <div className="cos-bg__aurora cos-bg__aurora--a" />
      <div className="cos-bg__aurora cos-bg__aurora--b" />
      <div className="cos-bg__aurora cos-bg__aurora--c" />
    </div>
    <div className="cos-bg__grid" />
    <canvas className="cos-bg__dust" />
  </div>
  <div className="cos-bg__vignette" />
</div>
```

**Sources of truth**

- Live page: `CONTENT-OS-frontend-upload/frontend/content-os-stage5.html`
- Components: `Landing.jsx`, `Landing.css`, `RobotCircle.jsx`, `RobotCircle.css`
- Agent names, hues, glyphs and taglines come from the built bundle.
- Type, colour, radius and shadow values were measured from the rendered page
  on 2026-12-13.
