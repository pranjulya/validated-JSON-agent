#!/usr/bin/env bash
set -euo pipefail
cleanup() { docker compose down -v 2>&1 | tail -10 || true; }
trap cleanup EXIT
docker build -t structured-output-gateway:latest .
docker compose up -d db
echo "waiting db..."
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if docker compose ps 2>&1 | grep -q healthy; then break; fi
  sleep 2
done
docker compose run --rm migrate
docker compose up -d api
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -sf http://localhost:8000/health/live >/dev/null 2>&1; then echo "live ok"; break; fi
  sleep 2
done
curl -sf http://localhost:8000/health/live | grep -q '"status"' || { echo "smoke: /health/live FAIL"; exit 1; }
echo "smoke: /health/live ok"
curl -sf http://localhost:8000/health/ready | grep -q '"status".*ok' || { echo "smoke: /health/ready FAIL"; cat /tmp/smoke_ready 2>/dev/null || true; exit 1; }
echo "smoke: /health/ready ok"
# Discovery requires valid api key from .env; fail-hard
if ! grep -q GATEWAY_API_KEYS .env 2>/dev/null; then echo "smoke: .env GATEWAY_API_KEYS missing"; exit 1; fi
KEY=$(grep GATEWAY_API_KEYS .env | cut -d= -f2 | tr -d '" ' | tr ',' '\n' | head -1)
curl -sf -H "Authorization: Bearer $KEY" http://localhost:8000/v1/schemas | grep -q schemas || { echo "smoke: /v1/schemas FAIL"; exit 1; }
echo "smoke: /v1/schemas ok"
echo "smoke: done"
