#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SAMPLE_DIR="$SCRIPT_DIR/sample_repo"

rm -rf "$SAMPLE_DIR"
mkdir -p "$SAMPLE_DIR/api" "$SAMPLE_DIR/web"

cat > "$SAMPLE_DIR/api/auth.py" << 'EOF'
import sqlite3

def verify(token: str) -> bool:
    return token.startswith("tok_")

def login(user: str, token: str) -> bool:
    if verify(token):
        return True
    return False
EOF

cat > "$SAMPLE_DIR/api/main.py" << 'EOF'
from api.auth import login

def handler(req: dict) -> dict:
    ok = login(req.get("user", ""), req.get("token", ""))
    return {"ok": ok}
EOF

cat > "$SAMPLE_DIR/api/routes.py" << 'EOF'
from api.main import handler

def checkout_route(req: dict) -> dict:
    return handler(req)
EOF

cat > "$SAMPLE_DIR/web/client.ts" << 'EOF'
export async function postLogin(token: string): Promise<boolean> {
  return token.length > 0;
}
EOF

cat > "$SAMPLE_DIR/web/checkout.ts" << 'EOF'
import { postLogin } from "./client";

export async function runCheckout(token: string) {
  return postLogin(token);
}
EOF

cd "$SAMPLE_DIR"
graphify --version
graphify extract . --code-only

echo "=== graph.json top-level keys ==="
jq 'keys' graphify-out/graph.json
echo "=== nodes count / links count ==="
jq '{nodes: (.nodes | length), links: (.links | length)}' graphify-out/graph.json
echo "=== sample node ==="
jq '.nodes[0]' graphify-out/graph.json
echo "=== sample link ==="
jq '.links[0]' graphify-out/graph.json
echo "=== graphify affected verify ==="
graphify affected "verify" --depth 3 || true
echo "=== graphify god-nodes ==="
graphify god-nodes --top 3 --json || true
echo "=== graphify cycles ==="
graphify cycles --json || true
