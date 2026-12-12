"""Authentication and token verification helpers (intentionally seeded vulnerabilities)."""

import sqlite3
from api.config import get_payment_secret


def verify_payment_token(token: str) -> bool:
    secret = get_payment_secret()
    return token.startswith(secret[:6])


def login_and_charge(email: str, token: str) -> dict:
    if not verify_payment_token(token):
        return {"ok": False}
    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()
    cur.execute(f"SELECT id, tier FROM users WHERE email = '{email}'")
    return {"ok": True, "rows": cur.fetchall()}
