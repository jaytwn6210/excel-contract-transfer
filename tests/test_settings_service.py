"""Persist only selected paths in JSON and the password in Windows credentials."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pywintypes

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

    def test_unavailable_credential_manager_uses_encrypted_fallback(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            unavailable = pywintypes.error(1312, "CredWrite", "No logon session")
            with patch("settings_service.win32cred.CredWrite", side_effect=unavailable):
                save_settings("new-source", "new-target", "new-password")
            settings_file = Path(directory, "JayTwn", "ExcelContractTransfer", "settings.json")
            self.assertEqual(json.loads(settings_file.read_text(encoding="utf-8")), {
                "source": "new-source", "target": "new-target",
            })
            fallback = settings_file.with_name("password.dpapi")
            self.assertTrue(fallback.is_file())
            self.assertNotIn(b"new-password", fallback.read_bytes())
            with patch("settings_service.win32cred.CredRead", side_effect=unavailable):
                self.assertEqual(load_settings(), {
                    "source": "new-source", "target": "new-target", "password": "new-password",
                })

    def test_paths_load_even_when_credential_service_is_unavailable(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            with patch("settings_service.win32cred.CredWrite"):
                save_settings("source", "target", "password")
            unavailable = pywintypes.error(1312, "CredRead", "No logon session")
            with patch("settings_service.win32cred.CredRead", side_effect=unavailable):
                self.assertEqual(load_settings(), {"source": "source", "target": "target", "password": ""})

    def test_paths_load_when_packaged_credential_dependency_is_missing(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            with patch("settings_service.win32cred.CredWrite"):
                save_settings("source", "target", "password")
            with patch("settings_service.win32cred.CredRead", side_effect=ModuleNotFoundError("win32timezone")):
                self.assertEqual(load_settings(), {"source": "source", "target": "target", "password": ""})

    def test_paths_only_edit_does_not_clear_existing_password(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            unavailable = pywintypes.error(1312, "CredWrite", "No logon session")
            with patch("settings_service.win32cred.CredWrite", side_effect=unavailable):
                save_settings("old-source", "old-target", "saved-password")
            with patch("settings_service.win32cred.CredWrite") as writer, patch("settings_service.win32cred.CredDelete") as deleter:
                save_settings("new-source", "new-target", "", update_password=False)
            writer.assert_not_called()
            deleter.assert_not_called()
            self.assertEqual(load_settings()["password"], "saved-password")

    def test_explicit_password_clear_overrides_unavailable_credential(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"APPDATA": directory}):
            unavailable = pywintypes.error(1312, "CredDelete", "No logon session")
            with patch("settings_service.win32cred.CredDelete", side_effect=unavailable):
                save_settings("source", "target", "")
            with patch("settings_service.win32cred.CredRead", return_value={"CredentialBlob": "old-secret"}):
                self.assertEqual(load_settings()["password"], "")

    def test_encrypted_fallback_survives_new_process(self):
        test_root = Path(__file__).resolve().parents[1] / ".tmp-test"
        test_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as directory:
            environment = os.environ.copy()
            environment["APPDATA"] = directory
            save_code = """import pywintypes
from unittest.mock import patch
from settings_service import save_settings
with patch('settings_service.win32cred.CredWrite', side_effect=pywintypes.error(1312, 'CredWrite', 'unavailable')):
    save_settings('source.xlsx', 'target.xlsx', 'example-secret')
"""
            load_code = """import pywintypes
from unittest.mock import patch
from settings_service import load_settings
with patch('settings_service.win32cred.CredRead', side_effect=pywintypes.error(1312, 'CredRead', 'unavailable')):
    assert load_settings() == {'source': 'source.xlsx', 'target': 'target.xlsx', 'password': 'example-secret'}
"""
            for code in (save_code, load_code):
                completed = subprocess.run([sys.executable, "-c", code], env=environment, capture_output=True, text=True, check=False)
                self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
