"""Generate PyInstaller VERSIONINFO while keeping creator identity fixed."""

import argparse
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

CREATOR = "李家榮（LEE CHIA JUNG）"
CREATED_DATE = "2026-12-13"
COPYRIGHT = "© LEE CHIA JUNG. All rights reserved."


def create(version: str, product: str, executable: str) -> VSVersionInfo:
    parts = version.split(".")
    if not 1 <= len(parts) <= 4 or any(not x.isdigit() or int(x) > 65535 for x in parts):
        raise ValueError(f"Windows file version must have 1–4 numeric parts: {version}")
    numbers = tuple(map(int, parts)) + (0,) * (4 - len(parts))
    strings = [
        StringStruct("Comments", f"Creator: {CREATOR}; Created Date: {CREATED_DATE}"),
        StringStruct("LegalCopyright", COPYRIGHT),
        StringStruct("FileDescription", product),
        StringStruct("ProductName", product),
        StringStruct("FileVersion", version),
        StringStruct("ProductVersion", version),
        StringStruct("InternalName", executable.removesuffix(".exe")),
        StringStruct("OriginalFilename", executable),
    ]
    return VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=numbers,
            prodvers=numbers,
            mask=0x3F,
            flags=0,
            OS=0x40004,
            fileType=1,
            subtype=0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo([StringTable("040904B0", strings)]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )


def write_version_file(version: str, product: str, executable: str, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(str(create(version, product, executable)), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("product")
    parser.add_argument("executable")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_version_file(args.version, args.product, args.executable, args.output)
