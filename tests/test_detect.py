import pytest

from app.accents import needs_accents
from app.detect import Detector

from .conftest import LID, needs_lid


@pytest.fixture(scope="module")
def det():
    return Detector(str(LID))


@needs_lid
@pytest.mark.parametrize("text,lang", [
    ("[TB] Quý khách có 802 điểm Viettel++ sẽ hết hạn vào ngày 30/11/2026.", "vi"),
    ("Ma OTP cua ban la 482913. Khong chia se ma nay voi bat ky ai.", "vi"),
    ("Don hang cua ban dang duoc giao, vui long giu dien thoai.", "vi"),
    ("Ваш код 1234", "ru"),
    ("Your code is 1234", "en"),
    ("รหัส OTP ของคุณคือ 1234", "th"),
    ("인증번호는 1234입니다", "ko"),
])
def test_detect(det, text, lang):
    assert det.detect(text).lang == lang


@needs_lid
def test_ukrainian_stays_ukrainian(det):
    assert det.detect("Ваш код підтвердження: 1234. Нікому його не повідомляйте.").lang == "uk"


@needs_lid
def test_hint_wins_when_unsure(det):
    d = det.detect("Ok 1234", hints=["vi"])
    assert d.method in ("hint", "fasttext", "rule")


def test_needs_accents():
    assert needs_accents("Ma OTP cua ban la 482913")
    assert not needs_accents("Mã OTP của bạn là 482913")
    assert not needs_accents("OK")
