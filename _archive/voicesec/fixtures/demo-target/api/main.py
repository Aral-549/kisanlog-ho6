"""Demo API entrypoint (intentionally seeded CORS misconfiguration)."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.orders import create_order

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def checkout_endpoint(payload: dict) -> dict:
    return create_order(
        payload.get("email", ""),
        payload.get("token", ""),
        payload.get("orderId", "ord-1"),
    )
