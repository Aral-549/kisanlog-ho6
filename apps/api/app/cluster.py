"""Block-level outbreak clusters: 2+ synthetic farmers, same block, same symptom, within 48 h.

Reads saved reports only. It never changes a report's own escalation decision
and never produces advice text (contracts/field-radar.md R1-R7).
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import UTC, datetime

from app.schemas import FieldReport, OutbreakCluster

logger = logging.getLogger(__name__)

SYNTHETIC_BLOCKS = ("SYN-BLOCK-A", "SYN-BLOCK-B", "SYN-BLOCK-C")
CLUSTER_WINDOW_HOURS = 48.0
CLUSTER_MIN_FARMERS = 2

# Own keyword table (not from a source). Latin cues match at a word start,
# Devanagari cues anywhere, because Hindi stems take many endings.
_SYMPTOM_CUES: dict[str, tuple[str, ...]] = {
    "yellowing": ("peel", "pila", "pile", "yellow", "पील", "पीला", "पीले", "पीली"),
    "wilting": ("murjh", "wilt", "sukh", "sookh", "dry", "drie", "मुरझ", "सूख", "सुख"),
    "pests": (
        "keed", "keet", "kida", "kide", "insect", "pest", "tiddi", "locust", "swarm",
        "caterpillar", "illi", "sundi", "worm", "hopper",
        "कीड़", "कीड", "कीट", "टिड्डी", "इल्ली", "सुंडी",
    ),
    "holes": ("ched", "chhed", "hole", "छेद"),
    "spots": ("dhabb", "spot", "धब्ब"),
    # Colour words (brown / bhura) are left out: "bhure dhabbe" is spots, not burn.
    "burn": ("jhulas", "jhuls", "burn", "scorch", "झुलस"),
    "rot": ("sad gay", "sad rah", "sadan", "rot", "सड़", "सड"),
}

_LATIN_RE = re.compile(r"[a-z]")


def symptom_keys(symptom: str | None) -> set[str]:
    """Map a free-text symptom to symptom groups; unmatched text keys by its own words."""
    if not symptom or not symptom.strip():
        return set()
    text = " ".join(symptom.casefold().split())
    keys: set[str] = set()
    for key, cues in _SYMPTOM_CUES.items():
        for cue in cues:
            if _LATIN_RE.match(cue):
                if re.search(rf"(?<![a-z]){re.escape(cue)}", text):
                    keys.add(key)
                    break
            elif cue in text:
                keys.add(key)
                break
    if not keys:
        keys.add(f"text:{text}")
    return keys


def _parse_time(value: str) -> datetime | None:
    try:
        ts = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def find_clusters(reports: list[FieldReport]) -> list[OutbreakCluster]:
    """Group reports by (block, symptom group); a chain whose consecutive gaps are
    <= 48 h and that holds 2+ distinct farmers is one cluster."""
    groups: dict[tuple[str, str], list[tuple[datetime, FieldReport]]] = defaultdict(list)
    for rep in reports:
        if not rep.block or rep.symptom.missing:
            continue
        ts = _parse_time(rep.createdAt)
        if ts is None:
            logger.info("pipeline_stage=cluster skipped=bad_time report=%s", rep.reportId)
            continue
        for key in symptom_keys(rep.symptom.display or rep.symptom.value):
            groups[(rep.block, key)].append((ts, rep))

    clusters: list[OutbreakCluster] = []
    for (block, key), items in sorted(groups.items()):
        items.sort(key=lambda it: (it[0], it[1].reportId))
        chain: list[tuple[datetime, FieldReport]] = []
        for item in items:
            if chain and (item[0] - chain[-1][0]).total_seconds() > CLUSTER_WINDOW_HOURS * 3600:
                _emit(clusters, block, key, chain)
                chain = []
            chain.append(item)
        _emit(clusters, block, key, chain)

    clusters.sort(key=lambda c: c.lastAt, reverse=True)
    logger.info(
        "pipeline_stage=cluster reports=%d clusters=%d",
        len(reports),
        len(clusters),
    )
    return clusters


def _emit(
    out: list[OutbreakCluster],
    block: str,
    key: str,
    chain: list[tuple[datetime, FieldReport]],
) -> None:
    farmers = sorted({rep.farmerRef for _, rep in chain})
    if len(farmers) < CLUSTER_MIN_FARMERS:
        return
    out.append(
        OutbreakCluster(
            clusterId=f"clu-{block[-1]}-{len(out) + 1}",
            block=block,
            symptomKey=key,
            farmerRefs=farmers,
            reportIds=[rep.reportId for _, rep in chain],
            firstAt=chain[0][1].createdAt,
            lastAt=chain[-1][1].createdAt,
        )
    )
