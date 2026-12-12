"use client";

import type { HealthResponse, SponsorHealth } from "@/lib/api";

interface SponsorHealthBarProps {
  health: HealthResponse | null;
  replayMode?: boolean;
}

const SPONSOR_LABELS: Array<{
  key: keyof HealthResponse["sponsors"];
  label: string;
}> = [
  { key: "graphify", label: "Graphify" },
  { key: "argosx", label: "ArgosX" },
  { key: "gnani", label: "Gnani" },
  { key: "prune", label: "Prune" },
];

export function SponsorHealthBar({ health, replayMode = false }: SponsorHealthBarProps) {
  return (
    <div className="health-strip" role="status" aria-label="Service health">
      {replayMode || health?.demoMode ? (
        <span
          className="health-pill"
          style={{ borderColor: "var(--warn)", color: "var(--warn)" }}
        >
          REPLAY MODE
        </span>
      ) : null}

      {SPONSOR_LABELS.map(({ key, label }) => {
        const status: SponsorHealth = health?.sponsors?.[key] ?? "off";
        return (
          <span key={key} className="health-pill" title={`${label}: ${status}`}>
            <span className={`health-dot ${status}`} aria-hidden="true" />
            <span>{label}</span>
            <span style={{ color: "var(--muted)", textTransform: "uppercase" }}>
              {status}
            </span>
          </span>
        );
      })}
    </div>
  );
}
