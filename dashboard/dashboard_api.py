"""Dashboard bridge with separate settings and no original-app update feed."""

from __future__ import annotations

from ui_bridge import DesktopApi
from dashboard_settings import load_settings as load_dashboard_settings
from dashboard_settings import save_settings as save_dashboard_settings
from mobile_capture import CaptureService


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

    def check_updates(self) -> dict[str, str]:
        # The original release feed contains a different package identity.
        # Keep this local edition independent until it has its own feed.
        with self._update_lock:
            self._update_status = {"state": "development", "version": self.version}
            return self._update_status.copy()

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
