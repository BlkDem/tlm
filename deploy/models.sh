#!/usr/bin/env bash
# Модели на сервер. Канал с машины разработчика до сервера медленный (~100 КБ/с), поэтому
# сервер качает всё сам:
#  - NLLB 600M (CTranslate2 int8) — с Hugging Face (JustFrederik/nllb-200-distilled-600M-ct2-int8);
#  - fastText lid.176 — с dl.fbaipublicfiles.com;
#  - диакритика (своя ONNX-конвертация, tools/prepare_accents.py) — из релиза models-v1 этого репозитория.
# Новая версия модели диакритики: tar -cf models-vi-accents.tar vi-accents → gh release upload models-v1 … --clobber.
set -euo pipefail
HOST=${HOST:-user1@fp.cloud28.umolab.ru}
APP=/var/www/fastuser/data/tlm-api
NLLB_REPO=JustFrederik/nllb-200-distilled-600M-ct2-int8
ACCENTS_URL=https://github.com/BlkDem/tlm/releases/download/models-v1/models-vi-accents.tar

ssh "$HOST" "sudo bash -s" <<REMOTE
set -euo pipefail
free=\$(df -Pm / | awk 'NR==2{print \$4}')
echo "[server] free \${free} MB"
[ "\$free" -gt 2500 ] || { echo "STOP: мало места"; exit 3; }
M=$APP/models
mkdir -p \$M/nllb-200-distilled-600M
cd \$M/nllb-200-distilled-600M
for f in config.json model.bin sentencepiece.bpe.model shared_vocabulary.txt; do
  [ -s \$f ] || curl -fsSL --retry 3 -o \$f "https://huggingface.co/$NLLB_REPO/resolve/main/\$f"
done
[ -s \$M/lid.176.ftz ] || curl -fsSL --retry 3 -o \$M/lid.176.ftz https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.ftz
if [ ! -s \$M/vi-accents/model.onnx ]; then
  curl -fsSL --retry 3 -o /tmp/tlm-acc.tar "$ACCENTS_URL"
  rm -rf \$M/vi-accents && tar -xf /tmp/tlm-acc.tar -C \$M && rm -f /tmp/tlm-acc.tar
fi
chown -R fastuser:fastuser \$M
du -sh \$M/*
df -Pm / | tail -1
REMOTE
