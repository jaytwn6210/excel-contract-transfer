"""Startup update behavior without contacting GitHub or the company network."""

import os
import unittest
from unittest.mock import MagicMock, patch

from update_service import GITHUB_REPO_URL, check_and_apply


class UpdateServiceTest(unittest.TestCase):
    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    @patch("velopack.GithubSource")
    @patch("velopack.UpdateManager")
    def test_public_github_feed_and_current_version(self, manager_type, source_type):
        manager_type.return_value.get_current_version.return_value = "1.0.5"
        manager_type.return_value.check_for_updates.return_value = None
        result = check_and_apply("1.0.5")
        self.assertEqual(result["state"], "current")
        source_type.assert_called_once_with(GITHUB_REPO_URL, prerelease=False)
        manager_type.assert_called_once_with(source_type.return_value)

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    @patch("update_service.time.sleep")
    @patch("velopack.GithubSource")
    @patch("velopack.UpdateManager")
    def test_available_update_downloads_and_restarts(self, manager_type, _source_type, _sleep):
        manager = manager_type.return_value
        manager.get_current_version.return_value = "1.0.5"
        update = MagicMock()
        update.TargetFullRelease.Version = "1.0.8"
        update.TargetFullRelease.Size = 20_000_000
        manager.check_for_updates.return_value = update
        states = []
        manager.download_updates.side_effect = lambda _update, progress_callback: progress_callback(42)
        result = check_and_apply("1.0.5", lambda state, percent, detail: states.append((state, percent, detail)))
        self.assertEqual(result["state"], "restarting")
        self.assertEqual([state for state, _, _ in states], ["checking", "available", "downloading", "downloading", "installing"])
        self.assertEqual(states[1][2], {"target_version": "1.0.8", "total_bytes": 20_000_000})
        self.assertEqual(states[3][2]["downloaded_bytes"], 8_400_000)
        manager.apply_updates_and_restart.assert_called_once_with(update)

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    @patch("velopack.UpdateManager")
    def test_connection_failure_keeps_current_version(self, manager_type):
        manager_type.return_value.get_current_version.return_value = "1.0.5"
        manager_type.return_value.check_for_updates.side_effect = OSError("GitHub unavailable")
        result = check_and_apply("1.0.5")
        self.assertEqual(result["state"], "warning")
        self.assertIn("GitHub unavailable", result["message"])

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    @patch("update_service.time.sleep")
    @patch("velopack.UpdateManager")
    def test_download_failure_does_not_apply_update(self, manager_type, _sleep):
        manager = manager_type.return_value
        manager.get_current_version.return_value = "1.0.5"
        manager.check_for_updates.return_value = MagicMock()
        manager.download_updates.side_effect = OSError("download interrupted")
        result = check_and_apply("1.0.5")
        self.assertEqual(result["state"], "warning")
        self.assertIn("download interrupted", result["message"])
        manager.apply_updates_and_restart.assert_not_called()

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    @patch("update_service.time.sleep")
    @patch("velopack.UpdateManager")
    def test_cancelled_available_update_does_not_download(self, manager_type, _sleep):
        manager = manager_type.return_value
        manager.get_current_version.return_value = "1.0.7"
        manager.check_for_updates.return_value = MagicMock()
        cancellation_checks = iter([False, True])
        result = check_and_apply("1.0.7", is_cancelled=lambda: next(cancellation_checks))
        self.assertEqual(result["state"], "warning")
        self.assertIn("逾時", result["message"])
        manager.download_updates.assert_not_called()

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    @patch("velopack.UpdateManager")
    def test_timed_out_check_does_not_download_or_restart(self, manager_type):
        manager = manager_type.return_value
        manager.get_current_version.return_value = "1.0.6"
        manager.check_for_updates.return_value = MagicMock()
        result = check_and_apply("1.0.6", is_cancelled=lambda: True)
        self.assertEqual(result["state"], "warning")
        manager.download_updates.assert_not_called()
        manager.apply_updates_and_restart.assert_not_called()

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {"EXCEL_CONTRACT_UPDATE_SOURCE": "D:\\feed"}, clear=True)
    @patch("update_service.Path.is_dir", return_value=True)
    @patch("velopack.GithubSource")
    @patch("velopack.UpdateManager")
    def test_local_feed_override(self, manager_type, source_type, _is_dir):
        manager_type.return_value.get_current_version.return_value = "1.0.5"
        manager_type.return_value.check_for_updates.return_value = None
        self.assertEqual(check_and_apply("1.0.5")["state"], "current")
        manager_type.assert_called_once_with("D:\\feed")
        source_type.assert_not_called()

    @patch("update_service.sys.frozen", True, create=True)
    @patch.dict(os.environ, {}, clear=True)
    @patch("velopack.UpdateOptions")
    @patch("velopack.UpdateManager")
    def test_dashboard_channel_is_explicit_and_separate(self, manager_type, options_type):
        manager_type.return_value.get_current_version.return_value = "1.1.6"
        manager_type.return_value.check_for_updates.return_value = None
        self.assertEqual(check_and_apply("1.1.6", channel="dashboard-win")["state"], "current")
        options_type.assert_called_once_with(False, 10, "dashboard-win")
        self.assertIs(manager_type.call_args.args[1], options_type.return_value)


if __name__ == "__main__":
    unittest.main()
