"""Check the public GitHub release feed when the installed app starts."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable


GITHUB_REPO_URL = "https://github.com/jaytwn6210/excel-contract-transfer"
UpdateDetail = dict[str, str | int | float]


def check_and_apply(
    version: str,
    on_status: Callable[[str, int | None, UpdateDetail], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    *,
    channel: str | None = None,
) -> dict[str, str]:
    def report(state: str, percent: int | None = None, **detail: str | int | float) -> None:
        if on_status:
            on_status(state, percent, detail)

    if not getattr(sys, "frozen", False):
        return {"state": "development", "version": version}
    try:
        import velopack

        source = os.environ.get("EXCEL_CONTRACT_UPDATE_SOURCE", "").strip()
        if source:
            if not Path(source).is_dir():
                raise FileNotFoundError("無法連線至更新資料夾")
        else:
            source = velopack.GithubSource(GITHUB_REPO_URL, prerelease=False)
        if channel:
            manager = velopack.UpdateManager(source, velopack.UpdateOptions(False, 10, channel))
        else:
            manager = velopack.UpdateManager(source)
        if manager.get_current_version() is None:
            return {"state": "development", "version": version}
        report("checking")
        update = manager.check_for_updates()
        if is_cancelled and is_cancelled():
            return {"state": "warning", "version": version, "message": "更新檢查已逾時；目前版本可繼續使用。"}
        if update is None:
            return {"state": "current", "version": version}
        target_version = str(update.TargetFullRelease.Version)
        total_bytes = max(0, int(update.TargetFullRelease.Size))
        report("available", target_version=target_version, total_bytes=total_bytes)
        # Keep the informative transition visible before automatic download.
        time.sleep(0.8)
        if is_cancelled and is_cancelled():
            return {"state": "warning", "version": version, "message": "更新準備已逾時；目前版本可繼續使用。"}

        started = time.monotonic()

        def progress_callback(value: int) -> None:
            percent = max(0, min(100, int(value)))
            downloaded = round(total_bytes * percent / 100)
            elapsed = max(time.monotonic() - started, 0.001)
            speed = round(downloaded / elapsed)
            remaining = round((total_bytes - downloaded) / speed) if speed > 0 else 0
            report(
                "downloading", percent, target_version=target_version,
                downloaded_bytes=downloaded, total_bytes=total_bytes,
                speed_bytes_per_second=speed, eta_seconds=remaining,
            )

        progress_callback(0)
        manager.download_updates(
            update,
            progress_callback=progress_callback if on_status else None,
        )
        if is_cancelled and is_cancelled():
            return {"state": "warning", "version": version, "message": "更新下載已逾時；目前版本可繼續使用。"}
        report("installing", 100, target_version=target_version)
        manager.apply_updates_and_restart(update)
        return {"state": "restarting", "version": version, "target_version": target_version}
    except Exception as exc:
        return {"state": "warning", "version": version, "message": f"自動更新檢查未完成：{exc}。仍可使用目前版本。"}
