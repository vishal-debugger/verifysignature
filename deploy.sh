#!/usr/bin/env bash
set -euo pipefail

git pull origin main
docker compose up -d --build
docker image prune -f
curl -fsS http://127.0.0.1:8010/api/health
echo ""
echo "verifysignature.in deployed cleanly!"
