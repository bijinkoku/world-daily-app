#!/usr/bin/env python3
"""
YouTube Shorts（1080x1920 縦型・30fps キネティック演出 v2）共通バッチ生成エンジン
- 対応ソース:
    1) world-daily   : 「❌教科書 vs ⭕ネイティブ本音」SNSエンタメ対比ビジュアル（全30言語対応）
    2) movie-phrases : シネマ黒帯＋フィルム装飾＋1語ハイライト字幕ビジュアル（名作映画30選対応）
- v2 ビジュアル刷新ポイント:
    - 30fps パイプ直接レンダリング（Ken Burns 背景ズーム＋バウンス登場＋赤取り消し線アニメーション）
    - 音声実波形連動のライブイコライザーバー（静止画スライド感を完全払拭）
    - 太黒フチ（アウトライン）バラエティ／SNS字幕＋傾きステッカーバッジ＋ストーリー風プログレスバー
    - 既存 .cache/tts_wav/<lang>/ を100%再利用（TTS待ちほぼゼロ）
    - YouTube Shorts セーフゾーン厳守（上220px・下420px・右164pxのUI被りを完全回避）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_language_media as glm  # noqa: E402

S_WIDTH = 1080
S_HEIGHT = 1920
S_FPS = 30

MOVIE_SYNC_ROOT = Path("/Users/arasuke/Sync/AntigravityProjects/movie-phrases")
MOVIE_REPO_ROOT = Path("/Users/arasuke/AntigravityProjects/01_プロジェクト/movie-phrases")
THUMB_DIR = Path("/Users/arasuke/Sync/AntigravityProjects/world-daily-app/youtube-kit/thumbnails")
FONT_DIR = Path(os.path.expanduser("~/Library/Fonts"))

# セーフゾーン定数（YouTube Shorts UI回避）
SAFE_LEFT = 52
SAFE_RIGHT = 916   # 右端164pxはいいね・コメント・共有ボタン帯のため空ける
SAFE_W = SAFE_RIGHT - SAFE_LEFT  # 864px

THEME_PALETTES = {
    "daily":  {
        "bg1": (14, 24, 38), "bg2": (20, 62, 56),
        "pop": (255, 214, 48), "pop2": (34, 211, 153),
        "sticker_bg": (255, 214, 48), "sticker_fg": (18, 24, 32),
        "sticker_text": "ネイティブ定番！",
    },
    "travel": {
        "bg1": (12, 26, 52), "bg2": (18, 72, 118),
        "pop": (56, 214, 255), "pop2": (255, 214, 48),
        "sticker_bg": (56, 214, 255), "sticker_fg": (10, 22, 42),
        "sticker_text": "旅先で即レス！",
    },
    "food":   {
        "bg1": (36, 18, 14), "bg2": (88, 36, 18),
        "pop": (255, 196, 46), "pop2": (255, 118, 64),
        "sticker_bg": (255, 196, 46), "sticker_fg": (38, 18, 10),
        "sticker_text": "現地グルメ英語！",
    },
    "casual": {
        "bg1": (24, 16, 42), "bg2": (68, 24, 62),
        "pop": (255, 220, 48), "pop2": (255, 92, 138),
        "sticker_bg": (255, 220, 48), "sticker_fg": (22, 14, 34),
        "sticker_text": "教科書 vs 本音！",
    },
    "movie":  {
        "bg1": (10, 10, 16), "bg2": (32, 14, 20),
        "pop": (248, 208, 86), "pop2": (239, 68, 68),
        "sticker_bg": (228, 56, 62), "sticker_fg": (255, 255, 255),
        "sticker_text": "名作シネマ英語！",
    },
}


def load_jp_font(size: int, black: bool = True) -> ImageFont.FreeTypeFont:
    candidates = (
        ["NotoSansJP-Black.otf", "ZenKakuGothicNew-Black.ttf", "NotoSansJP-Bold.otf"]
        if black else
        ["ZenKakuGothicNew-Bold.ttf", "NotoSansJP-Bold.otf", "NotoSansJP-Black.otf"]
    )
    for name in candidates:
        p = FONT_DIR / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return glm.load_font("ja", size)


def load_tgt_font(font_kind: str, size: int) -> ImageFont.FreeTypeFont:
    if font_kind in ("latin", "ja"):
        p = FONT_DIR / "NotoSansJP-Black.otf"
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return glm.load_font(font_kind, size)


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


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
        rem_idx = sum(len(l.split(" ")) for l in lines)
        if cur:
            rest = " ".join([cur] + words[rem_idx + len(cur.split(" ")):])
            lines.append(rest)
        return lines[:max_lines]
    return wrap_ja(draw, text, font, max_w, max_lines)


def draw_outlined_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font,
    fill,
    stroke_fill=(12, 14, 20),
    stroke_width: int = 6,
    shadow_offset: tuple[int, int] | None = (4, 6),
) -> None:
    x, y = xy
    if shadow_offset:
        sx, sy = shadow_offset
        draw.text(
            (x + sx, y + sy), text, font=font,
            fill=(0, 0, 0), stroke_width=stroke_width, stroke_fill=(0, 0, 0),
        )
    draw.text(
        (x, y), text, font=font,
        fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill,
    )


def make_rotated_sticker(text: str, bg_col, fg_col, angle: float = -4.5, font_size: int = 34) -> Image.Image:
    font = load_jp_font(font_size, black=True)
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dummy)
    bb = dd.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad_x, pad_y = 28, 14
    w, h = tw + pad_x * 2 + 16, th + pad_y * 2 + 16
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    # Hard comic drop shadow
    cd.rounded_rectangle([(8, 8), (w - 2, h - 2)], radius=18, fill=(0, 0, 0, 215))
    cd.rounded_rectangle([(2, 2), (w - 8, h - 8)], radius=18, fill=(*bg_col, 255), outline=(255, 255, 255, 255), width=4)
    cd.text((2 + pad_x, 2 + pad_y - bb[1]), text, font=font, fill=(*fg_col, 255))
    return card.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)


def build_rich_bg_source(palette: dict, cover_path: Path | None = None, is_movie: bool = False) -> Image.Image:
    """Ken Burns ズーム用に少し大きめ（1.12倍）のリッチ背景ソースを生成"""
    bw, bh = int(S_WIDTH * 1.12), int(S_HEIGHT * 1.12)
    y = np.repeat(np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None], bw, axis=1)
    c1, c2 = palette["bg1"], palette["bg2"]
    r = (c1[0] * (1.0 - y) + c2[0] * y)
    g = (c1[1] * (1.0 - y) + c2[1] * y)
    b = (c1[2] * (1.0 - y) + c2[2] * y)
    arr = np.stack([r, g, b], axis=-1).clip(0, 255).astype(np.uint8)
    bg = Image.fromarray(arr).convert("RGBA")

    if cover_path and cover_path.exists():
        try:
            cov = Image.open(cover_path).convert("RGB")
            # 既存サムネの右側アートが映えるように右寄りクロップ（映画は中央）
            scale = max(bw / cov.width, bh / cov.height)
            nw, nh = int(cov.width * scale), int(cov.height * scale)
            cov = cov.resize((nw, nh), Image.Resampling.LANCZOS)
            left = (nw - bw) // 2 if is_movie else max(0, nw - bw - int(nw * 0.04))
            top = (nh - bh) // 2
            cov = cov.crop((left, top, left + bw, top + bh))
            cov = cov.filter(ImageFilter.GaussianBlur(radius=6 if is_movie else 10)).convert("RGBA")
            alpha_blend = 0.56 if is_movie else 0.44
            bg = Image.blend(bg, cov, alpha=alpha_blend)
        except Exception:
            pass

    # ダイナミックな斜めポップ光線＆ビネット
    overlay = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    if not is_movie:
        # 雑誌・SNS風の斜めアクセントバンド＋ネオングロー
        pop = palette["pop"]
        pop2 = palette["pop2"]
        od.ellipse([(-180, 120), (620, 920)], fill=(*pop, 40))
        od.ellipse([(bw - 560, bh - 980), (bw + 220, bh - 180)], fill=(*pop2, 46))
        overlay = overlay.filter(ImageFilter.GaussianBlur(90))
        bg = Image.alpha_composite(bg, overlay)

        # 微細なドットパターン（アメコミ／ポップ感）
        dot_layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        dd = ImageDraw.Draw(dot_layer)
        for yy in range(0, bh, 36):
            for xx in range(0, bw, 36):
                dd.ellipse([(xx, yy), (xx + 4, yy + 4)], fill=(255, 255, 255, 18))
        bg = Image.alpha_composite(bg, dot_layer)
    else:
        # シネマ用スポットライト＆上下暗幕
        od.ellipse([(120, 260), (bw - 120, bh - 380)], fill=(255, 224, 150, 28))
        overlay = overlay.filter(ImageFilter.GaussianBlur(110))
        bg = Image.alpha_composite(bg, overlay)

    # 読みやすさ確保のための上下ダークビネット
    vig = np.zeros((bh, bw, 4), dtype=np.uint8)
    dist_y = np.abs(np.linspace(-1.0, 1.0, bh, dtype=np.float32))[:, None]
    alpha_v = np.clip(95 + 115 * (dist_y ** 1.6), 0, 225).astype(np.uint8)
    vig[:, :, 3] = alpha_v
    bg = Image.alpha_composite(bg, Image.fromarray(vig))
    return bg.convert("RGB")


def crop_ken_burns(bg_src: Image.Image, progress: float) -> Image.Image:
    """0.0 -> 1.0 でゆっくり 1.00x -> 1.08x にズームイン"""
    zoom = 1.0 + 0.08 * progress
    cw = int(S_WIDTH / zoom)
    ch = int(S_HEIGHT / zoom)
    cx = bg_src.width // 2
    cy = bg_src.height // 2
    left = max(0, cx - cw // 2)
    top = max(0, cy - ch // 2)
    return bg_src.crop((left, top, left + cw, top + ch)).resize((S_WIDTH, S_HEIGHT), Image.Resampling.BILINEAR)


def synth_se_pop(sr: int, freq_start: float = 520.0, freq_end: float = 980.0, dur: float = 0.09, vol: float = 0.16) -> np.ndarray:
    n = int(sr * dur)
    t = np.linspace(0, dur, n, dtype=np.float32)
    freqs = np.linspace(freq_start, freq_end, n, dtype=np.float32)
    phase = 2.0 * np.pi * np.cumsum(freqs) / sr
    env = np.maximum(0.0, np.sin(np.pi * np.linspace(0, 1, n, dtype=np.float32))) ** 0.7
    return (np.sin(phase) * env * vol).astype(np.float32)


def synth_se_whoosh(sr: int, dur: float = 0.14, vol: float = 0.08) -> np.ndarray:
    rng = np.random.default_rng(123)
    n = int(sr * dur)
    noise = rng.standard_normal(n).astype(np.float32)
    # simple moving average low-pass for soft whoosh
    kernel = np.ones(12, dtype=np.float32) / 12.0
    smooth = np.convolve(noise, kernel, mode="same")
    env = np.maximum(0.0, np.sin(np.pi * np.linspace(0, 1, n, dtype=np.float32))) ** 1.4
    return (smooth * env * vol).astype(np.float32)


def compute_audio_levels(samples: np.ndarray, sr: int, fps: int, total_frames: int) -> np.ndarray:
    spf = sr / fps
    levels = np.zeros(total_frames, dtype=np.float32)
    for f in range(total_frames):
        s0 = int(f * spf)
        s1 = min(len(samples), int((f + 1) * spf))
        if s1 > s0:
            rms = float(np.sqrt(np.mean(samples[s0:s1] ** 2)))
            levels[f] = min(1.0, rms * 4.2)
    return levels


def draw_story_progress(draw: ImageDraw.ImageDraw, seg_idx: int, total_segs: int, seg_prog: float, accent_col) -> None:
    """Instagram / TikTok ストーリー風の上部進行バー（セーフゾーン上端 y=206）"""
    y = 204
    gap = 12
    bar_w = (SAFE_W - gap * (total_segs - 1)) // total_segs
    for i in range(total_segs):
        x0 = SAFE_LEFT + i * (bar_w + gap)
        x1 = x0 + bar_w
        draw.rounded_rectangle([(x0, y), (x1, y + 10)], radius=5, fill=(255, 255, 255, 70))
        if i < seg_idx:
            draw.rounded_rectangle([(x0, y), (x1, y + 10)], radius=5, fill=(*accent_col, 255))
        elif i == seg_idx:
            fw = max(10, int(bar_w * max(0.0, min(1.0, seg_prog))))
            draw.rounded_rectangle([(x0, y), (x0 + fw, y + 10)], radius=5, fill=(*accent_col, 255))


def draw_live_equalizer(draw: ImageDraw.ImageDraw, x_left: int, y_base: int, width: int, max_h: int, level: float, frame_i: int, col1, col2) -> None:
    """音声の実レベルに連動して跳ねるライブ波形バー"""
    n_bars = 26
    gap = 8
    bw = max(6, (width - gap * (n_bars - 1)) // n_bars)
    for i in range(n_bars):
        # 端は低く、中央が高く自然な山型＋フレームごとの揺らぎ
        center_weight = 1.0 - abs((i / (n_bars - 1)) * 2.0 - 1.0) * 0.55
        wave_mod = 0.55 + 0.45 * math.sin(frame_i * 0.42 + i * 0.65)
        h = int(max(8, (0.14 + level * 0.86) * max_h * center_weight * wave_mod))
        x0 = x_left + i * (bw + gap)
        t = i / max(1, n_bars - 1)
        c = tuple(int(col1[k] * (1 - t) + col2[k] * t) for k in range(3))
        draw.rounded_rectangle([(x0, y_base - h), (x0 + bw, y_base)], radius=bw // 2, fill=(*c, 235))


def draw_film_sprockets(draw: ImageDraw.ImageDraw, frame_i: int) -> None:
    """映画モード専用：上下シネマ黒帯＋動くフィルムコマ穴装飾"""
    draw.rectangle([(0, 0), (S_WIDTH, 178)], fill=(6, 6, 10, 255))
    draw.rectangle([(0, 1525), (S_WIDTH, S_HEIGHT)], fill=(6, 6, 10, 255))
    draw.line([(0, 178), (S_WIDTH, 178)], fill=(224, 186, 94, 210), width=4)
    draw.line([(0, 1525), (S_WIDTH, 1525)], fill=(224, 186, 94, 210), width=4)
    # ゆっくり流れるフィルムパーフォレーション
    offset = (frame_i * 3) % 72
    for x in range(-72 + offset, S_WIDTH + 72, 72):
        draw.rounded_rectangle([(x, 128), (x + 36, 156)], radius=6, fill=(248, 224, 152, 75))
        draw.rounded_rectangle([(x, 1546), (x + 36, 1574)], radius=6, fill=(248, 224, 152, 75))


def short_nuance(item: dict) -> str:
    nuance = (item.get("nuance") or "").strip()
    if not nuance:
        return ""
    first = nuance.split("。")[0].strip()
    if len(first) > 34:
        first = first[:33] + "…"
    return f"💡 {first}"


def find_world_daily_cover(lang_id: str, series: str) -> Path | None:
    candidates = [
        THUMB_DIR / f"art_{series}_vintage.jpg",
        THUMB_DIR / f"thumb_{lang_id}_{series}.png",
        THUMB_DIR / f"thumb_en_{series}.png",
        THUMB_DIR / f"thumb_{lang_id}.png",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def render_frame_world_daily(
    *,
    bg_frame: Image.Image,
    palette: dict,
    sticker_img: Image.Image,
    hook_title: str,
    item: dict,
    seg_idx: int,
    total_segs: int,
    seg_t: float,
    seg_dur: float,
    frame_i: int,
    audio_level: float,
    font_kind: str,
    cta_text: str,
    is_cta: bool,
) -> Image.Image:
    canvas = bg_frame.convert("RGBA")
    draw = ImageDraw.Draw(canvas)

    # 1. 上部ストーリープログレスバー
    draw_story_progress(draw, min(seg_idx, total_segs - 1), total_segs, 1.0 if is_cta else seg_t / max(0.01, seg_dur), palette["pop"])

    # 2. 傾きステッカーバッジ（バウンス登場）
    st_scale = ease_out_back(min(1.0, frame_i / 10.0))
    sw = max(10, int(sticker_img.width * st_scale))
    sh = max(10, int(sticker_img.height * st_scale))
    st_resized = sticker_img.resize((sw, sh), Image.Resampling.BILINEAR)
    canvas.alpha_composite(st_resized, (SAFE_LEFT - 6, 224))

    # フレーズ番号のデカポップバッジ（右上セーフ内）
    if not is_cta:
        num_txt = f"{seg_idx + 1}/{total_segs}"
        f_num = load_jp_font(42, black=True)
        nb = draw.textbbox((0, 0), num_txt, font=f_num)
        nw = nb[2] - nb[0]
        bx1 = SAFE_RIGHT - nw - 44
        draw.rounded_rectangle([(bx1 + 5, 240), (SAFE_RIGHT + 5, 306)], radius=20, fill=(0, 0, 0, 190))
        draw.rounded_rectangle([(bx1, 234), (SAFE_RIGHT, 300)], radius=20, fill=(255, 255, 255, 245))
        draw.text((bx1 + 22, 242), num_txt, font=f_num, fill=(18, 22, 32, 255))

    # 3. 特大フック見出し（太黒フチ・バラエティ字幕風）
    f_hook = load_jp_font(54, black=True)
    hook_lines = wrap_ja(draw, hook_title, f_hook, SAFE_W, max_lines=2)
    hy = 330
    for li, line in enumerate(hook_lines):
        col = (255, 255, 255) if li == 0 else palette["pop"]
        draw_outlined_text(draw, (SAFE_LEFT, hy), line, f_hook, fill=col, stroke_width=8, shadow_offset=(5, 7))
        hy += 68

    if is_cta:
        # ラストCTA：巨大ポップ誘導カード＋上下バウンス矢印
        pop_p = ease_out_back(min(1.0, seg_t / 0.35))
        cy = int(560 + (1.0 - pop_p) * 90)
        draw.rounded_rectangle([(SAFE_LEFT + 10, cy + 12), (SAFE_RIGHT + 10, cy + 480 + 12)], radius=36, fill=(0, 0, 0, 210))
        draw.rounded_rectangle([(SAFE_LEFT, cy), (SAFE_RIGHT, cy + 480)], radius=36, fill=(*palette["pop"], 255), outline=(255, 255, 255, 255), width=6)

        f_c1 = load_jp_font(62, black=True)
        f_c2 = load_jp_font(44, black=True)
        draw_outlined_text(draw, (SAFE_LEFT + 44, cy + 54), "全80フレーズ", f_c1, fill=(255, 255, 255), stroke_fill=(18, 22, 32), stroke_width=8, shadow_offset=(4, 5))
        draw_outlined_text(draw, (SAFE_LEFT + 44, cy + 144), "一気に聞き流そう！", f_c1, fill=(18, 22, 32), stroke_fill=(255, 255, 255), stroke_width=6, shadow_offset=None)

        cta_lines = wrap_ja(draw, cta_text, f_c2, SAFE_W - 88, max_lines=2)
        ty = cy + 258
        for l in cta_lines:
            draw.text((SAFE_LEFT + 44, ty), l, font=f_c2, fill=(18, 22, 32, 255))
            ty += 58

        # バウンスする下向き矢印
        arrow_y = cy + 520 + int(math.sin(frame_i * 0.45) * 18)
        f_arr = load_jp_font(84, black=True)
        draw_outlined_text(draw, (SAFE_LEFT + SAFE_W // 2 - 42, arrow_y), "▼", f_arr, fill=palette["pop"], stroke_width=8)
        return canvas.convert("RGB")

    # 4. × 教科書カード（上段：白×赤枠＋アニメーション赤取り消し線）
    tb_text = (item.get("textbook") or "").strip()
    card_top_y = hy + 44
    if tb_text:
        tb_h = 190
        # Comic hard shadow
        draw.rounded_rectangle([(SAFE_LEFT + 8, card_top_y + 10), (SAFE_RIGHT + 8, card_top_y + tb_h + 10)], radius=28, fill=(0, 0, 0, 175))
        draw.rounded_rectangle([(SAFE_LEFT, card_top_y), (SAFE_RIGHT, card_top_y + tb_h)], radius=28, fill=(246, 244, 240, 242), outline=(235, 68, 78, 255), width=6)

        # 赤ラベル「× 教科書っぽく言うと…」
        draw.rounded_rectangle([(SAFE_LEFT + 22, card_top_y - 24), (SAFE_LEFT + 372, card_top_y + 26)], radius=14, fill=(228, 48, 62, 255))
        f_lbl = load_jp_font(26, black=True)
        draw.text((SAFE_LEFT + 40, card_top_y - 18), "×  教科書っぽく言うと…", font=f_lbl, fill=(255, 255, 255, 255))

        f_tb = load_tgt_font(font_kind, 42)
        tb_lines = wrap_latin_or_ja(draw, tb_text, f_tb, SAFE_W - 140, max_lines=2)
        ty = card_top_y + 54
        for l in tb_lines:
            draw.text((SAFE_LEFT + 36, ty), l, font=f_tb, fill=(68, 74, 86, 255))
            ty += 50

        # 0.15s〜0.55sで赤い斜め取り消し線＋ベクター赤バツスタンプがシュッと引かれる！
        slash_p = ease_out_cubic((seg_t - 0.15) / 0.35)
        if slash_p > 0.01:
            x0, y0 = SAFE_LEFT + 28, card_top_y + 124
            x1 = int(x0 + (SAFE_W - 150) * slash_p)
            y1 = int(y0 - 42 * slash_p)
            draw.line([(x0, y0), (x1, y1)], fill=(235, 38, 56, 235), width=12)
            if slash_p > 0.72:
                cx_x, cy_x, r_x = SAFE_RIGHT - 74, card_top_y + 98, 34
                # 白フチ＋極太赤クロス（フォント非依存で確実に美しい）
                for w_l, c_l in [(22, (255, 255, 255, 255)), (12, (232, 36, 54, 255))]:
                    draw.line([(cx_x - r_x, cy_x - r_x), (cx_x + r_x, cy_x + r_x)], fill=c_l, width=w_l)
                    draw.line([(cx_x + r_x, cy_x - r_x), (cx_x - r_x, cy_x + r_x)], fill=c_l, width=w_l)

        native_y_base = card_top_y + tb_h + 46
    else:
        native_y_base = card_top_y + 30

    # 5. ◎ ネイティブの本音カード（主役！バウンス登場＋ネオン枠＋極太フチ文字）
    in_p = ease_out_back(min(1.0, max(0.0, (seg_t - 0.06) / 0.36)))
    ny = int(native_y_base + (1.0 - in_p) * 110)
    nh = 460

    # ポップ立体シャドウ＋ネオンイエロー枠カード
    draw.rounded_rectangle([(SAFE_LEFT + 12, ny + 14), (SAFE_RIGHT + 12, ny + nh + 14)], radius=34, fill=(0, 0, 0, 215))
    draw.rounded_rectangle([(SAFE_LEFT, ny), (SAFE_RIGHT, ny + nh)], radius=34, fill=(18, 22, 34, 246), outline=(*palette["pop"], 255), width=8)

    # 緑/黄の「◎ ネイティブはこう言う！」ピルラベル
    draw.rounded_rectangle([(SAFE_LEFT + 24, ny - 26), (SAFE_LEFT + 416, ny + 30)], radius=16, fill=(*palette["pop"], 255), outline=(18, 22, 34, 255), width=4)
    f_nlbl = load_jp_font(28, black=True)
    draw.text((SAFE_LEFT + 44, ny - 18), "◎  ネイティブはこう言う！", font=f_nlbl, fill=(16, 20, 30, 255))

    # 主役フレーズ（特大太フチ文字）
    tgt_text = item["text"]
    tgt_size = 72 if len(tgt_text) <= 20 else (60 if len(tgt_text) <= 32 else 48)
    f_tgt = load_tgt_font(font_kind, tgt_size)
    tgt_lines = wrap_latin_or_ja(draw, tgt_text, f_tgt, SAFE_W - 68, max_lines=2)
    cy = ny + 56
    for l in tgt_lines:
        draw_outlined_text(draw, (SAFE_LEFT + 34, cy), l, f_tgt, fill=(255, 255, 255), stroke_fill=(8, 10, 16), stroke_width=7, shadow_offset=(4, 5))
        cy += tgt_size + 18

    # カタカナ読み（シアン発光系）
    kana = (item.get("kana") or item.get("pronunciation") or item.get("romaji") or "").strip()
    if kana:
        f_kana = load_jp_font(30, black=False)
        k_lines = wrap_ja(draw, kana, f_kana, SAFE_W - 68, max_lines=1)
        draw.text((SAFE_LEFT + 36, cy + 4), k_lines[0], font=f_kana, fill=(125, 232, 252, 255))
        cy += 48

    # 区切りライン
    draw.line([(SAFE_LEFT + 34, cy + 8), (SAFE_RIGHT - 34, cy + 8)], fill=(*palette["pop"], 150), width=3)

    # 日本語訳（ビビッドイエロー極太）
    ja_text = glm.get_short_ja(item)
    f_ja = load_jp_font(50, black=True)
    ja_lines = wrap_ja(draw, ja_text, f_ja, SAFE_W - 68, max_lines=2)
    jy = cy + 26
    for l in ja_lines:
        draw_outlined_text(draw, (SAFE_LEFT + 34, jy), l, f_ja, fill=palette["pop"], stroke_fill=(12, 14, 22), stroke_width=6, shadow_offset=(3, 4))
        jy += 62

    # ひとことツッコミ（カード最下部）
    tip = short_nuance(item)
    if tip:
        f_tip = load_jp_font(26, black=False)
        draw.text((SAFE_LEFT + 34, ny + nh - 52), tip, font=f_tip, fill=(226, 232, 240, 235))

    # 6. ライブ音声波形イコライザー（カード直下・セーフゾーン内 y=1448）
    eq_y = min(1450, ny + nh + 92)
    draw_live_equalizer(draw, SAFE_LEFT + 20, eq_y, SAFE_W - 40, 62, audio_level, frame_i, palette["pop"], palette["pop2"])

    return canvas.convert("RGB")


def render_frame_movie(
    *,
    bg_frame: Image.Image,
    palette: dict,
    sticker_img: Image.Image,
    hook_title: str,
    item: dict,
    seg_idx: int,
    total_segs: int,
    seg_t: float,
    seg_dur: float,
    frame_i: int,
    audio_level: float,
    font_kind: str,
    cta_text: str,
    is_cta: bool,
) -> Image.Image:
    canvas = bg_frame.convert("RGBA")
    draw = ImageDraw.Draw(canvas)

    # 映画館レターボックス＆動くフィルムパーフォレーション
    draw_film_sprockets(draw, frame_i)

    # ストーリープログレスバー（黒帯の下 y=204）
    draw_story_progress(draw, min(seg_idx, total_segs - 1), total_segs, 1.0 if is_cta else seg_t / max(0.01, seg_dur), palette["pop"])

    # 赤シネマステッカー
    st_scale = ease_out_back(min(1.0, frame_i / 10.0))
    sw = max(10, int(sticker_img.width * st_scale))
    sh = max(10, int(sticker_img.height * st_scale))
    canvas.alpha_composite(sticker_img.resize((sw, sh), Image.Resampling.BILINEAR), (SAFE_LEFT - 4, 226))

    # フックタイトル（映画ポスター風ゴールド＆白太フチ）
    f_hook = load_jp_font(52, black=True)
    hook_lines = wrap_ja(draw, hook_title, f_hook, SAFE_W, max_lines=2)
    hy = 334
    for li, line in enumerate(hook_lines):
        col = palette["pop"] if li == 0 else (255, 255, 255)
        draw_outlined_text(draw, (SAFE_LEFT, hy), line, f_hook, fill=col, stroke_width=8, shadow_offset=(4, 6))
        hy += 66

    if is_cta:
        pop_p = ease_out_back(min(1.0, seg_t / 0.35))
        cy = int(580 + (1.0 - pop_p) * 80)
        draw.rounded_rectangle([(SAFE_LEFT, cy), (SAFE_RIGHT, cy + 430)], radius=32, fill=(18, 16, 22, 238), outline=(*palette["pop"], 255), width=6)
        f_c1 = load_jp_font(58, black=True)
        f_c2 = load_jp_font(40, black=True)
        draw_outlined_text(draw, (SAFE_LEFT + 44, cy + 54), "映画1本まるごと", f_c1, fill=palette["pop"], stroke_width=7)
        draw_outlined_text(draw, (SAFE_LEFT + 44, cy + 136), "80フレーズ解説へ🎬", f_c1, fill=(255, 255, 255), stroke_width=7)
        for idx_l, l in enumerate(wrap_ja(draw, cta_text, f_c2, SAFE_W - 88, max_lines=2)):
            draw.text((SAFE_LEFT + 44, cy + 250 + idx_l * 54), l, font=f_c2, fill=(238, 234, 224, 255))
        arrow_y = cy + 470 + int(math.sin(frame_i * 0.45) * 16)
        draw_outlined_text(draw, (SAFE_LEFT + SAFE_W // 2 - 42, arrow_y), "▼", load_jp_font(80, black=True), fill=palette["pop"], stroke_width=8)
        return canvas.convert("RGB")

    # シネマセリフカード（半透明ダークガラス＋ゴールド上下ライン）
    in_p = ease_out_cubic(min(1.0, seg_t / 0.28))
    cy = int(560 + (1.0 - in_p) * 48)
    ch = 620
    draw.rounded_rectangle([(SAFE_LEFT, cy), (SAFE_RIGHT, cy + ch)], radius=28, fill=(10, 12, 18, 215), outline=(248, 208, 86, 200), width=4)

    # シーン番号タグ
    f_tag = load_jp_font(28, black=True)
    draw.text((SAFE_LEFT + 34, cy + 28), f"SCENE {seg_idx + 1} / {total_segs}   ★ 名セリフ", font=f_tag, fill=(248, 208, 86, 255))

    # カラオケ風に1語ずつハイライトされる英語セリフ
    tgt_text = item["text"]
    words = tgt_text.split(" ")
    tgt_size = 64 if len(tgt_text) <= 26 else (54 if len(tgt_text) <= 44 else 46)
    f_tgt = load_tgt_font(font_kind, tgt_size)
    lines = wrap_latin_or_ja(draw, tgt_text, f_tgt, SAFE_W - 72, max_lines=3)

    # 現在の再生進捗からハイライト語インデックスを算出
    active_word = int((seg_t / max(0.01, seg_dur * 0.82)) * max(1, len(words)))
    ly = cy + 92
    w_counter = 0
    for line in lines:
        lx = SAFE_LEFT + 36
        for w in line.split(" "):
            is_hi = w_counter <= active_word
            col = (255, 224, 102) if is_hi else (255, 255, 255)
            draw_outlined_text(draw, (lx, ly), w, f_tgt, fill=col, stroke_fill=(6, 8, 12), stroke_width=7, shadow_offset=(3, 4))
            wb = draw.textbbox((0, 0), w + " ", font=f_tgt)
            lx += (wb[2] - wb[0])
            w_counter += 1
        ly += tgt_size + 20

    # ゴールド区切り線
    div_y = max(ly + 14, cy + 345)
    draw.line([(SAFE_LEFT + 36, div_y), (SAFE_RIGHT - 36, div_y)], fill=(248, 208, 86, 175), width=3)

    # 日本語訳（映画字幕風・白太フチ）
    ja_text = glm.get_short_ja(item)
    f_ja = load_jp_font(48, black=True)
    ja_lines = wrap_ja(draw, ja_text, f_ja, SAFE_W - 72, max_lines=2)
    jy = div_y + 28
    for l in ja_lines:
        draw_outlined_text(draw, (SAFE_LEFT + 36, jy), l, f_ja, fill=(255, 255, 255), stroke_fill=(8, 10, 14), stroke_width=6, shadow_offset=(3, 4))
        jy += 62

    # ライブ波形バー（シネマゴールド×レッド）
    draw_live_equalizer(draw, SAFE_LEFT + 20, 1455, SAFE_W - 40, 66, audio_level, frame_i, (248, 208, 86), (239, 68, 68))
    return canvas.convert("RGB")


async def render_short_video(
    *,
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
    is_movie: bool = False,
) -> Path:
    cfg = glm.LANG_CONFIGS[lang_id]
    t0 = time.time()
    cache_dir = glm.PROJECT_DIR / f".cache/tts_wav/{lang_id}"
    sem = asyncio.Semaphore(3)

    tasks = []
    for item in items:
        tgt_text = glm.clean_target_text(item["text"], lang_id)
        ja_spoken = glm.clean_ja_text(glm.get_short_ja(item))
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vf"], sem, is_japanese=False, rate="-5%", fallback_voice=cfg["vm"]))
        tasks.append(glm.ensure_tts_wav(cache_dir, ja_spoken, glm.VOICE_JA_F, sem, is_japanese=True, rate="+0%"))
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vm"], sem, is_japanese=False, rate="+0%", fallback_voice=cfg["vf"]))
    wav_results = await asyncio.gather(*tasks)

    # 音声＋控えめSEの構築（各フレーズ開始に軽いポップ/ウーッシュSE）
    sr = glm.SAMPLE_RATE
    se_pop = synth_se_pop(sr, 560.0, 1040.0, dur=0.08, vol=0.14)
    se_whoosh = synth_se_whoosh(sr, dur=0.13, vol=0.07)

    audio_chunks: list[np.ndarray] = []
    seg_ranges: list[tuple[float, float]] = []
    cursor = 0.0

    def add_sil(sec: float) -> None:
        nonlocal cursor
        n = int(round(sec * sr))
        audio_chunks.append(np.zeros(n, dtype=np.float32))
        cursor += n / sr

    def add_arr(arr: np.ndarray) -> None:
        nonlocal cursor
        audio_chunks.append(arr)
        cursor += len(arr) / sr

    def add_wav(path: Path) -> None:
        add_arr(glm.read_wav_samples(path))

    add_arr(se_whoosh)
    for i in range(len(items)):
        wf, wj, wm = wav_results[i * 3], wav_results[i * 3 + 1], wav_results[i * 3 + 2]
        p_start = 0.0 if i == 0 else cursor
        if i > 0:
            add_arr(se_pop)
        add_wav(wf)
        add_sil(0.26)
        add_wav(wj)
        add_sil(0.24)
        add_wav(wm)
        add_sil(0.55)
        seg_ranges.append((p_start, cursor))

    # ラストCTA 2.2秒
    cta_start = cursor
    add_arr(se_pop)
    add_sil(2.12)
    seg_ranges.append((cta_start, cursor))

    full_audio = np.clip(np.concatenate(audio_chunks), -0.98, 0.98)
    total_sec = len(full_audio) / sr
    total_frames = int(math.ceil(total_sec * S_FPS))
    levels = compute_audio_levels(full_audio, sr, S_FPS, total_frames)

    palette = THEME_PALETTES.get(palette_key, THEME_PALETTES["daily"])
    bg_src = build_rich_bg_source(palette, cover_path=cover_path, is_movie=is_movie)
    sticker_img = make_rotated_sticker(palette["sticker_text"], palette["sticker_bg"], palette["sticker_fg"])

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wd_short_v2_") as td:
        tmp = Path(td)
        master_wav = tmp / "master.wav"
        pcm16 = np.clip(full_audio * 32767.0, -32768, 32767).astype(np.int16)
        with wave.open(str(master_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm16.tobytes())

        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24", "-s", f"{S_WIDTH}x{S_HEIGHT}",
            "-r", str(S_FPS), "-i", "-",
            "-i", str(master_wav),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        # 検証用キーフレーム保存タイミング（1フレーズ目の中盤）
        verify_frame_i = int((seg_ranges[0][0] + (seg_ranges[0][1] - seg_ranges[0][0]) * 0.55) * S_FPS)

        try:
            for f in range(total_frames):
                t = f / S_FPS
                # 現在のセグメントを特定
                seg_idx = len(seg_ranges) - 1
                for si, (s0, s1) in enumerate(seg_ranges):
                    if t < s1:
                        seg_idx = si
                        break
                is_cta = (seg_idx == len(items))
                s0, s1 = seg_ranges[seg_idx]
                seg_t = max(0.0, t - s0)
                seg_dur = max(0.05, s1 - s0)
                item = items[-1] if is_cta else items[seg_idx]

                bg_frame = crop_ken_burns(bg_src, f / max(1, total_frames - 1))
                if is_movie:
                    frame = render_frame_movie(
                        bg_frame=bg_frame, palette=palette, sticker_img=sticker_img,
                        hook_title=hook_title, item=item, seg_idx=seg_idx, total_segs=len(items),
                        seg_t=seg_t, seg_dur=seg_dur, frame_i=f, audio_level=float(levels[f]),
                        font_kind=cfg["font"], cta_text=cta_text, is_cta=is_cta,
                    )
                else:
                    frame = render_frame_world_daily(
                        bg_frame=bg_frame, palette=palette, sticker_img=sticker_img,
                        hook_title=hook_title, item=item, seg_idx=seg_idx, total_segs=len(items),
                        seg_t=seg_t, seg_dur=seg_dur, frame_i=f, audio_level=float(levels[f]),
                        font_kind=cfg["font"], cta_text=cta_text, is_cta=is_cta,
                    )

                if verify_png and f == verify_frame_i:
                    verify_png.parent.mkdir(parents=True, exist_ok=True)
                    frame.save(verify_png)

                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"ffmpeg exited with code {ret}")

    meta = {
        "videoPath": str(out_mp4),
        "lang": lang_id,
        "durationSec": round(total_sec, 2),
        "format": "shorts_1080x1920_v2_kinetic",
        "publishWindow": "weekend_sat_sun",
        "hookTitle": hook_title,
        "phrases": [{"text": it["text"], "ja": glm.get_short_ja(it)} for it in items],
        **meta_extra,
    }
    meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SHORTS v2] DONE in {time.time() - t0:.1f}s -> {out_mp4} ({total_sec:.1f}s, {total_frames}f)", flush=True)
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
    verify_png = glm.PROJECT_DIR / ".cache/verify/shorts" / f"{lang_id}_{series}_{tag}_v2.png"
    cover = find_world_daily_cover(lang_id, series)

    pill = f"{cfg['pill']} · {series.upper()}"
    cta = f"▶ 続き80選は関連動画へ｜{cfg['title']}"
    yt_title = f"{hook}｜{cfg['title']} #Shorts"
    return await render_short_video(
        lang_id=lang_id, items=picked, pill_text=pill, hook_title=hook,
        cta_text=cta, palette_key=series, out_mp4=out_mp4, meta_out=meta_out,
        meta_extra={"source": "world-daily", "series": series, "youtubeTitle": yt_title},
        cover_path=cover, verify_png=verify_png, is_movie=False,
    )


async def run_movie_short(lang_id: str, slug: str, title_ja: str, hook: str, indices: list[int]) -> Path:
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
    verify_png = glm.PROJECT_DIR / ".cache/verify/shorts" / f"movie_{slug}_v2.png"

    cfg = glm.LANG_CONFIGS[lang_id]
    pill = f"MOVIE · {cfg['pill']}"
    hook_final = hook or f"『{title_ja}』の名セリフ、日常でこう使う！"
    cta = f"▶ 続き80選（25分）は関連動画へ｜映画フレーズ"
    yt_title = f"{hook_final}｜映画で覚える日常英語 #Shorts"
    return await render_short_video(
        lang_id=lang_id, items=picked, pill_text=pill, hook_title=hook_final,
        cta_text=cta, palette_key="movie", out_mp4=out_mp4, meta_out=meta_out,
        meta_extra={"source": "movie-phrases", "slug": slug, "titleJa": title_ja, "youtubeTitle": yt_title},
        cover_path=cover_png if cover_png.exists() else None,
        verify_png=verify_png, is_movie=True,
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
            asyncio.run(run_world_daily_short(args.lang, "daily", "reactions", f"それ海外だと硬すぎ!? {lang_label}ネイティブ3選", "01_daily"))
            s2 = "casual" if (glm.PROJECT_DIR / f"data/{args.lang}/phrases-casual.json").exists() else "travel"
            h2 = f"教科書には載らない！{lang_label}ネイティブの本音3選" if s2 == "casual" else f"旅先で即使える！{lang_label}サバイバル3選"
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
