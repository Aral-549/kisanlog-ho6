"use client";

import type { PatchProposal } from "@/lib/types";

interface DiffViewProps {
  patch: PatchProposal;
}

export function DiffView({ patch }: DiffViewProps) {
  const handleDownload = () => {
    const blob = new Blob([patch.unifiedDiff], { type: "text/x-diff;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `voicesec-${patch.id}.patch`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="panel-box" aria-label="Verified Patch Proposal">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "8px",
          flexWrap: "wrap",
        }}
      >
        <span className="rail-title">Patch Proposal</span>
        <span
          className={`sev-badge ${patch.appliesCleanly ? "sev-low" : "sev-high"}`}
        >
          {patch.appliesCleanly ? "git apply --check: PASS" : "needs review"}
        </span>
      </div>

      <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--fg)" }}>
        {patch.explanation}
      </p>

      <div className="mono" style={{ fontSize: "0.72rem", color: "var(--muted)" }}>
        Files: {patch.files.join(", ")} · Risk: {patch.risk}
        {patch.findingResolved === true ? " · finding resolved" : ""}
      </div>

      {patch.unifiedDiff ? (
        <pre
          className="finding-evidence"
          style={{ maxHeight: "220px", overflowY: "auto", margin: 0 }}
        >
          {patch.unifiedDiff}
        </pre>
      ) : null}

      {patch.unifiedDiff ? (
        <button type="button" className="btn" onClick={handleDownload}>
          Download .patch
        </button>
      ) : null}
    </section>
  );
}
