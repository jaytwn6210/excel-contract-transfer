"""Check the public GitHub release feed when the installed app starts."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable


GITHUB_REPO_URL = "https://github.com/jaytwn6210/excel-contract-transfer"


def check_and_apply(
    version: str,
    on_status: Callable[[str, int | None], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> dict[str, str]:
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
        manager = velopack.UpdateManager(source)
        if manager.get_current_version() is None:
            return {"state": "development", "version": version}
        if on_status:
            on_status("checking", None)
        update = manager.check_for_updates()
        if is_cancelled and is_cancelled():
            return {"state": "warning", "version": version, "message": "更新檢查已逾時；目前版本可繼續使用。"}
        if update is None:
            return {"state": "current", "version": version}
        if on_status:
            on_status("downloading", 0)
        manager.download_updates(
            update,
            progress_callback=(lambda percent: on_status("downloading", percent)) if on_status else None,
        )
        if is_cancelled and is_cancelled():
            return {"state": "warning", "version": version, "message": "更新下載已逾時；目前版本可繼續使用。"}
        if on_status:
            on_status("installing", 100)
        manager.apply_updates_and_restart(update)
        return {"state": "restarting", "version": version}
    except Exception as exc:
        return {"state": "warning", "version": version, "message": f"自動更新檢查未完成：{exc}。仍可使用目前版本。"}
