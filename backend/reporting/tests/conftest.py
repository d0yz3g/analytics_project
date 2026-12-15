import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURES = Path(__file__).with_name("fixtures")          # копии Diagnosis из выхода Ч8 v1.2.2
EXAMPLES = sorted(p.stem for p in FIXTURES.glob("*.json"))
# выход Ч8 в репозитории (приёмка): experiments/diagnosis/results/examples, путь можно задать REPORTING_CH8_EXAMPLES
CH8_EXAMPLES = Path(os.environ.get("REPORTING_CH8_EXAMPLES", ROOT / "experiments/diagnosis/results/examples"))


def load(name: str) -> dict:
    """Diagnosis (контракт v1.2.2)."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def ch8_diagnoses() -> list[tuple[str, dict]]:
    """Все Diagnosis из выхода Ч8: diagnosis.<пример>.example.json и поле diagnosis в <пример>.json."""
    out = []
    if CH8_EXAMPLES.is_dir():
        for p in sorted(CH8_EXAMPLES.glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and "diagnosis" in d:
                d = d["diagnosis"]
            if isinstance(d, dict) and "problem_type" in d:
                out.append((p.name, d))
    return out


@pytest.fixture(params=EXAMPLES)
def example(request):
    return request.param, load(request.param)
