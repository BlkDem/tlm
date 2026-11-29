#!/usr/bin/env bash
# Экспорт модели диакритики в WSL; кэш загрузки удаляется сразу после.
set -uo pipefail
export HF_HOME=~/tlm-build/hf UV_CACHE_DIR=~/tlm-build/uv-cache
~/.local/bin/uv pip install -q --python ~/tlm-build/venv/bin/python onnx onnxruntime tokenizers && rm -rf "$UV_CACHE_DIR"
~/tlm-build/venv/bin/python /mnt/c/Users/maxim/projects/tlm-api/tools/prepare_accents.py ~/tlm-build/models/vi-accents 2>&1 \
  | grep -viE "warn|deprecat|fetching|^\s*$" | tail -5
rm -rf "$HF_HOME"
du -sh ~/tlm-build/models/* ~/tlm-build/venv
