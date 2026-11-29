#!/usr/bin/env bash
# Конвертация моделей на сервере во временной папке с контролем места и памяти.
# Исходники с Hugging Face удаляются сразу после конвертации каждой модели.
#   bash convert_on_server.sh <out_dir> <model>...
#   model: facebook/m2m100_418M | opus:<pair> (Helsinki-NLP/opus-mt-<pair>)
set -euo pipefail
OUT="$1"; shift
BUILD=/var/tmp/tlm-build
MIN_FREE_MB=1500

free_mb() { df -Pm "$1" | awk 'NR==2{print $4}'; }
guard() {
  local f; f=$(free_mb /)
  echo "[disk] free ${f} MB, [mem] available $(free -m | awk '/^Mem/{print $7}') MB — $1"
  if [ "$f" -lt "$MIN_FREE_MB" ]; then echo "STOP: меньше ${MIN_FREE_MB} MB свободно"; exit 3; fi
}

guard "start"
mkdir -p "$BUILD" "$OUT"
export HF_HOME="$BUILD/hf" PIP_NO_CACHE_DIR=1
if [ ! -x "$BUILD/venv/bin/python" ]; then
  python3 -m venv "$BUILD/venv"
  "$BUILD/venv/bin/pip" install -q --upgrade pip
  "$BUILD/venv/bin/pip" install -q torch --index-url https://download.pytorch.org/whl/cpu
  "$BUILD/venv/bin/pip" install -q "transformers<5" sentencepiece ctranslate2==4.9.0 huggingface_hub safetensors
fi
guard "venv ready ($(du -sh "$BUILD/venv" | cut -f1))"

for m in "$@"; do
  if [[ "$m" == opus:* ]]; then
    "$BUILD/venv/bin/python" "$BUILD/prepare_models.py" "$OUT" "${m#opus:}"
  else
    name=$(basename "$m")
    [ -f "$OUT/$name/model.bin" ] && { echo "$name: уже есть"; continue; }
    guard "before $name"
    "$BUILD/venv/bin/ct2-transformers-converter" --model "$m" --quantization int8 --low_cpu_mem_usage \
      --output_dir "$OUT/$name" --copy_files sentencepiece.bpe.model 2>&1 | grep -viE "warn|deprecat" | tail -3 || true
  fi
  rm -rf "$HF_HOME"
  guard "after $m ($(du -sh "$OUT" | cut -f1) models)"
done
