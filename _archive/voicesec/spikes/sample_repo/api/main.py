from api.auth import login

def handler(req: dict) -> dict:
    ok = login(req.get("user", ""), req.get("token", ""))
    return {"ok": ok}
