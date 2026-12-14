"""Verify dashboard isolation while reusing the original Excel bridge."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dashboard_api import DashboardApi
import dashboard_settings
from ui_bridge import DesktopApi


class DashboardTest(unittest.TestCase):
    def test_bridge_reuses_excel_operations_and_uses_dashboard_channel(self):
        api = DashboardApi("1.0.0")
        self.assertIsInstance(api, DesktopApi)
        self.assertIs(DashboardApi.check_updates, DesktopApi.check_updates)
        with patch("dashboard_api.check_and_apply", return_value={"state": "current", "version": "1.0.0"}) as updater:
            api._run_update()
            self.assertEqual(api.get_update_status(), {"state": "current", "version": "1.0.0"})
            self.assertEqual(updater.call_args.kwargs["channel"], "dashboard-win")

    def test_settings_are_separate_and_whitelisted(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            api = DashboardApi("1.0.0")
            with patch("dashboard_settings.win32cred.CredWrite") as writer:
                self.assertTrue(api.save_settings("source.xlsx", "target.xlsx", "secret"))
            path = Path(directory, "JayTwn", "ExcelContractTransferDashboard", "settings.json")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {
                "source": "source.xlsx", "target": "target.xlsx",
            })
            self.assertEqual(writer.call_args.args[0]["TargetName"], dashboard_settings.CREDENTIAL_TARGET)
            self.assertNotIn("secret", path.read_text(encoding="utf-8"))
            self.assertFalse(Path(directory, "JayTwn", "ExcelContractTransfer", "settings.json").exists())


if __name__ == "__main__":
    unittest.main()
