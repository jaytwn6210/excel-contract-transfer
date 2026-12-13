"""Standalone dark dashboard shell for the shared Excel transfer engine."""

from __future__ import annotations

from pathlib import Path
import sys

import webview

from dashboard_api import DashboardApi


VERSION = "1.1.4"


def ui_index() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "dashboard-ui" / "dist" / "index.html"
    return Path(__file__).resolve().parents[1] / "dashboard-ui" / "dist" / "index.html"


def main() -> None:
    if "--selftest" in sys.argv:
        if not ui_index().is_file():
            raise FileNotFoundError(f"前端建置檔不存在：{ui_index()}")
        from rapidocr import RapidOCR
        RapidOCR(params={"Rec.lang_type": "chinese_cht"})
        return
    try:
        import velopack
        velopack.App().run()
    except ImportError:
        pass
    index = ui_index()
    if not index.is_file():
        raise FileNotFoundError(f"前端建置檔不存在：{index}")
    api = DashboardApi(VERSION)
    window = webview.create_window(
        f"案件資料批次轉填－深色儀表板 v{VERSION}",
        str(index),
        js_api=api,
        width=1280,
        height=880,
        maximized=True,
        min_size=(960, 640),
        background_color="#0b1220",
    )
    api._window = window
    window.events.closed += lambda: api.cancel_capture()
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
