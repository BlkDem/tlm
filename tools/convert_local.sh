#!/usr/bin/env bash
# Конвертация многоязычных моделей в WSL с контролем места на диске C: (там лежит диск WSL).
# Модель пропускается, если после её загрузки на C: останется меньше MIN_FREE_GB.
# Исходники с Hugging Face удаляются сразу после конвертации каждой модели.
set -uo pipefail
BUILD=~/tlm-build
OUT=$BUILD/models
MIN_FREE_GB=${MIN_FREE_GB:-2.5}
export HF_HOME=$BUILD/hf UV_CACHE_DIR=$BUILD/uv-cache

c_free_gb() { df -Pk /mnt/c | awk 'NR==2{printf "%.1f", $4/1048576}'; }
say() { echo "[C: свободно $(c_free_gb) ГБ] $*"; }
fits() { awk -v f="$(c_free_gb)" -v n="$1" -v m="$MIN_FREE_GB" 'BEGIN{exit !(f - n >= m)}'; }

mkdir -p $BUILD/dl $OUT ~/.local/bin
say "старт"
if [ ! -x ~/.local/bin/uv ]; then
  curl -sSfL -o $BUILD/dl/uv.tgz https://github.com/astral-sh/uv/releases/download/0.9.5/uv-x86_64-unknown-linux-gnu.tar.gz
  tar -xzf $BUILD/dl/uv.tgz -C $BUILD/dl && cp $BUILD/dl/uv-x86_64-unknown-linux-gnu/uv ~/.local/bin/ && rm -rf $BUILD/dl
fi
if [ ! -x $BUILD/venv/bin/python ]; then
  fits 2.5 || { say "STOP: нет места под окружение"; exit 3; }
  ~/.local/bin/uv venv -q --python 3.12 $BUILD/venv
  ~/.local/bin/uv pip install -q --python $BUILD/venv/bin/python torch --index-url https://download.pytorch.org/whl/cpu
  ~/.local/bin/uv pip install -q --python $BUILD/venv/bin/python "transformers<5" sentencepiece ctranslate2==4.9.0 huggingface_hub safetensors
  rm -rf $UV_CACHE_DIR
fi
say "окружение готово ($(du -sh $BUILD/venv | cut -f1))"

# модель и сколько ГБ нужно на загрузку + результат
for spec in "$@"; do
  m=${spec%%:*}; need=${spec##*:}; name=$(basename $m)
  if [ -f $OUT/$name/model.bin ]; then say "$name уже есть"; continue; fi
  if ! fits "$need"; then say "ПРОПУСК $name: нужно ~${need} ГБ"; continue; fi
  say "конвертирую $name"
  $BUILD/venv/bin/ct2-transformers-converter --model $m --quantization int8 --low_cpu_mem_usage \
    --output_dir $OUT/$name --copy_files sentencepiece.bpe.model 2>&1 | grep -viE "warn|deprecat|^\s*$" | tail -2
  rm -rf $HF_HOME
  say "$name готово: $(du -sh $OUT/$name | cut -f1)"
done
