"""Движки перевода поверх CTranslate2 (int8, CPU).

- marian  — OPUS-MT: одна пара языков, source.spm / target.spm.
- m2m100  — многоязычная M2M100: sentencepiece.bpe.model, языковые токены `__vi__`.
- nllb    — многоязычная NLLB-200: те же файлы, токены `vie_Latn`.

Токенизация — голый SentencePiece: transformers на сервере не нужен.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field

import ctranslate2
import sentencepiece as spm

# ISO 639-1 → код NLLB (FLORES-200). Только то, что реально нужно; дополняется по мере подключения языков.
NLLB_CODES = {
    "af": "afr_Latn", "am": "amh_Ethi", "ar": "arb_Arab", "az": "azj_Latn", "be": "bel_Cyrl", "bg": "bul_Cyrl",
    "bn": "ben_Beng", "bs": "bos_Latn", "ca": "cat_Latn", "cs": "ces_Latn", "da": "dan_Latn", "de": "deu_Latn",
    "el": "ell_Grek", "en": "eng_Latn", "es": "spa_Latn", "et": "est_Latn", "fa": "pes_Arab", "fi": "fin_Latn",
    "fr": "fra_Latn", "he": "heb_Hebr", "hi": "hin_Deva", "hr": "hrv_Latn", "hu": "hun_Latn", "hy": "hye_Armn",
    "id": "ind_Latn", "it": "ita_Latn", "ja": "jpn_Jpan", "ka": "kat_Geor", "kk": "kaz_Cyrl", "km": "khm_Khmr",
    "ko": "kor_Hang", "ky": "kir_Cyrl", "lo": "lao_Laoo", "lt": "lit_Latn", "lv": "lvs_Latn", "mk": "mkd_Cyrl",
    "mn": "khk_Cyrl", "ms": "zsm_Latn", "my": "mya_Mymr", "nl": "nld_Latn", "no": "nob_Latn", "pl": "pol_Latn",
    "pt": "por_Latn", "ro": "ron_Latn", "ru": "rus_Cyrl", "sk": "slk_Latn", "sl": "slv_Latn", "sq": "als_Latn",
    "sr": "srp_Cyrl", "sv": "swe_Latn", "ta": "tam_Taml", "tg": "tgk_Cyrl", "th": "tha_Thai", "tl": "tgl_Latn",
    "tr": "tur_Latn", "uk": "ukr_Cyrl", "ur": "urd_Arab", "uz": "uzn_Latn", "vi": "vie_Latn", "zh": "zho_Hans",
}

# Языки M2M100 (ISO 639-1), токены вида `__vi__`.
M2M100_LANGS = (
    "af am ar ast az ba be bg bn br bs ca ceb cs cy da de el en es et fa ff fi fr fy ga gd gl gu ha he hi hr ht hu "
    "hy id ig ilo is it ja jv ka kk km kn ko lb lg ln lo lt lv mg mk ml mn mr ms my ne nl no ns oc or pa pl ps pt "
    "ro ru sd si sk sl so sq sr ss su sv sw ta th tl tn tr uk ur uz vi wo xh yi yo zh zu"
).split()


@dataclass
class ModelSpec:
    name: str
    engine: str            # marian | m2m100 | nllb
    path: str
    # marian: одна пара; многоязычные: все языки модели
    sources: list[str] = field(default_factory=list)
    targets: list[str] = field(default_factory=list)
    beam: int = 2


class Engine:
    """Загруженная модель. Один перевод за раз: на сервере два ядра, параллельный перевод только замедлит оба."""

    def __init__(self, spec: ModelSpec, threads: int):
        self.spec = spec
        self.lock = threading.Lock()
        self.translator = ctranslate2.Translator(
            spec.path, device="cpu", compute_type="int8", inter_threads=1, intra_threads=threads,
        )
        if spec.engine == "marian":
            self.src_sp = spm.SentencePieceProcessor(model_file=os.path.join(spec.path, "source.spm"))
            self.tgt_sp = spm.SentencePieceProcessor(model_file=os.path.join(spec.path, "target.spm"))
        else:
            sp = spm.SentencePieceProcessor(model_file=os.path.join(spec.path, "sentencepiece.bpe.model"))
            self.src_sp = self.tgt_sp = sp

    def _token(self, lang: str) -> str | None:
        if self.spec.engine == "m2m100":
            return f"__{lang}__"
        if self.spec.engine == "nllb":
            return NLLB_CODES[lang]
        return None

    def translate(self, sentences: list[str], source: str, target: str) -> list[str]:
        if not sentences:
            return []
        src_tok, tgt_tok = self._token(source), self._token(target)
        batch = []
        for s in sentences:
            pieces = self.src_sp.encode(s, out_type=str)
            batch.append(([src_tok] if src_tok else []) + pieces + ["</s>"])
        kwargs = {"target_prefix": [[tgt_tok]] * len(batch)} if tgt_tok else {}
        with self.lock:
            results = self.translator.translate_batch(
                batch, beam_size=self.spec.beam, max_decoding_length=384, repetition_penalty=1.1, **kwargs,
            )
        out = []
        for r in results:
            tokens = [t for t in r.hypotheses[0] if t not in ("</s>", tgt_tok)]
            out.append(self.tgt_sp.decode(tokens))
        return out
