from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def tmp_path() -> Path:
    path = ROOT / ".pytest_tmp" / str(uuid4())
    path.mkdir(parents=True, exist_ok=True)
    return path
