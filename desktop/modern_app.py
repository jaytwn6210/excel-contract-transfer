"""Modern desktop shell; Excel operations remain in excel_transfer.py."""

from __future__ import annotations

from pathlib import Path
import sys

import webview

from ui_bridge import DesktopApi


VERSION = "1.0.20"


def ui_index() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "ui" / "dist" / "index.html"
    return Path(__file__).resolve().parents[1] / "ui" / "dist" / "index.html"


def main() -> None:
    if "--selftest" in sys.argv:
        if not ui_index().is_file():
            raise FileNotFoundError(f"前端建置檔不存在：{ui_index()}")
        return
    try:
        import velopack
        velopack.App().run()
    except ImportError:
        pass
    index = ui_index()
    if not index.is_file():
        raise FileNotFoundError(f"前端建置檔不存在：{index}")
    api = DesktopApi(VERSION)
    window = webview.create_window(
        f"案件資料批次轉填 v{VERSION}",
        str(index),
        js_api=api,
        width=1180,
        height=850,
        maximized=True,
        min_size=(900, 620),
        background_color="#f6f8fb",
    )
    api._window = window
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
