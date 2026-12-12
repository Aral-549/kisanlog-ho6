"use client";

import type { IntentReceipt } from "@/lib/types";

interface IntentReceiptCardProps {
  receipt: IntentReceipt;
}

export function IntentReceiptCard({ receipt }: IntentReceiptCardProps) {
  const handleDownload = () => {
    const blob = new Blob([JSON.stringify(receipt, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `intent-receipt-${receipt.id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="panel-box" aria-label="Intent Receipt">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "8px",
        }}
      >
        <span className="rail-title">Intent Receipt</span>
        <span className="mono" style={{ fontSize: "0.7rem", color: "var(--muted)" }}>
          v{receipt.version} · {receipt.id}
        </span>
      </div>

      <div className="mono" style={{ fontSize: "0.74rem", display: "grid", gap: "4px" }}>
        <div>Intent: {receipt.spokenIntent}</div>
        <div>
          Blast: {receipt.blastRadius.nodes} nodes · {receipt.blastRadius.files.length} files
        </div>
        <div style={{ wordBreak: "break-all" }}>
          Patch SHA256: {receipt.patch.sha256.slice(0, 20)}...
        </div>
        {receipt.model.routed || receipt.model.requested ? (
          <div>
            Model: {receipt.model.routed ?? receipt.model.requested}
          </div>
        ) : null}
        {receipt.prune.receiptSignature ? (
          <div style={{ wordBreak: "break-all" }}>
            Prune Sig: {receipt.prune.receiptSignature.slice(0, 24)}...
          </div>
        ) : null}
      </div>

      <div className="mono" style={{ fontSize: "0.68rem", color: "var(--muted)" }}>
        {receipt.verifyHint}
      </div>

      <button type="button" className="btn" onClick={handleDownload}>
        Download Receipt JSON
      </button>
    </section>
  );
}
