"""Модель восстановления вьетнамской диакритики → ONNX int8 (для onnxruntime на сервере без PyTorch).

peterhung/vietnamese-accent-marker-xlm-roberta (Apache-2.0): XLM-RoBERTa Large, классификация токенов —
для каждого слова тег вида `a-ắ` (что заменить на что).

    python tools/prepare_accents.py <out_dir>
"""

import os
import shutil
import sys
import tempfile

import torch
from huggingface_hub import snapshot_download
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModelForTokenClassification

REPO = "peterhung/vietnamese-accent-marker-xlm-roberta"


def main(out: str) -> None:
    src = snapshot_download(REPO, allow_patterns=["config.json", "pytorch_model.bin", "tokenizer.json", "selected_tags_names.txt"])
    os.makedirs(out, exist_ok=True)
    model = AutoModelForTokenClassification.from_pretrained(src).eval()
    ids = torch.tensor([[0, 1000, 2000, 2]])
    mask = torch.ones_like(ids)
    with tempfile.TemporaryDirectory() as tmp:
        fp32 = os.path.join(tmp, "model.onnx")
        torch.onnx.export(
            model, (ids, mask), fp32, input_names=["input_ids", "attention_mask"], output_names=["logits"],
            dynamic_axes={"input_ids": {0: "b", 1: "t"}, "attention_mask": {0: "b", 1: "t"}, "logits": {0: "b", 1: "t"}},
            opset_version=17, dynamo=False,
        )
        del model
        quantize_dynamic(fp32, os.path.join(out, "model.onnx"), weight_type=QuantType.QInt8)
    for name in ("tokenizer.json", "selected_tags_names.txt"):
        shutil.copy(os.path.join(src, name), out)
    print("accents:", out)


if __name__ == "__main__":
    main(sys.argv[1])
