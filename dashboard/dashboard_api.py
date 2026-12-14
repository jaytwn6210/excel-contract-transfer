"""Dashboard bridge with separate settings and update channel."""

from __future__ import annotations

from ui_bridge import DesktopApi
from dashboard_settings import load_settings as load_dashboard_settings
from dashboard_settings import save_settings as save_dashboard_settings
from mobile_capture import CaptureService
from update_service import check_and_apply


class DashboardApi(DesktopApi):
    def __init__(self, version: str):
        super().__init__(version)
        self._capture = CaptureService()

    def load_settings(self) -> dict[str, str]:
        with self._settings_lock:
            return load_dashboard_settings()

    def save_settings(self, source: str, target: str, password: str, update_password: bool = True) -> bool:
        with self._settings_lock:
            save_dashboard_settings(source, target, password, update_password)
        return True

    def _run_update(self) -> None:
        result = check_and_apply(
            self.version, self._set_update_status, self._update_cancelled.is_set,
            channel="dashboard-win",
        )
        with self._update_lock:
            if not self._update_cancelled.is_set():
                self._update_status = result.copy()

    def start_capture(self) -> dict:
        return self._capture.start()

    def get_capture_status(self) -> dict:
        return self._capture.status()

    def refresh_capture(self) -> dict:
        return self._capture.refresh()

    def reset_capture_photos(self) -> dict:
        return self._capture.reset_photos()

    def cancel_capture(self) -> dict:
        return self._capture.stop()
