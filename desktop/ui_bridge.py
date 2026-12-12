"""In-memory bridge between the local view and the existing Excel engine."""

from __future__ import annotations

import threading
from pathlib import Path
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
        # Keep the pywebview Window private: exposing it makes the JS bridge
        # recursively inspect the window and its reference back to this API.
        self._window: webview.Window | None = None
        self._lock = threading.Lock()
        self._plan: Plan | None = None
        self._snapshot: tuple[str, str, str, str] | None = None
        self._update_status: dict[str, str | int | float] = {"state": "checking", "version": version}
        self._update_lock = threading.Lock()
        self._update_started = False
        self._update_cancelled = threading.Event()

    def _set_update_status(self, state: str, percent: int | None, detail: dict[str, str | int | float]) -> None:
        with self._update_lock:
            if self._update_cancelled.is_set():
                return
            status: dict[str, str | int | float] = {"state": state, "version": self.version, **detail}
            if percent is not None:
                status["percent"] = max(0, min(100, int(percent)))
            self._update_status = status

    def get_update_status(self) -> dict[str, str | int | float]:
        with self._update_lock:
            return self._update_status.copy()

    def _run_update(self) -> None:
        result = check_and_apply(self.version, self._set_update_status, self._update_cancelled.is_set)
        with self._update_lock:
            if not self._update_cancelled.is_set():
                self._update_status = result.copy()

    def check_updates(self) -> dict[str, str | int | float]:
        with self._update_lock:
            if not self._update_started:
                self._update_started = True
                threading.Thread(target=self._run_update, name="update-check", daemon=True).start()
            return self._update_status.copy()

    def cancel_update(self) -> dict[str, str | int | float]:
        with self._update_lock:
            if self._update_status["state"] not in {"checking", "available", "downloading"}:
                return self._update_status.copy()
            self._update_cancelled.set()
            self._update_status = {
                "state": "warning", "version": self.version,
                "message": "更新伺服器暫時沒有回應；目前版本可繼續使用。",
            }
            return self._update_status.copy()

    def choose_file(self, kind: str) -> str | None:
        if kind != "target" or self._window is None:
            raise ValueError("不支援的檔案類型")
        result = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            file_types=("Excel files (*.xlsx;*.xlsm;*.xls)",),
        )
        return str(result[0]) if result else None

    def choose_source_folder(self) -> dict[str, str | list[dict[str, str]]] | None:
        """List source filenames without opening or previewing any workbook."""
        if self._window is None:
            raise RuntimeError("檔案選擇視窗尚未準備好")
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not result:
            return None
        folder = Path(result[0])
        files = sorted(
            ({"name": item.name, "path": str(item)} for item in folder.iterdir()
             if item.is_file() and item.suffix.lower() in {".xlsx", ".xlsm", ".xls"}
             and not item.name.startswith("~$")),
            key=lambda item: item["name"].casefold(),
        )
        return {"folder": str(folder), "files": files}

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
