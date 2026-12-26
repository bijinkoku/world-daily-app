#!/usr/bin/env python3
"""
world-daily-app 全シリーズ（travel / food / casual / movie）の生成済みMP3・動画を
GitHub Releases (audio-v2)・data/languages.json・youtube-kit/upload_queue.json へ一括同期するツール。

使い方:
  python3 scripts/sync_series_releases.py --series travel food casual
  python3 scripts/sync_series_releases.py --series travel food casual --push
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

PROJECT_DIR = Path("/Users/arasuke/AntigravityProjects/01_プロジェクト/world-daily-app")
SYNC_ROOT = Path("/Users/arasuke/Sync/AntigravityProjects/world-daily-app")
LANGUAGES_JSON = PROJECT_DIR / "data" / "languages.json"
UPLOAD_QUEUE = SYNC_ROOT / "youtube-kit" / "upload_queue.json"
THUMB_DIR = SYNC_ROOT / "youtube-kit" / "thumbnails"
FFPROBE = "/Users/arasuke/.gemini/antigravity/bin/ffprobe"
REPO = "bijinkoku/world-daily-app"
TAG = "audio-v2"

SERIES_ORDER = ["daily", "travel", "food", "casual", "movie"]

SERIES_META = {
    "travel": {
        "audio_dir": "audio-travel",
        "video_dir": "video-travel",
        "prefix": "00_travel_phrases_all_80",
        "asset_suffix": "TravelPhrases80.mp3",
        "track_title": "旅行・緊急サバイバル 80選（通し版）",
        "track_desc": "空港・移動・ホテル・食事・買い物・観光・病院・紛失トラブルまで8シーン×10フレーズを一気に聞き流し",
        "yt_label": "旅行・トラブル編",
        "yt_block": "series-travel",
        "yt_intro_suffix": "フライト前・移動中・旅行準備のスキマ時間に繰り返し聞き流せます。",
    },
    "food": {
        "audio_dir": "audio-food",
        "video_dir": "video-food",
        "prefix": "00_food_phrases_all_80",
        "asset_suffix": "FoodPhrases80.mp3",
        "track_title": "グルメ・カフェ・ローカル食 80選（通し版）",
        "track_desc": "カフェ注文・レストラン・ローカル食堂・屋台・バー・食事制限・味の感想・お会計まで8シーン×10フレーズを一気に聞き流し",
        "yt_label": "グルメ・カフェ編",
        "yt_block": "series-food",
        "yt_intro_suffix": "旅行前のカフェ・レストラン・屋台の予習や移動中のスキマ時間に繰り返し聞き流せます。",
    },
    "casual": {
        "audio_dir": "audio-casual",
        "video_dir": "video-casual",
        "prefix": "00_casual_phrases_all_80",
        "asset_suffix": "CasualPhrases80.mp3",
        "track_title": "ネイティブ会話・本音編 80選（通し版）",
        "track_desc": "本音・共感・ツッコミ・やんわり否定・今の気分・ネイティブの口癖・友達トーク・別れ際まで8シーン×10フレーズを一気に聞き流し",
        "yt_label": "ネイティブ会話・本音編",
        "yt_block": "series-casual",
        "yt_intro_suffix": "教科書には載っていないリアルな相づち・本音・友達トークを通勤・散歩中に繰り返し聞き流せます。",
    },
    "movie": {
        "audio_dir": "audio-movie",
        "video_dir": "video-movie",
        "prefix": "00_movie_phrases_all_80",
        "asset_suffix": "MoviePhrases80.mp3",
        "track_title": "映画・ドラマ定番ワンフレーズ 80選（通し版）",
        "track_desc": "映画・海外ドラマで頻出し日常会話でもそのまま使える厳選8シーン×10フレーズを一気に聞き流し",
        "yt_label": "映画・ドラマ編",
        "yt_block": "series-movie",
        "yt_intro_suffix": "映画やドラマで何度も出てくる定番セリフをスキマ時間に繰り返し聞き流せます。",
    },
}

DISPLAY_REGION = {
    "en": ("英語", "アメリカ標準"),
    "en-gb": ("イギリス英語", "ロンドン・UK現地"),
    "en-au": ("オーストラリア英語", "シドニー・メルボルン"),
    "ko": ("韓国語", "ソウル標準"),
    "zh-tw": ("台湾華語", "台湾中国語"),
    "zh-cn": ("中国語", "普通話・簡体字"),
    "zh-hk": ("広東語", "香港ローカル"),
    "es-mx": ("スペイン語", "メキシコ現地"),
    "es-es": ("スペイン語", "スペイン本土"),
    "fr": ("フランス語", "パリ標準"),
    "it": ("イタリア語", "ローマ・ミラノ"),
    "de": ("ドイツ語", "ベルリン・標準"),
    "pt-br": ("ポルトガル語", "ブラジル現地"),
    "pt-pt": ("ポルトガル語", "リスボン・欧州標準"),
    "th": ("タイ語", "バンコク標準"),
    "vi": ("ベトナム語", "ハノイ・ホーチミン"),
    "id": ("インドネシア語", "バリ・ジャカルタ"),
    "fil": ("フィリピン語", "タガログ語"),
    "ms": ("マレー語", "クアラルンプール標準"),
    "tr": ("トルコ語", "イスタンブール標準"),
    "nl": ("オランダ語", "アムステルダム標準"),
    "el": ("ギリシャ語", "アテネ・サントリーニ"),
    "fi": ("フィンランド語", "ヘルシンキ標準"),
    "cs": ("チェコ語", "プラハ標準"),
}


def probe_duration_ja(mp3_path: Path) -> str:
    res = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(mp3_path)],
        capture_output=True, text=True, check=True,
    )
    sec = int(round(float(res.stdout.strip())))
    return f"{sec // 60}分{sec % 60:02d}秒"


def get_existing_release_assets() -> set[str]:
    res = subprocess.run(
        ["gh", "release", "view", TAG, "--repo", REPO, "--json", "assets", "--jq", ".assets[].name"],
        capture_output=True, text=True, check=True,
    )
    return {line.strip() for line in res.stdout.splitlines() if line.strip()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", nargs="+", default=["travel", "food", "casual"], choices=list(SERIES_META.keys()))
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--no-queue", action="store_true")
    args = ap.parse_args()

    existing_assets = get_existing_release_assets()
    lang_data = json.loads(LANGUAGES_JSON.read_text(encoding="utf-8"))

    to_upload: list[tuple[Path, str]] = []
    updated_tracks = 0

    for lang in lang_data["languages"]:
        lid = lang["id"]
        lang_code = lid.upper().replace("-", "_")
        tracks = lang.setdefault("mp3", {}).setdefault("tracks", [])
        track_by_series = {t.get("series", "daily"): t for t in tracks}

        changed = False
        for s in args.series:
            meta = SERIES_META[s]
            mp3_path = SYNC_ROOT / lid / meta["audio_dir"] / f"{meta['prefix']}.mp3"
            if not mp3_path.exists() or mp3_path.stat().st_size < 1_000_000:
                continue

            asset_name = f"WorldDaily_{lang_code}_{meta['asset_suffix']}"
            if asset_name not in existing_assets:
                to_upload.append((mp3_path, asset_name))

            dur_str = probe_duration_ja(mp3_path)
            size_mb = max(1, round(mp3_path.stat().st_size / (1024 * 1024)))
            new_track = {
                "series": s,
                "title": meta["track_title"],
                "desc": meta["track_desc"],
                "duration": dur_str,
                "size": f"{size_mb}MB",
                "badge": "NEW",
                "url": f"https://github.com/{REPO}/releases/download/{TAG}/{asset_name}",
                "filename": asset_name,
            }
            if track_by_series.get(s) != new_track:
                track_by_series[s] = new_track
                changed = True
                updated_tracks += 1

        if changed:
            ordered = []
            for s_key in SERIES_ORDER:
                if s_key in track_by_series:
                    ordered.append(track_by_series[s_key])
            for k, v in track_by_series.items():
                if k not in SERIES_ORDER:
                    ordered.append(v)
            lang["mp3"]["tracks"] = ordered

    if to_upload:
        print(f"[RELEASE] Uploading {len(to_upload)} MP3 assets to {REPO} ({TAG})...", flush=True)
        with tempfile.TemporaryDirectory(prefix="series_release_") as tmpdir:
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
        print("[RELEASE] No new MP3 assets to upload.", flush=True)

    if updated_tracks > 0:
        LANGUAGES_JSON.write_text(json.dumps(lang_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[WEB] Updated {updated_tracks} track entries in data/languages.json", flush=True)

    if not args.no_queue and UPLOAD_QUEUE.exists():
        q = json.loads(UPLOAD_QUEUE.read_text(encoding="utf-8"))
        items = q.get("queue", [])
        existing_ids = {it.get("id") for it in items}
        added_q = 0
        for lang in lang_data["languages"]:
            lid = lang["id"]
            lang_name, region = DISPLAY_REGION.get(lid, (lang.get("name", lid), lang.get("region", "")))
            for s in args.series:
                qid = f"{lid}:{s}"
                if qid in existing_ids:
                    continue
                meta = SERIES_META[s]
                mp4 = SYNC_ROOT / lid / meta["video_dir"] / f"{meta['prefix']}.mp4"
                chap = SYNC_ROOT / lid / meta["video_dir"] / f"{meta['prefix']}_chapters.txt"
                thumb = THUMB_DIR / f"thumb_{lid}_{s}.png"
                if not (mp4.exists() and mp4.stat().st_size > 1_000_000 and thumb.exists()):
                    continue
                chap_text = chap.read_text(encoding="utf-8").strip() if chap.exists() else ""
                desc = (
                    f"🎧 無料MP3ダウンロード＆発音チェックアプリはこちら\n"
                    f"→ https://world-daily-app.pages.dev/{lid}/?series={s}&mp3=1\n\n"
                    f"ネイティブ音声（2話者）でそのまま聞き流せる、{lang_name}（{region}）の{meta['yt_label']}フレーズ80選です。\n"
                    f"冒頭説明なし・チャイムなし。「現地語 → 日本語（控えめ）→ 現地語×2」のテンポで、{meta['yt_intro_suffix']}\n\n"
                    f"▼ 無料Webアプリでできること\n"
                    f"・全フレーズのMP3無料ダウンロード＆アプリ内試聴\n"
                    f"・カタカナ読み / 発音コツの確認\n"
                    f"・瞬発力トレーニング＆声に出す発音チェック\n\n"
                    f"▼ チャプター（もくじ）\n{chap_text}\n\n"
                    f"▼ リクエスト・ご感想お待ちしています！\n"
                    f"「この言語も増やしてほしい」「旅行・仕事などこのシーンが欲しい」「音声スピードの感想」など、ぜひコメント欄で教えてください！\n\n"
                    f"#{lang_name} #{lang_name}聞き流し #{meta['yt_label'].replace('・', '')}"
                )
                items.append({
                    "id": qid,
                    "source": "inline",
                    "block": meta["yt_block"],
                    "video": str(mp4),
                    "thumbnail": str(thumb),
                    "title": f"{lang_name} {meta['yt_label']}80選｜冒頭説明なし・ネイティブ聞き流し【ちょうどいい聞き流し】{region}",
                    "description": desc,
                    "tags": [lang_name, f"{lang_name}フレーズ", f"{lang_name}聞き流し", meta["yt_label"], "ネイティブ音声", "ちょうどいい聞き流し"],
                })
                existing_ids.add(qid)
                added_q += 1
        if added_q > 0:
            q["queue"] = items
            UPLOAD_QUEUE.write_text(json.dumps(q, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"[QUEUE] Registered {added_q} new videos to upload_queue.json", flush=True)

    if args.push:
        status = subprocess.run(
            ["git", "-C", str(PROJECT_DIR), "status", "--porcelain", "data/languages.json"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        if status:
            subprocess.run(["git", "-C", str(PROJECT_DIR), "add", "data/languages.json"], check=True)
            subprocess.run(
                ["git", "-C", str(PROJECT_DIR), "commit", "-m", f"feat: sync {'/'.join(args.series)} MP3 tracks to languages.json (audio-v2)"],
                check=True,
            )
            subprocess.run(["git", "-C", str(PROJECT_DIR), "push", "origin", "main"], check=True)
            print("[GIT] Committed and pushed data/languages.json to origin/main.", flush=True)


if __name__ == "__main__":
    main()
