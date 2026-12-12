"use client";

import type { PruneMetrics } from "@/lib/types";

interface PruneMeterProps {
  metrics: PruneMetrics | null;
  replayMode?: boolean;
}

export function PruneMeter({ metrics, replayMode = false }: PruneMeterProps) {
  const lastReceipt = metrics?.last?.[0];
  const isReplay = replayMode || lastReceipt?.cacheType === "replay";

  return (
    <section className="panel-box" aria-label="Prune Telemetry">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "8px",
        }}
      >
        <span className="rail-title">Prune Meter</span>
        {isReplay ? (
          <span className="sev-badge sev-medium">REPLAY</span>
        ) : (
          <span
            className="mono"
            style={{ fontSize: "0.68rem", color: "var(--ok)" }}
          >
            LIVE TELEMETRY
          </span>
        )}
      </div>

      <div className="metric-grid">
        <div className="metric-cell">
          <div className="metric-label">Calls</div>
          <div className="metric-val">{metrics?.calls ?? 0}</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Cache Hits</div>
          <div className="metric-val">{metrics?.cacheHits ?? 0}</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Routed</div>
          <div className="metric-val">{metrics?.routedCalls ?? 0}</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Saved USD</div>
          <div className="metric-val">${(metrics?.savedUsd ?? 0).toFixed(4)}</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Tokens Saved</div>
          <div className="metric-val">{metrics?.tokensSaved ?? 0}</div>
        </div>
        <div className="metric-cell">
          <div className="metric-label">Shield Blocks</div>
          <div
            className="metric-val"
            style={{
              color:
                (metrics?.shieldBlocks ?? 0) > 0 ? "var(--crit)" : "var(--fg)",
            }}
          >
            {metrics?.shieldBlocks ?? 0}
          </div>
        </div>
      </div>

      {lastReceipt ? (
        <div
          className="mono"
          style={{
            fontSize: "0.72rem",
            color: "var(--muted)",
            borderTop: "1px solid var(--border)",
            paddingTop: "8px",
            display: "flex",
            flexDirection: "column",
            gap: "3px",
          }}
        >
          <div>
            Last: {lastReceipt.feature} ·{" "}
            {lastReceipt.cacheHit ? "HIT" : "MISS"}
            {lastReceipt.routedModel ? ` · ${lastReceipt.routedModel}` : ""}
          </div>
          {lastReceipt.shieldCode ? (
            <div style={{ color: "var(--crit)" }}>
              Shield: {lastReceipt.shieldCode}
            </div>
          ) : null}
          {lastReceipt.receiptSignature ? (
            <div style={{ wordBreak: "break-all" }}>
              Sig: {lastReceipt.receiptSignature.slice(0, 24)}...
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
