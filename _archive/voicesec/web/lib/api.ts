import type {
  AnalysisState,
  BlastRadius,
  IntentReceipt,
  Lang,
  PatchProposal,
  PruneMetrics,
  RepoGraph,
  SecurityFinding,
  VoiceTurn,
} from "./types";

export type SponsorHealth = "ok" | "degraded" | "off";

export interface HealthResponse {
  ok: boolean;
  demoMode: boolean;
  sponsors: {
    graphify: SponsorHealth;
    argosx: SponsorHealth;
    gnani: SponsorHealth;
    prune: SponsorHealth;
  };
}

export interface AnalysisStatusResponse {
  status: AnalysisState;
  progress: number;
  error?: string | null;
}

export class ApiClientError extends Error {
  code: string;
  status: number;

  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";
  return raw.replace(/\/+$/, "");
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const resp = await fetch(url, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!resp.ok) {
    let code = "HTTP_ERROR";
    let message = `Request failed (${resp.status})`;
    try {
      const payload = (await resp.json()) as {
        error?: { code?: string; message?: string };
      };
      if (payload?.error?.code) code = payload.error.code;
      if (payload?.error?.message) message = payload.error.message;
    } catch {
      // Ignore invalid JSON body on error
    }
    throw new ApiClientError(code, message, resp.status);
  }

  return (await resp.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health");
}

export function startAnalysis(
  repoUrl: string,
  liveUrl?: string,
): Promise<{ analysisId: string }> {
  return requestJson<{ analysisId: string }>("/api/analyze", {
    method: "POST",
    body: JSON.stringify(
      liveUrl ? { repoUrl, liveUrl } : { repoUrl },
    ),
  });
}

export function loadDemoFixture(): Promise<{ analysisId: string }> {
  return requestJson<{ analysisId: string }>("/api/demo/fixture");
}

export function fetchAnalysisStatus(
  analysisId: string,
): Promise<AnalysisStatusResponse> {
  return requestJson<AnalysisStatusResponse>(`/api/analyze/${analysisId}`);
}

export function fetchGraph(analysisId: string): Promise<RepoGraph> {
  return requestJson<RepoGraph>(`/api/analyze/${analysisId}/graph`);
}

export function fetchFindings(analysisId: string): Promise<SecurityFinding[]> {
  return requestJson<SecurityFinding[]>(`/api/analyze/${analysisId}/findings`);
}

export function fetchBlastRadius(
  analysisId: string,
  findingId: string,
): Promise<BlastRadius> {
  return requestJson<BlastRadius>(
    `/api/analyze/${analysisId}/blast/${findingId}`,
  );
}

export function fetchMetrics(analysisId?: string): Promise<PruneMetrics> {
  const qs = analysisId ? `?analysisId=${encodeURIComponent(analysisId)}` : "";
  return requestJson<PruneMetrics>(`/api/metrics${qs}`);
}

export function narrateFinding(
  analysisId: string,
  findingId: string,
  lang: Lang = "en-IN",
  cache: "default" | "off" = "default",
): Promise<VoiceTurn> {
  return requestJson<VoiceTurn>(`/api/analyze/${analysisId}/narrate`, {
    method: "POST",
    body: JSON.stringify({ findingId, lang, cache }),
  });
}

export function sendVoiceTurn(
  analysisId: string,
  transcript: string,
  focusFindingId?: string,
  lang: Lang = "en-IN",
  cache: "default" | "off" = "default",
): Promise<VoiceTurn> {
  return requestJson<VoiceTurn>(`/api/analyze/${analysisId}/turn`, {
    method: "POST",
    body: JSON.stringify({
      transcript,
      focusFindingId,
      lang,
      cache,
    }),
  });
}

export function requestPatch(
  analysisId: string,
  findingId: string,
  instruction?: string,
): Promise<{ patch: PatchProposal; receipt: IntentReceipt }> {
  return requestJson<{ patch: PatchProposal; receipt: IntentReceipt }>(
    `/api/analyze/${analysisId}/patch`,
    {
      method: "POST",
      body: JSON.stringify(
        instruction ? { findingId, instruction } : { findingId },
      ),
    },
  );
}

export interface AnalysisStreamHandlers {
  onStatus?: (status: AnalysisStatusResponse) => void;
  onGraphReady?: (info: { replay?: boolean }) => void;
  onFindingsReady?: (info: { replay?: boolean; count?: number }) => void;
  onError?: () => void;
}

export function subscribeAnalysisEvents(
  analysisId: string,
  handlers: AnalysisStreamHandlers,
): () => void {
  const source = new EventSource(
    `${getApiBaseUrl()}/api/analyze/${analysisId}/events`,
  );

  source.addEventListener("status", (evt) => {
    try {
      const parsed = JSON.parse((evt as MessageEvent).data) as AnalysisStatusResponse;
      handlers.onStatus?.(parsed);
      if (parsed.status === "ready" || parsed.status === "failed") {
        source.close();
      }
    } catch {
      // ignore malformed SSE chunk
    }
  });

  source.addEventListener("graph_ready", (evt) => {
    try {
      handlers.onGraphReady?.(
        JSON.parse((evt as MessageEvent).data) as { replay?: boolean },
      );
    } catch {
      handlers.onGraphReady?.({});
    }
  });

  source.addEventListener("findings_ready", (evt) => {
    try {
      handlers.onFindingsReady?.(
        JSON.parse((evt as MessageEvent).data) as { replay?: boolean; count?: number },
      );
    } catch {
      handlers.onFindingsReady?.({});
    }
  });

  source.onerror = () => {
    handlers.onError?.();
  };

  return () => {
    source.close();
  };
}
