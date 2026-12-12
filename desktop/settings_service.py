"""Persist workbook paths separately from the Windows user credential."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pywintypes
import win32cred


CREDENTIAL_TARGET = "JayTwn.ExcelContractTransfer/source-password"


def _settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise RuntimeError("無法找到 Windows 使用者設定資料夾。")
    return Path(appdata) / "JayTwn" / "ExcelContractTransfer" / "settings.json"


def _read_password() -> str:
    try:
        blob = win32cred.CredRead(CREDENTIAL_TARGET, win32cred.CRED_TYPE_GENERIC)["CredentialBlob"]
    except pywintypes.error as exc:
        if exc.winerror == 1168:  # Credential not found.
            return ""
        raise
    return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)


def load_settings() -> dict[str, str]:
    path = _settings_path()
    if path.is_file():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or not all(isinstance(saved.get(key), str) for key in ("source", "target")):
                raise ValueError
        except (OSError, ValueError) as exc:
            raise ValueError("已儲存的檔案設定無法讀取，請重新設定。") from exc
    else:
        saved = {"source": "", "target": ""}
    return {"source": saved["source"], "target": saved["target"], "password": _read_password()}


def save_settings(source: str, target: str, password: str) -> None:
    if not all(isinstance(value, str) for value in (source, target, password)):
        raise ValueError("設定內容格式不正確。")
    if len(password.encode("utf-16-le")) > 2560:
        raise ValueError("來源密碼超過 Windows 憑證保管區的長度限制。")

    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if password:
        win32cred.CredWrite({
            "Type": win32cred.CRED_TYPE_GENERIC,
            "TargetName": CREDENTIAL_TARGET,
            "UserName": "ExcelContractTransfer",
            "CredentialBlob": password,
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
        }, 0)
    else:
        try:
            win32cred.CredDelete(CREDENTIAL_TARGET, win32cred.CRED_TYPE_GENERIC)
        except pywintypes.error as exc:
            if exc.winerror != 1168:
                raise

    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({"source": source, "target": target}, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
