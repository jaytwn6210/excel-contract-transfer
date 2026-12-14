"""Check the independent local dashboard package without reading workbooks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ID = "JayTwn.ExcelContractTransferDashboard"
EXE = "ExcelContractTransferDashboard.exe"
FORBIDDEN_SUFFIXES = {".xlsx", ".xlsm", ".xls", ".csv", ".pdf"}


def verify(version: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Version must be major.minor.patch")
    release_dir = ROOT / "Releases" / "dashboard" / f"v{version}"
    msi = release_dir / "ExcelContractTransfer-QR code-win.msi"
    if not msi.is_file() or not msi.stat().st_size:
        raise ValueError("Dashboard MSI missing")
    if list(release_dir.glob("*Setup.exe")):
        raise ValueError("Dashboard Setup.exe should not be retained")

    feed = json.loads((release_dir / "releases.dashboard-win.json").read_text(encoding="utf-8"))
    assets = feed.get("Assets", [])
    if len(assets) != 1 or assets[0].get("Type") != "Full":
        raise ValueError("Dashboard feed must have one full package")
    asset = assets[0]
    if asset.get("PackageId") != PACKAGE_ID or asset.get("Version") != version:
        raise ValueError("Dashboard package identity mismatch")
    package = release_dir / asset["FileName"]
    if package.resolve().parent != release_dir.resolve() or not package.is_file():
        raise ValueError("Invalid dashboard package path")
    if package.stat().st_size != asset["Size"]:
        raise ValueError("Dashboard package size mismatch")
    if hashlib.sha256(package.read_bytes()).hexdigest().upper() != asset["SHA256"]:
        raise ValueError("Dashboard package checksum mismatch")

    with zipfile.ZipFile(package) as archive:
        names = archive.namelist()
        version_xml = ElementTree.fromstring(archive.read("lib/app/sq.version"))
        ns = {"v": "http://schemas.microsoft.com/packaging/2010/07/nuspec.xsd"}
        if version_xml.findtext("v:metadata/v:channel", namespaces=ns) != "dashboard-win":
            raise ValueError("Dashboard package update channel mismatch")
        if any(Path(name).suffix.lower() in FORBIDDEN_SUFFIXES for name in names):
            raise ValueError("Workbook or source document found in dashboard package")
        if f"lib/app/{EXE}" not in names:
            raise ValueError("Dashboard EXE missing from package")
        if not any(name.endswith("dashboard-ui/dist/index.html") for name in names):
            raise ValueError("Dashboard UI missing from package")
        if not any(name.endswith("PP-OCRv6_det_small.onnx") for name in names) or not any(
            name.endswith("PP-OCRv6_rec_small.onnx") for name in names
        ):
            raise ValueError("Bundled local OCR models missing from package")
        if any(name == "lib/app/ExcelContractTransfer.exe" for name in names):
            raise ValueError("Original EXE included in dashboard package")

    print(f"Verified independent dashboard v{version}: MSI, update feed, UI and workbook exclusion")


if __name__ == "__main__":
    verify(sys.argv[1])
