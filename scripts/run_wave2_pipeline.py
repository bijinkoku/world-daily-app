#!/usr/bin/env python3
"""
Wave 2 (ブルーオーシャン13言語) 音声・動画生成 & YouTube公開パック同期パイプライン

使い方:
  python3 scripts/run_wave2_pipeline.py               # 未生成の全Wave 2言語を順番に生成＆同期
  python3 scripts/run_wave2_pipeline.py --sync-only   # 生成済み言語の upload_pack & languages.json 同期のみ
  python3 scripts/run_wave2_pipeline.py --langs en-au ms tr
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path("/Users/arasuke/AntigravityProjects/01_プロジェクト/world-daily-app")
SYNC_ROOT = Path("/Users/arasuke/Sync/AntigravityProjects/world-daily-app")
KIT_DIR = SYNC_ROOT / "youtube-kit"
UPLOAD_PACK = KIT_DIR / "youtube_upload_pack.md"
LANGUAGES_JSON = PROJECT_DIR / "data" / "languages.json"
GEN_MEDIA_SCRIPT = PROJECT_DIR / "scripts" / "generate_language_media.py"
FFPROBE = "/Users/arasuke/.gemini/antigravity/bin/ffprobe"

WAVE2_META = [
    ("en-au", "オーストラリア英語", "シドニー・メルボルン", "#オーストラリア英語 #オージー英語 #英語聞き流し", "オーストラリア英語,オージー英語,英会話,英語フレーズ,英語聞き流し,ワーホリ,シドニー旅行,ネイティブ音声,ちょうどいい聞き流し"),
    ("el",    "ギリシャ語",         "アテネ・サントリーニ", "#ギリシャ語 #ギリシャ語聞き流し #ギリシャ旅行",     "ギリシャ語,ギリシャ語フレーズ,日常会話,聞き流し,ギリシャ旅行,アテネ,サントリーニ,ネイティブ音声,ちょうどいい聞き流し"),
    ("fi",    "フィンランド語",     "ヘルシンキ標準",       "#フィンランド語 #フィンランド語聞き流し #北欧旅行", "フィンランド語,フィンランド語フレーズ,日常会話,聞き流し,フィンランド旅行,ヘルシンキ,サウナ,ネイティブ音声,ちょうどいい聞き流し"),
    ("sv",    "スウェーデン語",     "ストックホルム標準",   "#スウェーデン語 #スウェーデン語聞き流し #北欧旅行", "スウェーデン語,スウェーデン語フレーズ,日常会話,聞き流し,スウェーデン旅行,ストックホルム,フィーカ,ネイティブ音声,ちょうどいい聞き流し"),
    ("nb",    "ノルウェー語",       "オスロ・ブークモール", "#ノルウェー語 #ノルウェー語聞き流し #北欧旅行",     "ノルウェー語,ノルウェー語フレーズ,日常会話,聞き流し,ノルウェー旅行,オスロ,フィヨルド,ネイティブ音声,ちょうどいい聞き流し"),
    ("cs",    "チェコ語",           "プラハ標準",           "#チェコ語 #チェコ語聞き流し #プラハ旅行",           "チェコ語,チェコ語フレーズ,日常会話,聞き流し,チェコ旅行,プラハ,中欧旅行,ネイティブ音声,ちょうどいい聞き流し"),
    ("pl",    "ポーランド語",       "ワルシャワ・クラクフ", "#ポーランド語 #ポーランド語聞き流し #ポーランド旅行", "ポーランド語,ポーランド語フレーズ,日常会話,聞き流し,ポーランド旅行,ワルシャワ,クラクフ,ネイティブ音声,ちょうどいい聞き流し"),
    ("tr",    "トルコ語",           "イスタンブール標準",   "#トルコ語 #トルコ語聞き流し #トルコ旅行",           "トルコ語,トルコ語フレーズ,日常会話,聞き流し,トルコ旅行,イスタンブール,カッパドキア,ネイティブ音声,ちょうどいい聞き流し"),
    ("da",    "デンマーク語",       "コペンハーゲン標準",   "#デンマーク語 #デンマーク語聞き流し #北欧旅行",     "デンマーク語,デンマーク語フレーズ,日常会話,聞き流し,デンマーク旅行,コペンハーゲン,ヒュッゲ,ネイティブ音声,ちょうどいい聞き流し"),
    ("nl",    "オランダ語",         "アムステルダム標準",   "#オランダ語 #オランダ語聞き流し #オランダ旅行",     "オランダ語,オランダ語フレーズ,日常会話,聞き流し,オランダ旅行,アムステルダム,オランダ移住,ネイティブ音声,ちょうどいい聞き流し"),
    ("ms",    "マレー語",           "クアラルンプール標準", "#マレー語 #マレー語聞き流し #マレーシア旅行",       "マレー語,マレー語フレーズ,日常会話,聞き流し,マレーシア旅行,クアラルンプール,マレーシア移住,ネイティブ音声,ちょうどいい聞き流し"),
    ("hu",    "ハンガリー語",       "ブダペスト標準",       "#ハンガリー語 #ハンガリー語聞き流し #ブダペスト旅行", "ハンガリー語,ハンガリー語フレーズ,日常会話,聞き流し,ハンガリー旅行,ブダペスト,中欧旅行,ネイティブ音声,ちょうどいい聞き流し"),
    ("pt-pt", "ポルトガル語",       "リスボン・欧州標準",   "#ポルトガル語 #欧州ポルトガル語 #ポルトガル旅行",   "ポルトガル語,欧州ポルトガル語,ポルトガル語フレーズ,日常会話,聞き流し,ポルトガル旅行,リスボン,ポルト,ネイティブ音声,ちょうどいい聞き流し"),
]


def probe_duration_str(mp3_path: Path) -> str:
    res = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp3_path)],
        capture_output=True, text=True, check=True,
    )
    sec = int(round(float(res.stdout.strip())))
    m, s = divmod(sec, 60)
    return f"{m}分{s:02d}秒"


def sync_metadata() -> None:
    # 1. Update languages.json duration & size for generated MP3s
    lang_data = json.loads(LANGUAGES_JSON.read_text(encoding="utf-8"))
    lang_updated = 0
    for lang in lang_data["languages"]:
        lid = lang["id"]
        mp3_path = SYNC_ROOT / lid / "audio-daily" / "00_daily_phrases_all_90.mp3"
        if mp3_path.exists() and lang.get("mp3", {}).get("tracks"):
            dur_str = probe_duration_str(mp3_path)
            size_mb = f"{int(round(mp3_path.stat().st_size / (1024 * 1024)))}MB"
            tr = lang["mp3"]["tracks"][0]
            if tr.get("duration") != dur_str or tr.get("size") != size_mb:
                tr["duration"] = dur_str
                tr["size"] = size_mb
                lang_updated += 1
    if lang_updated:
        LANGUAGES_JSON.write_text(json.dumps(lang_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[SYNC] Updated duration/size for {lang_updated} languages in languages.json", flush=True)

    # 2. Append missing generated Wave 2 languages to youtube_upload_pack.md
    pack_text = UPLOAD_PACK.read_text(encoding="utf-8")
    existing_nums = [int(m.group(1)) for m in re.finditer(r"^## (\d+)\.", pack_text, re.MULTILINE)]
    next_num = max(existing_nums, default=17) + 1
    appended = []

    for lid, title, sub_region, hashtags, tags in WAVE2_META:
        if f"`{lid}`" in pack_text:
            continue
        vid_path = SYNC_ROOT / lid / "video-daily" / "00_daily_phrases_all_90.mp4"
        chap_path = SYNC_ROOT / lid / "video-daily" / "00_daily_phrases_all_90_chapters.txt"
        thumb_path = KIT_DIR / "thumbnails" / f"thumb_{lid}.png"
        if not (vid_path.exists() and chap_path.exists()):
            continue
        chapters = chap_path.read_text(encoding="utf-8").strip()
        block = f"""
## {next_num:02d}. {title}（{sub_region}）`{lid}`

- **動画ファイル**：`{vid_path}`
- **サムネイル**：`{thumb_path}`

### タイトル（コピペ用）
```text
{title} 日常フレーズ90選【ちょうどいい聞き流し】ネイティブ音声・冒頭説明なし｜{sub_region}
```

### 概要欄（コピペ用）
```text
🎧 無料MP3ダウンロード＆発音チェックアプリはこちら
→ https://world-daily-app.pages.dev/{lid}/?mp3=1

ネイティブ音声（2話者）でそのまま聞き流せる、{title}（{sub_region}）の日常フレーズ90選です。
冒頭説明なし・チャイムなし。「現地語 → 日本語（控えめ）→ 現地語×2」のテンポで、通勤・散歩・家事・旅行前のスキマ時間に繰り返し聞き流せます。

▼ 無料Webアプリでできること
・全フレーズのMP3無料ダウンロード＆アプリ内試聴
・カタカナ読み / 発音コツの確認
・瞬発力トレーニング＆声に出す発音チェック

▼ チャプター（もくじ）
{chapters}

▼ リクエスト・ご感想お待ちしています！
「この言語も増やしてほしい」「旅行・仕事などこのシーンが欲しい」「音声スピードの感想」など、ぜひコメント欄で教えてください！

{hashtags}
```

### タグ（カンマ区切り・コピペ用）
```text
{tags}
```

---
"""
        pack_text = pack_text.rstrip() + "\n" + block
        appended.append(lid)
        next_num += 1

    if appended:
        UPLOAD_PACK.write_text(pack_text, encoding="utf-8")
        print(f"[SYNC] Appended {len(appended)} languages to youtube_upload_pack.md: {appended}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sync-only", action="store_true")
    parser.add_argument("--langs", nargs="*", default=[m[0] for m in WAVE2_META])
    args = parser.parse_args()

    if args.sync_only:
        sync_metadata()
        return

    failed = []
    for lid in args.langs:
        vid_path = SYNC_ROOT / lid / "video-daily" / "00_daily_phrases_all_90.mp4"
        if vid_path.exists() and vid_path.stat().st_size > 1_000_000:
            print(f"[SKIP] {lid} already has video: {vid_path.name}", flush=True)
            sync_metadata()
            continue
        print(f"\n========== [{lid}] Starting media generation ==========", flush=True)
        res = subprocess.run([sys.executable, str(GEN_MEDIA_SCRIPT), "--lang", lid])
        if res.returncode != 0:
            print(f"[ERROR] {lid} failed with code {res.returncode}", flush=True)
            failed.append(lid)
        else:
            print(f"[DONE] {lid} completed!", flush=True)
            sync_metadata()

    sync_metadata()
    if failed:
        print(f"\n[SUMMARY] Failed languages: {failed}", flush=True)
        sys.exit(1)
    print("\n[SUMMARY] All requested Wave 2 languages completed successfully!", flush=True)


if __name__ == "__main__":
    main()
