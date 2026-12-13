import React, { useEffect, useState } from "react";
import { listCampaigns, CampaignSummary } from "../lib/api";

export default function Campaigns() {
  const [items, setItems] = useState<CampaignSummary[]>([]);
  const [platform, setPlatform] = useState("all");
  const [status, setStatus] = useState("all");
  const [query, setQuery] = useState("");

  useEffect(() => {
    void listCampaigns().then(setItems);
  }, []);

  const filtered = items.filter((c) => {
    if (platform !== "all" && c.platform !== platform) return false;
    if (status !== "all" && c.status !== status) return false;
    if (query && !c.title.toLowerCase().includes(query.toLowerCase())) return false;
    return true;
  });

  return (
    <div>
      <h1 style={{ fontSize: "clamp(28px, 3vw, 40px)", fontWeight: 800, fontStyle: "italic", letterSpacing: "-0.02em", marginBottom: 8 }}>
        Every campaign keeps its own thread.
      </h1>
      <div style={{ display: "flex", gap: 12, marginBottom: 16 }}>
        <input placeholder="Search…" value={query} onChange={(e) => setQuery(e.target.value)} style={{ flex: 1 }} />
        <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
          <option value="all">All platforms</option>
          <option value="linkedin">LinkedIn</option>
          <option value="instagram">Instagram</option>
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="all">All statuses</option>
          <option value="done">done</option>
        </select>
      </div>
      <div className="panel" style={{ padding: 0 }}>
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ textAlign: "left", fontSize: 12, color: "var(--text-4)", textTransform: "uppercase", letterSpacing: ".12em" }}>
              <th style={{ padding: "16px 24px", borderBottom: "1px solid var(--line-1)" }}>Title</th>
              <th style={{ padding: "16px 24px", borderBottom: "1px solid var(--line-1)" }}>Platform</th>
              <th style={{ padding: "16px 24px", borderBottom: "1px solid var(--line-1)" }}>Status</th>
              <th style={{ padding: "16px 24px", borderBottom: "1px solid var(--line-1)" }}>Updated</th>
              <th style={{ padding: "16px 24px", borderBottom: "1px solid var(--line-1)" }} />
            </tr>
          </thead>
          <tbody>
            {filtered.map((c) => (
              <tr key={c.id} style={{ borderBottom: "1px solid var(--line-1)" }}>
                <td style={{ padding: "16px 24px", color: "var(--text-1)" }}>{c.title}</td>
                <td style={{ padding: "16px 24px", color: "var(--text-2)" }}>{c.platform}</td>
                <td style={{ padding: "16px 24px" }}><StatusWord status={c.status} /></td>
                <td style={{ padding: "16px 24px", color: "var(--text-4)" }}>{c.updatedAt}</td>
                <td style={{ padding: "16px 24px", textAlign: "right" }}>
                  <a href={`/campaigns/${c.id}`}>Open</a>
                </td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr><td colSpan={5} style={{ padding: 32, textAlign: "center", color: "var(--text-4)" }}>No campaigns match.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function StatusWord({ status }: { status: string }) {
  const map: Record<string, [string, string]> = {
    done: ["done", "✓"],
  };
  const [label, icon] = map[status] ?? [status, "·"];
  return <span style={{ color: "var(--mint)" }}>{icon} {label}</span>;
}
