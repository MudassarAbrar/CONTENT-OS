// Design system primitives (design §5).  Layout values follow the design
// book; dynamic colors come from the token tables in src/lib/design.ts.

import React from "react";
import { AGENTS, STATUS_META, AgentDef } from "../lib/design";

/* ---------------------------------- helpers ---------------------------------- */

const FONT = '"Plus Jakarta Sans", system-ui, -apple-system, "Segoe UI", sans-serif';
const MONO = '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace';

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "ghost" | "quiet" | "danger";
  loading?: boolean;
  children?: React.ReactNode;
}

export function Button({ variant = "primary", loading, children, disabled, className = "", style, ...rest }: ButtonProps) {
  const base: React.CSSProperties = {
    height: 44,
    padding: "0 22px",
    borderRadius: "99px",
    fontSize: 14,
    fontWeight: 700,
    fontFamily: FONT,
    display: "inline-flex",
    alignItems: "center",
    gap: 8,
    cursor: disabled ? "default" : "pointer",
    opacity: disabled ? 0.4 : 1,
    border: "none",
    transition: "transform var(--dur-1), box-shadow var(--dur-1), opacity var(--dur-1)",
  };
  let s: React.CSSProperties = { ...base, ...style };
  if (variant === "primary") {
    s = { ...s, background: "linear-gradient(90deg,#16E4FF,#1596FF)", color: "#02102E", boxShadow: "var(--glow-cta)" };
  } else if (variant === "ghost") {
    s = { ...s, background: "transparent", color: "var(--text-1)", border: "1px solid #3A78D8" };
  } else if (variant === "quiet") {
    s = { ...s, background: "transparent", color: "var(--text-3)" };
  } else {
    s = { ...s, background: "transparent", color: "var(--magenta)", border: "1px solid rgba(255,79,195,.5)" };
  }
  return (
    <button type="button" disabled={disabled || loading} className={className} style={s} {...rest}>
      {loading ? "Working…" : children}
    </button>
  );
}

/* ----------------------------------- Panel ----------------------------------- */

export interface PanelProps {
  title?: React.ReactNode;
  eyebrow?: React.ReactNode;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  style?: React.CSSProperties;
  pad?: number;
}

export function Panel({ title, eyebrow, meta, actions, children, className = "", style, pad = 24 }: PanelProps) {
  const s: React.CSSProperties = {
    background: "var(--surface-panel)",
    border: "1px solid var(--line-1)",
    borderRadius: 24,
    boxShadow: "inset 0 1px 0 rgba(255,255,255,.06)",
    backdropFilter: "blur(18px)",
    padding: pad,
    ...style,
  };
  return (
    <section className={className} style={s}>
      {(title || eyebrow || meta || actions) && (
        <header
          style={{
            display: "flex",
            alignItems: "baseline",
            justifyContent: "space-between",
            gap: 12,
            marginBottom: 16,
          }}
        >
          <div>
            {eyebrow && (
              <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: ".12em", textTransform: "uppercase", color: "var(--text-3)", marginBottom: 4 }}>
                {eyebrow}
              </div>
            )}
            {title && (
              <h3 style={{ fontSize: 20, fontWeight: 700, color: "var(--text-1)", margin: 0 }}>{title}</h3>
            )}
          </div>
          {meta}
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}

/* -------------------------------- StatusChip --------------------------------- */

export interface StatusChipProps {
  status: string;
  reason?: string;
  style?: React.CSSProperties;
}

export function StatusChip({ status, reason, style }: StatusChipProps) {
  const meta = STATUS_META[status] ?? STATUS_META.idle;
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        height: 24,
        padding: "0 10px",
        borderRadius: 99,
        fontSize: 12,
        fontWeight: 700,
        color: meta.color,
        border: `1px solid ${meta.color}66`,
        ...style,
      }}
    >
      <span aria-hidden="true">{meta.icon}</span>
      <span>{meta.label}</span>
      {reason ? <span style={{ color: "var(--text-4)" }}> · {reason}</span> : null}
    </span>
  );
}

/* --------------------------------- AgentChip --------------------------------- */

export interface AgentChipProps {
  agent: AgentDef;
  size?: number;
}

export function AgentChip({ agent, size = 28 }: AgentChipProps) {
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        height: 28,
        padding: "0 10px",
        borderRadius: 99,
        fontSize: 12,
        fontWeight: 600,
        color: "var(--text-2)",
        background: "rgba(159,196,255,.06)",
      }}
    >
      <span aria-hidden="true" style={{ width: size, height: size, borderRadius: 99, background: agent.hue, display: "inline-block" }} />
      <span>{agent.name}</span>
    </span>
  );
}

/* --------------------------------- ScoreBar ---------------------------------- */

export interface ScoreBarProps {
  score: number; // 0-5
  showValue?: boolean;
  style?: React.CSSProperties;
}

const SCORE_COLORS = ["#FF4FC3", "#FF4FC3", "#FFC53D", "#22E6E0", "#22E6E0"];

export function ScoreBar({ score, showValue = true, style }: ScoreBarProps) {
  const clamped = Math.max(0, Math.min(5, Math.round(score)));
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 10, ...style }}>
      <span style={{ display: "inline-flex", gap: 4 }}>
        {[0, 1, 2, 3, 4].map((i) => (
          <span
            key={i}
            style={{
              width: 14,
              height: 8,
              borderRadius: 99,
              background: i < clamped ? SCORE_COLORS[i] : "rgba(159,196,255,.15)",
            }}
          />
        ))}
      </span>
      {showValue ? <span style={{ fontSize: 13, color: "var(--text-3)", fontVariantNumeric: "tabular-nums" }}>{clamped}/5</span> : null}
    </span>
  );
}

/* -------------------------------- PipelineRail ------------------------------- */

export type NodeState = "idle" | "running" | "done" | "failed" | "waiting";

const NODE_STATE_COLOR: Record<NodeState, { border: string; fill: string; iconColor: string }> = {
  idle: { border: "rgba(143,166,204,.4)", fill: "transparent", iconColor: "#8FA6CC" },
  running: { border: "#16d9ff", fill: "rgba(22,217,255,.12)", iconColor: "#16d9ff" },
  done: { border: "#22e6e0", fill: "rgba(34,230,224,.14)", iconColor: "#22e6e0" },
  failed: { border: "#FF4FC3", fill: "rgba(255,79,195,.12)", iconColor: "#FF4FC3" },
  waiting: { border: "#FFC53D", fill: "rgba(255,197,61,.12)", iconColor: "#FFC53D" },
};

export interface PipelineRailProps {
  agents: AgentDef[];
  states: Record<string, NodeState>;
  onSelect?: (id: string) => void;
}

export function PipelineRail({ agents, states, onSelect }: PipelineRailProps) {
  return (
    <div style={{ display: "flex", gap: 0, flexWrap: "wrap" }}>
      {agents.map((a, i) => {
        const st = states[a.id] ?? "idle";
        const meta = NODE_STATE_COLOR[st];
        return (
          <React.Fragment key={a.id}>
            {i > 0 && <div style={{ width: 32, height: 2, background: "var(--line-2)", margin: "0 4px", alignSelf: "center" }} aria-hidden="true" />}
            <button
              type="button"
              onClick={() => onSelect?.(a.id)}
              aria-label={`${a.name}: ${st}`}
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 6,
                width: 96,
                background: "none",
                border: "none",
                cursor: "pointer",
                padding: 0,
              }}
            >
              <span
                style={{
                  width: 32,
                  height: 32,
                  borderRadius: 16,
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontSize: 14,
                  color: meta.iconColor,
                  border: `1px solid ${meta.border}`,
                  background: meta.fill,
                }}
              >
                {a.glyph}
              </span>
              <span style={{ fontSize: 12, color: "var(--text-2)" }}>{a.name}</span>
            </button>
          </React.Fragment>
        );
      })}
    </div>
  );
}

/* -------------------------------- StreamConsole ------------------------------ */

export interface StreamRow {
  time: string;
  agent: string;
  message: string;
  kind?: "text" | "tool" | "result" | "error";
}

export interface StreamConsoleProps {
  rows: StreamRow[];
  autoScroll?: boolean;
  onJumpToLive?: () => void;
}

export function StreamConsole({ rows, autoScroll = true, onJumpToLive }: StreamConsoleProps) {
  return (
    <div>
      <div
        role="log"
        aria-live="polite"
        style={{
          maxHeight: 320,
          overflowY: "auto",
          fontFamily: MONO,
          fontSize: 12.5,
          lineHeight: 1.65,
          color: "var(--text-2)",
        }}
      >
        {rows.map((r, i) => (
          <div key={i}>
            <span style={{ color: "var(--text-4)" }}>{r.time} </span>
            <span style={{ color: "var(--cyan-400)" }}>{r.agent}: </span>
            <span style={r.kind === "tool" ? { color: "var(--cyan-400)" } : r.kind === "result" ? { color: "var(--mint)" } : r.kind === "error" ? { color: "var(--magenta)" } : undefined}>
              {r.kind === "tool" ? `→ ${r.message}` : r.kind === "result" ? `← ${r.message}` : r.kind === "error" ? r.message : r.message}
            </span>
            {"\n"}
          </div>
        ))}
      </div>
      {!autoScroll && <div style={{ marginTop: 8 }}><Button variant="ghost" onClick={onJumpToLive}>Jump to live</Button></div>}
    </div>
  );
}

/* ------------------------------ Empty / Loading / Error ---------------------- */

export function Empty({ title, message, action }: { title: string; message: string; action?: React.ReactNode }) {
  return (
    <div style={{ textAlign: "center", padding: "48px 24px", color: "var(--text-3)" }}>
      <div style={{ fontSize: 28, marginBottom: 8 }} aria-hidden="true">∅</div>
      <p style={{ marginBottom: 4 }}>{title}</p>
      <p style={{ fontSize: 14, marginBottom: action ? 16 : 0 }}>{message}</p>
      {action}
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div aria-busy="true" style={{ display: "grid", gap: 12 }}>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} style={{ height: 64, borderRadius: 18, background: "var(--ink-2)", animation: "cos-shimmer 1.6s ease-in-out infinite" }} />
      ))}
    </div>
  );
}

export function ErrorState({ title, message, action }: { title: string; message: string; action?: React.ReactNode }) {
  return (
    <div style={{ border: "1px solid rgba(255,79,195,.5)", borderRadius: 24, padding: 24, background: "rgba(255,79,195,.06)" }}>
      <p style={{ fontWeight: 700, color: "var(--magenta)" }}>{title}</p>
      <p style={{ fontSize: 14, margin: "4px 0 12px" }}>{message}</p>
      {action}
    </div>
  );
}

/* ----------------------------------- Toast ----------------------------------- */

export interface ToastItem {
  id: number;
  message: string;
  tone: "success" | "error" | "info";
  action?: React.ReactNode;
}

export function ToastHost({ toasts, onDismiss }: { toasts: ToastItem[]; onDismiss: (id: number) => void }) {
  return (
    <div style={{ position: "fixed", right: 16, bottom: 16, zIndex: 120, display: "grid", gap: 8, maxWidth: 420 }}>
      {toasts.map((t) => (
        <div
          key={t.id}
          role="status"
          style={{
            background: "rgba(3,10,34,.92)",
            border: `1px solid ${t.tone === "error" ? "rgba(255,79,195,.5)" : t.tone === "success" ? "#22e6e0" : "#3A78D8"}`,
            borderRadius: 16,
            padding: "12px 16px",
            color: "var(--text-1)",
            display: "flex",
            justifyContent: "space-between",
            gap: 12,
            alignItems: "center",
          }}
        >
          <span>{t.message}</span>
          <button type="button" aria-label="Dismiss" onClick={() => onDismiss(t.id)}>×</button>
        </div>
      ))}
    </div>
  );
}

/* ----------------------------------- Dialog ---------------------------------- */

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  children?: React.ReactNode;
  maxWidth?: number;
  showClose?: boolean;
  escapeCloses?: boolean;
}

export function Dialog({ open, onClose, title, children, maxWidth = 960, showClose = true, escapeCloses = true }: DialogProps) {
  if (!open) return null;
  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 100,
        background: "rgba(1,6,20,.72)",
        backdropFilter: "blur(8px)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
      }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={typeof title === "string" ? title : "Dialog"}
        style={{ maxWidth, width: "100%", background: "var(--surface-panel)", border: "1px solid var(--line-2)", borderRadius: 24, padding: 24, boxShadow: "var(--shadow-up)" }}
        onClick={(e) => e.stopPropagation()}
      >
        {title && <h2 style={{ fontSize: 20, fontWeight: 700, marginBottom: 16 }}>{title}</h2>}
        {children}
        {showClose && <div style={{ marginTop: 16, textAlign: "right" }}><Button variant="ghost" onClick={onClose}>Close</Button></div>}
      </div>
    </div>
  );
}
