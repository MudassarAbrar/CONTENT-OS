import React, { useEffect, useState } from "react";
import { getCampaignState } from "../lib/api";
import { campaignIdFromPath, usePath } from "../lib/router";
import { ScoreBar } from "../components/ui";

export default function Gates() {
  const path = usePath();
  const id = campaignIdFromPath(path);
  const [state, setState] = useState<ReturnType<typeof getCampaignState> | null>(null);

  useEffect(() => {
    if (!id) return;
    void getCampaignState(id).then(setState);
  }, [id]);

  if (!id || !state) return <p>Loading…</p>;

  const passed = state.gates.filter((g) => g.status === "passed").length;
  const revisions = state.gates.reduce((n, g) => n + (g.revisionCount ?? 0), 0);

  return (
    <div>
      <h1 style={{ fontSize: "clamp(28px, 3vw, 40px)", fontWeight: 800, fontStyle: "italic", letterSpacing: "-0.02em", marginBottom: 8 }}>
        Six code checks pass before a judge is asked to score the work.
      </h1>
      <div style={{ display: "flex", gap: 12, marginBottom: 24 }}>
        <span className="pill">Gates passed: <b>{passed}/{state.gates.length}</b></span>
        <span className="pill">Revisions used: <b>{revisions}</b></span>
        <span className="pill">Decision: <b>{state.approval.status}</b></span>
      </div>
      {[...state.gates].reverse().map((g) => (
        <div className="panel" key={g.id} style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
            <h3 style={{ fontSize: 20, fontWeight: 700 }}>{g.agent}</h3>
            {g.score !== undefined && <ScoreBar score={g.score} />}
          </div>
          {g.checks.map((c) => (
            <div key={c.name} style={{ display: "flex", justifyContent: "space-between", gap: 12, padding: "6px 0", fontSize: 14 }}>
              <span>{c.name}</span>
              <span style={{ color: c.status === "pass" ? "var(--mint)" : "var(--magenta)" }}>{c.status === "pass" ? "pass" : "fail"} — {c.detail}</span>
            </div>
          ))}
          {g.failedField && <p style={{ color: "var(--amber)", fontSize: 14 }}>Exact failed field: <span className="mono">{g.failedField}</span></p>}
        </div>
      ))}
    </div>
  );
}
