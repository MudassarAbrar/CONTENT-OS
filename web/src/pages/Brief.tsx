import React, { useState } from "react";
import { startCampaign } from "../lib/api";
import { PLATFORM_PROFILES } from "../lib/design";

interface FormState {
  topic: string;
  audience: string;
  objective: string;
  tone: string;
  brand: string;
  platform: "linkedin" | "instagram" | "";
}

const initial: FormState = { topic: "", audience: "", objective: "", tone: "professional and informative", brand: "", platform: "" };

export default function Brief() {
  const [form, setForm] = useState<FormState>(initial);
  const [errors, setErrors] = useState<Partial<Record<keyof FormState, string>>>({});
  const [submitting, setSubmitting] = useState(false);

  const set = (k: keyof FormState) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
  };

  const validate = (): boolean => {
    const next: Partial<Record<keyof FormState, string>> = {};
    if (!form.topic.trim()) next.topic = "Topic is required.";
    if (!form.audience.trim()) next.audience = "Audience is required.";
    if (!form.objective.trim()) next.objective = "Objective is required.";
    if (!form.brand.trim()) next.brand = "Brand is required.";
    if (!form.platform) next.platform = "Choose a platform.";
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const submit = async () => {
    if (!validate()) return;
    setSubmitting(true);
    try {
      const state = await startCampaign({
        topic: form.topic.trim(),
        audience: form.audience.trim(),
        objective: form.objective.trim(),
        tone: form.tone,
        brand: form.brand.trim(),
        platform: form.platform as "linkedin" | "instagram",
      });
      window.location.assign(`/campaigns/${state.thread_id}`);
    } finally {
      setSubmitting(false);
    }
  };

  const summary = `${form.topic || "—"} · ${form.audience || "—"} · ${form.objective || "—"}`;

  return (
    <div>
      <h1 style={{ fontSize: "clamp(28px, 3vw, 40px)", fontWeight: 800, fontStyle: "italic", letterSpacing: "-0.02em", marginBottom: 8 }}>
        One brief. Seven agents. One post you can defend.
      </h1>
      <div style={{ display: "grid", gridTemplateColumns: "7fr 5fr", gap: 24 }}>
        <div style={{ display: "grid", gap: 16 }}>
          <Field label="Topic" error={errors.topic} help="The one idea.">
            <input value={form.topic} onBlur={() => validate()} onChange={set("topic")} placeholder="e.g. A repeatable content workflow" />
          </Field>
          <Field label="Audience" error={errors.audience} help="Who the post is for.">
            <input value={form.audience} onBlur={() => validate()} onChange={set("audience")} placeholder="e.g. professionals who publish weekly" />
          </Field>
          <Field label="Objective" error={errors.objective} help="What the post should achieve.">
            <input value={form.objective} onBlur={() => validate()} onChange={set("objective")} placeholder="e.g. get one defensible post this week" />
          </Field>
          <Field label="Tone">
            <select value={form.tone} onChange={set("tone")}>
              <option>professional and informative</option>
              <option>conversational and engaging</option>
            </select>
          </Field>
          <Field label="Brand" error={errors.brand}>
            <input value={form.brand} onBlur={() => validate()} onChange={set("brand")} placeholder="e.g. CONTENT OS" />
          </Field>
          <Field label="Platform" error={errors.platform}>
            <div style={{ display: "flex", gap: 12 }}>
              {(["linkedin", "instagram"] as const).map((p) => (
                <button
                  key={p}
                  type="button"
                  className={form.platform === p ? "btn btn--primary" : "btn btn--ghost"}
                  onClick={() => setForm((f) => ({ ...f, platform: p }))}
                >
                  {PLATFORM_PROFILES[p].display_name}
                </button>
              ))}
            </div>
          </Field>
        </div>
        <div className="panel" style={{ position: "sticky", top: 80 }}>
          <h3 style={{ fontSize: 20, fontWeight: 700 }}>Brief card</h3>
          <p style={{ color: "var(--text-3)", fontSize: 14, margin: "8px 0 16px" }}>{summary}</p>
          {form.platform && (
            <ul style={{ fontSize: 14, color: "var(--text-2)", display: "grid", gap: 6 }}>
              <li>Body words {PLATFORM_PROFILES[form.platform].body_word_range[0]}–{PLATFORM_PROFILES[form.platform].body_word_range[1]}</li>
              <li>Hook words {PLATFORM_PROFILES[form.platform].hook_word_range[0]}–{PLATFORM_PROFILES[form.platform].hook_word_range[1]}</li>
              <li>Hashtags {PLATFORM_PROFILES[form.platform].hashtag_range[0]}–{PLATFORM_PROFILES[form.platform].hashtag_range[1]}</li>
              <li>Emoji limit {PLATFORM_PROFILES[form.platform].emoji_limit}</li>
            </ul>
          )}
          <button className="btn btn--primary" style={{ width: "100%", marginTop: 16 }} onClick={submit} disabled={submitting}>
            {submitting ? "Working…" : "Start campaign"}
          </button>
        </div>
      </div>
    </div>
  );
}

function Field({ label, help, error, children }: { label: string; help?: string; error?: string; children: React.ReactNode }) {
  return (
    <label style={{ display: "block" }}>
      <span style={{ display: "block", fontSize: 14, fontWeight: 600, marginBottom: 6 }}>{label}</span>
      {children}
      {error ? <span style={{ display: "block", fontSize: 12, color: "var(--magenta)", marginTop: 4 }}>{error}</span> : help ? <span style={{ display: "block", fontSize: 12, color: "var(--text-4)", marginTop: 4 }}>{help}</span> : null}
    </label>
  );
}
