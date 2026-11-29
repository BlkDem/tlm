#!/usr/bin/env bash
# Локальный запуск в WSL: Redis (если не запущен) + uvicorn на 127.0.0.1:8790.
set -euo pipefail
cd /mnt/c/Users/maxim/projects/tlm-api
redis-cli -p 6379 ping >/dev/null 2>&1 || redis-server --port 6379 --save "" --daemonize yes >/dev/null
export TLM_MODELS_DIR=~/tlm-build/models TLM_LID_MODEL=~/tlm-build/models/lid.176.ftz TLM_REDIS_URL=redis://127.0.0.1:6379/5
exec ~/tlm-build/rt/bin/uvicorn app.main:app --host 127.0.0.1 --port 8790 --no-access-log
