#!/usr/bin/env bash
set -uo pipefail
cd /mnt/c/Users/maxim/projects/tlm-api
redis-cli ping >/dev/null 2>&1 || redis-server --save "" --daemonize yes >/dev/null
export TLM_MODELS_DIR=~/tlm-build/models TLM_LID_MODEL=~/tlm-build/models/lid.176.ftz TLM_REDIS_URL=redis://127.0.0.1:6379/6
redis-cli -n 6 flushdb >/dev/null
~/tlm-build/rt/bin/python -m pytest -q -p no:cacheprovider tests "$@" 2>&1 | tail -25
