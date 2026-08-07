#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {
    ".git",
    ".venv",
    "node_modules",
    "dist",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".tracedrill",
}
EXCLUDED_SUFFIXES = {".pyc", ".db", ".zip", ".sha256", ".tsbuildinfo"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def include(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    if EXCLUDED_PARTS.intersection(relative.parts):
        return False
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return False
    if relative.parts[:2] == ("apps", "web") and "dist" in relative.parts:
        return False
    return path.is_file()


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a clean TraceDrill submission archive.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "release")
    parser.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="Build a release candidate even when the strict submission doctor reports blockers.",
    )
    args = parser.parse_args()

    doctor = [sys.executable, str(ROOT / "scripts" / "submission-doctor.py")]
    if args.allow_incomplete:
        doctor.append("--allow-incomplete")
    result = subprocess.run(doctor, cwd=ROOT, check=False)
    if result.returncode != 0:
        print("Submission package blocked. Resolve the doctor failures first.", file=sys.stderr)
        return result.returncode

    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    archive = output / "tracedrill-submission.zip"
    files = sorted(path for path in ROOT.rglob("*") if include(path))
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as handle:
        for path in files:
            handle.write(path, Path("tracedrill") / path.relative_to(ROOT))

    checksum = sha256(archive)
    (output / "tracedrill-submission.zip.sha256").write_text(
        f"{checksum}  {archive.name}\n"
    )
    manifest = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "archive": archive.name,
        "sha256": checksum,
        "file_count": len(files),
        "bytes": archive.stat().st_size,
        "strict": not args.allow_incomplete,
    }
    (output / "release-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
