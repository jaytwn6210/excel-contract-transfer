"""Startup update check for an explicitly configured Velopack feed."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def check_and_apply(version: str) -> dict[str, str]:
    if not getattr(sys, "frozen", False):
        return {"state": "development", "version": version}
    source = os.environ.get("EXCEL_CONTRACT_UPDATE_SOURCE", "").strip()
    if not source:
        return {"state": "warning", "version": version, "message": "尚未設定更新來源；目前版本可繼續使用。"}
    try:
        import velopack

        if not Path(source).is_dir():
            raise FileNotFoundError("無法連線至更新資料夾")
        manager = velopack.UpdateManager(source)
        if manager.get_current_version() is None:
            return {"state": "development", "version": version}
        update = manager.check_for_updates()
        if update is None:
            return {"state": "current", "version": version}
        manager.download_updates(update)
        manager.apply_updates_and_restart(update)
        return {"state": "restarting", "version": version}
    except Exception as exc:
        return {"state": "warning", "version": version, "message": f"自動更新檢查未完成：{exc}。仍可使用目前版本。"}
