"""Secret redaction utilities for logs, API responses, and LLM prompts."""

from __future__ import annotations

import re

MASK = "••••"

_SECRET_TOKEN_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"sk_(?:live|test)_[0-9a-zA-Z]{12,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"prune_[A-Za-z0-9_-]{12,}"),
    re.compile(r"axk_(?:live|test)_[A-Za-z0-9_-]{12,}"),
]

_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"
    r"[\s\S]*?"
    r"(?:-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----|$)"
)

_PEM_HEADER_RE = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")

_BEARER_RE = re.compile(r"(Bearer\s+)([A-Za-z0-9._\-]{10,})", re.IGNORECASE)

_ASSIGNMENT_RE = re.compile(
    r"""(?i)\b([A-Z0-9_]*(?:secret|token|passw(?:or)?d|api[_-]?key|service_role)[A-Z0-9_]*)\b(\s*[:=]\s*)(["'])([^"'\n]{6,})\3"""
)

_ENV_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(=)(.+)$")


def mask_value(secret: str) -> str:
    """Keep at most the first 4 characters and mask the rest."""
    cleaned = secret.strip()
    if len(cleaned) <= 4:
        return MASK
    return f"{cleaned[:4]}{MASK}"


def redact_text(text: str) -> str:
    """Redact tokens, PEM blocks, Bearer headers, and secret assignments in arbitrary text."""
    if not text:
        return text

    out = _PEM_BLOCK_RE.sub(f"----{MASK}[REDACTED PRIVATE KEY]", text)
    out = _PEM_HEADER_RE.sub(f"----{MASK}[REDACTED PRIVATE KEY]", out)

    for pattern in _SECRET_TOKEN_PATTERNS:
        out = pattern.sub(lambda m: mask_value(m.group(0)), out)

    out = _BEARER_RE.sub(lambda m: f"{m.group(1)}{mask_value(m.group(2))}", out)
    out = _ASSIGNMENT_RE.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{mask_value(m.group(4))}{m.group(3)}",
        out,
    )
    return out


def redact_env_line(line: str) -> str:
    """Redact KEY=VALUE assignments in .env files while keeping key name visible."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return stripped
    match = _ENV_LINE_RE.match(stripped)
    if not match:
        return redact_text(stripped)
    key, eq, val = match.groups()
    val_unquoted = val.strip().strip("\"'")
    return f"{key}{eq}{mask_value(val_unquoted)}"


def redact_evidence(line: str, max_len: int = 240, *, is_env_file: bool = False) -> str:
    """Produce a safe, bounded evidence snippet (<= 240 chars)."""
    base = redact_env_line(line) if is_env_file else redact_text(line)
    compact = " ".join(base.strip().split())
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3] + "..."


def drop_secret_lines(text: str) -> str:
    """Strip or redact lines matching secret patterns before sending code to an LLM."""
    safe_lines: list[str] = []
    for raw_line in text.splitlines():
        redacted = redact_text(raw_line)
        if MASK in redacted or _ENV_LINE_RE.match(raw_line.strip()):
            safe_lines.append("[REDACTED LINE]")
        else:
            safe_lines.append(redacted)
    return "\n".join(safe_lines)
