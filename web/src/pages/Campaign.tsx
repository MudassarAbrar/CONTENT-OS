import React, { useEffect, useState } from "react";
import { getCampaignState } from "../lib/api";
import { campaignIdFromPath, usePath } from "../lib/router";
import { AGENTS, AGENT_ORDER, formatClock } from "../lib/design";
import { PipelineRail, StreamConsole, StatusChip } from "../components/ui";

export default function Campaign() {
  const path = usePath();
  const id = campaignIdFromPath(path);
  const [state, setState] = useState<ReturnType<typeof getCampaignState> | null>(null);

  useEffect(() => {
    if (!id) return;
    void getCampaignState(id).then(setState);
  }, [id]);

  if (!id || !state) return <p>Loading…</p>;

  const states: Record<string, "idle" | "running" | "done" | "failed" | "waiting"> = {};
  for (const s of state.stages) states[s.agent] = s.status;

  const rows = state.stages.flatMap((s) => s.messages.map((m) => ({ time: "10:00:00", agent: s.agent, message: m })));

  return (
    <div>
      <h1 style={{ fontSize: "clamp(28px, 3vw, 40px)", fontWeight: 800, fontStyle: "italic", letterSpacing: "-0.02em", marginBottom: 8 }}>
        The crew is working. You can leave this tab; the thread keeps its place.
      </h1>
      <PipelineRail agents={AGENTS} states={states} />
      <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 24, marginTop: 24 }}>
        <div className="panel">
          <h3 style={{ fontSize: 20, fontWeight: 700, marginBottom: 8 }}>Stream console</h3>
          <StreamConsole rows={rows} />
        </div>
        <div className="panel">
          <h3 style={{ fontSize: 20, fontWeight: 700, marginBottom: 8 }}>Current stage</h3>
          {(() => {
            const running = state.stages.find((s) => s.status === "running");
            const current = running ?? state.stages[state.stages.length - 1];
            return (
              <div>
                <StatusChip status={current.status} />
                <p style={{ marginTop: 8 }}>{current.messages.join(" ")}</p>
                <p style={{ fontSize: 12, color: "var(--text-4)" }}>Elapsed {formatClock(42)}</p>
              </div>
            );
          })()}
        </div>
      </div>
    </div>
  );
}
