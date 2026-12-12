"""Validate a local Velopack release without opening any user workbook."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ID = "JayTwn.ExcelContractTransfer"
FORBIDDEN_SUFFIXES = {".xlsx", ".xlsm", ".xls", ".csv", ".pdf"}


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
    if forbidden:
        raise ValueError(f"User document types found in package: {forbidden}")

    print(f"Verified v{version}: Setup, feed, full package and document exclusion")


if __name__ == "__main__":
    verify(sys.argv[1])
