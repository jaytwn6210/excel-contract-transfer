"""Bridge keeps plans in memory and refuses stale writes."""

import unittest
from unittest.mock import patch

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

    @patch("ui_bridge.query")
    def test_file_selection_only_returns_path(self, reader):
        self.api.window = type("Window", (), {"create_file_dialog": lambda _self, *_args, **_kwargs: ["D:/source.xlsx"]})()
        self.assertEqual(self.api.choose_file("source"), "D:/source.xlsx")
        reader.assert_not_called()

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


if __name__ == "__main__":
    unittest.main()
