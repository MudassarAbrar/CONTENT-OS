// API layer: real backend (FastAPI bridge under web/server/api) with an
// offline mock so the workspace can be developed without keys.

export interface BriefInput {
  topic: string;
  audience: string;
  objective: string;
  tone: string;
  brand: string;
  platform: "linkedin" | "instagram";
}

export interface StageRun {
  id: string;
  agent: string;
  status: "idle" | "running" | "done" | "failed" | "waiting";
  messages: string[];
  tokenCount: number;
  startedAt?: string;
  finishedAt?: string;
}

export interface GateResult {
  id: string;
  agent: string;
  status: "passed" | "needs_review" | "failed";
  checks: Array<{ name: string; status: "pass" | "fail"; detail: string }>;
  score?: number;
  revisionCount?: number;
  failedField?: string;
  attempts?: number;
}

export interface ApprovalState {
  hash?: string;
  status: "pending" | "approved" | "rejected" | "void";
  platform?: string;
  destination?: string;
  approvedAt?: string;
  edited?: boolean;
}

export interface PublishItem {
  idempotencyKey: string;
  platform: string;
  status: "simulated" | "scheduled" | "published" | "rejected" | "unknown" | "failed";
  adapter: string;
  receipt?: string;
  createdAt: string;
}

export interface MetricRow {
  [col: string]: string | number;
}

export interface MetricUpload {
  columns: string[];
  rows: MetricRow[];
  source: string;
}

export interface ReportData {
  kpis: Array<{ label: string; value: string; delta?: number; source: string }>;
  worked: string[];
  toChange: string[];
  recommendations: string[];
  sourceNote: string;
}

export interface CampaignState {
  thread_id: string;
  status: string;
  brief: BriefInput;
  stages: StageRun[];
  gates: GateResult[];
  approval: ApprovalState;
  queue: PublishItem[];
  metrics?: MetricUpload;
  report?: ReportData;
  last_seq: number;
  updatedAt: string;
}

export interface CampaignSummary {
  id: string;
  title: string;
  platform: "linkedin" | "instagram";
  status: string;
  updatedAt: string;
}

export interface MemoryEntry {
  id: string;
  scope: "brand" | "campaign" | "creator";
  text: string;
  source: string;
  updatedAt: string;
}

export interface EventEnvelope {
  id: string;
  type: "stage" | "token" | "gate" | "interrupt" | "status" | "error" | "done";
  thread_id: string;
  seq: number;
  agent: string;
  data: Record<string, unknown>;
}

/* ---------------------------------- backend switch ---------------------------- */

let backendEnabled: boolean | null = null;

export async function initBackend(): Promise<boolean> {
  if (backendEnabled !== null) return backendEnabled;
  try {
    const res = await fetch("/api/health", { headers: { Accept: "application/json" } });
    if (res.ok) {
      backendEnabled = true;
      return true;
    }
  } catch {
    // offline: fall back to the mock
  }
  backendEnabled = false;
  return false;
}

export function isBackendEnabled(): boolean {
  return backendEnabled === true;
}

function requireBackend(): boolean {
  if (backendEnabled !== true) throw new Error("Backend is not running. Start it with `uvicorn web.server.api.main:app`.");
  return true;
}

/* ---------------------------------- helpers ---------------------------------- */

let seqCounter = 0;
function nextSeq(): number {
  seqCounter += 1;
  return seqCounter;
}

function envelope(type: EventEnvelope["type"], thread_id: string, agent: string, data: Record<string, unknown>): EventEnvelope {
  return { id: String(nextSeq()), type, thread_id, seq: nextSeq(), agent, data };
}

/* ---------------------------------- mock data -------------------------------- */

const LINKEDIN_BRIEF: BriefInput = {
  topic: "A repeatable content workflow for small teams",
  audience: "professionals who publish weekly",
  objective: "get one defensible LinkedIn post this week",
  tone: "professional and informative",
  brand: "CONTENT OS",
  platform: "linkedin",
};

const INSTAGRAM_BRIEF: BriefInput = {
  topic: "A visual checklist the team can reuse",
  audience: "interest-based followers",
  objective: "get one saveable Instagram post this week",
  tone: "conversational and engaging",
  brand: "CONTENT OS",
  platform: "instagram",
};

const STAGE_ORDER = ["manager", "researcher", "hook-writer", "script-writer", "designer", "publisher", "analyst"];

const STAGE_MESSAGES: Record<string, string> = {
  manager: "I coordinate the crew.",
  researcher: "Research complete.",
  "hook-writer": "3 hook candidates, 1 selected.",
  "script-writer": "Script written.",
  designer: "Visual designed.",
  publisher: "Publish planned.",
  analyst: "Metrics compared.",
};

function buildStages(): StageRun[] {
  return STAGE_ORDER.map((id) => ({
    id,
    agent: id,
    status: "done" as const,
    messages: [STAGE_MESSAGES[id] ?? id],
    tokenCount: 12,
  }));
}

const LINKEDIN_CAPTION = "A repeatable workflow is a published post. Start small, repeat weekly.";
const INSTAGRAM_CAPTION = "One checklist, reused every week.";

function buildLinkedInGates(): GateResult[] {
  return [
    { id: "research-gate", agent: "researcher", status: "passed", checks: [
      { name: "claims have sources", status: "pass", detail: "3 claims, 3 sources" },
      { name: "relevance", status: "pass", detail: "relevance 4/5" },
    ] },
    { id: "hook-gate", agent: "hook-writer", status: "passed", score: 5, checks: [
      { name: "hook_words in range", status: "pass", detail: "hook has 9 words" },
      { name: "candidates distinct", status: "pass", detail: "3 distinct hooks" },
    ] },
    { id: "script-gate", agent: "script-writer", status: "passed", score: 5, checks: [
      { name: "body_words in range", status: "pass", detail: "body has 118 words (LinkedIn limit 100-250)" },
      { name: "hashtags in range", status: "pass", detail: "4 hashtags (3-5)" },
      { name: "claims sourced", status: "pass", detail: "2 claim_source_ids" },
    ] },
    { id: "design-gate", agent: "designer", status: "passed", checks: [
      { name: "asset hash matches", status: "pass", detail: "sha256 verified" },
      { name: "alt_text present", status: "pass", detail: "alt text length 42" },
    ] },
  ];
}

function buildInstagramGates(): GateResult[] {
  return [
    { id: "research-gate", agent: "researcher", status: "passed", checks: [
      { name: "claims have sources", status: "pass", detail: "2 claims, 2 sources" },
    ] },
    { id: "hook-gate", agent: "hook-writer", status: "passed", score: 4, checks: [
      { name: "hook_words in range", status: "pass", detail: "hook has 5 words" },
    ] },
    { id: "script-gate", agent: "script-writer", status: "passed", score: 4, checks: [
      { name: "body_words in range", status: "pass", detail: "body has 96 words (Instagram limit 50-150)" },
      { name: "hashtags in range", status: "pass", detail: "4 hashtags (3-5)" },
    ] },
    { id: "design-gate", agent: "designer", status: "passed", checks: [
      { name: "asset hash matches", status: "pass", detail: "sha256 verified" },
    ] },
  ];
}

function buildLinkedInApproval(): ApprovalState {
  return {
    hash: "9f2c1a7b4d5e608192a3b4c5d6e7f8090123456789abcdef0123456789abcdef",
    status: "approved",
    platform: "linkedin",
    destination: "urn:li:person:eval",
    approvedAt: "2026-12-13T10:12:00Z",
  };
}

function buildInstagramApproval(): ApprovalState {
  return {
    hash: "c81d05e2f3a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e",
    status: "approved",
    platform: "instagram",
    destination: "urn:ig:person:eval",
    approvedAt: "2026-12-13T11:40:00Z",
  };
}

function buildLinkedInQueue(): PublishItem[] {
  return [
    { idempotencyKey: "k-li-export-1", platform: "linkedin", status: "scheduled", adapter: "export", createdAt: "2026-12-13T10:20:00Z" },
  ];
}

function buildInstagramQueue(): PublishItem[] {
  return [
    { idempotencyKey: "k-ig-export-1", platform: "instagram", status: "scheduled", adapter: "export", createdAt: "2026-12-13T11:55:00Z" },
  ];
}

function buildLinkedInMetrics(): MetricUpload {
  return {
    source: "metrics-linkedin-upload.csv",
    columns: ["date", "impressions", "clicks", "likes", "comments", "shares", "reach"],
    rows: [
      { date: "2026-12-01", impressions: 118, clicks: 9, likes: 14, comments: 2, shares: 1, reach: 150 },
      { date: "2026-12-08", impressions: 141, clicks: 11, likes: 22, comments: 3, shares: 2, reach: 190 },
    ],
  };
}

function buildInstagramMetrics(): MetricUpload {
  return {
    source: "metrics-instagram-upload.csv",
    columns: ["date", "reach", "likes", "comments", "saves", "shares", "impressions"],
    rows: [
      { date: "2026-12-02", reach: 96, likes: 31, comments: 4, saves: 7, shares: 3, impressions: 128 },
      { date: "2026-12-09", reach: 132, likes: 58, comments: 6, saves: 11, shares: 5, impressions: 189 },
    ],
  };
}

const MOCK_CAMPAIGNS: CampaignSummary[] = [
  { id: "thread-li-1", title: "Repeatable content workflow (LinkedIn)", platform: "linkedin", status: "done", updatedAt: "2026-12-13T12:05:00Z" },
  { id: "thread-ig-1", title: "Visual checklist (Instagram)", platform: "instagram", status: "done", updatedAt: "2026-12-13T12:05:00Z" },
];

function mockState(id: string): CampaignState {
  const isLinkedIn = id.startsWith("thread-li");
  const brief = isLinkedIn ? LINKEDIN_BRIEF : INSTAGRAM_BRIEF;
  return {
    thread_id: id,
    status: "done",
    brief,
    stages: buildStages(),
    gates: isLinkedIn ? buildLinkedInGates() : buildInstagramGates(),
    approval: isLinkedIn ? buildLinkedInApproval() : buildInstagramApproval(),
    queue: isLinkedIn ? buildLinkedInQueue() : buildInstagramQueue(),
    metrics: isLinkedIn ? buildLinkedInMetrics() : buildInstagramMetrics(),
    report: {
      kpis: [
        { label: "Impressions", value: "259", delta: 12, source: "metrics upload" },
        { label: "Clicks", value: "20", delta: 8, source: "metrics upload" },
        { label: "Approval", value: "hash-bound", source: "approval hash" },
      ],
      worked: ["The workflow is repeatable", "The visual matches the brief"],
      toChange: ["Add a second variant", "Share the source links"],
      recommendations: ["Replicate the workflow for the next campaign"],
      sourceNote: "metrics upload (metrics-linkedin-upload.csv)",
    },
    last_seq: 42,
    updatedAt: "2026-12-13T12:05:00Z",
  };
}

/* --------------------------------- API surface -------------------------------- */

export async function startCampaign(brief: BriefInput, idempotencyKey?: string): Promise<CampaignState> {
  if (requireBackend()) {
    const res = await fetch("/api/campaigns", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}) },
      body: JSON.stringify(brief),
    });
    if (!res.ok) throw new Error(`Campaign start failed (${res.status})`);
    return res.json();
  }
  return mockState(`thread-${brief.platform}-1`);
}

export async function listCampaigns(): Promise<CampaignSummary[]> {
  if (requireBackend()) {
    const res = await fetch("/api/campaigns");
    if (!res.ok) throw new Error(`Campaign list failed (${res.status})`);
    return res.json();
  }
  return MOCK_CAMPAIGNS;
}

export async function getCampaignState(id: string): Promise<CampaignState> {
  if (requireBackend()) {
    const res = await fetch(`/api/campaigns/${encodeURIComponent(id)}/state`);
    if (!res.ok) throw new Error(`State failed (${res.status})`);
    return res.json();
  }
  return mockState(id);
}

export async function uploadMetrics(id: string, columns: string[], rows: MetricRow[], source: string): Promise<MetricUpload> {
  if (requireBackend()) {
    const res = await fetch(`/api/campaigns/${encodeURIComponent(id)}/metrics`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ columns, rows, source }),
    });
    if (!res.ok) throw new Error(`Metrics upload failed (${res.status})`);
    return res.json();
  }
  return { columns, rows, source };
}

/* ------------------------------ SSE client ----------------------------------- */

export interface SSEEventHandler {
  (event: EventEnvelope): void;
}

export interface SSEHandle {
  close: () => void;
  reconnect: () => Promise<void>;
}

export function sseUrl(threadId: string, since?: number): string {
  const base = `/api/campaigns/${encodeURIComponent(threadId)}/events`;
  return since ? `${base}?since=${since}` : base;
}

export async function openSSE(threadId: string, onEvent: SSEEventHandler, signal?: AbortSignal): Promise<SSEHandle> {
  const res = await fetch(sseUrl(threadId), {
    headers: { Accept: "text/event-stream" },
    signal,
  });
  if (!res.ok || !res.body) throw new Error(`SSE failed (${res.status})`);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let closed = false;
  let seq = 0;

  const handle: SSEHandle = {
    close: () => {
      closed = true;
      void reader.cancel();
    },
    reconnect: async () => {
      await openSSE(threadId, onEvent).then((h) => {
        h.close();
      });
    },
  };

  const pump = async () => {
    while (!closed) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx: number;
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const raw = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        for (const line of raw.split("\n")) {
          if (line.startsWith("id: ")) continue;
          if (!line.startsWith("data:")) continue;
          try {
            const env = JSON.parse(line.slice(5).trim()) as EventEnvelope;
            if (env.thread_id === threadId) onEvent(env);
          } catch {
            // ignore malformed keepalive frames
          }
        }
      }
    }
  };
  void pump();
  return handle;
}

/* ------------------------------ decisions (mock) ----------------------------- */

export async function postDecision(
  threadId: string,
  decision: "approve" | "edit" | "reject",
  idempotencyKey?: string,
  payload?: Record<string, unknown>,
): Promise<CampaignState> {
  if (requireBackend()) {
    const res = await fetch(`/api/campaigns/${encodeURIComponent(threadId)}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}) },
      body: JSON.stringify({ decision, ...(payload ?? {}) }),
    });
    if (!res.ok) throw new Error(`Decision failed (${res.status})`);
    return res.json();
  }
  // Mock: editing voids the approval hash and reruns gates.
  const state = mockState(threadId);
  state.approval = { status: "void" };
  return state;
}
