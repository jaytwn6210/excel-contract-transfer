"""Persist workbook paths separately from the Windows user credential."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pywintypes
import win32cred
import win32crypt


CREDENTIAL_TARGET = "JayTwn.ExcelContractTransfer/source-password"
_FALLBACK_HEADER = b"ECT1"
_MACHINE_PROTECTION = 4  # CRYPTPROTECT_LOCAL_MACHINE


def _settings_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise RuntimeError("無法找到 Windows 使用者設定資料夾。")
    return Path(appdata) / "JayTwn" / "ExcelContractTransfer" / "settings.json"


def _password_path() -> Path:
    return _settings_path().with_name("password.dpapi")


def _atomic_write_password(data: bytes) -> None:
    path = _password_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _read_fallback_password() -> str | None:
    path = _password_path()
    if not path.is_file():
        return None
    try:
        data = path.read_bytes()
        if data == _FALLBACK_HEADER + b"E":
            return ""  # Password was deliberately cleared while credentials were unavailable.
        if not data.startswith(_FALLBACK_HEADER) or data[4:5] not in (b"U", b"M"):
            return None
        flags = _MACHINE_PROTECTION if data[4:5] == b"M" else 0
        return win32crypt.CryptUnprotectData(data[5:], None, None, None, flags)[1].decode("utf-8")
    except (OSError, UnicodeError, pywintypes.error):
        return None


def _write_fallback_password(password: str) -> None:
    raw = password.encode("utf-8")
    try:
        encrypted = win32crypt.CryptProtectData(raw, "ExcelContractTransfer", None, None, None, 0)
        scope = b"U"
    except pywintypes.error:
        encrypted = win32crypt.CryptProtectData(raw, "ExcelContractTransfer", None, None, None, _MACHINE_PROTECTION)
        scope = b"M"
    _atomic_write_password(_FALLBACK_HEADER + scope + encrypted)


def _read_password() -> str:
    fallback = _read_fallback_password()
    if fallback is not None:
        return fallback
    try:
        blob = win32cred.CredRead(CREDENTIAL_TARGET, win32cred.CRED_TYPE_GENERIC)["CredentialBlob"]
    except pywintypes.error as exc:
        if exc.winerror == 1168:  # Credential not found.
            return ""
        return ""  # Credential service failure must not hide saved workbook paths.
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


def save_settings(source: str, target: str, password: str, update_password: bool = True) -> None:
    if not all(isinstance(value, str) for value in (source, target, password)):
        raise ValueError("設定內容格式不正確。")
    if len(password.encode("utf-16-le")) > 2560:
        raise ValueError("來源密碼超過 Windows 憑證保管區的長度限制。")

    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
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

    if not update_password:
        return
    if password:
        try:
            win32cred.CredWrite({
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": CREDENTIAL_TARGET,
                "UserName": "ExcelContractTransfer",
                "CredentialBlob": password,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            }, 0)
        except pywintypes.error:
            _write_fallback_password(password)
        else:
            try:
                _password_path().unlink(missing_ok=True)
            except OSError:
                _write_fallback_password(password)
    else:
        try:
            win32cred.CredDelete(CREDENTIAL_TARGET, win32cred.CRED_TYPE_GENERIC)
        except pywintypes.error as exc:
            if exc.winerror != 1168:
                _atomic_write_password(_FALLBACK_HEADER + b"E")
            else:
                _password_path().unlink(missing_ok=True)
        else:
            _password_path().unlink(missing_ok=True)
