#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREENSHOTS = ROOT / "docs" / "screenshots"
RECORDINGS = ROOT / "demo" / "recordings"
OUTPUT = ROOT / "artifacts" / "media-manifest.json"
REQUIRED_SCREENSHOT_STEMS = {
    "tracedrill-workbench",
    "signoz-trace",
    "signoz-dashboard",
    "signoz-alert",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def media_files(directory: Path, suffixes: set[str]) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(path for path in directory.iterdir() if path.is_file() and path.suffix.lower() in suffixes)


def main() -> int:
    parser = argparse.ArgumentParser(description="Checksum final TraceDrill screenshots and recordings.")
    parser.add_argument("--allow-missing", action="store_true")
    args = parser.parse_args()

    screenshots = media_files(SCREENSHOTS, {".png", ".jpg", ".jpeg", ".webp"})
    recordings = media_files(RECORDINGS, {".mp4", ".webm", ".mkv", ".mov"})
    screenshot_stems = {path.stem for path in screenshots}
    missing = sorted(REQUIRED_SCREENSHOT_STEMS - screenshot_stems)
    files = screenshots + recordings
    payload = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "complete" if not missing and recordings else "incomplete",
        "missing_screenshots": missing,
        "recording_present": bool(recordings),
        "files": {
            str(path.relative_to(ROOT)): {"sha256": sha256(path), "bytes": path.stat().st_size}
            for path in files
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["status"] == "complete" or args.allow_missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
