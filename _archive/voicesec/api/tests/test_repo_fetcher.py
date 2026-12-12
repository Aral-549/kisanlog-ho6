"""Tests for hardened repo URL validation, SSRF liveUrl checks, and clone flags."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.services.repo_fetcher import (
    cleanup_expired_workdirs,
    clone_repo,
    validate_live_url,
    validate_repo_url,
)


def test_validate_repo_url_accepts_and_rejects_correctly() -> None:
    meta = validate_repo_url("https://github.com/org-1/voicesec-demo-target.git")
    assert meta.owner == "org-1"
    assert meta.name == "voicesec-demo-target"
    assert meta.url == "https://github.com/org-1/voicesec-demo-target"

    bad_urls = [
        "http://github.com/org/repo",
        "https://user:pass@github.com/org/repo",
        "https://github.com:443/org/repo",
        "https://gitlab.com/org/repo",
        "https://github.com/org/repo?tab=readme",
        "https://github.com/../repo",
        "file:///tmp/repo",
    ]
    for bad in bad_urls:
        with pytest.raises(ValueError):
            validate_repo_url(bad)


def test_validate_live_url_blocks_private_and_loopback() -> None:
    for blocked in (
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/",
        "https://user@example.com/",
    ):
        with pytest.raises(ValueError):
            validate_live_url(blocked)

    with patch("app.services.repo_fetcher.socket.getaddrinfo") as mock_dns:
        mock_dns.return_value = [(2, 1, 6, "", ("93.184.216.34", 443))]
        assert validate_live_url("https://example.com/app") == "https://example.com/app"


def test_clone_repo_uses_hardened_git_flags(tmp_path: Path) -> None:
    meta = validate_repo_url("https://github.com/org/demo")
    calls: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        if "clone" in cmd:
            target = Path(cmd[-1])
            target.mkdir(parents=True, exist_ok=True)
            (target / "a.py").write_text("x = 1\n", encoding="utf-8")
            return MagicMock(returncode=0, stdout="", stderr="")
        return MagicMock(returncode=0, stdout="abc1234\n", stderr="")

    with patch("app.services.repo_fetcher.subprocess.run", side_effect=fake_run):
        repo_dir, commit = clone_repo(meta, tmp_path, "job1")

    assert commit == "abc1234"
    assert repo_dir.exists()
    clone_cmd = calls[0]
    assert "core.hooksPath=/dev/null" in clone_cmd
    assert "protocol.file.allow=never" in clone_cmd
    assert "core.symlinks=false" in clone_cmd
    assert "--depth" in clone_cmd


def test_cleanup_expired_workdirs(tmp_path: Path) -> None:
    old_dir = tmp_path / "old-job"
    old_dir.mkdir()
    fresh_dir = tmp_path / "fresh-job"
    fresh_dir.mkdir()
    import os

    os.utime(old_dir, (1_000_000, 1_000_000))
    removed = cleanup_expired_workdirs(tmp_path, max_age_seconds=60)
    assert removed == 1
    assert not old_dir.exists()
    assert fresh_dir.exists()
