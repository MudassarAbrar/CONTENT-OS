import React, { Suspense, lazy, useEffect, useState } from "react";
import { AuroraDeck } from "./components/AuroraDeck";
import { Button, StatusChip, Empty, Loading, ErrorState } from "./components/ui";
import { isBackendEnabled } from "./lib/api";
import { usePath, campaignIdFromPath } from "./lib/router";
import { AGENTS, STATUS_META } from "./lib/design";

// Lazy pages
const LandingPage = lazy(() => import("./pages/Landing"));
const BriefPage = lazy(() => import("./pages/Brief"));
const BrandPage = lazy(() => import("./pages/Brand"));
const CampaignPage = lazy(() => import("./pages/Campaign"));
const CampaignsPage = lazy(() => import("./pages/Campaigns"));
const GatesPage = lazy(() => import("./pages/Gates"));

// --- App Shell ---

const NAV_ITEMS = [
  { label: "New campaign", path: "/new", primary: true },
  { label: "Campaigns", path: "/campaigns" },
  { label: "Approvals", path: "/campaigns/approvals" },
  { label: "Reports", path: "/campaigns/reports" },
  { label: "Memory", path: "/memory" },
];

function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePath();
  const [backendOk, setBackendOk] = useState<boolean | null>(null);

  useEffect(() => {
  void (isBackendEnabled() as Promise<boolean>).then((ok) => setBackendOk(ok));
  }, []);

  const threadId = campaignIdFromPath(path);
  const breadcrumb = path === "/" ? "Home" : threadId ? `Campaign ${threadId.slice(0, 8)}` : path.split("/").filter(Boolean).join(" / ") || "Home";

  return (
  <div className="app-shell">
  <AuroraDeck />
  <div className="shell">
  {/* Left rail */}
  <nav className="rail" aria-label="Main navigation">
  <div className="rail__logo">
  <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
  <path d="M25 8 A12 12 0 1 0 25 24" fill="none" stroke="#16d9ff" strokeWidth="6" strokeLinecap="round" />
  </svg>
  <b>CONTENT</b> OS
  </div>
  {NAV_ITEMS.map((item) => (
  <a
  key={item.path}
  href={item.path}
  className={`rail__item${path === item.path ? " rail__item--active" : ""}`}
  >
  {item.primary ? (
  <Button variant="primary" style={{ width: "100%", justifyContent: "center" }}>{item.label}</Button>
  ) : (
  <span>{item.label}</span>
  )}
  </a>
  ))}
  <div className="rail__spacer" />
  <a href="#" className="rail__item">Settings</a>
  </nav>

  {/* Main area */}
  <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>
  {/* Top bar */}
  <header className="topbar">
  <span style={{ fontWeight: 700, fontSize: 14 }}>{breadcrumb}</span>
  {threadId && <StatusChip status="running" />}
  <div style={{ flex: 1 }} />
  <span style={{ fontSize: 14, color: "var(--text-4)" }}>Help</span>
  <span style={{ width: 32, height: 32, borderRadius: "50%", background: "var(--ink-3)" }} />
  </header>

  {/* Content */}
  <main className="content">
  <Suspense fallback={<Loading rows={4} />}>
  {children}
  </Suspense>
  </main>
  </div>
  </div>
  </div>
  );
}

// --- Router ---

function Router() {
  const path = usePath();
  const threadId = campaignIdFromPath(path);

  if (path === "/") return <LandingPage />;
  if (path === "/new") return <BriefPage />;
  if (path === "/brand") return <BrandPage />;
  if (path === "/campaigns") return <CampaignsPage />;
  if (path === "/campaigns/approvals") return <Empty title="No pending approvals" message="All campaigns are approved or rejected." />;
  if (path === "/campaigns/reports") return <Empty title="No reports yet" message="Start a campaign to see the report." />;
  if (path === "/memory") return <Empty title="No memories yet" message="The crew will remember your preferences." />;
  if (threadId) return <CampaignPage />;
  return <ErrorState title="Not found" message="The page you are looking for does not exist." action={<Button onClick={() => (window.location.href = "/")}>Go home</Button>} />;
}

// --- App ---

export default function App() {
  return (
  <AppShell>
  <Router />
  </AppShell>
  );
}
