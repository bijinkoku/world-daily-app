#!/usr/bin/env python3
"""
YouTube Shorts（1080x1920 縦型・3フレーズ構成 約35〜45秒）共通バッチ生成エンジン
- 対応ソース:
    1) world-daily   : world-daily-app の全30言語（各言語2本＝60本想定）
    2) movie-phrases : movie-phrases の名作映画（30作品×1本＝30本想定）
- 特徴:
    - 既存 .cache/tts_wav/<lang>/ を100%再利用（TTS待ちほぼゼロ・爆速レンダリング）
    - YouTube Shorts セーフゾーン厳守（上220px・下420px・右160pxのUI被りを完全回避）
    - 冒頭無音ゼロ（0.15sで即発声＋特大フック見出し）
    - Plan D 自動投稿キュー連携用のメタデータJSONを同時出力
- 使い方:
    # world-daily パイロット（英語 casual 本音3選）
    python generate_shorts.py --source world-daily --lang en --series casual --scene honest --hook "英語ネイティブの『本音』3選"
    # world-daily バッチ（1言語2本自動生成）
    python generate_shorts.py --source world-daily --lang en --batch-default
    # movie-phrases パイロット（ショーシャンクの空に 3選）
    python generate_shorts.py --source movie-phrases --lang en --slug the-shawshank-redemption --title-ja "ショーシャンクの空に" --hook "『ショーシャンクの空に』名英語3選"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_language_media as glm  # noqa: E402

S_WIDTH = 1080
S_HEIGHT = 1920
S_FPS = 30

MOVIE_SYNC_ROOT = Path("/Users/arasuke/Sync/AntigravityProjects/movie-phrases")
MOVIE_REPO_ROOT = Path("/Users/arasuke/AntigravityProjects/01_プロジェクト/movie-phrases")

# セーフゾーン定数（YouTube Shorts UI回避）
SAFE_LEFT = 56
SAFE_RIGHT = 916   # 右端164pxはいいね・コメント・共有ボタン帯のため空ける
SAFE_W = SAFE_RIGHT - SAFE_LEFT  # 860px

THEME_PALETTES = {
    "daily":  {"bg1": (15, 23, 42), "bg2": (30, 41, 59), "accent": (16, 185, 129), "badge": (6, 78, 59)},
    "travel": {"bg1": (15, 23, 42), "bg2": (30, 58, 138), "accent": (56, 189, 248), "badge": (12, 74, 110)},
    "food":   {"bg1": (28, 18, 12), "bg2": (67, 20, 7), "accent": (245, 158, 11), "badge": (120, 53, 15)},
    "casual": {"bg1": (24, 16, 36), "bg2": (49, 24, 58), "accent": (249, 115, 22), "badge": (124, 45, 18)},
    "movie":  {"bg1": (12, 12, 18), "bg2": (36, 16, 24), "accent": (239, 68, 68), "badge": (127, 29, 29)},
}


def make_vertical_bg(palette: dict, cover_path: Path | None = None) -> Image.Image:
    y = np.linspace(0.0, 1.0, S_HEIGHT, dtype=np.float32)[:, None]
    c1, c2 = palette["bg1"], palette["bg2"]
    r = (c1[0] * (1.0 - y) + c2[0] * y).astype(np.uint8)
    g = (c1[1] * (1.0 - y) + c2[1] * y).astype(np.uint8)
    b = (c1[2] * (1.0 - y) + c2[2] * y).astype(np.uint8)
    arr = np.broadcast_to(np.stack([r, g, b], axis=-1), (S_HEIGHT, S_WIDTH, 3)).copy()
    bg = Image.fromarray(arr)

    if cover_path and cover_path.exists():
        try:
            cov = Image.open(cover_path).convert("RGB")
            # アスペクト比維持で中央クロップ拡大し、ぼかし＋暗幕で映画のムードを出す
            scale = max(S_WIDTH / cov.width, S_HEIGHT / cov.height)
            nw, nh = int(cov.width * scale), int(cov.height * scale)
            cov = cov.resize((nw, nh), Image.Resampling.LANCZOS)
            left = (nw - S_WIDTH) // 2
            top = (nh - S_HEIGHT) // 2
            cov = cov.crop((left, top, left + S_WIDTH, top + S_HEIGHT)).filter(ImageFilter.GaussianBlur(radius=22))
            bg = Image.blend(bg, cov, alpha=0.28)
        except Exception:
            pass
    return bg


def wrap_ja(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int = 3) -> list[str]:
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


def wrap_latin_or_ja(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int = 3) -> list[str]:
    bbox = draw.textbbox((0, 0), text, font=font)
    if (bbox[2] - bbox[0]) <= max_w:
        return [text]
    words = text.split(" ")
    if len(words) > 1:
        lines: list[str] = []
        cur = ""
        for w in words:
            cand = (cur + " " + w).strip()
            cb = draw.textbbox((0, 0), cand, font=font)
            if (cb[2] - cb[0]) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
                if len(lines) >= max_lines - 1:
                    break
        if cur:
            rest_idx = sum(len(l.split(" ")) for l in lines)
            rem = " ".join(words[rest_idx:])
            lines.append(rem)
        return lines[:max_lines]
    return wrap_ja(draw, text, font, max_w, max_lines=max_lines)


def render_short_slide(
    base_bg: Image.Image,
    palette: dict,
    pill_text: str,
    hook_title: str,
    item: dict,
    idx: int,
    total: int,
    font_kind: str,
    cta_text: str,
    is_cta_end: bool = False,
) -> Image.Image:
    img = base_bg.copy()
    draw = ImageDraw.Draw(img)
    accent = palette["accent"]

    # 1. 上段フックエリア（y=220..410、セーフゾーン内）
    f_pill = glm.load_font(glm.FONT_LATIN_DEMI, 28)
    pb = draw.textbbox((0, 0), pill_text, font=f_pill)
    pw = (pb[2] - pb[0]) + 40
    draw.rounded_rectangle((SAFE_LEFT, 224, SAFE_LEFT + pw, 278), radius=27, fill=palette["badge"], outline=accent, width=2)
    draw.text((SAFE_LEFT + 20, 234), pill_text, font=f_pill, fill=(255, 255, 255))

    # フック見出し（視認性最強の黄色/アクセント帯）
    f_hook = glm.fit_text_font(draw, hook_title, glm.FONT_JA_W6, 48, 30, SAFE_W - 20, step=2)
    draw.text((SAFE_LEFT, 304), hook_title, font=f_hook, fill=(253, 224, 71))
    draw.rounded_rectangle((SAFE_LEFT, 376, SAFE_LEFT + 160, 384), radius=4, fill=accent)

    # 2. 中央メインカード（y=424..1310, x=56..916）
    card_box = (SAFE_LEFT, 424, SAFE_RIGHT, 1310)
    draw.rounded_rectangle(card_box, radius=36, fill=(15, 23, 42), outline=(51, 65, 85), width=2)

    cx = (SAFE_LEFT + SAFE_RIGHT) // 2
    inner_w = SAFE_W - 88

    if is_cta_end:
        f_big = glm.load_font(glm.FONT_JA_W6, 54)
        f_sub = glm.load_font(glm.FONT_JA_W4, 34)
        l1 = "続き80選は"
        l2 = "関連動画・概要欄へ！"
        for y_pos, txt, fnt, col in [
            (660, l1, f_big, (248, 250, 252)),
            (745, l2, f_big, (253, 224, 71)),
            (860, "通勤・作業・寝る前の聞き流しに", f_sub, (148, 163, 184)),
            (920, "チャンネル登録＆保存で毎日インプット", f_sub, (203, 213, 225)),
        ]:
            bb = draw.textbbox((0, 0), txt, font=fnt)
            draw.text((cx - (bb[2] - bb[0]) // 2, y_pos), txt, font=fnt, fill=col)
    else:
        # 番号バッジ
        num_label = f"PHRASE {idx:02d} / {total:02d}"
        f_num = glm.load_font(glm.FONT_LATIN_DEMI, 28)
        nb = draw.textbbox((0, 0), num_label, font=f_num)
        nw = (nb[2] - nb[0]) + 36
        draw.rounded_rectangle((SAFE_LEFT + 40, 466, SAFE_LEFT + 40 + nw, 514), radius=24, fill=accent)
        draw.text((SAFE_LEFT + 58, 474), num_label, font=f_num, fill=(15, 23, 42))

        # 特大の原語テキスト（最大2〜3行ラップ）
        p_spec = glm.primary_font_spec(font_kind)
        raw_text = item["text"]
        f_main = glm.load_font(p_spec, 76 if len(raw_text) <= 22 else (64 if len(raw_text) <= 36 else 52))
        main_lines = wrap_latin_or_ja(draw, raw_text, f_main, inner_w, max_lines=3)
        y_m = 585 if len(main_lines) <= 2 else 550
        for ln in main_lines:
            mb = draw.textbbox((0, 0), ln, font=f_main)
            draw.text((cx - (mb[2] - mb[0]) // 2, y_m), ln, font=f_main, fill=(255, 255, 255))
            y_m += int(f_main.size * 1.24)

        # カタカナ発音ヒント
        kana, _ = glm.split_katakana_and_note(item.get("pronunciationTip", ""))
        if kana:
            f_kana = glm.fit_text_font(draw, kana, glm.FONT_JA_W4, 32, 22, inner_w, step=2)
            kb = draw.textbbox((0, 0), kana, font=f_kana)
            draw.text((cx - (kb[2] - kb[0]) // 2, max(y_m + 18, 790)), kana, font=f_kana, fill=(148, 163, 184))

        # 区切り線
        div_y = max(y_m + 82, 865)
        draw.line((cx - 110, div_y, cx + 110, div_y), fill=accent, width=3)

        # 日本語訳（大きく明確に）
        ja_text = glm.get_short_ja(item)
        f_ja = glm.fit_text_font(draw, ja_text, glm.FONT_JA_W6, 50, 32, inner_w, step=2)
        jb = draw.textbbox((0, 0), ja_text, font=f_ja)
        draw.text((cx - (jb[2] - jb[0]) // 2, div_y + 34), ja_text, font=f_ja, fill=(253, 224, 71))

        # 一言ニュアンス
        nuance = (item.get("nuance") or "").strip()
        if nuance:
            f_nua = glm.load_font(glm.FONT_JA_W3, 27)
            n_lines = wrap_ja(draw, nuance, f_nua, inner_w, max_lines=3)
            y_n = div_y + 124
            for ln in n_lines:
                lb = draw.textbbox((0, 0), ln, font=f_nua)
                draw.text((cx - (lb[2] - lb[0]) // 2, y_n), ln, font=f_nua, fill=(203, 213, 225))
                y_n += 40

    # 3. 下段プログレス＆CTAエリア（y=1340..1490、下420pxは完全余白）
    dot_y = 1364
    spacing = 42
    start_x = cx - ((total - 1) * spacing) // 2
    for i in range(1, total + 1):
        dx = start_x + (i - 1) * spacing
        col = accent if (not is_cta_end and i == idx) or is_cta_end else (71, 85, 105)
        r = 10 if (not is_cta_end and i == idx) else 7
        draw.ellipse((dx - r, dot_y - r, dx + r, dot_y + r), fill=col)

    # CTAバー
    draw.rounded_rectangle((SAFE_LEFT, 1408, SAFE_RIGHT, 1480), radius=36, fill=(30, 41, 59), outline=(71, 85, 105), width=1)
    f_cta = glm.fit_text_font(draw, cta_text, glm.FONT_JA_W6, 28, 22, SAFE_W - 48, step=2)
    cb = draw.textbbox((0, 0), cta_text, font=f_cta)
    draw.text((cx - (cb[2] - cb[0]) // 2, 1428), cta_text, font=f_cta, fill=(226, 232, 240))

    return img


async def render_short_video(
    lang_id: str,
    items: list[dict],
    pill_text: str,
    hook_title: str,
    cta_text: str,
    palette_key: str,
    out_mp4: Path,
    meta_out: Path,
    meta_extra: dict,
    cover_path: Path | None = None,
    verify_png: Path | None = None,
) -> Path:
    cfg = glm.LANG_CONFIGS[lang_id]
    t0 = time.time()
    cache_dir = glm.PROJECT_DIR / f".cache/tts_wav/{lang_id}"
    sem = asyncio.Semaphore(3)

    # 既存TTS WAVキャッシュを再利用（通常版と完全同一キーなので即ヒット）
    tasks = []
    for item in items:
        tgt_text = glm.clean_target_text(item["text"], lang_id)
        ja_spoken = glm.clean_ja_text(glm.get_short_ja(item))
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vf"], sem, is_japanese=False, rate="-5%", fallback_voice=cfg["vm"]))
        tasks.append(glm.ensure_tts_wav(cache_dir, ja_spoken, glm.VOICE_JA_F, sem, is_japanese=True, rate="+0%"))
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vm"], sem, is_japanese=False, rate="+0%", fallback_voice=cfg["vf"]))
    wav_results = await asyncio.gather(*tasks)

    # Shortsテンポ音声構築（冒頭0.15s即発声、原語→日本語→原語、ラスト2.2s CTA）
    audio_chunks: list[np.ndarray] = []
    slide_durs: list[float] = []
    cursor = 0.0

    def add_sil(sec: float) -> None:
        nonlocal cursor
        n = int(round(sec * glm.SAMPLE_RATE))
        audio_chunks.append(np.zeros(n, dtype=np.float32))
        cursor += n / glm.SAMPLE_RATE

    def add_wav(path: Path) -> None:
        nonlocal cursor
        arr = glm.read_wav_samples(path)
        audio_chunks.append(arr)
        cursor += len(arr) / glm.SAMPLE_RATE

    add_sil(0.15)
    for i in range(len(items)):
        wf, wj, wm = wav_results[i * 3], wav_results[i * 3 + 1], wav_results[i * 3 + 2]
        p_start = cursor
        add_wav(wf)
        add_sil(0.30)
        add_wav(wj)
        add_sil(0.30)
        add_wav(wm)
        add_sil(0.65)
        dur = cursor - p_start
        if i == 0:
            dur += 0.15
        slide_durs.append(dur)

    # ラストCTAカード 2.2秒
    add_sil(2.20)
    slide_durs.append(2.20)

    full_audio = np.concatenate(audio_chunks)
    total_sec = len(full_audio) / glm.SAMPLE_RATE
    palette = THEME_PALETTES.get(palette_key, THEME_PALETTES["daily"])
    base_bg = make_vertical_bg(palette, cover_path=cover_path)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wd_short_") as td:
        tmp = Path(td)
        master_wav = tmp / "master.wav"
        pcm16 = np.clip(full_audio * 32767.0, -32768, 32767).astype(np.int16)
        with wave.open(str(master_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(glm.SAMPLE_RATE)
            wf.writeframes(pcm16.tobytes())

        concat_lines: list[str] = []
        last_img = None
        for idx, item in enumerate(items, start=1):
            slide = render_short_slide(
                base_bg=base_bg, palette=palette, pill_text=pill_text,
                hook_title=hook_title, item=item, idx=idx, total=len(items),
                font_kind=cfg["font"], cta_text=cta_text, is_cta_end=False,
            )
            p = tmp / f"slide_{idx:02d}.png"
            slide.save(p)
            if idx == 1 and verify_png:
                verify_png.parent.mkdir(parents=True, exist_ok=True)
                slide.save(verify_png)
            concat_lines.append(f"file '{p}'")
            concat_lines.append(f"duration {slide_durs[idx - 1]:.6f}")
            last_img = p

        cta_slide = render_short_slide(
            base_bg=base_bg, palette=palette, pill_text=pill_text,
            hook_title=hook_title, item=items[-1], idx=len(items), total=len(items),
            font_kind=cfg["font"], cta_text=cta_text, is_cta_end=True,
        )
        p_cta = tmp / "slide_cta.png"
        cta_slide.save(p_cta)
        concat_lines.append(f"file '{p_cta}'")
        concat_lines.append(f"duration {slide_durs[-1]:.6f}")
        concat_lines.append(f"file '{p_cta}'")

        list_file = tmp / "slides.txt"
        list_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        glm.run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-i", str(master_wav),
            "-vf", f"fps={S_FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ])

    meta = {
        "videoPath": str(out_mp4),
        "lang": lang_id,
        "durationSec": round(total_sec, 2),
        "format": "shorts_1080x1920",
        "hookTitle": hook_title,
        "phrases": [{"text": it["text"], "ja": glm.get_short_ja(it)} for it in items],
        **meta_extra,
    }
    meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SHORTS] DONE in {time.time() - t0:.1f}s -> {out_mp4} ({total_sec:.1f}s)", flush=True)
    return out_mp4


async def run_world_daily_short(lang_id: str, series: str, scene_id: str, hook: str, tag: str) -> Path:
    scfg = glm.SERIES_CONFIGS[series]
    cfg = glm.LANG_CONFIGS[lang_id]
    data = json.loads((glm.PROJECT_DIR / f"data/{lang_id}/{scfg['data_file']}").read_text(encoding="utf-8"))
    phrases = data["phrases"]
    if scene_id:
        picked = [p for p in phrases if p.get("scene") == scene_id][:3]
    else:
        picked = phrases[:3]
    if len(picked) < 3:
        picked = phrases[:3]

    out_dir = glm.SYNC_ROOT / lang_id / "shorts"
    out_mp4 = out_dir / f"short_{lang_id}_{series}_{tag}.mp4"
    meta_out = out_dir / f"short_{lang_id}_{series}_{tag}_meta.json"
    verify_png = glm.PROJECT_DIR / ".cache/verify/shorts" / f"{lang_id}_{series}_{tag}.png"

    pill = f"{cfg['pill']} · {series.upper()}"
    cta = f"▶ 続き80選は関連動画へ｜{cfg['title']}"
    yt_title = f"{hook}｜{cfg['title']} #Shorts"
    return await render_short_video(
        lang_id=lang_id, items=picked, pill_text=pill, hook_title=hook,
        cta_text=cta, palette_key=series, out_mp4=out_mp4, meta_out=meta_out,
        meta_extra={"source": "world-daily", "series": series, "youtubeTitle": yt_title},
        verify_png=verify_png,
    )


async def run_movie_short(lang_id: str, slug: str, title_ja: str, hook: str, indices: list[int]) -> Path:
    # 1. 作品JSON（将来リポジトリ）または Sync 側 timeline.json を自動検出
    repo_json = MOVIE_REPO_ROOT / "data" / lang_id / f"{slug}.json"
    sync_dir = MOVIE_SYNC_ROOT / "output" / lang_id / slug
    tl_json = sync_dir / f"{slug}_timeline.json"
    cover_png = sync_dir / f"{slug}_thumbnail.png"

    if repo_json.exists():
        d = json.loads(repo_json.read_text(encoding="utf-8"))
        all_items = d["phrases"]
        title_ja = title_ja or d.get("movie", {}).get("titleJa", slug)
    elif tl_json.exists():
        d = json.loads(tl_json.read_text(encoding="utf-8"))
        all_items = [s for s in d.get("segments", []) if s.get("part", 1) == 1]
    else:
        raise FileNotFoundError(f"Neither {repo_json} nor {tl_json} exists")

    picked = [all_items[i] for i in indices if i < len(all_items)][:3]
    out_mp4 = sync_dir / f"{slug}_short.mp4"
    meta_out = sync_dir / f"{slug}_short_meta.json"
    verify_png = glm.PROJECT_DIR / ".cache/verify/shorts" / f"movie_{slug}.png"

    cfg = glm.LANG_CONFIGS[lang_id]
    pill = f"MOVIE · {cfg['pill']}"
    hook_final = hook or f"『{title_ja}』名フレーズ3選"
    cta = f"▶ 続き80選（25分）は関連動画へ｜映画フレーズ"
    yt_title = f"{hook_final}｜映画で覚える日常英語 #Shorts"
    return await render_short_video(
        lang_id=lang_id, items=picked, pill_text=pill, hook_title=hook_final,
        cta_text=cta, palette_key="movie", out_mp4=out_mp4, meta_out=meta_out,
        meta_extra={"source": "movie-phrases", "slug": slug, "titleJa": title_ja, "youtubeTitle": yt_title},
        cover_path=cover_png if cover_png.exists() else None,
        verify_png=verify_png,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=["world-daily", "movie-phrases"])
    ap.add_argument("--lang", default="en")
    ap.add_argument("--series", default="casual")
    ap.add_argument("--scene", default="")
    ap.add_argument("--tag", default="01")
    ap.add_argument("--hook", default="")
    ap.add_argument("--batch-default", action="store_true", help="Generate 2 default Shorts for the given world-daily lang")
    ap.add_argument("--slug", default="")
    ap.add_argument("--title-ja", default="")
    ap.add_argument("--indices", default="0,1,2", help="Comma-separated 0-based indices for movie-phrases")
    args = ap.parse_args()

    if args.source == "world-daily":
        if args.batch_default:
            cfg = glm.LANG_CONFIGS[args.lang]
            lang_label = cfg["title"].replace("ちょうどいい", "").replace("フレーズ", "")
            asyncio.run(run_world_daily_short(args.lang, "daily", "reactions", f"{lang_label}ネイティブの定番リアクション3選", "01_daily"))
            s2 = "casual" if (glm.PROJECT_DIR / f"data/{args.lang}/phrases-casual.json").exists() else "travel"
            h2 = f"{lang_label}ネイティブの『本音』3選" if s2 == "casual" else f"{lang_label}旅行で即使える3選"
            sc2 = "honest" if s2 == "casual" else ""
            asyncio.run(run_world_daily_short(args.lang, s2, sc2, h2, f"02_{s2}"))
        else:
            hook = args.hook or f"{glm.LANG_CONFIGS[args.lang]['title']} 厳選3選"
            asyncio.run(run_world_daily_short(args.lang, args.series, args.scene, hook, args.tag))
    else:
        if not args.slug:
            ap.error("--slug is required for --source movie-phrases")
        idxs = [int(x.strip()) for x in args.indices.split(",") if x.strip()]
        asyncio.run(run_movie_short(args.lang, args.slug, args.title_ja, args.hook, idxs))


if __name__ == "__main__":
    main()
