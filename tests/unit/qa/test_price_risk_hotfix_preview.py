"""Synthetic checks for the three-file, PREVIEW-only VeR hotfix archive."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from scripts.qa import apply_preview_patch
from scripts.qa.build_price_risk_hotfix_preview import (
    INSTALLER,
    PATCH_FILES,
    UPDATER,
    build,
)

DUMMY_SHA = "a" * 40


def _synthetic_tree(root: Path) -> None:
    for name in PATCH_FILES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"synthetic {name}\n", encoding="utf-8")

    installer = root / INSTALLER
    installer.parent.mkdir(parents=True, exist_ok=True)
    installer.write_text("@echo off\n", encoding="ascii")

    updater = root / UPDATER
    updater.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(apply_preview_patch.__file__), updater)


def test_minimal_hotfix_reuses_verified_installer_and_backs_up_local_reader(tmp_path):
    root = tmp_path / "repository"
    _synthetic_tree(root)
    zip_path = tmp_path / "hotfix.zip"
    outcome = build(root, zip_path, source_sha=DUMMY_SHA)
    assert outcome["files"] == 3
    assert zip_path.with_suffix(".zip.sha256").exists()

    package = tmp_path / "extracted"
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(package)
    manifest, entries = apply_preview_patch.verify_payload(package)
    assert manifest["source_sha"] == DUMMY_SHA
    assert {relative.as_posix() for relative, _ in entries} == set(PATCH_FILES)

    preview = tmp_path / "AIP-V451-PREVIEW"
    (preview / "src/aip").mkdir(parents=True)
    (preview / "run_aip_ux_preview.cmd").write_text("@echo off\n", encoding="ascii")
    reader = preview / PATCH_FILES[0]
    reader.parent.mkdir(parents=True)
    reader.write_text("preexisting local code\n", encoding="utf-8")
    private = preview / "config/runtime.local.cmd"
    private.parent.mkdir()
    private.write_text("private synthetic setting\n", encoding="utf-8")

    check = apply_preview_patch.install(package, preview, dry_run=True)
    assert check["status"] == "verified_only"
    assert reader.read_text(encoding="utf-8") == "preexisting local code\n"

    result = apply_preview_patch.install(package, preview)
    assert result["status"] == "applied"
    assert reader.read_text(encoding="utf-8").startswith("synthetic")
    assert private.read_text(encoding="utf-8") == "private synthetic setting\n"
    for name in PATCH_FILES[1:]:
        assert (preview / name).is_file()
    backup = Path(result["backup"])
    assert (
        (backup / PATCH_FILES[0]).read_text(encoding="utf-8")
        == "preexisting local code\n"
    )
    restore = json.loads((backup / "RESTORE_MANIFEST.json").read_text(encoding="utf-8"))
    assert restore["source_sha"] == DUMMY_SHA
    assert len(restore["new_files"]) == 2
