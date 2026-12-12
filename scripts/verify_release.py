"""Validate a local Velopack release without opening any user workbook."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zipfile

import pefile


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ID = "JayTwn.ExcelContractTransfer"
FORBIDDEN_SUFFIXES = {".xlsx", ".xlsm", ".xls", ".csv", ".pdf"}


def _icon_images(icon: bytes) -> set[str]:
    count = struct.unpack_from("<H", icon, 4)[0]
    images = set()
    for index in range(count):
        size, offset = struct.unpack_from("<II", icon, 6 + index * 16 + 8)
        images.add(hashlib.sha256(icon[offset:offset + size]).hexdigest())
    return images


def _executable_icon_images(executable: bytes) -> set[str]:
    pe = pefile.PE(data=executable)
    images = set()
    for kind in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if kind.id != 3:  # RT_ICON
            continue
        for name in kind.directory.entries:
            for language in name.directory.entries:
                data = language.data.struct
                images.add(hashlib.sha256(pe.get_data(data.OffsetToData, data.Size)).hexdigest())
    return images


def verify(version: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Version must be major.minor.patch")
    release_dir = (ROOT / "Releases" / f"v{version}").resolve(strict=True)
    if release_dir.parent != (ROOT / "Releases").resolve(strict=True):
        raise ValueError("Release directory escaped the project")

    setup = release_dir / f"{PACKAGE_ID}-win-Setup.exe"
    if not setup.is_file() or setup.stat().st_size == 0:
        raise ValueError("Missing Setup.exe")

    feed = json.loads((release_dir / "releases.win.json").read_text(encoding="utf-8"))
    assets = feed.get("Assets", [])
    if len(assets) != 1 or assets[0].get("Type") != "Full":
        raise ValueError("Release feed must contain one full package")
    asset = assets[0]
    if asset.get("PackageId") != PACKAGE_ID or asset.get("Version") != version:
        raise ValueError("Package ID or version mismatch")
    package = release_dir / asset["FileName"]
    if package.parent.resolve() != release_dir or not package.is_file():
        raise ValueError("Invalid package path")
    if package.stat().st_size != asset["Size"]:
        raise ValueError("Package size mismatch")
    if hashlib.sha256(package.read_bytes()).hexdigest().upper() != asset["SHA256"]:
        raise ValueError("Package checksum mismatch")

    with zipfile.ZipFile(package) as archive:
        forbidden = [
            name for name in archive.namelist()
            if Path(name).suffix.lower() in FORBIDDEN_SUFFIXES
        ]
        expected_icon = (ROOT / "installer" / "Excel_Data_Extractor_Color.ico").read_bytes()
        if archive.read("setup.ico") != expected_icon:
            raise ValueError("Setup icon differs from the requested app icon")
        icon_images = _icon_images(expected_icon)
        for name in ("lib/app/ExcelContractTransfer.exe", "lib/app/Excel Contract Transfer_ExecutionStub.exe"):
            if not icon_images.issubset(_executable_icon_images(archive.read(name))):
                raise ValueError(f"Executable icon differs from the requested app icon: {name}")
    if forbidden:
        raise ValueError(f"User document types found in package: {forbidden}")

    print(f"Verified v{version}: Setup, feed, desktop shortcut executable icon and document exclusion")


if __name__ == "__main__":
    verify(sys.argv[1])
