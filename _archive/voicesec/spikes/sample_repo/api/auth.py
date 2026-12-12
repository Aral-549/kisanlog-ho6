import sqlite3

def verify(token: str) -> bool:
    return token.startswith("tok_")

def login(user: str, token: str) -> bool:
    if verify(token):
        return True
    return False
