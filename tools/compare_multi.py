"""Сравнение многоязычных моделей (M2M100, NLLB-200) на образцах SMS: качество и скорость на 2 потоках.

Токенизация — голый SentencePiece + языковые токены, как в рабочем сервисе (без transformers).

    python tools/compare_multi.py <models_dir> [model ...]
"""

import os
import re
import sys
import time

import ctranslate2
import sentencepiece as spm

SAMPLES = [
    "[TB] Quý khách có 802 điểm Viettel++ sẽ hết hạn vào ngày 30/11/2026. Để đổi điểm lấy các ưu đãi hấp dẫn, "
    "vui lòng truy cập https://viettel.vn/tammi/vtplus . Chi tiết liên hệ 198 (0đ). Trân trọng.",
    "[TB] Nhằm kích cầu tiêu dùng trong nước, Bộ Công Thương phát động Chương trình khuyến mại tập trung quốc gia "
    "lần 2 năm 2026 từ ngày 01/12/2026 - 05/01/2027, doanh nghiệp sẽ thực hiện khuyến mại với hạn mức có thể lên "
    "đến 100%. Chi tiết https://kmttqg.vietrade.gov.vn .",
    "Ma OTP cua ban la 482913. Khong chia se ma nay voi bat ky ai.",
    "Don hang cua ban dang duoc giao, vui long giu dien thoai.",
]

URL = re.compile(r"https?://\S+|www\.\S+")
SENT = re.compile(r"(?<=[.!?])\s+(?=[\[\(\"'«]?[A-ZÀ-Ỹ0-9])")

LANG = {
    "m2m100": ("__vi__", "__ru__"),
    "nllb": ("vie_Latn", "rus_Cyrl"),
}


class Multi:
    def __init__(self, d):
        self.kind = "nllb" if "nllb" in d else "m2m100"
        self.t = ctranslate2.Translator(d, device="cpu", compute_type="int8", intra_threads=2)
        self.sp = spm.SentencePieceProcessor(model_file=os.path.join(d, "sentencepiece.bpe.model"))

    def __call__(self, sents, beam=2):
        src, tgt = LANG[self.kind]
        toks = [[src] + self.sp.encode(s, out_type=str) + ["</s>"] for s in sents]
        res = self.t.translate_batch(toks, target_prefix=[[tgt]] * len(toks), beam_size=beam, max_decoding_length=256)
        out = []
        for r in res:
            h = [t for t in r.hypotheses[0] if t not in (tgt, "</s>")]
            out.append(self.sp.decode(h))
        return out


def run(m, text, beam):
    urls = URL.findall(text)
    body = text
    for i, u in enumerate(urls, 1):
        body = body.replace(u, f"[{i}]")
    sents = [s for s in SENT.split(body) if s.strip()]
    out = " ".join(m(sents, beam))
    for i, u in enumerate(urls, 1):
        out = out.replace(f"[{i}]", u)
    return out


if __name__ == "__main__":
    d = sys.argv[1]
    names = sys.argv[2:] or ["m2m100_418M", "nllb-200-distilled-600M", "m2m100_1.2B", "nllb-200-distilled-1.3B"]
    for name in names:
        path = os.path.join(d, name)
        if not os.path.exists(os.path.join(path, "model.bin")):
            print(f"\n######## {name}: нет модели")
            continue
        t0 = time.perf_counter()
        m = Multi(path)
        print(f"\n######## {name} (загрузка {time.perf_counter() - t0:.1f} с)")
        for s in SAMPLES:
            t = time.perf_counter()
            out = run(m, s, beam=2)
            print(f"({(time.perf_counter() - t) * 1000:.0f}ms) {out}")
