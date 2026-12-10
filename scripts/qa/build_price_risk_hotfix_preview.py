"""Build a narrowly scoped, verifiable Price Risk patch for AIP PREVIEW only.

The resulting archive is compatible with scripts/qa/apply_preview_patch.py.
Only the patched master reader and two read-only diagnostic files may change.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.qa.apply_preview_patch import verify_payload

PATCH_FILES = (
    "src/aip/product/configured/readers/institutional_portfolio_master_reader.py",
    "scripts/qa/verify_price_risk_cutoffs.py",
    "scripts/qa/verify_price_risk_cutoffs.cmd",
)
UPDATER = "scripts/qa/apply_preview_patch.py"
INSTALLER = "scripts/qa/preview_patch_installer.cmd"


def build(root: Path, destination: Path, *, source_sha: str) -> dict[str, object]:
    """Build and verify a three-file PREVIEW archive; never include private data."""
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("invalid source commit")

    root = root.resolve()
    payload: dict[str, bytes] = {}
    manifest_files: list[dict[str, object]] = []
    for name in PATCH_FILES:
        source = root / name
        if source.is_symlink() or not source.is_file():
            raise ValueError("expected tracked source is missing or linked")
        data = source.read_bytes()
        payload[f"payload/{name}"] = data
        manifest_files.append(
            {
                "path": name,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )

    installer_source = root / INSTALLER
    updater_source = root / UPDATER
    for source in (installer_source, updater_source):
        if source.is_symlink() or not source.is_file():
            raise ValueError("preview installer resources missing")

    manifest = {
        "format": "aip-v451-preview-patch-v1",
        "repository": "vernan2020/AIP-Enterprise",
        "source_sha": source_sha,
        "target_name": "AIP-V451-PREVIEW",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "files": manifest_files,
    }
    archive_files = {
        **payload,
        "manifest.json": (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode(
            "utf-8"
        ),
        "INSTALAR_PREVIEW.cmd": installer_source.read_bytes(),
        "tools/apply_preview_patch.py": updater_source.read_bytes(),
        "LEEME.txt": (
            "AIP RIESGO DE PRECIO - PARCHE EXCLUSIVO PREVIEW\r\n"
            "Contiene unicamente lector Maestro y diagnostico de octubre/noviembre.\r\n"
            "No contiene ni solicita archivos institucionales.\r\n"
            "Cierre AIP PREVIEW antes de instalar.\r\n"
            "Primero ejecute INSTALAR_PREVIEW.cmd --dry-run.\r\n"
            "Si verifica correctamente, ejecute INSTALAR_PREVIEW.cmd.\r\n"
            "El instalador guarda respaldos en PREVIEW/.aip-preview-backups.\r\n"
            "Despues ejecute scripts\\qa\\verify_price_risk_cutoffs.cmd desde PREVIEW.\r\n"
            "Nunca ejecute el instalador sobre el release certificado.\r\n"
        ).encode("utf-8"),
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w") as archive:
        for name, data in sorted(archive_files.items()):
            entry = zipfile.ZipInfo(name, date_time=(2026, 10, 14, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)

    # Use the production patch verifier in an isolated temporary extraction.
    with TemporaryDirectory(prefix="aip-var-hotfix-") as temporary:
        extracted = Path(temporary)
        with zipfile.ZipFile(destination) as archive:
            archive.extractall(extracted)
        verified_manifest, verified_files = verify_payload(extracted)
        if verified_manifest["source_sha"] != source_sha or {
            relative.as_posix() for relative, _ in verified_files
        } != set(PATCH_FILES):
            raise ValueError("unexpected patch payload")

    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix(destination.suffix + ".sha256").write_text(
        f"{digest}  {destination.name}\n", encoding="ascii"
    )
    return {"source_sha": source_sha, "files": len(PATCH_FILES), "sha256": digest}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()
    print(json.dumps(build(root, args.output, source_sha=sha), sort_keys=True))


if __name__ == "__main__":
    main()
