from api.main import handler

def checkout_route(req: dict) -> dict:
    return handler(req)
