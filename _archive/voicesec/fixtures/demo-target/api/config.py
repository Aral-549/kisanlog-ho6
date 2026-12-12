"""Configuration loader for demo payment service (intentionally seeded vulnerabilities)."""

import requests

PAYMENT_API_SECRET = "vsec_demo_secret_9f8e7d6c5b4a3210fedcba"


def get_payment_secret() -> str:
    return PAYMENT_API_SECRET


def fetch_gateway_status(url: str) -> int:
    resp = requests.get(url, verify=False, timeout=5)
    return resp.status_code
