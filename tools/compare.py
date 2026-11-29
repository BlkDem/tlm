"""Сравнение маршрутов перевода на образцах: прямая модель против перевода через английский.

    python tools/compare.py <models_dir>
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


class M:
    def __init__(self, d, beam):
        self.t = ctranslate2.Translator(d, device="cpu", compute_type="int8", intra_threads=2)
        self.s = spm.SentencePieceProcessor(model_file=os.path.join(d, "source.spm"))
        self.g = spm.SentencePieceProcessor(model_file=os.path.join(d, "target.spm"))
        self.beam = beam

    def __call__(self, sents):
        toks = [self.s.encode(x, out_type=str) + ["</s>"] for x in sents]
        res = self.t.translate_batch(toks, beam_size=self.beam, max_decoding_length=256)
        return [self.g.decode([t for t in r.hypotheses[0] if t != "</s>"]) for r in res]


def run(text, chain):
    urls = URL.findall(text)
    body = URL.sub(lambda m: f"[{URL.findall(text).index(m.group(0)) + 1}]", text)
    sents = [s for s in SENT.split(body) if s.strip()]
    for m in chain:
        sents = m(sents)
    out = " ".join(sents)
    for i, u in enumerate(urls, 1):
        out = out.replace(f"[{i}]", u)
    return out


if __name__ == "__main__":
    d = sys.argv[1]
    for beam in (2, 4):
        vi_ru, vi_en, en_ru = (M(os.path.join(d, p), beam) for p in ("vi-ru", "vi-en", "en-ru"))
        print(f"\n######## beam={beam}")
        for s in SAMPLES:
            print("\nSRC  ", s)
            for name, chain in (("vi-ru", [vi_ru]), ("vi>en>ru", [vi_en, en_ru])):
                t = time.perf_counter()
                out = run(s, chain)
                print(f"{name:9}({(time.perf_counter() - t) * 1000:.0f}ms) {out}")
