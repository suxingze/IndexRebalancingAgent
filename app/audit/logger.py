from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class AuditLogger:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    def create_task_dir(self, task_id: str) -> Path:
        task_dir = self.base_dir / task_id
        task_dir.mkdir(parents=True, exist_ok=True)
        return task_dir

    def write_json(self, task_dir: Path, filename: str, payload: BaseModel | dict[str, Any] | list[Any]) -> Path:
        path = task_dir / filename
        serializable = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
        path.write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def write_csv(self, task_dir: Path, filename: str, rows: list[dict[str, Any]]) -> Path:
        path = task_dir / filename
        with path.open("w", newline="", encoding="utf-8") as handle:
            if not rows:
                handle.write("")
                return path
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        return path
