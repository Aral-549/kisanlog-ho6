"""Officer sign-in: one shared password, signed HttpOnly cookie. Locked if no password is set."""

from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

COOKIE = "kisanlog_officer"
TTL = 8 * 60 * 60


class Login(BaseModel):
    password: str = Field(max_length=200)


def _sign(password: str, expires: str) -> str:
    return hmac.new(password.encode(), f"officer:{expires}".encode(), hashlib.sha256).hexdigest()


def officer_auth(password: str):
    """Return (router, dependency). Passwords under 10 characters are refused."""
    password = password.strip()
    router = APIRouter(prefix="/api/officer")
    failures: dict[str, list[float]] = {}

    def require(request: Request) -> None:
        expires, _, sig = request.cookies.get(COOKIE, "").partition(".")
        ok = (
            len(password) >= 10
            and expires.isdigit()
            and int(expires) > time.time()
            and hmac.compare_digest(sig.encode(), _sign(password, expires).encode())
        )
        if not ok:
            raise HTTPException(status_code=401, detail="Officer sign-in required")

    @router.post("/login")
    async def login(body: Login, request: Request, response: Response) -> dict[str, bool]:
        if not password:
            raise HTTPException(503, "Officer sign-in is not set up. Add OFFICER_PASSWORD to .env and restart the server.")
        if len(password) < 10:
            raise HTTPException(503, f"OFFICER_PASSWORD on the server is too short ({len(password)} characters). Use 10 or more and restart.")
        ip = request.client.host if request.client else "?"
        recent = [t for t in failures.get(ip, []) if time.time() - t < 300]
        if len(recent) >= 5:
            raise HTTPException(429, "Too many attempts. Wait 5 minutes.")
        if not hmac.compare_digest(body.password.strip().encode(), password.encode()):
            failures[ip] = [*recent, time.time()]
            raise HTTPException(401, "Wrong password")
        expires = str(int(time.time()) + TTL)
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie(
            COOKIE, f"{expires}.{_sign(password, expires)}",
            max_age=TTL, httponly=True, samesite="strict", secure=https,
        )
        return {"ok": True}

    @router.post("/logout")
    async def logout(response: Response) -> dict[str, bool]:
        response.delete_cookie(COOKIE)
        return {"ok": True}

    return router, require
