"use client";

import type { SecurityFinding } from "@/lib/types";

interface FindingsPanelProps {
  findings: SecurityFinding[];
  selectedFindingId: string | null;
  onSelectFinding: (finding: SecurityFinding) => void;
  loading?: boolean;
}

export function FindingsPanel({
  findings,
  selectedFindingId,
  onSelectFinding,
  loading = false,
}: FindingsPanelProps) {
  const staticCount = findings.filter((f) => f.source === "static").length;
  const argosCount = findings.filter((f) => f.source === "argosx").length;

  return (
    <aside className="rail" aria-label="Security Findings">
      <div className="rail-header">
        <h2 className="rail-title">Findings ({findings.length})</h2>
        <span className="mono" style={{ fontSize: "0.7rem", color: "var(--muted)" }}>
          {argosCount > 0 ? `${staticCount} static · ${argosCount} argosx` : "pattern scan"}
        </span>
      </div>

      <div className="rail-scroll">
        <div
          className="mono"
          style={{
            fontSize: "0.7rem",
            color: "var(--muted)",
            borderBottom: "1px solid var(--border)",
            paddingBottom: "8px",
          }}
        >
          VoiceSec static scan: pattern-based rules (not full SAST).
        </div>

        {loading && findings.length === 0 ? (
          <p className="mono" style={{ fontSize: "0.8rem", color: "var(--muted)" }}>
            Scanning repository files...
          </p>
        ) : findings.length === 0 ? (
          <p className="mono" style={{ fontSize: "0.8rem", color: "var(--muted)" }}>
            Paste a GitHub repo or load the demo fixture to inspect findings.
          </p>
        ) : (
          findings.map((finding) => {
            const active = finding.id === selectedFindingId;
            return (
              <button
                key={finding.id}
                type="button"
                className={`finding-card${active ? " active" : ""}`}
                onClick={() => onSelectFinding(finding)}
                aria-pressed={active}
              >
                <div className="finding-meta-row">
                  <span className={`sev-badge sev-${finding.severity}`}>
                    {finding.severity}
                  </span>
                  <span style={{ color: "var(--muted)" }}>
                    {finding.ruleId} ·{" "}
                    {finding.source === "argosx" ? "ArgosX live scan" : "VoiceSec static"}
                  </span>
                </div>

                <div className="finding-title">{finding.title}</div>

                <div className="finding-loc">
                  {finding.file ?? "public surface"}
                  {finding.line ? `:${finding.line}` : ""}
                  {finding.nodeId ? ` -> ${finding.nodeId}` : ""}
                </div>

                <div className="finding-evidence">{finding.evidence}</div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
