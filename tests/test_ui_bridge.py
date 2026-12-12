"""Bridge keeps plans in memory and refuses stale writes."""

import unittest
import threading
import time
import tempfile
from pathlib import Path
from unittest.mock import patch
import webview

from excel_transfer import Item, Plan, SourceRow
from ui_bridge import DesktopApi, serialize_plan


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.api = DesktopApi("1.0.3")
        self.plan = Plan((Item("C1232612001", "2026-Dec", (SourceRow("Client", "Product", "Model", "Service"),), "new", "新增至第 9 列", 9),))

    def test_whitelist_serialization(self):
        payload = serialize_plan(self.plan)
        self.assertEqual(set(payload), {"can_write", "duplicates", "items"})
        self.assertEqual(set(payload["items"][0]["rows"][0]), {"client", "product", "model", "service_item"})

    def test_window_is_not_exposed_to_js_api_inspection(self):
        self.api._window = object()
        public_fields = {name for name in vars(self.api) if not name.startswith("_")}
        self.assertEqual(public_fields, {"version"})

    @patch("ui_bridge.save_saved_settings")
    def test_path_change_does_not_touch_saved_password(self, save):
        self.assertTrue(self.api.save_settings("source", "target", "", False))
        save.assert_called_once_with("source", "target", "", False)

    def test_available_update_can_time_out_safely(self):
        self.api._set_update_status("available", None, {"target_version": "1.0.8"})
        status = self.api.cancel_update()
        self.assertEqual(status["state"], "warning")
        self.assertIn("沒有回應", status["message"])

    @patch("ui_bridge.os.startfile")
    @patch("ui_bridge.query")
    def test_both_file_selections_list_folder_without_opening_excel(self, reader, opener):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "source.xlsx").write_bytes(b"not opened")
            Path(directory, "target.xlsm").write_bytes(b"not opened")
            Path(directory, "~$locked.xlsx").write_bytes(b"ignored")
            Path(directory, "notes.txt").write_bytes(b"ignored")
            calls = []
            def dialog(_self, *args, **kwargs):
                calls.append((args, kwargs))
                return [directory]
            self.api._window = type("Window", (), {"create_file_dialog": dialog})()
            source = self.api.choose_excel_folder("source")
            target = self.api.choose_excel_folder("target")
            self.assertEqual(source, target)
            self.assertEqual(source["folder"], directory)
            self.assertEqual([file["name"] for file in source["files"]], ["source.xlsx", "target.xlsm"])
            self.assertEqual(calls[0], calls[1])
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][0][0], webview.FileDialog.FOLDER)
            reader.assert_not_called()
            opener.assert_not_called()

    @patch("ui_bridge.os.startfile")
    def test_target_opens_only_after_successful_write(self, opener):
        with tempfile.TemporaryDirectory() as directory:
            target = str(Path(directory) / "target.xlsx")
            Path(target).write_bytes(b"placeholder")
            with self.assertRaisesRegex(ValueError, "尚無完成寫入"):
                self.api.open_target(target)
            self.api._last_written_target = target
            self.assertTrue(self.api.open_target(target))
            opener.assert_called_once_with(target)
            with self.assertRaisesRegex(ValueError, "尚無完成寫入"):
                self.api.open_target(target)

    @patch("ui_bridge.query")
    @patch("ui_bridge.write")
    def test_stale_input_blocks_write_and_preserves_plan(self, writer, reader):
        reader.return_value = self.plan
        self.api.query("source", "target", "password", "C1232612001")
        with self.assertRaises(ValueError):
            self.api.write("source", "target", "password", "C1232612002")
        writer.assert_not_called()
        self.assertIs(self.api._plan, self.plan)

    @patch("ui_bridge.query")
    @patch("ui_bridge.write")
    def test_failed_write_preserves_plan(self, writer, reader):
        reader.return_value = self.plan
        writer.side_effect = RuntimeError("write failed")
        self.api.query("source", "target", "password", "C1232612001")
        with self.assertRaises(RuntimeError):
            self.api.write("source", "target", "password", "C1232612001")
        self.assertIs(self.api._plan, self.plan)

    @patch("ui_bridge.check_and_apply")
    def test_slow_update_check_does_not_block_ui_and_can_be_cancelled(self, checker):
        entered = threading.Event()
        release = threading.Event()

        def slow_check(_version, _status, _is_cancelled):
            entered.set()
            release.wait(2)
            return {"state": "current", "version": "1.0.3"}

        checker.side_effect = slow_check
        started = time.monotonic()
        self.assertEqual(self.api.check_updates()["state"], "checking")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertTrue(entered.wait(1))
        self.assertEqual(self.api.cancel_update()["state"], "warning")
        release.set()
        self.assertEqual(self.api.get_update_status()["state"], "warning")


if __name__ == "__main__":
    unittest.main()
