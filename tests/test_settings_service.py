"""Persist only selected paths in JSON and the password in Windows credentials."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from settings_service import CREDENTIAL_TARGET, load_settings, save_settings


class SettingsServiceTest(unittest.TestCase):
    def test_paths_and_password_survive_restart_without_plaintext_password(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            with patch("settings_service.win32cred.CredWrite") as write_credential:
                save_settings(r"Z:\source.xlsx", r"Z:\target.xlsx", "example-secret")
            settings_file = Path(directory, "JayTwn", "ExcelContractTransfer", "settings.json")
            self.assertEqual(json.loads(settings_file.read_text(encoding="utf-8")), {
                "source": r"Z:\source.xlsx", "target": r"Z:\target.xlsx",
            })
            self.assertNotIn("example-secret", settings_file.read_text(encoding="utf-8"))
            self.assertEqual(write_credential.call_args.args[0]["TargetName"], CREDENTIAL_TARGET)
            self.assertEqual(write_credential.call_args.args[0]["CredentialBlob"], "example-secret")
            with patch("settings_service.win32cred.CredRead", return_value={"CredentialBlob": "example-secret".encode("utf-16-le")}):
                self.assertEqual(load_settings(), {
                    "source": r"Z:\source.xlsx", "target": r"Z:\target.xlsx", "password": "example-secret",
                })

    def test_failed_credential_update_keeps_existing_paths(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            with patch("settings_service.win32cred.CredWrite"):
                save_settings("old-source", "old-target", "old-password")
            with patch("settings_service.win32cred.CredWrite", side_effect=OSError("credential unavailable")):
                with self.assertRaisesRegex(OSError, "credential unavailable"):
                    save_settings("new-source", "new-target", "new-password")
            settings_file = Path(directory, "JayTwn", "ExcelContractTransfer", "settings.json")
            self.assertEqual(json.loads(settings_file.read_text(encoding="utf-8")), {
                "source": "old-source", "target": "old-target",
            })


if __name__ == "__main__":
    unittest.main()
