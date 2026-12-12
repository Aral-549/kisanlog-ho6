"""Order processing and invoice export (intentionally seeded vulnerabilities)."""

import subprocess
from api.auth import login_and_charge


def export_invoice(order_id: str) -> int:
    cmd = f"echo Exporting invoice {order_id}"
    proc = subprocess.run(cmd, shell=True, check=False)
    return proc.returncode


def create_order(email: str, token: str, order_id: str) -> dict:
    auth_res = login_and_charge(email, token)
    if not auth_res.get("ok"):
        return {"created": False}
    code = export_invoice(order_id)
    return {"created": code == 0, "orderId": order_id}
