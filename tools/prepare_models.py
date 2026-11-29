"""Скачивает модели OPUS-MT (Helsinki-NLP) и конвертирует их в CTranslate2 int8.

Запускается на машине разработчика: для конвертации нужны PyTorch и transformers,
которых на сервере нет и не будет. На сервер едет только результат.

    python tools/prepare_models.py <out_dir> vi-ru vi-en en-ru mul-en

Для каждой пары `xx-yy` берётся `Helsinki-NLP/opus-mt-xx-yy` (Apache-2.0).
Старые снапшоты содержат только pickled `pytorch_model.bin` — он читается с
weights_only=True (отказывается от всего, кроме тензоров) и пересохраняется в safetensors.
"""

import os
import shutil
import sys
import tempfile

import ctranslate2
import torch
from huggingface_hub import snapshot_download
from transformers import MarianConfig, MarianMTModel


def convert(pair: str, out_dir: str) -> None:
    repo = f"Helsinki-NLP/opus-mt-{pair}"
    src = snapshot_download(repo, allow_patterns=["*.json", "*.spm", "*.bin", "*.safetensors", "*.txt"])
    out = os.path.join(out_dir, pair)

    with tempfile.TemporaryDirectory() as staging:
        for name in os.listdir(src):
            if name not in ("pytorch_model.bin", "model.safetensors"):
                shutil.copy(os.path.join(src, name), staging)
        model = MarianMTModel(MarianConfig.from_pretrained(src, local_files_only=True))
        if os.path.exists(os.path.join(src, "model.safetensors")):
            from safetensors.torch import load_file
            state = load_file(os.path.join(src, "model.safetensors"))
        else:
            state = torch.load(os.path.join(src, "pytorch_model.bin"), map_location="cpu", weights_only=True)
        model.load_state_dict(state, strict=False)
        model.tie_weights()
        model.save_pretrained(staging, safe_serialization=True)
        ctranslate2.converters.TransformersConverter(staging).convert(out, quantization="int8", force=True)

    for name in ("source.spm", "target.spm"):
        shutil.copy(os.path.join(src, name), out)
    print(f"{pair}: {out}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    out_dir, pairs = sys.argv[1], sys.argv[2:]
    os.makedirs(out_dir, exist_ok=True)
    for p in pairs:
        convert(p, out_dir)
