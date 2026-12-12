"""Positive and negative tests for all 14 StaticScanner rules (spec 6.3)."""

from pathlib import Path

from app.services.static_scanner import scan_repo, scan_text


def test_sec001_to_sec004_positive_and_negative() -> None:
    aws = "AKIA" + "1234567890ABCDEF"
    stripe = "sk_live_" + "AbCdEfGhIjKlMnOpQrSt"
    gh = "ghp_" + ("A1b2C3d4E5" * 4)
    pem = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"

    findings = scan_text(
        "secrets.py",
        f'AWS="{aws}"\nSTRIPE="{stripe}"\nGH="{gh}"\nKEY="{pem}"\n',
    )
    rule_ids = {f.ruleId for f in findings}
    assert {"SEC-001", "SEC-002", "SEC-003", "SEC-004"}.issubset(rule_ids)
    for f in findings:
        assert aws not in f.evidence
        assert stripe not in f.evidence
        assert gh not in f.evidence

    clean = scan_text("clean.py", 'PUBLIC_ID = "not_a_secret"\n')
    assert clean == []


def test_sec005_generic_secret_positive_and_placeholder_negative() -> None:
    pos = scan_text("cfg.py", 'JWT_SECRET = "x9K2mP8qR4vW7zN1cB5tY"\n')
    assert [f.ruleId for f in pos] == ["SEC-005"]
    assert "x9K2mP8qR4vW7zN1cB5tY" not in pos[0].evidence

    neg_placeholder = scan_text("cfg.py", 'JWT_SECRET = "your_placeholder_secret_value"\n')
    assert neg_placeholder == []

    neg_low_entropy = scan_text("cfg.py", 'JWT_SECRET = "aaaaaaaaaaaaaaaaaaaa"\n')
    assert neg_low_entropy == []


def test_sec006_committed_env_positive_and_example_negative(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("STRIPE_KEY=real_prod_value_98765\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("STRIPE_KEY=placeholder\n", encoding="utf-8")

    findings = scan_repo(tmp_path)
    assert [f.ruleId for f in findings] == ["SEC-006"]
    assert "real_prod_value_98765" not in findings[0].evidence


def test_vul001_sql_injection_positive_and_negative() -> None:
    pos = scan_text("db.py", 'cur.execute(f"SELECT * FROM users WHERE id = {uid}")\n')
    assert [f.ruleId for f in pos] == ["VUL-001"]

    pos_concat = scan_text("db.ts", 'db.query("SELECT * FROM users WHERE name = " + name)\n')
    assert [f.ruleId for f in pos_concat] == ["VUL-001"]

    neg = scan_text("db.py", 'cur.execute("SELECT * FROM users WHERE id = ?", (uid,))\n')
    assert neg == []


def test_vul002_eval_positive_and_negative() -> None:
    pos = scan_text("calc.py", "res = eval(user_expr)\n")
    assert [f.ruleId for f in pos] == ["VUL-002"]

    pos_fn = scan_text("calc.ts", "const fn = new Function(body);\n")
    assert [f.ruleId for f in pos_fn] == ["VUL-002"]

    neg_regex = scan_text("calc.ts", "const m = pattern.exec(input);\n")
    assert neg_regex == []


def test_vul003_shell_injection_positive_and_negative() -> None:
    pos = scan_text("cmd.py", "subprocess.run(cmd, shell=True)\n")
    assert [f.ruleId for f in pos] == ["VUL-003"]

    pos_node = scan_text(
        "cmd.ts",
        'import { exec } from "child_process";\nexec(userCmd);\n',
    )
    assert [f.ruleId for f in pos_node] == ["VUL-003"]

    neg = scan_text("cmd.py", 'subprocess.run(["echo", user_arg], shell=False)\n')
    assert neg == []


def test_vul004_dom_xss_positive_and_negative() -> None:
    pos = scan_text("view.tsx", "return <div dangerouslySetInnerHTML={{ __html: html }} />;\n")
    assert [f.ruleId for f in pos] == ["VUL-004"]

    pos_dom = scan_text("view.ts", "el.innerHTML = userText;\n")
    assert [f.ruleId for f in pos_dom] == ["VUL-004"]

    neg = scan_text("view.ts", 'el.innerHTML = "static";\n')
    assert neg == []


def test_vul005_deserialization_positive_and_negative() -> None:
    pos = scan_text("load.py", "obj = pickle.loads(raw)\n")
    assert [f.ruleId for f in pos] == ["VUL-005"]

    pos_yaml = scan_text("load.py", "cfg = yaml.load(data)\n")
    assert [f.ruleId for f in pos_yaml] == ["VUL-005"]

    neg_yaml = scan_text("load.py", "cfg = yaml.load(data, Loader=yaml.SafeLoader)\n")
    assert neg_yaml == []


def test_vul006_cors_positive_and_negative() -> None:
    pos = scan_text(
        "app.py",
        'app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True)\n',
    )
    assert [f.ruleId for f in pos] == ["VUL-006"]

    neg = scan_text(
        "app.py",
        'app.add_middleware(CORSMiddleware, allow_origins=["https://app.example.com"], allow_credentials=True)\n',
    )
    assert neg == []


def test_vul007_tls_positive_and_negative() -> None:
    pos = scan_text("http.py", "requests.get(url, verify=False)\n")
    assert [f.ruleId for f in pos] == ["VUL-007"]

    pos_js = scan_text("http.ts", "https.request({ rejectUnauthorized: false });\n")
    assert [f.ruleId for f in pos_js] == ["VUL-007"]

    neg = scan_text("http.py", "requests.get(url, verify=True)\n")
    assert neg == []


def test_vul008_client_secret_prefix_positive_and_negative() -> None:
    pos = scan_text("env.ts", "const k = process.env.NEXT_PUBLIC_SUPABASE_SERVICE_ROLE_KEY;\n")
    assert [f.ruleId for f in pos] == ["VUL-008"]

    neg = scan_text("env.ts", "const k = process.env.NEXT_PUBLIC_API_BASE_URL;\n")
    assert neg == []


def test_scan_repo_skips_binary_and_node_modules(tmp_path: Path) -> None:
    nm = tmp_path / "node_modules" / "pkg"
    nm.mkdir(parents=True)
    (nm / "bad.js").write_text("eval(x);\n", encoding="utf-8")

    (tmp_path / "blob.json").write_bytes(b"\x00\x01\x02eval(x)")
    (tmp_path / "main.py").write_text("eval(user_input)\n", encoding="utf-8")

    findings = scan_repo(tmp_path)
    assert len(findings) == 1
    assert findings[0].file == "main.py"
