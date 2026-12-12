"""Safe GitHub repository validation and shallow cloning (never executes repo code)."""

from __future__ import annotations

import ipaddress
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

from app.schemas import RepoMeta

_GITHUB_URL_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]{1,39})/([A-Za-z0-9_.-]{1,100})(?:\.git)?/?$"
)

MAX_REPO_BYTES = 150 * 1024 * 1024
CLONE_TIMEOUT_SECONDS = 30
WORK_TTL_SECONDS = 30 * 60


def validate_repo_url(repo_url: str) -> RepoMeta:
    """Validate and normalize a public github.com HTTPS repository URL."""
    cleaned = repo_url.strip()
    match = _GITHUB_URL_RE.match(cleaned)
    if not match:
        raise ValueError(
            "repoUrl must be an https://github.com/<owner>/<repo> URL without credentials, ports, or query strings"
        )
    owner, name = match.groups()
    if name.endswith(".git"):
        name = name[:-4]
    if owner in {".", ".."} or name in {".", ".."} or not name:
        raise ValueError("Invalid repository owner or name")
    canonical = f"https://github.com/{owner}/{name}"
    return RepoMeta(url=canonical, owner=owner, name=name)


def validate_live_url(live_url: str) -> str:
    """Validate an http(s) public URL and block loopback, private, link-local, and metadata IPs."""
    cleaned = live_url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("liveUrl must be a valid http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("liveUrl must not contain embedded credentials")

    host = parsed.hostname
    if host.lower() in {"localhost", "localhost.localdomain"}:
        raise ValueError("liveUrl must point to a public host, not localhost")

    try:
        addr_info = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValueError(f"liveUrl host could not be resolved: {host}") from exc

    if not addr_info:
        raise ValueError(f"liveUrl host resolved to no addresses: {host}")

    for info in addr_info:
        ip_str = info[4][0].split("%")[0]
        ip = ipaddress.ip_address(ip_str)
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ValueError(f"liveUrl resolves to a non-public IP address: {ip_str}")

    return cleaned


def _dir_size_bytes(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        if item.is_symlink():
            continue
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def cleanup_expired_workdirs(work_dir: Path, max_age_seconds: int = WORK_TTL_SECONDS) -> int:
    """Remove expired analysis scratch directories under WORK_DIR."""
    if not work_dir.exists():
        return 0
    now = time.time()
    removed = 0
    for entry in work_dir.iterdir():
        if not entry.is_dir():
            continue
        try:
            age = now - entry.stat().st_mtime
            if age > max_age_seconds:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


def clone_repo(
    repo_meta: RepoMeta,
    work_dir: Path,
    analysis_id: str,
    *,
    timeout_seconds: int = CLONE_TIMEOUT_SECONDS,
    max_bytes: int = MAX_REPO_BYTES,
) -> tuple[Path, str | None]:
    """Perform a hardened shallow git clone with hooks, local file protocol, and symlinks disabled."""
    work_root = work_dir.resolve()
    analysis_dir = (work_root / analysis_id).resolve()
    if not analysis_dir.is_relative_to(work_root):
        raise ValueError("Invalid analysis directory path")

    repo_dir = (analysis_dir / "repo").resolve()
    if not repo_dir.is_relative_to(analysis_dir):
        raise ValueError("Invalid repo directory path")

    analysis_dir.mkdir(parents=True, exist_ok=True)
    if repo_dir.exists():
        shutil.rmtree(repo_dir, ignore_errors=True)

    clone_url = f"{repo_meta.url}.git"
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "GIT_TERMINAL_PROMPT": "0"}
    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "protocol.file.allow=never",
        "-c",
        "core.symlinks=false",
        "clone",
        "--depth",
        "1",
        "--no-tags",
        "--filter=blob:limit=1m",
        clone_url,
        str(repo_dir),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            shell=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(repo_dir, ignore_errors=True)
        raise RuntimeError(f"Repository clone timed out after {timeout_seconds}s") from exc

    if proc.returncode != 0:
        shutil.rmtree(repo_dir, ignore_errors=True)
        err = (proc.stderr or proc.stdout or "git clone failed").strip()
        raise RuntimeError(f"git clone failed: {err[:200]}")

    size = _dir_size_bytes(repo_dir)
    if size > max_bytes:
        shutil.rmtree(repo_dir, ignore_errors=True)
        raise ValueError(f"Repository exceeds {max_bytes // (1024 * 1024)} MB cap")

    commit: str | None = None
    rev = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        timeout=5,
        shell=False,
        env=env,
    )
    if rev.returncode == 0:
        commit = rev.stdout.strip() or None

    return repo_dir, commit
