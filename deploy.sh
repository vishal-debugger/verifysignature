#!/usr/bin/env bash
set -euo pipefail

git pull origin main
sudo docker compose -f docker-compose.yml -f docker-compose.tunnel.yml up -d --build
sudo docker image prune -f
curl -fsS http://127.0.0.1:8010/api/health
echo ""
echo "verifysignature.in deployed cleanly!"
