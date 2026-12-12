import demoFindings from "../../../fixtures/demo-target.findings.json";
import demoGraph from "../../../fixtures/demo-target.graph.json";
import demoNarration from "../../../fixtures/demo-target.narration.json";
import type { RepoGraph, SecurityFinding, VoiceTurn } from "./types";

const _graphCheck: RepoGraph = demoGraph as RepoGraph;
const _findingsCheck: SecurityFinding[] = demoFindings as SecurityFinding[];
const _narrationCheck: VoiceTurn = demoNarration as VoiceTurn;

export const fixtureContractsVerified = Boolean(
  _graphCheck.analysisId && _findingsCheck.length && _narrationCheck.id,
);
