"""In-memory bridge between the local view and the existing Excel engine."""

from __future__ import annotations

import threading
import webview

from excel_transfer import Plan, query, write
from update_service import check_and_apply


def serialize_plan(plan: Plan) -> dict:
    """Send only approved transfer fields and minimal trace data to the view."""
    return {
        "can_write": plan.can_write,
        "duplicates": plan.duplicates,
        "items": [
            {
                "code": item.code,
                "month": item.month,
                "status": item.status,
                "detail": item.detail,
                "target_row": item.target_row,
                "rows": [
                    {"client": row.client, "product": row.product, "model": row.model, "service_item": row.service_item}
                    for row in item.rows
                ],
            }
            for item in plan.items
        ],
    }


class DesktopApi:
    def __init__(self, version: str):
        self.version = version
        self.window: webview.Window | None = None
        self._lock = threading.Lock()
        self._plan: Plan | None = None
        self._snapshot: tuple[str, str, str, str] | None = None
        self._update_status: dict[str, str | int] = {"state": "checking", "version": version}

    def _set_update_status(self, state: str, percent: int | None) -> None:
        self._update_status = {"state": state, "version": self.version}
        if percent is not None:
            self._update_status["percent"] = max(0, min(100, int(percent)))

    def get_update_status(self) -> dict[str, str | int]:
        return self._update_status.copy()

    def check_updates(self) -> dict[str, str | int]:
        result = check_and_apply(self.version, self._set_update_status)
        self._update_status = result.copy()
        return result

    def choose_file(self, kind: str) -> str | None:
        if kind not in {"source", "target"} or self.window is None:
            raise ValueError("不支援的檔案類型")
        result = self.window.create_file_dialog(
            webview.OPEN_DIALOG,
            file_types=("Excel files (*.xlsx;*.xlsm;*.xls)",),
        )
        return str(result[0]) if result else None

    def query(self, source: str, target: str, password: str, codes: str) -> dict:
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Excel 作業進行中，請稍候。")
        try:
            snapshot = (source, target, password, codes)
            plan = query(*snapshot)
            self._plan = plan
            self._snapshot = snapshot
            return serialize_plan(plan)
        finally:
            self._lock.release()

    def write(self, source: str, target: str, password: str, codes: str) -> dict:
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Excel 作業進行中，請稍候。")
        try:
            snapshot = (source, target, password, codes)
            if self._plan is None or not self._plan.can_write or snapshot != self._snapshot:
                raise ValueError("輸入或檔案狀態可能已改變，請重新查詢。")
            result = write(*snapshot, self._plan)
            self._plan = None
            self._snapshot = None
            return serialize_plan(result)
        finally:
            self._lock.release()
