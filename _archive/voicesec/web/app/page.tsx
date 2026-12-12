"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { DiffView } from "@/components/DiffView";
import { FindingsPanel } from "@/components/FindingsPanel";
import { GraphCanvas, type GraphCanvasHandle } from "@/components/GraphCanvas";
import { IntentReceiptCard } from "@/components/IntentReceiptCard";
import { PruneMeter } from "@/components/PruneMeter";
import { SponsorHealthBar } from "@/components/SponsorHealthBar";
import {
  ApiClientError,
  fetchAnalysisStatus,
  fetchBlastRadius,
  fetchFindings,
  fetchGraph,
  fetchHealth,
  fetchMetrics,
  loadDemoFixture,
  narrateFinding,
  requestPatch,
  sendVoiceTurn,
  startAnalysis,
  subscribeAnalysisEvents,
  type AnalysisStatusResponse,
  type HealthResponse,
} from "@/lib/api";
import type {
  BlastRadius,
  GraphNode,
  IntentReceipt,
  Lang,
  PatchProposal,
  PruneMetrics,
  RepoGraph,
  SecurityFinding,
  VoiceTurn,
} from "@/lib/types";

export default function WarRoomPage() {
  const graphRef = useRef<GraphCanvasHandle>(null);

  const [repoUrl, setRepoUrl] = useState(
    "https://github.com/voicesec-demo/voicesec-demo-target",
  );
  const [liveUrl, setLiveUrl] = useState("");
  const [authorizedLiveScan, setAuthorizedLiveScan] = useState(false);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [analysisId, setAnalysisId] = useState<string | null>(null);
  const [status, setStatus] = useState<AnalysisStatusResponse | null>(null);
  const [isReplay, setIsReplay] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [graph, setGraph] = useState<RepoGraph | null>(null);
  const [findings, setFindings] = useState<SecurityFinding[]>([]);
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const [blastRadius, setBlastRadius] = useState<BlastRadius | null>(null);
  const [metrics, setMetrics] = useState<PruneMetrics | null>(null);

  const [lang, setLang] = useState<Lang>("en-IN");
  const [cacheOff, setCacheOff] = useState(false);
  const [copilotBusy, setCopilotBusy] = useState(false);
  const [turns, setTurns] = useState<VoiceTurn[]>([]);
  const [activeSegmentIdx, setActiveSegmentIdx] = useState<number | null>(null);
  const [pulsingNodeIds, setPulsingNodeIds] = useState<string[]>([]);
  const [questionInput, setQuestionInput] = useState("");
  const [patchBundle, setPatchBundle] = useState<{
    patch: PatchProposal;
    receipt: IntentReceipt;
  } | null>(null);

  const refreshHealth = useCallback(async () => {
    try {
      const h = await fetchHealth();
      setHealth(h);
    } catch {
      // Backend might still be booting
    }
  }, []);

  const refreshMetricsNow = useCallback(async (id?: string | null) => {
    try {
      const m = await fetchMetrics(id ?? undefined);
      setMetrics(m);
    } catch {
      // Ignore transient poll errors
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
    const timer = window.setInterval(() => {
      void refreshHealth();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [refreshHealth]);

  useEffect(() => {
    void refreshMetricsNow(analysisId);
    const timer = window.setInterval(() => {
      void refreshMetricsNow(analysisId);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [analysisId, refreshMetricsNow]);

  const loadBlastForFinding = useCallback(
    async (id: string, findingId: string) => {
      try {
        const br = await fetchBlastRadius(id, findingId);
        setBlastRadius(br);
      } catch (err) {
        if (err instanceof ApiClientError) {
          setError(err.message);
        }
      }
    },
    [],
  );

  const hydrateCompletedAnalysis = useCallback(
    async (id: string) => {
      const [g, fList] = await Promise.all([fetchGraph(id), fetchFindings(id)]);
      setGraph(g);
      setFindings(fList);
      if (fList.length > 0) {
        const first = fList[0];
        setSelectedFindingId(first.id);
        await loadBlastForFinding(id, first.id);
      } else {
        setSelectedFindingId(null);
        setBlastRadius(null);
      }
    },
    [loadBlastForFinding],
  );

  useEffect(() => {
    if (!analysisId) return undefined;

    let cancelled = false;
    const unsubscribe = subscribeAnalysisEvents(analysisId, {
      onStatus: (nextStatus) => {
        if (cancelled) return;
        setStatus(nextStatus);
        if (nextStatus.status === "failed") {
          setError(nextStatus.error || "Repository analysis failed");
        } else if (nextStatus.status === "ready") {
          void hydrateCompletedAnalysis(analysisId);
        }
      },
      onGraphReady: (info) => {
        if (cancelled) return;
        if (info.replay) setIsReplay(true);
        void fetchGraph(analysisId)
          .then((g) => {
            if (!cancelled) setGraph(g);
          })
          .catch(() => {});
      },
      onFindingsReady: (info) => {
        if (cancelled) return;
        if (info.replay) setIsReplay(true);
        void hydrateCompletedAnalysis(analysisId);
      },
      onError: () => {
        if (cancelled) return;
        void fetchAnalysisStatus(analysisId)
          .then((st) => {
            if (cancelled) return;
            setStatus(st);
            if (st.status === "ready") {
              void hydrateCompletedAnalysis(analysisId);
            } else if (st.status === "failed") {
              setError(st.error || "Analysis failed");
            }
          })
          .catch(() => {});
      },
    });

    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [analysisId, hydrateCompletedAnalysis]);

  const resetAnalysisState = () => {
    setGraph(null);
    setFindings([]);
    setSelectedFindingId(null);
    setBlastRadius(null);
    setTurns([]);
    setActiveSegmentIdx(null);
    setPulsingNodeIds([]);
    setPatchBundle(null);
  };

  const handleAnalyzeSubmit = async (evt: React.FormEvent) => {
    evt.preventDefault();
    setError(null);

    const trimmedLive = liveUrl.trim();
    if (trimmedLive && !authorizedLiveScan) {
      setError("Confirm you own or are authorized to scan the live URL before submitting.");
      return;
    }

    setSubmitting(true);
    resetAnalysisState();
    setIsReplay(false);

    try {
      const { analysisId: nextId } = await startAnalysis(
        repoUrl.trim(),
        trimmedLive || undefined,
      );
      setStatus({ status: "queued", progress: 0.05 });
      setAnalysisId(nextId);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Could not start analysis against backend API.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleLoadDemo = async () => {
    setError(null);
    setSubmitting(true);
    resetAnalysisState();
    try {
      const { analysisId: demoId } = await loadDemoFixture();
      setIsReplay(true);
      setStatus({ status: "ready", progress: 1.0 });
      setAnalysisId(demoId);
      await hydrateCompletedAnalysis(demoId);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Failed to load cached demo fixture.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectFinding = (finding: SecurityFinding) => {
    setSelectedFindingId(finding.id);
    setPatchBundle(null);
    setPulsingNodeIds(finding.nodeId ? [finding.nodeId] : []);
    if (analysisId) {
      void loadBlastForFinding(analysisId, finding.id);
    }
  };

  const handleGraphNodeClick = (node: GraphNode) => {
    if (node.findingIds.length > 0) {
      const matched = findings.find((f) => f.id === node.findingIds[0]);
      if (matched) {
        handleSelectFinding(matched);
      }
    }
  };

  const handleNarrate = async (cacheMode: "default" | "off") => {
    if (!analysisId || !selectedFindingId) return;
    setError(null);
    setCopilotBusy(true);
    try {
      const turn = await narrateFinding(analysisId, selectedFindingId, lang, cacheMode);
      setTurns((prev) => [...prev, turn]);
      const firstSeg = turn.segments?.[0];
      if (firstSeg) {
        setActiveSegmentIdx(0);
        setPulsingNodeIds(firstSeg.nodeIds);
        graphRef.current?.pulse(firstSeg.nodeIds);
      }
      await refreshMetricsNow(analysisId);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? err.message : "Failed to narrate finding.",
      );
    } finally {
      setCopilotBusy(false);
    }
  };

  const handleProposePatch = async () => {
    if (!analysisId || !selectedFindingId) return;
    setError(null);
    setCopilotBusy(true);
    try {
      const res = await requestPatch(analysisId, selectedFindingId);
      setPatchBundle(res);
      await refreshMetricsNow(analysisId);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? err.message : "Failed to generate patch.",
      );
    } finally {
      setCopilotBusy(false);
    }
  };

  const handleQuestionSubmit = async (evt: React.FormEvent) => {
    evt.preventDefault();
    const trimmed = questionInput.trim();
    if (!analysisId || !trimmed) return;
    setError(null);
    setCopilotBusy(true);
    setQuestionInput("");
    try {
      const turn = await sendVoiceTurn(
        analysisId,
        trimmed,
        selectedFindingId ?? undefined,
        lang,
        cacheOff ? "off" : "default",
      );
      setTurns((prev) => [...prev, turn]);
      const firstSeg = turn.segments?.[0];
      if (firstSeg) {
        setActiveSegmentIdx(0);
        setPulsingNodeIds(firstSeg.nodeIds);
        graphRef.current?.pulse(firstSeg.nodeIds);
      }
      if (turn.intent === "patch" && selectedFindingId) {
        const res = await requestPatch(analysisId, selectedFindingId, trimmed);
        setPatchBundle(res);
      }
      await refreshMetricsNow(analysisId);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? err.message : "Co-pilot turn failed.",
      );
    } finally {
      setCopilotBusy(false);
    }
  };

  const selectedFinding = useMemo(
    () => findings.find((f) => f.id === selectedFindingId) ?? null,
    [findings, selectedFindingId],
  );

  const latestAssistantTurn = useMemo(
    () => [...turns].reverse().find((t) => t.role === "assistant") ?? null,
    [turns],
  );

  const nodeLabelMap = useMemo(() => {
    const map = new Map<string, GraphNode>();
    for (const n of graph?.nodes ?? []) {
      map.set(n.id, n);
    }
    return map;
  }, [graph]);

  const busy =
    submitting ||
    Boolean(
      status && status.status !== "ready" && status.status !== "failed",
    );

  return (
    <div className="warroom-shell">
      <header className="topbar">
        <div className="topbar-row">
          <div className="brand-lockup">
            <h1 className="brand-title">VoiceSec War Room</h1>
            <span className="brand-tag">Graphify + Prune + Gnani + ArgosX</span>
          </div>
          <SponsorHealthBar health={health} replayMode={isReplay} />
        </div>

        <form className="intake-form" onSubmit={handleAnalyzeSubmit}>
          <div className="intake-input-group">
            <label htmlFor="repo-url-input" className="skip-link">
              GitHub Repository URL
            </label>
            <input
              id="repo-url-input"
              type="url"
              className="text-input"
              placeholder="https://github.com/owner/repo"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              required
            />
            <label htmlFor="live-url-input" className="skip-link">
              Optional deployed live URL
            </label>
            <input
              id="live-url-input"
              type="url"
              className="text-input text-input-secondary"
              placeholder="Optional live URL (ArgosX)"
              value={liveUrl}
              onChange={(e) => setLiveUrl(e.target.value)}
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Analyzing..." : "Analyze Repo"}
          </button>

          <button
            type="button"
            className="btn"
            onClick={handleLoadDemo}
            disabled={busy}
          >
            Load Demo Fixture
          </button>
        </form>

        {liveUrl.trim() ? (
          <label
            className="mono"
            style={{
              display: "flex",
              alignItems: "center",
              gap: "8px",
              fontSize: "0.75rem",
              color: "var(--muted)",
            }}
          >
            <input
              type="checkbox"
              checked={authorizedLiveScan}
              onChange={(e) => setAuthorizedLiveScan(e.target.checked)}
            />
            I confirm I own or am authorized to run an ArgosX scan against this live URL.
          </label>
        ) : null}

        {status ? (
          <div className="status-ribbon">
            <span>
              Pipeline: <strong style={{ color: "var(--fg)" }}>{status.status}</strong>
              {analysisId ? ` · id ${analysisId}` : ""}
              {isReplay ? " · replay" : ""}
            </span>
            <div className="progress-track" aria-label="Analysis progress">
              <div
                className="progress-fill"
                style={{ width: `${Math.round(status.progress * 100)}%` }}
              />
            </div>
            <span>{Math.round(status.progress * 100)}%</span>
          </div>
        ) : null}

        {error ? (
          <div className="error-banner" role="alert">
            {error}
          </div>
        ) : null}
      </header>

      <main id="main-stage" className="stage-grid">
        <FindingsPanel
          findings={findings}
          selectedFindingId={selectedFindingId}
          onSelectFinding={handleSelectFinding}
          loading={busy}
        />

        <GraphCanvas
          ref={graphRef}
          graph={graph}
          blastRadius={blastRadius}
          pulsingNodeIds={pulsingNodeIds}
          onNodeClick={handleGraphNodeClick}
          onLoadDemo={handleLoadDemo}
          busy={busy}
        />

        <aside className="rail rail-right" aria-label="Blast Radius and Co-Pilot">
          <div className="rail-header">
            <h2 className="rail-title">Co-Pilot & Telemetry</h2>
            <select
              aria-label="Co-pilot language"
              value={lang}
              onChange={(e) => setLang(e.target.value as Lang)}
              className="mono"
              style={{
                background: "var(--bg)",
                color: "var(--fg)",
                border: "1px solid var(--border-strong)",
                padding: "3px 6px",
                fontSize: "0.72rem",
              }}
            >
              <option value="en-IN">en-IN</option>
              <option value="hi-IN">hi-IN</option>
            </select>
          </div>

          <div className="rail-scroll">
            <section className="panel-box" aria-label="Blast Radius Details">
              <div className="rail-title">Selected Finding</div>
              {selectedFinding ? (
                <>
                  <div className="finding-title">{selectedFinding.title}</div>
                  <div className="finding-loc">
                    {selectedFinding.ruleId} · {selectedFinding.file}
                    {selectedFinding.line ? `:${selectedFinding.line}` : ""}
                  </div>
                  {selectedFinding.recommendation ? (
                    <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--muted)" }}>
                      {selectedFinding.recommendation}
                    </p>
                  ) : null}

                  <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => handleNarrate(cacheOff ? "off" : "default")}
                      disabled={copilotBusy}
                    >
                      {copilotBusy ? "Working..." : "Narrate Tour"}
                    </button>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => handleNarrate("default")}
                      disabled={copilotBusy}
                    >
                      Re-run (cached)
                    </button>
                    <button
                      type="button"
                      className="btn"
                      onClick={handleProposePatch}
                      disabled={copilotBusy}
                    >
                      Patch It
                    </button>
                  </div>

                  <label
                    className="mono"
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: "6px",
                      fontSize: "0.72rem",
                      color: "var(--muted)",
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={cacheOff}
                      onChange={(e) => setCacheOff(e.target.checked)}
                    />
                    Fresh (cache off: X-Prune-Cache: off)
                  </label>

                  {blastRadius ? (
                    <>
                      <div className="metric-grid">
                        <div className="metric-cell">
                          <div className="metric-label">Impacted Nodes</div>
                          <div className="metric-val">{blastRadius.summary.nodes}</div>
                        </div>
                        <div className="metric-cell">
                          <div className="metric-label">Files Touched</div>
                          <div className="metric-val">{blastRadius.summary.files}</div>
                        </div>
                      </div>
                      {blastRadius.impacted.length === 0 ? (
                        <div className="mono" style={{ fontSize: "0.75rem", color: "var(--muted)" }}>
                          Isolated node (0 upstream callers).
                        </div>
                      ) : (
                        <ul
                          style={{
                            margin: 0,
                            paddingLeft: "16px",
                            display: "flex",
                            flexDirection: "column",
                            gap: "4px",
                          }}
                        >
                          {blastRadius.impacted.slice(0, 10).map((item) => {
                            const targetNode = nodeLabelMap.get(item.nodeId);
                            return (
                              <li
                                key={item.nodeId}
                                className="mono"
                                style={{ fontSize: "0.74rem", color: "var(--fg)" }}
                              >
                                +{item.distance} {targetNode?.label ?? item.nodeId}{" "}
                                <span style={{ color: "var(--muted)" }}>
                                  [{item.viaRelation}]
                                </span>
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </>
                  ) : null}
                </>
              ) : (
                <p className="mono" style={{ margin: 0, fontSize: "0.8rem", color: "var(--muted)" }}>
                  Select a finding on the left or click a pinned node in the graph to trace its
                  blast radius.
                </p>
              )}
            </section>

            <section className="panel-box" aria-label="Co-pilot Narration and Q&A">
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <span className="rail-title">Co-Pilot Segments</span>
                {latestAssistantTurn?.fallbackUsed ? (
                  <span className="sev-badge sev-medium">
                    {latestAssistantTurn.fallbackUsed === "cached"
                      ? "REPLAY"
                      : "OFFLINE NARRATION"}
                  </span>
                ) : null}
              </div>

              {latestAssistantTurn?.segments?.length ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                  {latestAssistantTurn.segments.map((seg, idx) => {
                    const active = idx === activeSegmentIdx;
                    return (
                      <button
                        key={`${latestAssistantTurn.id}-${idx}`}
                        type="button"
                        className={`finding-card${active ? " active" : ""}`}
                        onClick={() => {
                          setActiveSegmentIdx(idx);
                          setPulsingNodeIds(seg.nodeIds);
                          graphRef.current?.pulse(seg.nodeIds);
                        }}
                      >
                        <div style={{ fontSize: "0.84rem", lineHeight: 1.4 }}>{seg.text}</div>
                        <div className="mono" style={{ fontSize: "0.68rem", color: "var(--muted)" }}>
                          Nodes: {seg.nodeIds.join(", ") || "none"}
                        </div>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <p className="mono" style={{ margin: 0, fontSize: "0.76rem", color: "var(--muted)" }}>
                  Click &ldquo;Narrate Tour&rdquo; or ask a question below to step through affected
                  graph nodes.
                </p>
              )}

              <form
                onSubmit={handleQuestionSubmit}
                style={{ display: "flex", gap: "6px", marginTop: "4px" }}
              >
                <label htmlFor="qa-input" className="skip-link">
                  Ask co-pilot a question
                </label>
                <input
                  id="qa-input"
                  type="text"
                  className="text-input"
                  style={{ minHeight: "38px", fontSize: "0.78rem" }}
                  placeholder="Ask: What breaks if I fix this?"
                  value={questionInput}
                  onChange={(e) => setQuestionInput(e.target.value)}
                  disabled={!analysisId || copilotBusy}
                />
                <button
                  type="submit"
                  className="btn"
                  style={{ minHeight: "38px", padding: "0 12px" }}
                  disabled={!analysisId || copilotBusy || !questionInput.trim()}
                >
                  Ask
                </button>
              </form>
            </section>

            {patchBundle ? (
              <>
                <DiffView patch={patchBundle.patch} />
                <IntentReceiptCard receipt={patchBundle.receipt} />
              </>
            ) : null}

            <PruneMeter
              metrics={metrics}
              replayMode={isReplay || health?.demoMode}
            />
          </div>
        </aside>
      </main>
    </div>
  );
}
