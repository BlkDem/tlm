import os
from pathlib import Path

import pytest

MODELS = Path(os.environ.get("TLM_MODELS_DIR", Path(__file__).resolve().parent.parent / "models"))
LID = Path(os.environ.get("TLM_LID_MODEL", MODELS / "lid.176.ftz"))

needs_lid = pytest.mark.skipif(not LID.exists(), reason="нет модели fastText (TLM_LID_MODEL)")
needs_models = pytest.mark.skipif(
    not (MODELS / "nllb-200-distilled-600M" / "model.bin").exists(), reason="нет моделей перевода (TLM_MODELS_DIR)"
)
