// Design tokens mirrored from DOCS/design.md §3.3, §5 and the platform
// profiles (profiles/linkedin.yaml, profiles/instagram.yaml).

export interface AgentDef {
  id: string;
  name: string;
  glyph: string;
  hue: string;
  tagline: string;
}

export const AGENTS: AgentDef[] = [
  { id: "manager", name: "Manager", glyph: "C", hue: "#2F9BFF", tagline: "I coordinate your AI crew." },
  { id: "researcher", name: "Researcher", glyph: "⌕", hue: "#6FC3FF", tagline: "I uncover trends and insights." },
  { id: "hook-writer", name: "Hook Writer", glyph: "★", hue: "#FFC53D", tagline: "I create scroll-stopping hooks." },
  { id: "script-writer", name: "Script Writer", glyph: "≣", hue: "#22E6E0", tagline: "I turn ideas into scripts." },
  { id: "designer", name: "Designer", glyph: "✿", hue: "#FF4FC3", tagline: "I bring your ideas to life." },
  { id: "publisher", name: "Publisher", glyph: "➤", hue: "#A57BFF", tagline: "I schedule and publish content." },
  { id: "analyst", name: "Analyst", glyph: "▥", hue: "#4D7DFF", tagline: "I turn data into insights." },
];

export interface StatusMeta {
  label: string;
  icon: string;
  color: string;
}

export const STATUS_META: Record<string, StatusMeta> = {
  ok: { label: "ok", icon: "✓", color: "#22E6E0" },
  passed: { label: "passed", icon: "✓", color: "#22E6E0" },
  published: { label: "published", icon: "✓", color: "#22E6E0" },
  running: { label: "running", icon: "●", color: "#16d9ff" },
  streaming: { label: "streaming", icon: "●", color: "#16d9ff" },
  needs_review: { label: "needs review", icon: "▲", color: "#FFC53D" },
  failed: { label: "failed", icon: "✕", color: "#FF4FC3" },
  rejected: { label: "rejected", icon: "✕", color: "#FF4FC3" },
  unknown: { label: "unknown", icon: "?", color: "#9fc4ff" },
  idle: { label: "idle", icon: "○", color: "#8fa6cc" },
  simulated: { label: "simulated", icon: "◌", color: "#9fc4ff" },
  scheduled: { label: "scheduled", icon: "◌", color: "#9fc4ff" },
  failed_status: { label: "failed", icon: "✕", color: "#FF4FC3" },
};

export interface PlatformProfileDef {
  id: string;
  version: number;
  display_name: string;
  format: string;
  master_format: string;
  body_word_range: [number, number];
  hook_word_range: [number, number];
  hashtag_range: [number, number];
  emoji_limit: number;
  image_width: number;
  image_height: number;
  max_image_bytes: number;
  max_chars: number;
  prohibited_terms: string[];
  required_fields: string[];
}

export const PLATFORM_PROFILES: Record<string, PlatformProfileDef> = {
  linkedin: {
    id: "linkedin",
    version: 1,
    display_name: "LinkedIn",
    format: "jpeg",
    master_format: "png",
    body_word_range: [100, 250],
    hook_word_range: [8, 20],
    hashtag_range: [3, 5],
    emoji_limit: 2,
    image_width: 1200,
    image_height: 1200,
    max_image_bytes: 5242880,
    max_chars: 3000,
    prohibited_terms: [
      "guaranteed", "guarantee", "100%", "risk-free", "get rich",
      "miracle", "cure", "instantly", "overnight success", "no effort", "clickbait",
    ],
    required_fields: ["hook", "body", "hashtags", "cta", "alt_text", "asset_path", "approval_hash"],
  },
  instagram: {
    id: "instagram",
    version: 1,
    display_name: "Instagram",
    format: "jpeg",
    master_format: "png",
    body_word_range: [50, 150],
    hook_word_range: [3, 12],
    hashtag_range: [3, 5],
    emoji_limit: 5,
    image_width: 1080,
    image_height: 1350,
    max_image_bytes: 5242880,
    max_chars: 2200,
    prohibited_terms: [
      "guaranteed", "guarantee", "100%", "risk-free", "get rich",
      "miracle", "cure", "instantly", "overnight success", "no effort", "clickbait",
    ],
    required_fields: ["hook", "body", "hashtags", "cta", "alt_text", "asset_path", "approval_hash"],
  },
};

export const AGENT_ORDER = ["manager", "researcher", "hook-writer", "script-writer", "designer", "publisher", "analyst"];

export function wordCount(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return [h, m, sec].map((n) => String(n).padStart(2, "0")).join(":");
}
