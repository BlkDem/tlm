#!/usr/bin/env bash
# Рабочее окружение сервиса в WSL (~/tlm-build/rt) + модель определения языка + названия языков.
set -euo pipefail
export UV_CACHE_DIR=~/tlm-build/uv-cache
cd /mnt/c/Users/maxim/projects/tlm-api
[ -x ~/tlm-build/rt/bin/python ] || ~/.local/bin/uv venv -q --python 3.12 ~/tlm-build/rt
~/.local/bin/uv pip install -q --python ~/tlm-build/rt/bin/python -r requirements.txt pytest httpx babel
rm -rf "$UV_CACHE_DIR"
mkdir -p ~/tlm-build/models
[ -f ~/tlm-build/models/lid.176.ftz ] || curl -sSfL -o ~/tlm-build/models/lid.176.ftz https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.ftz
~/tlm-build/rt/bin/python tools/gen_languages.py
du -sh ~/tlm-build/rt ~/tlm-build/models/*
