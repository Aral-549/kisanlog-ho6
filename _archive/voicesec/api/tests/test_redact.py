"""Tests for secret redaction helpers (Acceptance A3)."""

from app.services.redact import drop_secret_lines, redact_env_line, redact_evidence, redact_text


def test_redacts_known_provider_tokens_and_pem() -> None:
    aws = "AKIA" + "IOSFODNN7EXAMPLE"
    stripe = "sk_live_" + "51AbCdEfGhIjKlMnOpQr"
    gh = "ghp_" + "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8"
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA123456\n-----END RSA PRIVATE KEY-----"

    text = f"aws={aws}\nstripe={stripe}\ngh={gh}\n{pem}"
    redacted = redact_text(text)

    assert aws not in redacted
    assert stripe not in redacted
    assert gh not in redacted
    assert "MIIEowIBAAKCAQEA123456" not in redacted
    assert "AKIA••••" in redacted
    assert "sk_l••••" in redacted
    assert "ghp_••••" in redacted
    assert "[REDACTED PRIVATE KEY]" in redacted


def test_redact_evidence_caps_length_and_masks_env() -> None:
    secret_val = "super_secret_token_987654321"
    line = f"DATABASE_PASSWORD={secret_val}"
    ev = redact_env_line(line)
    assert secret_val not in ev
    assert ev == "DATABASE_PASSWORD=supe••••"

    long_line = "x = " + ("a" * 300)
    capped = redact_evidence(long_line, max_len=240)
    assert len(capped) == 240
    assert capped.endswith("...")


def test_drop_secret_lines_removes_secrets_for_llm() -> None:
    secret = "vsec_live_supersecretvalue12345"
    snippet = f'API_KEY = "{secret}"\nreturn ok'
    safe = drop_secret_lines(snippet)
    assert secret not in safe
    assert "[REDACTED LINE]" in safe
    assert "return ok" in safe
