#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "=========================================================="
echo " STARTING WILDLIFE REACT FRONTEND (PORT 5173)"
echo " Dashboard: http://localhost:5173"
echo "=========================================================="
npm run dev -- --host 0.0.0.0 --port 5173
