import React, { useState } from "react";

export default function Brand() {
  const [file, setFile] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const names = Array.from(e.dataTransfer?.files ?? []);
    if (names.length > 0) setFile(names[0].name);
  };

  return (
    <div>
      <h1 style={{ fontSize: "clamp(28px, 3vw, 40px)", fontWeight: 800, fontStyle: "italic", letterSpacing: "-0.02em", marginBottom: 8 }}>
        Your brand, not the model&rsquo;s guess.
      </h1>
      <p style={{ color: "var(--text-3)", marginBottom: 24 }}>Upload the brand kit once and preview how it constrains output.</p>
      <div
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        style={{
          border: `1px dashed ${dragOver ? "var(--cyan-400)" : "var(--line-2)"}`,
          borderRadius: 24,
          padding: 64,
          textAlign: "center",
          color: "var(--text-3)",
        }}
      >
        Drop a PNG, JPG, SVG or PDF here, or choose a file.
        <input
          type="file"
          accept=".png,.jpg,.jpeg,.svg,.pdf"
          style={{ display: "none" }}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) setFile(f.name);
          }}
        />
      </div>
      {file && (
        <p style={{ marginTop: 16, fontSize: 14 }}>
          Provenance: extracted from <span className="mono">{file}</span>. Token extraction runs on the server; no palette is invented here.
        </p>
      )}
    </div>
  );
}
