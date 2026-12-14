#!/usr/bin/env python3
"""
生成済みの Wave 2 MP3 を GitHub Releases (audio-v2) へ一括アップロードし、
languages.json と youtube_upload_pack.md を同期するユーティリティ。

使い方:
  python3 scripts/sync_wave2_releases.py           # 未アップロードの生成済みMP3をすべてアップロード＆同期
  python3 scripts/sync_wave2_releases.py --push    # 上記に加えて変更があれば git commit & push まで実行
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_DIR = Path("/Users/arasuke/AntigravityProjects/01_プロジェクト/world-daily-app")
SYNC_ROOT = Path("/Users/arasuke/Sync/AntigravityProjects/world-daily-app")
LANGUAGES_JSON = PROJECT_DIR / "data" / "languages.json"
PIPELINE_SCRIPT = PROJECT_DIR / "scripts" / "run_wave2_pipeline.py"
REPO = "bijinkoku/world-daily-app"
TAG = "audio-v2"


def get_existing_release_assets() -> set[str]:
    res = subprocess.run(
        ["gh", "release", "view", TAG, "--repo", REPO, "--json", "assets", "--jq", ".assets[].name"],
        capture_output=True, text=True, check=True,
    )
    return {line.strip() for line in res.stdout.splitlines() if line.strip()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--push", action="store_true", help="Commit and push languages.json updates if changed")
    parser.add_argument("--force", action="store_true", help="Re-upload even if asset already exists in release")
    args = parser.parse_args()

    # 1. Sync measured durations/sizes & youtube_upload_pack.md
    subprocess.run([sys.executable, str(PIPELINE_SCRIPT), "--sync-only"], check=True)

    # 2. Check existing assets on GitHub Release
    existing = get_existing_release_assets()
    lang_data = json.loads(LANGUAGES_JSON.read_text(encoding="utf-8"))

    to_upload: list[tuple[Path, str]] = []
    for lang in lang_data["languages"]:
        lid = lang["id"]
        tracks = lang.get("mp3", {}).get("tracks", [])
        if not tracks:
            continue
        asset_name = tracks[0].get("filename")
        if not asset_name:
            continue
        if not args.force and asset_name in existing:
            continue
        src_mp3 = SYNC_ROOT / lid / "audio-daily" / "00_daily_phrases_all_90.mp3"
        if not src_mp3.exists():
            src_mp3 = SYNC_ROOT / lid / "audio-daily" / "00_daily_phrases_all_80.mp3"
        if src_mp3.exists() and src_mp3.stat().st_size > 1_000_000:
            to_upload.append((src_mp3, asset_name))

    if to_upload:
        print(f"[RELEASE] Uploading {len(to_upload)} MP3 assets to {REPO} ({TAG})...", flush=True)
        with tempfile.TemporaryDirectory(prefix="wave2_release_") as tmpdir:
            tmp_files = []
            for src, asset_name in to_upload:
                dst = Path(tmpdir) / asset_name
                shutil.copy2(src, dst)
                tmp_files.append(str(dst))
                print(f"  + {asset_name} ({src.stat().st_size / (1024*1024):.1f} MB)", flush=True)
            subprocess.run(
                ["gh", "release", "upload", TAG, *tmp_files, "--repo", REPO, "--clobber"],
                check=True,
            )
        print("[RELEASE] Upload completed!", flush=True)
    else:
        print("[RELEASE] All generated MP3s are already uploaded to audio-v2.", flush=True)

    if args.push:
        status = subprocess.run(
            ["git", "-C", str(PROJECT_DIR), "status", "--porcelain", "data/languages.json"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        if status:
            subprocess.run(["git", "-C", str(PROJECT_DIR), "add", "data/languages.json"], check=True)
            subprocess.run(
                ["git", "-C", str(PROJECT_DIR), "commit", "-m", "Update Wave 2 MP3 durations and sizes"],
                check=True,
            )
            subprocess.run(["git", "-C", str(PROJECT_DIR), "push", "origin", "main"], check=True)
            print("[GIT] Committed and pushed data/languages.json to origin/main.", flush=True)
        else:
            print("[GIT] No changes in data/languages.json to commit.", flush=True)


if __name__ == "__main__":
    main()
