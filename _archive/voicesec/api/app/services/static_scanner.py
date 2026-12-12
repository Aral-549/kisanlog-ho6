"""Pattern-based static scanner (VoiceSec rules SEC-001..006, VUL-001..008)."""

from __future__ import annotations

import hashlib
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path

from app.schemas import FindingCategory, SecurityFinding, Severity
from app.services.redact import redact_evidence

MAX_FILES = 5000
MAX_FILE_BYTES = 512 * 1024

SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    ".next",
    "out",
    "graphify-out",
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

SKIP_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
    "Cargo.lock",
}

TEXT_EXTENSIONS = {
    ".py",
    ".pyw",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".json",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".env",
    ".sh",
    ".bash",
    ".sql",
    ".go",
    ".rs",
    ".java",
    ".rb",
    ".php",
    ".html",
    ".htm",
    ".md",
    ".txt",
    ".fixture",
}

SEVERITY_RANK: dict[Severity, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "info": 4,
}


@dataclass(frozen=True)
class RuleSpec:
    rule_id: str
    title: str
    severity: Severity
    category: FindingCategory
    recommendation: str


RULES: dict[str, RuleSpec] = {
    "SEC-001": RuleSpec(
        "SEC-001",
        "AWS access key ID exposed in source",
        "critical",
        "secret",
        "Remove the AWS key from code, rotate it in IAM, and inject credentials via environment variables.",
    ),
    "SEC-002": RuleSpec(
        "SEC-002",
        "Stripe live secret key exposed in source",
        "critical",
        "secret",
        "Revoke the Stripe key immediately and load it from a server-side secret manager or environment variable.",
    ),
    "SEC-003": RuleSpec(
        "SEC-003",
        "GitHub token exposed in source",
        "critical",
        "secret",
        "Revoke the GitHub token and pass credentials via runtime secrets instead of source literals.",
    ),
    "SEC-004": RuleSpec(
        "SEC-004",
        "Private key block committed in source",
        "critical",
        "secret",
        "Remove the private key material from version control, rotate the keypair, and store it outside the repository.",
    ),
    "SEC-005": RuleSpec(
        "SEC-005",
        "Hard-coded high-entropy secret literal",
        "high",
        "secret",
        "Move the secret literal into an environment variable or vault and fail closed if unset.",
    ),
    "SEC-006": RuleSpec(
        "SEC-006",
        "Committed .env file with secret-like values",
        "high",
        "secret",
        "Remove .env files from version control, add .env* to .gitignore, and keep only .env.example with blank values.",
    ),
    "VUL-001": RuleSpec(
        "VUL-001",
        "Potential SQL injection via dynamic string formatting",
        "high",
        "injection",
        "Use parameterized queries / bind placeholders instead of string interpolation or concatenation.",
    ),
    "VUL-002": RuleSpec(
        "VUL-002",
        "Dynamic code evaluation sink (eval/exec/Function)",
        "high",
        "injection",
        "Replace dynamic code evaluation with safe data parsing or explicit dispatch tables.",
    ),
    "VUL-003": RuleSpec(
        "VUL-003",
        "Command injection risk via shell execution",
        "high",
        "injection",
        "Pass an argument list with shell=False (or execFile) and avoid interpolating user input into shell commands.",
    ),
    "VUL-004": RuleSpec(
        "VUL-004",
        "DOM XSS sink (dangerouslySetInnerHTML / innerHTML)",
        "medium",
        "exposure",
        "Render text content directly or sanitize HTML through a strict allow-list sanitizer before insertion.",
    ),
    "VUL-005": RuleSpec(
        "VUL-005",
        "Unsafe deserialization (pickle.loads / yaml.load)",
        "high",
        "injection",
        "Use yaml.safe_load (or SafeLoader) and replace pickle with JSON or schema-validated serialization.",
    ),
    "VUL-006": RuleSpec(
        "VUL-006",
        "Permissive wildcard CORS combined with credentials",
        "medium",
        "config",
        "Restrict allow_origins to explicit trusted origins rather than ['*'] when allow_credentials=True.",
    ),
    "VUL-007": RuleSpec(
        "VUL-007",
        "TLS certificate verification disabled",
        "medium",
        "crypto",
        "Enable TLS certificate verification in HTTP/TLS clients and configure proper CA bundles instead.",
    ),
    "VUL-008": RuleSpec(
        "VUL-008",
        "Privileged secret or service-role key exposed via client env prefix",
        "high",
        "exposure",
        "Never expose SERVICE_ROLE or SECRET variables through NEXT_PUBLIC_ or VITE_ client environment prefixes.",
    ),
}

_AWS_RE = re.compile(r"AKIA[0-9A-Z]{16}")
_STRIPE_RE = re.compile(r"sk_live_[0-9a-zA-Z]{16,}")
_GITHUB_RE = re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}")
_PEM_RE = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
_GENERIC_SECRET_RE = re.compile(
    r"""(?i)\b([A-Za-z0-9_]*(?:secret|token|passw(?:or)?d|api[_-]?key)[A-Za-z0-9_]*)\b\s*[:=]\s*(["'])([^"'\n]{16,})\2"""
)
_ENV_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.+)$")

_SQL_CALL_RE = re.compile(r"""\b(?:execute|executemany|query)\s*\((.+)\)""")
_SQL_FSTRING_RE = re.compile(r"""(?<![A-Za-z0-9_])f(["']).*\{.+\}.*\1""")
_SQL_PERCENT_RE = re.compile(r"""["'][^"']*["']\s*%\s*[A-Za-z0-9_\(\[]""")
_SQL_FORMAT_RE = re.compile(r"""["'][^"']*["']\.format\s*\(""")
_SQL_CONCAT_RE = re.compile(r"""["'][^"']*["']\s*\+\s*[A-Za-z_]|[A-Za-z_][A-Za-z0-9_.]*\s*\+\s*["']""")

_EVAL_CALL_RE = re.compile(r"""(?:^|[^.\w])(eval|exec)\s*\(([^)]*)\)|\bnew\s+Function\s*\(([^)]*)\)""")
_PURE_QUOTED_RE = re.compile(r"""^\s*(["'])[^"']*\1\s*$""")
_JS_EXTENSIONS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}

_SUBPROCESS_SHELL_RE = re.compile(r"""\bsubprocess\.(?:run|Popen|call|check_output|check_call)\s*\(""")
_OS_SYSTEM_RE = re.compile(r"""\bos\.system\s*\(([^)]+)\)""")
_CP_EXEC_RE = re.compile(r"""\b(?:child_process\.)?exec(?:Sync)?\s*\(([^)]+)\)""")
_CP_CONTEXT_RE = re.compile(r"""child_process""")

_DANGEROUS_HTML_RE = re.compile(r"""\bdangerouslySetInnerHTML\b""")
_INNER_HTML_RE = re.compile(r"""\.innerHTML\s*=\s*(.+)$""")

_PICKLE_RE = re.compile(r"""\bpickle\.loads?\s*\(""")
_YAML_LOAD_RE = re.compile(r"""\byaml\.load\s*\(([^)]*)\)""")

_TLS_VERIFY_FALSE_RE = re.compile(r"""\bverify\s*=\s*False\b""")
_TLS_REJECT_UNAUTH_RE = re.compile(r"""\brejectUnauthorized\s*:\s*false\b""")

_CLIENT_SECRET_RE = re.compile(r"""\b(?:NEXT_PUBLIC|VITE)_[A-Z0-9_]*(?:SERVICE_ROLE|SECRET)[A-Z0-9_]*\b""")

_PLACEHOLDER_HINTS = (
    "placeholder",
    "example",
    "changeme",
    "replace_me",
    "your_",
    "dummy",
    "sample",
    "xxxx",
    "0000",
    "todo",
    "<your",
    "${",
)


def _shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _is_placeholder(value: str) -> bool:
    lower = value.lower().strip()
    if any(hint in lower for hint in _PLACEHOLDER_HINTS):
        return True
    if len(set(lower)) <= 4:
        return True
    return False


def _make_finding_id(rule_id: str, rel_file: str, line: int, raw_line: str) -> str:
    ev_hash = hashlib.sha1(raw_line.encode("utf-8", errors="replace")).hexdigest()[:10]
    digest = hashlib.sha1(f"{rule_id}|{rel_file}|{line}|{ev_hash}".encode()).hexdigest()
    return digest[:12]


def _make_finding(
    rule_id: str,
    rel_file: str,
    line: int,
    raw_line: str,
    *,
    is_env_file: bool = False,
) -> SecurityFinding:
    spec = RULES[rule_id]
    return SecurityFinding(
        id=_make_finding_id(rule_id, rel_file, line, raw_line),
        source="static",
        ruleId=spec.rule_id,
        title=spec.title,
        severity=spec.severity,
        category=spec.category,
        file=rel_file,
        line=line,
        evidence=redact_evidence(raw_line, max_len=240, is_env_file=is_env_file),
        recommendation=spec.recommendation,
    )


def _is_text_candidate(path: Path) -> bool:
    name = path.name
    if name in SKIP_FILENAMES:
        return False
    if name in {".env", ".env.local"}:
        return True
    if name.startswith(".env."):
        return False
    if path.suffix.lower() in TEXT_EXTENSIONS:
        return True
    return name in {"Dockerfile", "Makefile"}


def _iter_safe_files(repo_dir: Path) -> list[Path]:
    root = repo_dir.resolve()
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            candidate = Path(dirpath) / fname
            if candidate.is_symlink():
                continue
            try:
                resolved = candidate.resolve()
                if not resolved.is_relative_to(root):
                    continue
                if not _is_text_candidate(resolved):
                    continue
                if resolved.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            files.append(resolved)
            if len(files) >= MAX_FILES:
                return files
    return files


def scan_text(rel_file: str, content: str) -> list[SecurityFinding]:
    """Scan a single text file for VoiceSec static security rules."""
    findings: list[SecurityFinding] = []
    filename = Path(rel_file).name
    is_env_file = filename in {".env", ".env.local"}
    lines = content.splitlines()

    if is_env_file:
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            match = _ENV_ASSIGN_RE.match(stripped)
            if not match:
                continue
            _, value = match.groups()
            cleaned = value.strip().strip("\"'")
            if cleaned and not _is_placeholder(cleaned):
                findings.append(_make_finding("SEC-006", rel_file, idx, line, is_env_file=True))
                break

    has_child_process = bool(_CP_CONTEXT_RE.search(content))

    # File-level check for VUL-006 (permissive CORS with credentials)
    if re.search(r"""allow_origins\s*=\s*\[\s*["']\*["']\s*\]""", content) and re.search(
        r"""allow_credentials\s*=\s*True""", content
    ):
        cors_line_no = 1
        cors_line = ""
        for idx, line in enumerate(lines, start=1):
            if "allow_origins" in line:
                cors_line_no = idx
                cors_line = line
                break
        findings.append(_make_finding("VUL-006", rel_file, cors_line_no, cors_line))

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue

        matched_secret = False
        if _AWS_RE.search(line):
            findings.append(_make_finding("SEC-001", rel_file, idx, line, is_env_file=is_env_file))
            matched_secret = True
        if _STRIPE_RE.search(line):
            findings.append(_make_finding("SEC-002", rel_file, idx, line, is_env_file=is_env_file))
            matched_secret = True
        if _GITHUB_RE.search(line):
            findings.append(_make_finding("SEC-003", rel_file, idx, line, is_env_file=is_env_file))
            matched_secret = True
        if _PEM_RE.search(line):
            findings.append(_make_finding("SEC-004", rel_file, idx, line, is_env_file=is_env_file))
            matched_secret = True

        if not matched_secret and not is_env_file:
            sec5 = _GENERIC_SECRET_RE.search(line)
            if sec5:
                literal = sec5.group(3)
                if not _is_placeholder(literal) and _shannon_entropy(literal) > 3.5:
                    findings.append(_make_finding("SEC-005", rel_file, idx, line))

        sql_match = _SQL_CALL_RE.search(line)
        if sql_match:
            arg_part = sql_match.group(1)
            if (
                _SQL_FSTRING_RE.search(arg_part)
                or _SQL_PERCENT_RE.search(arg_part)
                or _SQL_FORMAT_RE.search(arg_part)
                or _SQL_CONCAT_RE.search(arg_part)
            ):
                findings.append(_make_finding("VUL-001", rel_file, idx, line))

        eval_match = _EVAL_CALL_RE.search(line)
        if eval_match:
            fn_name = eval_match.group(1)
            arg = (eval_match.group(2) or eval_match.group(3) or "").strip()
            is_js_exec = fn_name == "exec" and Path(rel_file).suffix.lower() in _JS_EXTENSIONS
            if arg and not is_js_exec and not _PURE_QUOTED_RE.match(arg):
                findings.append(_make_finding("VUL-002", rel_file, idx, line))

        if _SUBPROCESS_SHELL_RE.search(line) and "shell=True" in line:
            if not re.search(r"""subprocess\.\w+\s*\(\s*["'][^"']+["']\s*,""", line):
                findings.append(_make_finding("VUL-003", rel_file, idx, line))
        else:
            os_sys = _OS_SYSTEM_RE.search(line)
            if os_sys and not _PURE_QUOTED_RE.match(os_sys.group(1)):
                findings.append(_make_finding("VUL-003", rel_file, idx, line))
            elif has_child_process:
                cp_exec = _CP_EXEC_RE.search(line)
                if cp_exec:
                    first_arg = cp_exec.group(1).split(",")[0].strip()
                    if first_arg and not _PURE_QUOTED_RE.match(first_arg):
                        findings.append(_make_finding("VUL-003", rel_file, idx, line))

        if _DANGEROUS_HTML_RE.search(line):
            findings.append(_make_finding("VUL-004", rel_file, idx, line))
        else:
            inner_match = _INNER_HTML_RE.search(line)
            if inner_match:
                rhs = inner_match.group(1).strip().rstrip(";")
                if rhs and not _PURE_QUOTED_RE.match(rhs):
                    findings.append(_make_finding("VUL-004", rel_file, idx, line))

        if _PICKLE_RE.search(line):
            findings.append(_make_finding("VUL-005", rel_file, idx, line))
        else:
            yaml_match = _YAML_LOAD_RE.search(line)
            if yaml_match:
                args = yaml_match.group(1)
                if "SafeLoader" not in args and "CSafeLoader" not in args:
                    findings.append(_make_finding("VUL-005", rel_file, idx, line))

        if _TLS_VERIFY_FALSE_RE.search(line) or _TLS_REJECT_UNAUTH_RE.search(line):
            findings.append(_make_finding("VUL-007", rel_file, idx, line))

        if _CLIENT_SECRET_RE.search(line):
            findings.append(_make_finding("VUL-008", rel_file, idx, line))

    return findings


def scan_repo(repo_dir: Path) -> list[SecurityFinding]:
    """Walk safe text files in a cloned repository and return sorted findings."""
    root = repo_dir.resolve()
    all_findings: list[SecurityFinding] = []

    for path in _iter_safe_files(root):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw[:4096]:
            continue
        text = raw.decode("utf-8", errors="replace")
        rel_file = path.relative_to(root).as_posix()
        all_findings.extend(scan_text(rel_file, text))

    all_findings.sort(
        key=lambda f: (
            SEVERITY_RANK.get(f.severity, 99),
            f.ruleId,
            f.file or "",
            f.line or 0,
        )
    )
    return all_findings
