#!/usr/bin/env python3
"""
World Daily 睡眠・作業用 1時間〜1時間半・重複ゼロ総集編（案A）動画生成エンジン
- 対象: 3シリーズ以上（240フレーズ以上）を持つ言語（水増し・ループ一切なし）
- 入力: data/<lang>/phrases*.json（正規順: daily → travel → food → casual → movie）
- 出力: /Users/arasuke/Sync/AntigravityProjects/world-daily-app/<lang>/video-sleep/
    - 00_sleep_phrases_all_<count>.mp4 (1920x1080, 完全ダークUI, 睡眠特化 -10% テンポ)
    - 00_sleep_phrases_all_<count>_chapters.txt (YouTubeチャプター)
- 配信方針: YouTube専用（WebサイトからはYouTubeリンクのみ）
- 使い方:
    python generate_sleep_video.py --lang en
    python generate_sleep_video.py --all-eligible
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_language_media as glm  # noqa: E402

SLEEP_SERIES_ORDER = ["daily", "travel", "food", "casual", "movie"]
SERIES_LABELS_JA = {
    "daily": "日常編",
    "travel": "旅行・トラブル編",
    "food": "グルメ・カフェ編",
    "casual": "ネイティブ会話・本音編",
    "movie": "映画・ドラマ編",
}
MIN_SERIES_FOR_SLEEP = 3

# 睡眠用ダークパレット（寝室でも眩しくない低輝度コントラスト）
BG_TOP = (8, 12, 24)
BG_BOT = (15, 23, 42)
CARD_BG = (17, 26, 46)
CARD_BORDER = (34, 48, 76)
TEXT_MAIN = (224, 231, 240)
TEXT_KANA = (148, 163, 184)
TEXT_JA = (203, 213, 225)
TEXT_NUANCE = (116, 134, 158)
ACCENT_PILL_BG = (30, 41, 72)
ACCENT_PILL_FG = (147, 197, 253)
BAR_BG = (24, 34, 56)
BAR_FG = (96, 165, 250)


def norm_phrase_key(text: str) -> str:
    return re.sub(r"[^0-9a-z\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7a3]+", "", text.lower()).strip()


def load_sleep_dataset(lang_id: str) -> tuple[list[dict], list[str]]:
    """指定言語の全シリーズを正規順に読み込み、重複ゼロで統合する"""
    lang_dir = glm.PROJECT_DIR / "data" / lang_id
    included_series: list[str] = []
    blocks: list[dict] = []
    seen_keys: set[str] = set()

    for sid in SLEEP_SERIES_ORDER:
        scfg = glm.SERIES_CONFIGS[sid]
        p_path = lang_dir / scfg["data_file"]
        if not p_path.exists():
            continue
        data = json.loads(p_path.read_text(encoding="utf-8"))
        scenes = list(data.get("scenes", []))
        phrases = list(data.get("phrases", []))
        if scfg["include_basics"] and lang_id not in ("en", "en-gb") and data.get("basics"):
            basics_scene = {"id": "basics", "title": "まずはこれだけ！超基本"}
            scenes = [basics_scene] + scenes
            phrases = list(data["basics"]) + phrases

        scene_map = {sc["id"]: sc["title"] for sc in scenes}
        unique_items = []
        for item in phrases:
            k = norm_phrase_key(item.get("text", ""))
            if not k or k in seen_keys:
                continue
            seen_keys.add(k)
            unique_items.append({
                **item,
                "_series": sid,
                "_seriesLabel": SERIES_LABELS_JA[sid],
                "_sceneTitle": scene_map.get(item.get("scene", ""), ""),
            })
        if unique_items:
            included_series.append(sid)
            blocks.append({
                "series": sid,
                "label": SERIES_LABELS_JA[sid],
                "items": unique_items,
            })

    return blocks, included_series


def make_dark_bg() -> Image.Image:
    y = np.linspace(0.0, 1.0, glm.HEIGHT, dtype=np.float32)[:, None]
    r = (BG_TOP[0] * (1.0 - y) + BG_BOT[0] * y).astype(np.uint8)
    g = (BG_TOP[1] * (1.0 - y) + BG_BOT[1] * y).astype(np.uint8)
    b = (BG_TOP[2] * (1.0 - y) + BG_BOT[2] * y).astype(np.uint8)
    arr = np.broadcast_to(np.stack([r, g, b], axis=-1), (glm.HEIGHT, glm.WIDTH, 3)).copy()
    return Image.fromarray(arr)


def wrap_ja(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int = 2) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        bb = draw.textbbox((0, 0), cand, font=font)
        if (bb[2] - bb[0]) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    elif cur and len(lines) == max_lines and lines:
        lines[-1] = lines[-1][:-1] + "…"
    return lines


def render_sleep_card(
    base_bg: Image.Image,
    item: dict,
    index: int,
    total: int,
    brand_title: str,
    pill_prefix: str,
    font_kind: str,
    progress_ratio: float,
) -> Image.Image:
    img = base_bg.copy()
    draw = ImageDraw.Draw(img)

    # Top header: pill + brand + counter
    f_pill = glm.load_font(glm.FONT_LATIN_DEMI, 24)
    f_brand = glm.load_font(glm.FONT_JA_W4, 26)
    f_meta = glm.load_font(glm.FONT_JA_W3, 24)

    pill_text = f"{pill_prefix} · SLEEP"
    pb = draw.textbbox((0, 0), pill_text, font=f_pill)
    pw = (pb[2] - pb[0]) + 34
    draw.rounded_rectangle((96, 62, 96 + pw, 108), radius=23, fill=ACCENT_PILL_BG, outline=CARD_BORDER, width=1)
    draw.text((113, 72), pill_text, font=f_pill, fill=ACCENT_PILL_FG)

    draw.text((96 + pw + 24, 72), f"{brand_title}【睡眠・作業用 完全版】", font=f_brand, fill=TEXT_KANA)

    right_label = f"{item['_seriesLabel']}  ｜  {item['_sceneTitle']}   {index:03d} / {total}"
    rb = draw.textbbox((0, 0), right_label, font=f_meta)
    draw.text((glm.WIDTH - 96 - (rb[2] - rb[0]), 74), right_label, font=f_meta, fill=TEXT_NUANCE)

    # Main dark card
    card_box = (96, 152, glm.WIDTH - 96, glm.HEIGHT - 126)
    draw.rounded_rectangle(card_box, radius=32, fill=CARD_BG, outline=CARD_BORDER, width=2)

    cx = glm.WIDTH // 2
    max_w = (glm.WIDTH - 96 * 2) - 140

    # Primary phrase text
    p_spec = glm.primary_font_spec(font_kind)
    text_str = item["text"]
    f_main = glm.fit_text_font(draw, text_str, p_spec, 96, 48, max_w, step=4)
    mb = draw.textbbox((0, 0), text_str, font=f_main)
    draw.text((cx - (mb[2] - mb[0]) // 2, 315), text_str, font=f_main, fill=TEXT_MAIN)

    # Katakana / reading tip
    kana, note = glm.split_katakana_and_note(item.get("pronunciationTip", ""))
    if kana:
        f_kana = glm.fit_text_font(draw, kana, glm.FONT_JA_W3, 34, 22, max_w, step=2)
        kb = draw.textbbox((0, 0), kana, font=f_kana)
        draw.text((cx - (kb[2] - kb[0]) // 2, 468), kana, font=f_kana, fill=TEXT_KANA)

    # Subtle divider
    draw.line((cx - 120, 550, cx + 120, 550), fill=CARD_BORDER, width=2)

    # Japanese meaning (short & calm)
    ja_text = glm.get_short_ja(item)
    f_ja = glm.fit_text_font(draw, ja_text, glm.FONT_JA_W6, 52, 32, max_w, step=2)
    jb = draw.textbbox((0, 0), ja_text, font=f_ja)
    draw.text((cx - (jb[2] - jb[0]) // 2, 598), ja_text, font=f_ja, fill=TEXT_JA)

    # Nuance (calm footer inside card)
    nuance = (item.get("nuance") or "").strip()
    if nuance:
        f_nua = glm.load_font(glm.FONT_JA_W3, 26)
        lines = wrap_ja(draw, nuance, f_nua, max_w - 60, max_lines=2)
        y_n = 730
        for ln in lines:
            lb = draw.textbbox((0, 0), ln, font=f_nua)
            draw.text((cx - (lb[2] - lb[0]) // 2, y_n), ln, font=f_nua, fill=TEXT_NUANCE)
            y_n += 40

    # Bottom subtle progress bar
    bar_x1, bar_x2, bar_y = 96, glm.WIDTH - 96, glm.HEIGHT - 64
    draw.rounded_rectangle((bar_x1, bar_y, bar_x2, bar_y + 8), radius=4, fill=BAR_BG)
    fill_w = max(8, int((bar_x2 - bar_x1) * min(1.0, max(0.0, progress_ratio))))
    draw.rounded_rectangle((bar_x1, bar_y, bar_x1 + fill_w, bar_y + 8), radius=4, fill=BAR_FG)

    return img


async def build_sleep_video(lang_id: str, limit: int = 0) -> Path:
    if lang_id not in glm.LANG_CONFIGS:
        raise ValueError(f"Unknown lang: {lang_id}")
    cfg = glm.LANG_CONFIGS[lang_id]
    blocks, included_series = load_sleep_dataset(lang_id)
    if len(included_series) < MIN_SERIES_FOR_SLEEP:
        raise RuntimeError(
            f"[{lang_id}] Only {len(included_series)} series found ({included_series}). "
            f"Option A requires >= {MIN_SERIES_FOR_SLEEP} series."
        )

    all_items = [it for blk in blocks for it in blk["items"]]
    if limit > 0:
        all_items = all_items[:limit]
    total = len(all_items)
    t0 = time.time()
    print(f"[{lang_id}:sleep] Series={included_series} ({len(included_series)} series), unique phrases={total}", flush=True)

    # 1. Reuse existing normal TTS WAV cache (zero network calls if series already generated!)
    #    and apply pitch-preserving local slowdown (atempo) to achieve calm -10% sleep tempo.
    cache_dir = glm.PROJECT_DIR / f".cache/tts_wav/{lang_id}"
    sem = asyncio.Semaphore(2)
    tasks = []
    for item in all_items:
        tgt_text = glm.clean_target_text(item["text"], lang_id)
        ja_spoken = glm.clean_ja_text(item["ja"])
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vf"], sem, is_japanese=False, rate="-5%", fallback_voice=cfg["vm"]))
        tasks.append(glm.ensure_tts_wav(cache_dir, ja_spoken, glm.VOICE_JA_F, sem, is_japanese=True, rate="+0%"))
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vm"], sem, is_japanese=False, rate="+0%", fallback_voice=cfg["vf"]))
    wav_results = await asyncio.gather(*tasks)
    phrase_wavs = {all_items[i]["id"]: (wav_results[i * 3], wav_results[i * 3 + 1], wav_results[i * 3 + 2]) for i in range(total)}
    print(f"[{lang_id}:sleep] TTS cache ready in {time.time() - t0:.1f}s (reused existing WAVs)", flush=True)

    # 2. Assemble calm sleep master audio (EN_f -> 0.70s -> JA quiet -> 0.70s -> EN_m -> 1.80s)
    #    Apply pitch-preserving atempo=0.92 on final audio for gentle sleep cadence.
    audio_chunks: list[np.ndarray] = []
    durations: list[float] = []
    series_starts: list[tuple[str, float]] = []
    cursor = 0.0
    prev_series = None
    SLEEP_TEMPO = 0.92

    def add_sil(sec: float) -> None:
        nonlocal cursor
        n = int(round(sec * glm.SAMPLE_RATE))
        audio_chunks.append(np.zeros(n, dtype=np.float32))
        cursor += n / glm.SAMPLE_RATE

    def add_wav_scaled(path: Path, gain: float) -> None:
        nonlocal cursor
        arr = glm.read_wav_samples(path) * gain
        audio_chunks.append(arr)
        cursor += len(arr) / glm.SAMPLE_RATE

    add_sil(0.80)
    for idx, item in enumerate(all_items):
        if item["_series"] != prev_series:
            series_starts.append((item["_seriesLabel"], cursor / SLEEP_TEMPO))
            prev_series = item["_series"]
        wf, wj, wm = phrase_wavs[item["id"]]
        p_start = cursor
        add_wav_scaled(wf, 0.84)  # -1.5 dB softer
        add_sil(0.65)
        add_wav_scaled(wj, 0.67)  # -3.5 dB whisper-quiet JA
        add_sil(0.65)
        add_wav_scaled(wm, 0.84)
        add_sil(1.65 if idx < total - 1 else 1.85)
        durations.append((cursor - p_start) / SLEEP_TEMPO)

    # Adjust first card duration to include initial 0.80s lead silence
    durations[0] += 0.80 / SLEEP_TEMPO

    full_audio = np.concatenate(audio_chunks)
    total_sec = (len(full_audio) / glm.SAMPLE_RATE) / SLEEP_TEMPO
    print(f"[{lang_id}:sleep] Master audio assembled: {total_sec/60:.2f} min ({total} phrases, atempo={SLEEP_TEMPO})", flush=True)

    out_dir = glm.SYNC_ROOT / lang_id / "video-sleep"
    out_dir.mkdir(parents=True, exist_ok=True)
    snap_dir = glm.PROJECT_DIR / ".cache/verify" / f"{lang_id}_sleep"
    snap_dir.mkdir(parents=True, exist_ok=True)

    out_mp4 = out_dir / f"00_sleep_phrases_all_{total}.mp4"
    chap_path = out_dir / f"00_sleep_phrases_all_{total}_chapters.txt"

    # 3. Render dark static cards + concat demuxer (ultra-fast, zero flicker)
    base_bg = make_dark_bg()
    with tempfile.TemporaryDirectory(prefix=f"wd_sleep_{lang_id}_") as td:
        tmp = Path(td)
        raw_wav = tmp / "master_raw.wav"
        master_wav = tmp / "master_sleep.wav"
        pcm16 = np.clip(full_audio * 32767.0, -32768, 32767).astype(np.int16)
        with wave.open(str(raw_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(glm.SAMPLE_RATE)
            wf.writeframes(pcm16.tobytes())

        glm.run_ffmpeg([
            "-i", str(raw_wav),
            "-af", f"atempo={SLEEP_TEMPO}",
            "-ar", str(glm.SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
            str(master_wav),
        ])

        concat_lines: list[str] = []
        last_img_path = None
        for idx, (item, dur) in enumerate(zip(all_items, durations), start=1):
            card = render_sleep_card(
                base_bg=base_bg,
                item=item,
                index=idx,
                total=total,
                brand_title=cfg["title"],
                pill_prefix=cfg["pill"],
                font_kind=cfg["font"],
                progress_ratio=idx / total,
            )
            img_path = tmp / f"card_{idx:04d}.png"
            card.save(img_path, optimize=False)
            if idx in (1, max(2, total // 2), total):
                card.save(snap_dir / f"sleep_{idx:04d}.png")
            concat_lines.append(f"file '{img_path}'")
            concat_lines.append(f"duration {dur:.6f}")
            last_img_path = img_path

        if last_img_path:
            concat_lines.append(f"file '{last_img_path}'")

        list_file = tmp / "slides.txt"
        list_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        print(f"[{lang_id}:sleep] Encoding Full HD dark video ({total_sec/60:.2f} min)...", flush=True)
        glm.run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-i", str(master_wav),
            "-vf", "fps=2,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "24",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ])

    # 4. Write YouTube chapters
    chap_lines = [f"【{cfg['title']} 睡眠・作業用 完全版（重複なし全{total}選）｜チャプター】", ""]
    for i, (label, ts_sec) in enumerate(series_starts, start=1):
        ts = "00:00" if i == 1 else glm.format_timestamp(ts_sec)
        chap_lines.append(f"{ts} Part {i}｜{label}")
    chap_lines.append("")
    chap_path.write_text("\n".join(chap_lines), encoding="utf-8")

    print(f"[{lang_id}:sleep] ALL DONE in {time.time() - t0:.1f}s -> {out_mp4} ({out_mp4.stat().st_size / (1024*1024):.1f} MB)", flush=True)
    return out_mp4


def list_eligible_langs() -> list[str]:
    eligible = []
    for lid in glm.LANG_CONFIGS:
        _, sids = load_sleep_dataset(lid)
        if len(sids) >= MIN_SERIES_FOR_SLEEP:
            eligible.append(lid)
    return eligible


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", help="Language ID (e.g. en, ko, zh-tw)")
    ap.add_argument("--all-eligible", action="store_true", help="Run for all languages with >= 3 series")
    ap.add_argument("--limit", type=int, default=0, help="Optional phrase limit for quick smoke test")
    args = ap.parse_args()
    if not args.all_eligible and not args.lang:
        ap.error("Specify --lang <id> or --all-eligible")
    langs = list_eligible_langs() if args.all_eligible else [args.lang]
    for lid in langs:
        asyncio.run(build_sleep_video(lid, limit=args.limit))


if __name__ == "__main__":
    main()
