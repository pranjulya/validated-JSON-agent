#!/usr/bin/env bash
set -euo pipefail
docker build -t structured-output-gateway:latest . 2>&1 | tail -5
docker compose up -d db 2>&1 | tail -10
echo "waiting db..."; for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do if docker compose ps 2>&1 | grep -q healthy; then break; fi; sleep 2; done
docker compose run --rm migrate 2>&1 | tail -10 || true
docker compose up -d api 2>&1 | tail -10
for i in 1 2 3 4 5 6 7 8 9 10; do if curl -sf http://localhost:8000/health/live >/dev/null 2>&1; then echo "live ok"; break; fi; sleep 2; done
curl -s http://localhost:8000/health/live | grep -q '"status"' && echo "smoke: /health/live ok" || (echo "smoke: /health/live FAIL"; exit 1)
curl -s http://localhost:8000/health/ready | cat; echo
# discovery requires api key from env; use dev key if present
if grep -q GATEWAY_API_KEYS .env 2>/dev/null; then KEY=$(grep GATEWAY_API_KEYS .env | cut -d= -f2 | tr -d '" ' | tr ',' '\n' | head -1); curl -s -H "Authorization: Bearer $KEY" http://localhost:8000/v1/schemas | head -c 500; echo; fi
docker compose down -v 2>&1 | tail -5
echo "smoke: done"
