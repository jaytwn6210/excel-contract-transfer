"""Startup update behavior without contacting the company network."""

import os
import unittest
from unittest.mock import MagicMock, patch

from update_service import check_and_apply


class UpdateServiceTest(unittest.TestCase):
    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    def test_missing_feed_keeps_current_version(self):
        result = check_and_apply("1.0.3")
        self.assertEqual(result["state"], "warning")
        self.assertEqual(result["version"], "1.0.3")

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {"EXCEL_CONTRACT_UPDATE_SOURCE": "D:\\feed"})
    @patch("update_service.Path.is_dir", return_value=True)
    @patch("velopack.UpdateManager")
    def test_available_update_downloads_and_restarts(self, manager_type, _is_dir):
        manager = manager_type.return_value
        manager.get_current_version.return_value = "1.0.3"
        update = MagicMock()
        manager.check_for_updates.return_value = update
        result = check_and_apply("1.0.3")
        self.assertEqual(result["state"], "restarting")
        manager.download_updates.assert_called_once_with(update)
        manager.apply_updates_and_restart.assert_called_once_with(update)

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {"EXCEL_CONTRACT_UPDATE_SOURCE": "D:\\feed"})
    @patch("update_service.Path.is_dir", return_value=True)
    @patch("velopack.UpdateManager")
    def test_update_failure_keeps_current_version(self, manager_type, _is_dir):
        manager_type.return_value.get_current_version.return_value = "1.0.3"
        manager_type.return_value.check_for_updates.side_effect = OSError("feed unavailable")
        result = check_and_apply("1.0.3")
        self.assertEqual(result["state"], "warning")
        self.assertIn("feed unavailable", result["message"])


if __name__ == "__main__":
    unittest.main()
