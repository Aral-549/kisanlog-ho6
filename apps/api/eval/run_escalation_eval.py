"""Escalation recall/false-alarm check for the deterministic layer (rules + recall guards).

Runs every phrase in fixtures/escalation_eval.json through the same steps the unit tests use
(normalize -> extract area -> build_escalation_decision) with the LLM path switched off, so it
measures the safety net that must work even when Evon misses a sign.

Usage (from apps/api):
    python -m eval.run_escalation_eval [--verbose] [--fail-on-miss]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from app.escalation import build_escalation_decision
from app.normalize import extract_area, normalize_transcript
from app.schemas import FieldReport, FieldValue

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"
DATASET = FIXTURES / "escalation_eval.json"
HELDOUT = FIXTURES / "escalation_heldout.json"


def _blank_report() -> FieldReport:
    return FieldReport(
        reportId="eval",
        sessionId="eval",
        farmerRef="SYN-EVAL",
        createdAt="2026-12-13T00:00:00Z",
        updatedAt="2026-12-13T00:00:00Z",
    )


def decide(text: str) -> tuple[bool, list[str]]:
    report = _blank_report()
    norm = normalize_transcript(text)
    area, area_raw = extract_area(norm)
    if area:
        report.area_affected = FieldValue(value=area, raw=area_raw, missing=False)
    dec = build_escalation_decision(full_text=norm, report=report, lang="hi-IN")
    return dec.escalate, [m.ruleId for m in dec.matchedRules]


def pct(num: int, den: int) -> str:
    return f"{100 * num / den:5.1f}%" if den else "   n/a"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true", help="print every case")
    ap.add_argument("--heldout", action="store_true", help="also run fixtures/escalation_heldout.json")
    ap.add_argument("--fail-on-miss", action="store_true", help="exit 1 if any escalation is missed")
    args = ap.parse_args()

    cases = json.loads(DATASET.read_text(encoding="utf-8"))
    if args.heldout:
        cases += json.loads(HELDOUT.read_text(encoding="utf-8"))
    stats: dict[str, dict[str, int]] = defaultdict(lambda: {"pos": 0, "hit": 0, "neg": 0, "fa": 0})
    misses: list[dict] = []
    false_alarms: list[dict] = []

    for c in cases:
        got, rules = decide(c["text"])
        for key in ("ALL", f"group:{c['group']}", f"lang:{c['lang']}", f"sign:{c['sign']}"):
            s = stats[key]
            if c["expect"]:
                s["pos"] += 1
                s["hit"] += int(got)
            else:
                s["neg"] += 1
                s["fa"] += int(got)
        if c["expect"] and not got:
            misses.append(c)
        if not c["expect"] and got:
            false_alarms.append({**c, "rules": rules})
        if args.verbose:
            ok = "ok  " if got == c["expect"] else "FAIL"
            print(f"{ok} {c['id']} [{c['lang']}] expect={c['expect']} got={got} {rules} :: {c['text']}")

    print("\nEscalation recall (should-escalate cases)  |  false alarms (should-stay-quiet cases)")
    print(f"{'slice':<24}{'recall':>9}{'hit/pos':>10}{'false-alarm':>14}{'fa/neg':>9}")
    for key in sorted(stats, key=lambda k: (k != "ALL", k)):
        s = stats[key]
        print(
            f"{key:<24}{pct(s['hit'], s['pos']):>9}{s['hit']}/{s['pos']:<6}"
            f"{pct(s['fa'], s['neg']):>14}{s['fa']}/{s['neg']:<5}"
        )

    print(f"\nMISSED ESCALATIONS ({len(misses)}):")
    for c in misses:
        print(f"  {c['id']} [{c['lang']}/{c['sign']}] {c['text']}")
    print(f"\nFALSE ALARMS ({len(false_alarms)}):")
    for c in false_alarms:
        print(f"  {c['id']} [{c['lang']}] {c['text']}  -> {c['rules']}  ({c['note']})")

    return 1 if (args.fail_on_miss and misses) else 0


if __name__ == "__main__":
    sys.exit(main())
