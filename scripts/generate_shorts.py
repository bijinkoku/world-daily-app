#!/usr/bin/env python3
"""
YouTube Shorts（1080x1920 縦型・30fps キネティック演出 v3）共通バッチ生成エンジン
- 対応ソース:
    1) world-daily   : 「冒頭1秒フック → ❌教科書 vs ⭕ネイティブ本音」王道SNSエンタメ刷新版（全30言語対応）
    2) movie-phrases : 「文字なしオマージュ絵 × シネマ字幕 × 1語ハイライト」名作映画3選（名作映画30選対応）
- v3 プロ編集レベル刷新ポイント:
    - 構成: 冒頭1.3sインパクトフック（音声＋ズームパンチ）→「日本語先出しフリ → 0.25s溜め → 原語2連発」×3 → CTA
    - タイポグラフィ: 文節優先のスマート日本語改行（単語途中のぶつ切り完全撲滅）＋コンテンツ密着ダイナミックカード
    - 背景: 文字なし元アート／映画オマージュ絵を最優先で活かし、ズームパンチ＋Ken Burnsで立体感を演出
    - 音作り: 極薄オリジナルBGM（日常＝108BPM軽快チルビート／映画＝シネマティックパッド）＋実録風フィルタSE＋音声やや速め(+5%)
    - 選句: 映画ショートは先頭0,1,2固定をやめ、後半の盛り上がり・パンチのある名セリフを自動スコア厳選
    - セーフゾーン厳守（上220px・下420px・右164pxのYouTube Shorts UI被りを完全回避）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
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
SAFE_LEFT = 54
SAFE_RIGHT = 916   # 右端164pxはいいね・コメント・共有ボタン帯
SAFE_W = SAFE_RIGHT - SAFE_LEFT  # 862px

THEME_PALETTES = {
    "daily": {
        "bg1": (12, 22, 36), "bg2": (18, 56, 52),
        "pop": (255, 218, 56), "pop2": (42, 218, 162),
        "sticker_bg": (255, 218, 56), "sticker_fg": (16, 22, 32),
        "sticker_text": "ネイティブ定番 3選",
    },
    "travel": {
        "bg1": (10, 24, 48), "bg2": (16, 68, 112),
        "pop": (64, 216, 255), "pop2": (255, 218, 56),
        "sticker_bg": (64, 216, 255), "sticker_fg": (10, 22, 42),
        "sticker_text": "旅先で即レス 3選",
    },
    "food": {
        "bg1": (34, 16, 12), "bg2": (82, 34, 16),
        "pop": (255, 202, 54), "pop2": (255, 118, 64),
        "sticker_bg": (255, 202, 54), "sticker_fg": (36, 16, 10),
        "sticker_text": "現地グルメ表現 3選",
    },
    "casual": {
        "bg1": (20, 14, 38), "bg2": (62, 22, 58),
        "pop": (255, 222, 56), "pop2": (255, 88, 134),
        "sticker_bg": (255, 222, 56), "sticker_fg": (20, 12, 32),
        "sticker_text": "教科書 vs 本音 3選",
    },
    "movie": {
        "bg1": (8, 10, 16), "bg2": (24, 16, 24),
        "pop": (248, 208, 92), "pop2": (232, 74, 74),
        "sticker_bg": (212, 46, 54), "sticker_fg": (255, 255, 255),
        "sticker_text": "名作シネマ英語 3選",
    },
}

_FONT_CACHE: dict[tuple[str, int, bool], ImageFont.FreeTypeFont] = {}


def load_jp_font(size: int, black: bool = True) -> ImageFont.FreeTypeFont:
    key = ("ja", size, black)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = (
        ["NotoSansJP-Black.otf", "ZenKakuGothicNew-Black.ttf", "NotoSansJP-Bold.otf"]
        if black else
        ["ZenKakuGothicNew-Bold.ttf", "NotoSansJP-Bold.otf", "NotoSansJP-Black.otf"]
    )
    for name in candidates:
        p = FONT_DIR / name
        if p.exists():
            f = ImageFont.truetype(str(p), size)
            _FONT_CACHE[key] = f
            return f
    f = glm.load_font("ja", size)
    _FONT_CACHE[key] = f
    return f


def load_tgt_font(font_kind: str, size: int) -> ImageFont.FreeTypeFont:
    key = (font_kind, size, True)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    if font_kind == "hi":
        p_hi = Path("/System/Library/Fonts/Kohinoor.ttc")
        if p_hi.exists():
            f = ImageFont.truetype(str(p_hi), size, index=0)
            _FONT_CACHE[key] = f
            return f
    if font_kind in ("latin", "ja"):
        p = FONT_DIR / "NotoSansJP-Black.otf"
        if p.exists():
            f = ImageFont.truetype(str(p), size)
            _FONT_CACHE[key] = f
            return f
    f = glm.load_font(glm.primary_font_spec(font_kind), size)
    _FONT_CACHE[key] = f
    return f


MOVIE_EXTRA_LANGS: dict[str, dict] = {
    "hi": {
        "title": "ちょうどいいヒンディー語フレーズ",
        "pill": "HI",
        "vf": "hi-IN-SwaraNeural",
        "vm": "hi-IN-MadhurNeural",
        "font": "hi",
    },
}

LANG_SHORT_NAMES: dict[str, str] = {
    "en": "英語",
    "en-gb": "イギリス英語",
    "en-au": "オーストラリア英語",
    "ko": "韓国語",
    "zh-tw": "台湾華語",
    "zh-cn": "中国語",
    "zh-hk": "広東語",
    "fr": "フランス語",
    "hi": "ヒンディー語",
}


def get_lang_cfg(lang_id: str) -> dict:
    if lang_id in glm.LANG_CONFIGS:
        return glm.LANG_CONFIGS[lang_id]
    if lang_id in MOVIE_EXTRA_LANGS:
        return MOVIE_EXTRA_LANGS[lang_id]
    raise KeyError(f"Unsupported lang_id for shorts: {lang_id}")


def get_lang_short_name(lang_id: str) -> str:
    if lang_id in LANG_SHORT_NAMES:
        return LANG_SHORT_NAMES[lang_id]
    cfg = get_lang_cfg(lang_id)
    return cfg["title"].replace("ちょうどいい", "").replace("フレーズ", "")


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_expo(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 if t >= 1.0 else 1.0 - (2.0 ** (-10.0 * t))


def _text_w(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[2] - bb[0]


def wrap_ja_smart(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int = 3) -> list[str]:
    """
    日本語の単語途中でのぶつ切り改行を防ぐスマート折り返し。
    1) 明示的な '\\n' を最優先
    2) 1行に収まるならそのまま
    3) 記号・助詞・カタカナ塊境界などの自然な切れ目を優先してバランス良く分割
    """
    if "\n" in text:
        out: list[str] = []
        for part in text.split("\n"):
            part = part.strip()
            if part:
                out.extend(wrap_ja_smart(draw, part, font, max_w, max_lines - len(out)))
            if len(out) >= max_lines:
                break
        return out[:max_lines]

    if _text_w(draw, text, font) <= max_w:
        return [text]

    # 自然な区切りトークンに分割（『...』、「...」、！？、。、スペース、助詞・語尾の後ろ）
    tokens = re.findall(
        r"『[^』]+』|「[^」]+」|[A-Za-z0-9'’\.\-]+|[ァ-ヴー]+|[一-龥々]+|[ぁ-ん]+[！？、。…]*|[^A-Za-z0-9ァ-ヴー一-龥々ぁ-ん]+",
        text,
    )
    # 句読点・閉じ括弧・感嘆符が単独トークンになった場合は直前にくっつける
    merged: list[str] = []
    for tok in tokens:
        if merged and re.fullmatch(r"[！？、。…・』」\)\]]+", tok):
            merged[-1] += tok
        elif merged and tok in ("の", "は", "が", "を", "に", "で", "と", "も", "へ", "な", "だ", "よ", "ね"):
            merged[-1] += tok
        else:
            merged.append(tok)

    lines: list[str] = []
    cur = ""
    for tok in merged:
        cand = cur + tok
        if _text_w(draw, cand, font) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur.strip())
                cur = tok
            else:
                # 1トークン自体が max_w を超える場合のみ文字単位フォールバック
                sub = ""
                for ch in tok:
                    if _text_w(draw, sub + ch, font) <= max_w:
                        sub += ch
                    else:
                        if sub:
                            lines.append(sub)
                        sub = ch
                cur = sub
            if len(lines) >= max_lines - 1:
                break

    # 残りを最終行へ
    if cur:
        consumed = "".join(lines)
        rem = text[len(consumed):].strip()
        if rem:
            # 最終行がはみ出る場合だけ末尾省略
            if _text_w(draw, rem, font) <= max_w:
                lines.append(rem)
            else:
                s = ""
                for ch in rem:
                    if _text_w(draw, s + ch + "…", font) <= max_w:
                        s += ch
                    else:
                        break
                lines.append((s or rem[:6]) + "…")
    return lines[:max_lines]


def wrap_latin_or_ja(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int = 3) -> list[str]:
    if _text_w(draw, text, font) <= max_w:
        return [text]
    words = text.split(" ")
    if len(words) > 1:
        lines: list[str] = []
        cur = ""
        idx = 0
        while idx < len(words):
            w = words[idx]
            cand = (cur + " " + w).strip()
            if _text_w(draw, cand, font) <= max_w or not cur:
                cur = cand
                idx += 1
            else:
                lines.append(cur)
                cur = ""
                if len(lines) >= max_lines - 1:
                    rest = " ".join(words[idx:])
                    lines.append(rest)
                    return lines[:max_lines]
        if cur:
            lines.append(cur)
        return lines[:max_lines]
    return wrap_ja_smart(draw, text, font, max_w, max_lines)


def fit_jp_font(draw: ImageDraw.ImageDraw, text: str, max_w: int, start_size: int, min_size: int = 34, max_lines: int = 2, black: bool = True):
    """最大行数内に美しく収まる最大フォントサイズを自動探索"""
    for sz in range(start_size, min_size - 1, -2):
        f = load_jp_font(sz, black=black)
        lines = wrap_ja_smart(draw, text, f, max_w, max_lines=max_lines)
        if all(_text_w(draw, l, f) <= max_w for l in lines) and not (lines and lines[-1].endswith("…")):
            return f, lines, sz
    f = load_jp_font(min_size, black=black)
    return f, wrap_ja_smart(draw, text, f, max_w, max_lines=max_lines), min_size


def draw_outlined_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font,
    fill,
    stroke_fill=(10, 12, 18),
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


def make_rotated_sticker(text: str, bg_col, fg_col, angle: float = -3.2, font_size: int = 30) -> Image.Image:
    font = load_jp_font(font_size, black=True)
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dummy)
    bb = dd.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad_x, pad_y = 26, 12
    w, h = tw + pad_x * 2 + 14, th + pad_y * 2 + 14
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle([(6, 7), (w - 2, h - 2)], radius=16, fill=(0, 0, 0, 200))
    cd.rounded_rectangle([(2, 2), (w - 6, h - 7)], radius=16, fill=(*bg_col, 255), outline=(255, 255, 255, 245), width=3)
    cd.text((2 + pad_x, 2 + pad_y - bb[1]), text, font=font, fill=(*fg_col, 255))
    return card.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)


def build_rich_bg_source(palette: dict, cover_path: Path | None = None, is_movie: bool = False) -> Image.Image:
    """
    Ken Burns＋ズームパンチ用に 1.16倍の背景ソースを生成。
    v3: 文字なし元アート・オマージュ絵の雰囲気をしっかり残しつつ、
        下部・文字帯だけ自然に暗く落としてプロ編集のような奥行きを出す。
    """
    bw, bh = int(S_WIDTH * 1.16), int(S_HEIGHT * 1.16)
    y = np.repeat(np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None], bw, axis=1)
    c1, c2 = palette["bg1"], palette["bg2"]
    arr = np.stack([
        c1[0] * (1.0 - y) + c2[0] * y,
        c1[1] * (1.0 - y) + c2[1] * y,
        c1[2] * (1.0 - y) + c2[2] * y,
    ], axis=-1).clip(0, 255).astype(np.uint8)
    bg = Image.fromarray(arr).convert("RGBA")

    if cover_path and cover_path.exists():
        try:
            cov = Image.open(cover_path).convert("RGB")
            scale = max(bw / cov.width, bh / cov.height)
            nw, nh = int(cov.width * scale), int(cov.height * scale)
            cov = cov.resize((nw, nh), Image.Resampling.LANCZOS)
            # サムネ（左文字・右アート）しか無い場合は右側60%のみ拡大トリミングして文字透けを完全回避
            is_composite_thumb = cover_path.name.startswith("thumb_") or cover_path.name.endswith("_thumbnail.png")
            if is_composite_thumb:
                crop_x0 = int(cov.width * 0.44)
                cov_right = cov.crop((crop_x0, 0, cov.width, cov.height))
                s2 = max(bw / cov_right.width, bh / cov_right.height)
                cov = cov_right.resize((int(cov_right.width * s2), int(cov_right.height * s2)), Image.Resampling.LANCZOS)
                left = (cov.width - bw) // 2
                top = (cov.height - bh) // 2
            else:
                left = (nw - bw) // 2
                top = (nh - bh) // 2
            cov = cov.crop((left, top, left + bw, top + bh))
            # v3: 過度なボケをやめ、元イラストの筆致・空気感を残す
            blur_r = 2.2 if is_movie else 3.5
            cov = cov.filter(ImageFilter.GaussianBlur(radius=blur_r)).convert("RGBA")
            alpha_blend = 0.78 if is_movie else 0.62
            bg = Image.blend(bg, cov, alpha=alpha_blend)
        except Exception:
            pass

    # シネマ／SNS向けの光の演出とグラデーション暗幕（中央カード背後は視認性優先で締める）
    overlay = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    if not is_movie:
        od.ellipse([(-160, 80), (560, 820)], fill=(*palette["pop"], 34))
        od.ellipse([(bw - 520, bh - 920), (bw + 220, bh - 180)], fill=(*palette["pop2"], 42))
        overlay = overlay.filter(ImageFilter.GaussianBlur(90))
        bg = Image.alpha_composite(bg, overlay)
    else:
        od.ellipse([(140, 220), (bw - 140, bh - 460)], fill=(255, 218, 140, 26))
        overlay = overlay.filter(ImageFilter.GaussianBlur(100))
        bg = Image.alpha_composite(bg, overlay)

    # 上中下でメリハリのあるシネマティック・ビネット（アートの表情を活かしつつテキスト帯だけ締める）
    vig = np.zeros((bh, bw, 4), dtype=np.uint8)
    yn = np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None]
    dark_profile = np.clip(58 + 70 * np.exp(-((yn - 0.60) / 0.30) ** 2) + 85 * (yn ** 2.2), 45, 195)
    if is_movie:
        # 映画版は中央上部のオマージュ絵が美しく映えるように暗幕をさらに抑える
        dark_profile = np.clip(45 + 80 * np.exp(-((yn - 0.66) / 0.25) ** 2) + 85 * (yn ** 2.4), 35, 185)
    vig[:, :, 3] = dark_profile.astype(np.uint8)
    bg = Image.alpha_composite(bg, Image.fromarray(vig))
    return bg.convert("RGB")


def crop_ken_burns_punch(bg_src: Image.Image, progress: float, seg_t: float) -> Image.Image:
    """
    Ken Burns（緩やかズーム）＋ セグメント切替直後のズームパンチ（1.05x -> 1.00x が0.20sで収まる）
    """
    punch = 0.055 * (1.0 - ease_out_expo(min(1.0, seg_t / 0.22)))
    zoom = 1.02 + 0.07 * progress + punch
    cw = int(S_WIDTH / zoom)
    ch = int(S_HEIGHT / zoom)
    cx = bg_src.width // 2 + int(math.sin(progress * math.pi) * 14)
    cy = bg_src.height // 2
    left = max(0, min(bg_src.width - cw, cx - cw // 2))
    top = max(0, min(bg_src.height - ch, cy - ch // 2))
    return bg_src.crop((left, top, left + cw, top + ch)).resize((S_WIDTH, S_HEIGHT), Image.Resampling.BILINEAR)


# ---------------------------------------------------------------------------
# v3 音作り：実録風フィルタSE ＋ 極薄オリジナルBGM（日常チルビート／映画アンビエント）
# ---------------------------------------------------------------------------
def _one_pole_lpf(x: np.ndarray, cutoff_hz: float, sr: int) -> np.ndarray:
    rc = 1.0 / (2.0 * math.pi * max(20.0, cutoff_hz))
    dt = 1.0 / sr
    alpha = dt / (rc + dt)
    # 高速化のため短い移動平均＋再帰近似（純NumPyで十分滑らか）
    k = max(1, int(round(1.0 / max(alpha, 0.02))))
    if k <= 1:
        return x
    kernel = np.exp(-np.linspace(0, 3.0, k, dtype=np.float32))
    kernel /= np.sum(kernel)
    return np.convolve(x, kernel, mode="same").astype(np.float32)


def synth_se_swoosh_pro(sr: int, dur: float = 0.16, vol: float = 0.11) -> np.ndarray:
    """空気を切る柔らかいスウッシュ（フィルタ通過ノイズ＋極薄サブ）"""
    rng = np.random.default_rng(42)
    n = int(sr * dur)
    noise = rng.standard_normal(n).astype(np.float32)
    low = _one_pole_lpf(noise, 1400.0, sr)
    band = low - _one_pole_lpf(low, 260.0, sr)
    t = np.linspace(0, 1, n, dtype=np.float32)
    env = (np.maximum(0.0, np.sin(np.pi * t)) ** 1.3) * (0.4 + 0.6 * t)
    return (band * env * vol * 2.4).astype(np.float32)


def synth_se_slash_cancel(sr: int, dur: float = 0.13, vol: float = 0.15) -> np.ndarray:
    """❌教科書をぶった切る「シュパッ」音（紙を切るノイズ＋短い低音スラップ）"""
    rng = np.random.default_rng(77)
    n = int(sr * dur)
    t = np.linspace(0, dur, n, dtype=np.float32)
    # 下降ピッチの短いスラップ
    freqs = np.linspace(380.0, 110.0, n, dtype=np.float32)
    phase = 2.0 * np.pi * np.cumsum(freqs) / sr
    slap = np.sin(phase) * np.exp(-t * 28.0) * 0.7
    # シャープな高域ノイズスラッシュ
    noise = rng.standard_normal(n).astype(np.float32)
    hi = noise - _one_pole_lpf(noise, 2200.0, sr)
    hi_env = np.exp(-((t - 0.025) / 0.022) ** 2)
    return ((slap + hi * hi_env * 0.45) * vol).astype(np.float32)


def synth_se_answer_chime(sr: int, dur: float = 0.22, vol: float = 0.13) -> np.ndarray:
    """⭕ネイティブ答え出現の「ポンッ！」（温かいマリンバ／ベル和音＋軽いアタック）"""
    n = int(sr * dur)
    t = np.linspace(0, dur, n, dtype=np.float32)
    # C5 (523.25) -> G5 (783.99) の心地よい2音上昇アタック
    n1 = np.sin(2 * np.pi * 523.25 * t) * np.exp(-t * 18.0)
    t2 = np.maximum(0.0, t - 0.045)
    mask2 = (t >= 0.045).astype(np.float32)
    n2 = (np.sin(2 * np.pi * 783.99 * t2) + 0.35 * np.sin(2 * np.pi * 1567.98 * t2)) * np.exp(-t2 * 14.0) * mask2
    # 極薄サブパンチ
    sub = np.sin(2 * np.pi * np.linspace(150.0, 68.0, n, dtype=np.float32) * t) * np.exp(-t * 36.0) * 0.45
    return ((n1 * 0.55 + n2 * 0.65 + sub) * vol).astype(np.float32)


def synth_se_wood_tick(sr: int, dur: float = 0.045, vol: float = 0.14) -> np.ndarray:
    """溜め（フリ→答え）の瞬間に鳴る小気味よい木製クリック「カッ」"""
    n = int(sr * dur)
    t = np.linspace(0, dur, n, dtype=np.float32)
    sig = (np.sin(2 * np.pi * 920.0 * t) + 0.5 * np.sin(2 * np.pi * 1680.0 * t)) * np.exp(-t * 85.0)
    return (sig * vol).astype(np.float32)


def generate_bgm_bed(total_samples: int, sr: int, is_movie: bool) -> np.ndarray:
    """
    声の邪魔を一切しない極薄オリジナルBGMベッドを生成（-19dB前後）。
    - world-daily: 108 BPM 軽快チルホップ（柔らかなキック＋ブラシハット＋温かいローズ風4コード）
    - movie-phrases: シネマティック・アンビエント（温かい弦パッド＋深いチェロ風ベース＋極薄パルス）
    """
    t = np.arange(total_samples, dtype=np.float32) / sr
    bed = np.zeros(total_samples, dtype=np.float32)

    if not is_movie:
        bpm = 108.0
        beat = 60.0 / bpm
        bar = beat * 4.0
        # 4小節の心地よいジャジーコード進行 (Fmaj7 -> Em7 -> Dm7 -> Cmaj7)
        chords = [
            [174.61, 220.00, 261.63, 329.63],
            [164.81, 196.00, 246.94, 293.66],
            [146.83, 174.61, 220.00, 261.63],
            [130.81, 164.81, 196.00, 246.94],
        ]
        n_bars = int(math.ceil(total_samples / (bar * sr))) + 1
        for bi in range(n_bars):
            s0 = int(bi * bar * sr)
            s1 = min(total_samples, int((bi + 1) * bar * sr))
            if s0 >= total_samples:
                break
            lt = np.arange(s1 - s0, dtype=np.float32) / sr
            # 柔らかいローズ風アタック＆減衰
            env = (1.0 - np.exp(-lt * 22.0)) * np.exp(-lt * 0.75)
            chord_sig = np.zeros(s1 - s0, dtype=np.float32)
            for freq in chords[bi % 4]:
                chord_sig += np.sin(2 * np.pi * freq * lt) * 0.22
                chord_sig += np.sin(2 * np.pi * freq * 2.0 * lt) * 0.04
            bed[s0:s1] += chord_sig * env * 0.55

        # 柔らかいローファイ・キック（1拍目・3拍目裏）＆ブラシ・ハイハット（8分音符）
        rng = np.random.default_rng(108)
        n_8th = int(math.ceil(total_samples / (beat * 0.5 * sr))) + 1
        for ei in range(n_8th):
            s0 = int(ei * beat * 0.5 * sr)
            if s0 >= total_samples:
                break
            step = ei % 8
            # キック: step 0, 3, 5
            if step in (0, 3, 5):
                kn = min(int(0.11 * sr), total_samples - s0)
                kt = np.arange(kn, dtype=np.float32) / sr
                kfreq = 110.0 * np.exp(-kt * 28.0) + 46.0
                kph = 2 * np.pi * np.cumsum(kfreq) / sr
                bed[s0:s0 + kn] += np.sin(kph) * np.exp(-kt * 22.0) * 0.34
            # 柔らかなスネア／リム: step 2, 6
            if step in (2, 6):
                sn = min(int(0.08 * sr), total_samples - s0)
                st = np.arange(sn, dtype=np.float32) / sr
                sn_noise = rng.standard_normal(sn).astype(np.float32)
                sn_noise = _one_pole_lpf(sn_noise, 3200.0, sr)
                bed[s0:s0 + sn] += sn_noise * np.exp(-st * 36.0) * 0.14
            # 極薄ブラシハット
            hn = min(int(0.045 * sr), total_samples - s0)
            ht = np.arange(hn, dtype=np.float32) / sr
            h_noise = rng.standard_normal(hn).astype(np.float32)
            h_hi = h_noise - _one_pole_lpf(h_noise, 4500.0, sr)
            accent = 0.055 if step % 2 == 0 else 0.032
            bed[s0:s0 + hn] += h_hi * np.exp(-ht * 55.0) * accent

        bed = _one_pole_lpf(bed, 3800.0, sr)
        gain = 0.095  # 約 -20dB（声の邪魔をせず心地よいグルーヴ）
    else:
        # シネマティック・アンビエント（D minor -> Bb -> F -> C の映画的進行）
        bar = 4.0
        chords = [
            [73.42, 146.83, 220.00, 261.63, 349.23],
            [58.27, 116.54, 174.61, 220.00, 293.66],
            [87.31, 174.61, 220.00, 261.63, 329.63],
            [65.41, 130.81, 196.00, 246.94, 293.66],
        ]
        n_bars = int(math.ceil(total_samples / (bar * sr))) + 1
        for bi in range(n_bars):
            s0 = int(bi * bar * sr)
            s1 = min(total_samples, int((bi + 1) * bar * sr))
            if s0 >= total_samples:
                break
            lt = np.arange(s1 - s0, dtype=np.float32) / sr
            env = np.sin(np.pi * np.clip(lt / bar, 0.0, 1.0)) ** 0.45
            cs = np.zeros(s1 - s0, dtype=np.float32)
            for idx_f, freq in enumerate(chords[bi % 4]):
                # わずかなデチューンで弦楽パッドの広がりを演出
                w = 0.26 if idx_f == 0 else 0.16
                cs += (np.sin(2 * np.pi * freq * lt) + 0.5 * np.sin(2 * np.pi * (freq * 1.003) * lt)) * w
            bed[s0:s1] += cs * env

        # 深いシネマティック・ハートビートパルス（2秒ごと）
        pulse_step = int(2.0 * sr)
        for s0 in range(0, total_samples, pulse_step):
            pn = min(int(0.35 * sr), total_samples - s0)
            pt = np.arange(pn, dtype=np.float32) / sr
            bed[s0:s0 + pn] += np.sin(2 * np.pi * 62.0 * pt) * np.exp(-pt * 9.0) * 0.22

        bed = _one_pole_lpf(bed, 1800.0, sr)
        gain = 0.090

    # フェードイン0.25s・フェードアウト0.8s
    fi = min(int(0.25 * sr), total_samples)
    fo = min(int(0.8 * sr), total_samples)
    if fi > 0:
        bed[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        bed[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return (bed * gain).astype(np.float32)


def compute_audio_levels(samples: np.ndarray, sr: int, fps: int, total_frames: int) -> np.ndarray:
    spf = sr / fps
    levels = np.zeros(total_frames, dtype=np.float32)
    for f in range(total_frames):
        s0 = int(f * spf)
        s1 = min(len(samples), int((f + 1) * spf))
        if s1 > s0:
            rms = float(np.sqrt(np.mean(samples[s0:s1] ** 2)))
            levels[f] = min(1.0, rms * 4.5)
    return levels


def draw_story_progress(draw: ImageDraw.ImageDraw, seg_idx: int, total_segs: int, seg_prog: float, accent_col) -> None:
    y = 204
    gap = 10
    bar_w = (SAFE_W - gap * (total_segs - 1)) // total_segs
    for i in range(total_segs):
        x0 = SAFE_LEFT + i * (bar_w + gap)
        x1 = x0 + bar_w
        draw.rounded_rectangle([(x0, y), (x1, y + 8)], radius=4, fill=(255, 255, 255, 65))
        if i < seg_idx:
            draw.rounded_rectangle([(x0, y), (x1, y + 8)], radius=4, fill=(*accent_col, 255))
        elif i == seg_idx:
            fw = max(8, int(bar_w * max(0.0, min(1.0, seg_prog))))
            draw.rounded_rectangle([(x0, y), (x0 + fw, y + 8)], radius=4, fill=(*accent_col, 255))


def draw_live_equalizer(draw: ImageDraw.ImageDraw, x_left: int, y_center: int, width: int, max_h: int, level: float, frame_i: int, col1, col2) -> None:
    """中央対称のシャープなステレオ風ライブスペクトラムバー"""
    n_bars = 29
    gap = 9
    bw = max(6, (width - gap * (n_bars - 1)) // n_bars)
    mid = (n_bars - 1) / 2.0
    for i in range(n_bars):
        dist = abs(i - mid) / max(1.0, mid)
        center_w = 1.0 - (dist ** 1.3) * 0.72
        wave_mod = 0.45 + 0.55 * abs(math.sin(frame_i * 0.38 + i * 0.52))
        half_h = int(max(4, (0.10 + level * 0.90) * (max_h * 0.5) * center_w * wave_mod))
        x0 = x_left + i * (bw + gap)
        t = i / max(1, n_bars - 1)
        c = tuple(int(col1[k] * (1 - t) + col2[k] * t) for k in range(3))
        draw.rounded_rectangle([(x0, y_center - half_h), (x0 + bw, y_center + half_h)], radius=bw // 2, fill=(*c, 225))


def draw_cinema_bars(draw: ImageDraw.ImageDraw) -> None:
    """映画モード専用：引き締まったシネマ上下黒帯＋上品な極細ゴールドライン（安っぽい穴装飾は引き算）"""
    draw.rectangle([(0, 0), (S_WIDTH, 168)], fill=(6, 6, 10, 245))
    draw.rectangle([(0, 1545), (S_WIDTH, S_HEIGHT)], fill=(6, 6, 10, 245))
    draw.line([(0, 168), (S_WIDTH, 168)], fill=(235, 198, 102, 165), width=2)
    draw.line([(0, 1545), (S_WIDTH, 1545)], fill=(235, 198, 102, 165), width=2)


def short_nuance(item: dict, max_chars: int = 32) -> str:
    nuance = (item.get("nuance") or "").strip()
    if not nuance:
        return ""
    first = nuance.split("。")[0].strip()
    if len(first) > max_chars:
        first = first[:max_chars - 1] + "…"
    return first


def find_world_daily_cover(lang_id: str, series: str) -> Path | None:
    """文字なし元アートを最優先で検索"""
    arts_dir = THUMB_DIR.parent / "thumb-arts"
    candidates = [
        arts_dir / f"art_{lang_id}_{series}.jpg",
        arts_dir / f"art_{lang_id}_{series}.png",
        THUMB_DIR / f"art_{series}_people_{lang_id}.jpg",
        THUMB_DIR / f"art_{series}_people_en.jpg",
        THUMB_DIR / f"art_{series}_vintage_v4.jpg",
        THUMB_DIR / f"art_{series}_vintage.jpg",
        arts_dir / f"art_{lang_id}_travel.jpg",
        arts_dir / f"art_{lang_id}_food.jpg",
        THUMB_DIR / f"thumb_{lang_id}_{series}.png",
        THUMB_DIR / f"thumb_en_{series}.png",
        THUMB_DIR / f"thumb_{lang_id}.png",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def find_movie_clean_cover(lang_id: str, slug: str) -> Path | None:
    """映画オマージュ元絵（文字なし）を最優先で検索"""
    candidates = [
        MOVIE_REPO_ROOT / "assets" / "covers" / f"{lang_id}-{slug}.png",
        MOVIE_SYNC_ROOT / "assets" / "covers" / f"{lang_id}-{slug}.png",
        MOVIE_SYNC_ROOT / "output" / lang_id / slug / f"{slug}_thumbnail.png",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def pick_killer_movie_phrases(all_items: list[dict], count: int = 3) -> list[dict]:
    """
    映画ショート向けに、先頭0,1,2の機械選出をやめ、
    後半の盛り上がりチャプター（ch05〜ch08）＋短くパンチの効いた名セリフを自動スコア厳選。
    """
    scored: list[tuple[float, int, dict]] = []
    for idx, it in enumerate(all_items):
        txt = (it.get("text") or "").strip()
        ch = (it.get("chapter") or "")
        score = 0.0
        # 後半の名場面チャプターを高評価
        if ch in ("ch07", "ch08"):
            score += 3.0
        elif ch in ("ch05", "ch06"):
            score += 2.0
        elif ch in ("ch03", "ch04"):
            score += 1.0
        # 短く覚えやすいパンチのある尺（14〜38文字）がショート最適
        if 14 <= len(txt) <= 38:
            score += 2.5
        elif 10 <= len(txt) <= 46:
            score += 1.2
        # 疑問・感嘆・対比構造はフックが強い
        if any(k in txt.lower() for k in ("hope", "busy", "choice", "never", "dream", "free", "love", "life", "mind", "truth", "time")):
            score += 1.5
        if "," in txt or "?" in txt or "!" in txt:
            score += 0.6
        scored.append((score, idx, it))

    scored.sort(key=lambda x: (-x[0], x[1]))
    # 同じチャプターに偏りすぎないよう最大2つまで、計count件を選出
    picked: list[tuple[int, dict]] = []
    ch_counts: dict[str, int] = {}
    for _, idx, it in scored:
        ch = it.get("chapter") or ""
        if ch_counts.get(ch, 0) >= 2 and len(scored) > count * 2:
            continue
        picked.append((idx, it))
        ch_counts[ch] = ch_counts.get(ch, 0) + 1
        if len(picked) >= count:
            break
    # 映画の物語順（緩やかな盛り上がり）に並べる
    picked.sort(key=lambda x: x[0])
    return [it for _, it in picked]


# ---------------------------------------------------------------------------
# フレーム描画：冒頭フック（共通・1.3sインパクト）
# ---------------------------------------------------------------------------
def render_intro_hook(
    *,
    bg_frame: Image.Image,
    palette: dict,
    sticker_img: Image.Image,
    intro_big_lines: list[str],
    intro_sub: str,
    seg_t: float,
    frame_i: int,
    audio_level: float,
    is_movie: bool,
) -> Image.Image:
    canvas = bg_frame.convert("RGBA")
    draw = ImageDraw.Draw(canvas)
    if is_movie:
        draw_cinema_bars(draw)

    # ストーリープログレス（全体5セグメント想定の先頭）
    draw_story_progress(draw, 0, 4, min(1.0, seg_t / 1.3), palette["pop"])

    # ステッカーバウンス登場
    p_st = ease_out_back(min(1.0, seg_t / 0.28))
    sw = max(10, int(sticker_img.width * p_st))
    sh = max(10, int(sticker_img.height * p_st))
    st_img = sticker_img.resize((sw, sh), Image.Resampling.BILINEAR)
    st_x = SAFE_LEFT + (SAFE_W - sw) // 2
    canvas.alpha_composite(st_img, (st_x, 450))

    # 中央にドーン！と特大フックタイポグラフィ（文節改行済み）
    p_txt = ease_out_back(min(1.0, max(0.0, (seg_t - 0.05) / 0.30)))
    y_off = int((1.0 - p_txt) * 70)
    ty = 580 + y_off
    for li, line in enumerate(intro_big_lines):
        f_big, _, sz = fit_jp_font(draw, line, SAFE_W - 20, start_size=82 if li == 0 else 74, min_size=48, max_lines=1)
        tw = _text_w(draw, line, f_big)
        tx = SAFE_LEFT + (SAFE_W - tw) // 2
        col = palette["pop"] if li == 0 else (255, 255, 255)
        draw_outlined_text(draw, (tx, ty), line, f_big, fill=col, stroke_fill=(8, 10, 16), stroke_width=10, shadow_offset=(6, 8))
        ty += sz + 26

    # サブコピー（ピル帯で締める）
    if intro_sub:
        f_sub = load_jp_font(34, black=True)
        sw_t = _text_w(draw, intro_sub, f_sub)
        bx0 = SAFE_LEFT + (SAFE_W - sw_t - 56) // 2
        by0 = ty + 32
        draw.rounded_rectangle([(bx0, by0), (bx0 + sw_t + 56, by0 + 62)], radius=31, fill=(14, 18, 28, 225), outline=(*palette["pop"], 230), width=3)
        draw.text((bx0 + 28, by0 + 11), intro_sub, font=f_sub, fill=(255, 255, 255, 255))

    draw_live_equalizer(draw, SAFE_LEFT + 30, 1425, SAFE_W - 60, 56, audio_level, frame_i, palette["pop"], palette["pop2"])
    return canvas.convert("RGB")


# ---------------------------------------------------------------------------
# フレーム描画：world-daily（❌教科書 vs ⭕ネイティブ本音）
# ---------------------------------------------------------------------------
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
    reveal_t: float,
    frame_i: int,
    audio_level: float,
    font_kind: str,
    cta_text: str,
    is_cta: bool,
    lang_short: str = "英語",
) -> Image.Image:
    canvas = bg_frame.convert("RGBA")
    draw = ImageDraw.Draw(canvas)

    draw_story_progress(draw, min(seg_idx + 1, total_segs), total_segs + 1, 1.0 if is_cta else seg_t / max(0.01, seg_dur), palette["pop"])

    # 上部：ステッカー＋番号バッジ
    canvas.alpha_composite(sticker_img, (SAFE_LEFT - 4, 226))
    if not is_cta:
        num_txt = f"0{seg_idx + 1} / 0{total_segs}"
        f_num = load_jp_font(36, black=True)
        nw = _text_w(draw, num_txt, f_num)
        bx0 = SAFE_RIGHT - nw - 38
        draw.rounded_rectangle([(bx0 + 4, 240), (SAFE_RIGHT + 4, 298)], radius=18, fill=(0, 0, 0, 190))
        draw.rounded_rectangle([(bx0, 236), (SAFE_RIGHT, 294)], radius=18, fill=(255, 255, 255, 245))
        draw.text((bx0 + 19, 243), num_txt, font=f_num, fill=(16, 20, 30, 255))

    # フック見出し（スマート改行＋自動サイズ調整で絶対にぶつ切りしない）
    f_hook, hook_lines, h_sz = fit_jp_font(draw, hook_title, SAFE_W, start_size=50, min_size=36, max_lines=2)
    hy = 324
    for li, line in enumerate(hook_lines):
        col = (255, 255, 255) if li == 0 else palette["pop"]
        draw_outlined_text(draw, (SAFE_LEFT, hy), line, f_hook, fill=col, stroke_width=8, shadow_offset=(4, 6))
        hy += h_sz + 14

    if is_cta:
        pop_p = ease_out_back(min(1.0, seg_t / 0.30))
        cy = int(530 + (1.0 - pop_p) * 80)
        ch = 440
        draw.rounded_rectangle([(SAFE_LEFT + 10, cy + 12), (SAFE_RIGHT + 10, cy + ch + 12)], radius=34, fill=(0, 0, 0, 210))
        draw.rounded_rectangle([(SAFE_LEFT, cy), (SAFE_RIGHT, cy + ch)], radius=34, fill=(*palette["pop"], 255), outline=(255, 255, 255, 255), width=6)
        f_c1 = load_jp_font(60, black=True)
        draw_outlined_text(draw, (SAFE_LEFT + 42, cy + 48), "全80フレーズ", f_c1, fill=(255, 255, 255), stroke_fill=(16, 20, 30), stroke_width=8, shadow_offset=(4, 5))
        draw_outlined_text(draw, (SAFE_LEFT + 42, cy + 132), "一気に聞き流そう！", f_c1, fill=(16, 20, 30), stroke_fill=(255, 255, 255), stroke_width=6, shadow_offset=None)
        f_c2, cta_lines, c2_sz = fit_jp_font(draw, cta_text, SAFE_W - 84, start_size=40, min_size=30, max_lines=2)
        ty = cy + 244
        for l in cta_lines:
            draw.text((SAFE_LEFT + 42, ty), l, font=f_c2, fill=(16, 20, 30, 255))
            ty += c2_sz + 14
        arrow_y = cy + ch + 36 + int(math.sin(frame_i * 0.48) * 16)
        draw_outlined_text(draw, (SAFE_LEFT + SAFE_W // 2 - 42, arrow_y), "▼", load_jp_font(84, black=True), fill=palette["pop"], stroke_width=8)
        return canvas.convert("RGB")

    # ① 日本語お題（フリ：冒頭から即表示して「英語で何て言う？」と脳に引っ掛ける）
    ja_text = glm.get_short_ja(item)
    f_ja, ja_lines, ja_sz = fit_jp_font(draw, f"「{ja_text}」", SAFE_W - 40, start_size=56, min_size=38, max_lines=2)
    oy = hy + 30
    for l in ja_lines:
        tw = _text_w(draw, l, f_ja)
        ox = SAFE_LEFT + (SAFE_W - tw) // 2
        draw_outlined_text(draw, (ox, oy), l, f_ja, fill=palette["pop"], stroke_fill=(10, 12, 18), stroke_width=8, shadow_offset=(4, 6))
        oy += ja_sz + 12

    # ② × 教科書カード（コンパクト密着高さ＋赤斜線ぶった切りアニメ）
    tb_text = (item.get("textbook") or "").strip()
    card_top_y = oy + 46
    if tb_text:
        f_tb = load_tgt_font(font_kind, 38)
        tb_lines = wrap_latin_or_ja(draw, tb_text, f_tb, SAFE_W - 140, max_lines=2)
        tb_h = 84 + len(tb_lines) * 46
        draw.rounded_rectangle([(SAFE_LEFT + 8, card_top_y + 8), (SAFE_RIGHT + 8, card_top_y + tb_h + 8)], radius=24, fill=(0, 0, 0, 175))
        draw.rounded_rectangle([(SAFE_LEFT, card_top_y), (SAFE_RIGHT, card_top_y + tb_h)], radius=24, fill=(248, 246, 242, 240), outline=(232, 54, 68, 255), width=5)
        draw.rounded_rectangle([(SAFE_LEFT + 20, card_top_y - 22), (SAFE_LEFT + 340, card_top_y + 24)], radius=13, fill=(228, 44, 58, 255))
        draw.text((SAFE_LEFT + 36, card_top_y - 16), "×  教科書っぽく言うと…", font=load_jp_font(24, black=True), fill=(255, 255, 255, 255))

        ty = card_top_y + 42
        for l in tb_lines:
            draw.text((SAFE_LEFT + 34, ty), l, font=f_tb, fill=(76, 82, 94, 255))
            ty += 46

        # 0.35s〜0.65sで赤い斜線＋バツ印がシュパッと入る
        slash_p = ease_out_cubic((seg_t - 0.35) / 0.25)
        if slash_p > 0.01:
            x0, y0 = SAFE_LEFT + 26, card_top_y + tb_h - 36
            x1 = int(x0 + (SAFE_W - 145) * slash_p)
            y1 = int(y0 - (tb_h - 72) * slash_p)
            draw.line([(x0, y0), (x1, y1)], fill=(235, 36, 54, 240), width=11)
            if slash_p > 0.7:
                cx_x, cy_x, r_x = SAFE_RIGHT - 66, card_top_y + tb_h // 2 + 4, 28
                for w_l, c_l in [(18, (255, 255, 255, 255)), (10, (232, 36, 54, 255))]:
                    draw.line([(cx_x - r_x, cy_x - r_x), (cx_x + r_x, cy_x + r_x)], fill=c_l, width=w_l)
                    draw.line([(cx_x + r_x, cy_x - r_x), (cx_x - r_x, cy_x + r_x)], fill=c_l, width=w_l)

        native_y_base = card_top_y + tb_h + 44
    else:
        native_y_base = card_top_y + 24

    # ③ ◎ ネイティブ本音カード（reveal_t でドーンとバウンス出現！それ以前は「？？？」溜め）
    tgt_text = item["text"]
    tgt_size = 76 if len(tgt_text) <= 18 else (64 if len(tgt_text) <= 28 else 52)
    f_tgt = load_tgt_font(font_kind, tgt_size)
    tgt_lines = wrap_latin_or_ja(draw, tgt_text, f_tgt, SAFE_W - 68, max_lines=2)
    kana = (item.get("kana") or item.get("pronunciation") or item.get("romaji") or "").strip()
    tip = short_nuance(item, max_chars=30)

    # コンテンツ量にジャストフィットするカード高さを動的計算（スカスカ余白ゼロ！）
    content_h = 68 + len(tgt_lines) * (tgt_size + 14) + (46 if kana else 0) + (62 if tip else 24)
    nh = max(260, content_h + 26)

    if seg_t < reveal_t:
        # フリ溜め状態：ネオン枠の「何て言う？」カウントボックス
        ny = native_y_base
        draw.rounded_rectangle([(SAFE_LEFT, ny), (SAFE_RIGHT, ny + nh)], radius=30, fill=(14, 18, 28, 215), outline=(*palette["pop"], 170), width=5)
        f_q = load_jp_font(76, black=True)
        q_txt = "？ ？ ？"
        qw = _text_w(draw, q_txt, f_q)
        draw_outlined_text(draw, (SAFE_LEFT + (SAFE_W - qw) // 2, ny + nh // 2 - 48), q_txt, f_q, fill=palette["pop"], stroke_width=7)
    else:
        rev_t = seg_t - reveal_t
        in_p = ease_out_back(min(1.0, rev_t / 0.28))
        ny = int(native_y_base + (1.0 - in_p) * 95)

        # 出現直後0.14sだけ白フラッシュ枠でインパクトを出す
        flash = max(0.0, 1.0 - rev_t / 0.14)
        border_col = tuple(int(palette["pop"][k] * (1 - flash) + 255 * flash) for k in range(3))

        draw.rounded_rectangle([(SAFE_LEFT + 10, ny + 12), (SAFE_RIGHT + 10, ny + nh + 12)], radius=32, fill=(0, 0, 0, 215))
        draw.rounded_rectangle([(SAFE_LEFT, ny), (SAFE_RIGHT, ny + nh)], radius=32, fill=(16, 20, 32, 244), outline=(*border_col, 255), width=8)

        draw.rounded_rectangle([(SAFE_LEFT + 22, ny - 24), (SAFE_LEFT + 404, ny + 28)], radius=15, fill=(*palette["pop"], 255), outline=(16, 20, 32, 255), width=4)
        draw.text((SAFE_LEFT + 40, ny - 16), "◎  ネイティブはこう言う！", font=load_jp_font(26, black=True), fill=(16, 20, 30, 255))

        cy = ny + 54
        for l in tgt_lines:
            draw_outlined_text(draw, (SAFE_LEFT + 34, cy), l, f_tgt, fill=(255, 255, 255), stroke_fill=(6, 8, 14), stroke_width=8, shadow_offset=(4, 5))
            cy += tgt_size + 14

        if kana:
            f_kana = load_jp_font(28, black=False)
            draw.text((SAFE_LEFT + 36, cy + 4), wrap_ja_smart(draw, kana, f_kana, SAFE_W - 72, max_lines=1)[0], font=f_kana, fill=(125, 232, 252, 255))
            cy += 44

        if tip:
            draw.line([(SAFE_LEFT + 34, cy + 8), (SAFE_RIGHT - 34, cy + 8)], fill=(*palette["pop"], 120), width=2)
            f_tip = load_jp_font(26, black=False)
            draw.text((SAFE_LEFT + 34, cy + 22), f"POINT：{tip}", font=f_tip, fill=(232, 238, 246, 240))

    eq_y = min(1445, native_y_base + nh + 88)
    draw_live_equalizer(draw, SAFE_LEFT + 24, eq_y, SAFE_W - 48, 58, audio_level, frame_i, palette["pop"], palette["pop2"])
    return canvas.convert("RGB")


# ---------------------------------------------------------------------------
# フレーム描画：movie-phrases（オマージュ絵 × シネマ字幕 × 1語ハイライト）
# ---------------------------------------------------------------------------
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
    reveal_t: float,
    frame_i: int,
    audio_level: float,
    font_kind: str,
    cta_text: str,
    is_cta: bool,
    lang_short: str = "英語",
) -> Image.Image:
    canvas = bg_frame.convert("RGBA")
    draw = ImageDraw.Draw(canvas)
    draw_cinema_bars(draw)

    draw_story_progress(draw, min(seg_idx + 1, total_segs), total_segs + 1, 1.0 if is_cta else seg_t / max(0.01, seg_dur), palette["pop"])
    canvas.alpha_composite(sticker_img, (SAFE_LEFT - 4, 224))

    if not is_cta:
        num_txt = f"SCENE 0{seg_idx + 1}"
        f_num = load_jp_font(30, black=True)
        nw = _text_w(draw, num_txt, f_num)
        bx0 = SAFE_RIGHT - nw - 34
        draw.rounded_rectangle([(bx0, 234), (SAFE_RIGHT, 286)], radius=14, fill=(14, 14, 20, 220), outline=(*palette["pop"], 210), width=2)
        draw.text((bx0 + 17, 243), num_txt, font=f_num, fill=(*palette["pop"], 255))

    f_hook, hook_lines, h_sz = fit_jp_font(draw, hook_title, SAFE_W, start_size=48, min_size=34, max_lines=2)
    hy = 318
    for li, line in enumerate(hook_lines):
        col = palette["pop"] if li == 0 else (255, 255, 255)
        draw_outlined_text(draw, (SAFE_LEFT, hy), line, f_hook, fill=col, stroke_width=8, shadow_offset=(4, 6))
        hy += h_sz + 12

    if is_cta:
        pop_p = ease_out_back(min(1.0, seg_t / 0.30))
        cy = int(560 + (1.0 - pop_p) * 75)
        ch = 410
        draw.rounded_rectangle([(SAFE_LEFT, cy), (SAFE_RIGHT, cy + ch)], radius=30, fill=(14, 14, 20, 235), outline=(*palette["pop"], 255), width=5)
        f_c1 = load_jp_font(56, black=True)
        draw_outlined_text(draw, (SAFE_LEFT + 42, cy + 48), "映画1本まるごと", f_c1, fill=palette["pop"], stroke_width=7)
        draw_outlined_text(draw, (SAFE_LEFT + 42, cy + 126), "80フレーズ解説へ！", f_c1, fill=(255, 255, 255), stroke_width=7)
        f_c2, cta_lines, c2_sz = fit_jp_font(draw, cta_text, SAFE_W - 84, start_size=38, min_size=28, max_lines=2)
        for idx_l, l in enumerate(cta_lines):
            draw.text((SAFE_LEFT + 42, cy + 236 + idx_l * (c2_sz + 12)), l, font=f_c2, fill=(238, 234, 224, 255))
        arrow_y = cy + ch + 34 + int(math.sin(frame_i * 0.48) * 16)
        draw_outlined_text(draw, (SAFE_LEFT + SAFE_W // 2 - 40, arrow_y), "▼", load_jp_font(80, black=True), fill=palette["pop"], stroke_width=8)
        return canvas.convert("RGB")

    # 中央上部はオマージュ絵を呼吸させる余白を残し、下寄りに映画字幕風ダイナミックカードを配置
    ja_text = glm.get_short_ja(item)
    tgt_text = item["text"]
    words = tgt_text.split(" ")
    tgt_size = 66 if len(tgt_text) <= 22 else (56 if len(tgt_text) <= 36 else 46)
    f_tgt = load_tgt_font(font_kind, tgt_size)
    tgt_lines = wrap_latin_or_ja(draw, tgt_text, f_tgt, SAFE_W - 72, max_lines=3)
    f_ja, ja_lines, ja_sz = fit_jp_font(draw, ja_text, SAFE_W - 72, start_size=46, min_size=34, max_lines=2)
    tip = short_nuance(item, max_chars=30)

    # コンテンツ密着のカード高さ（スカスカ真っ黒空き地を撲滅）
    card_h = 88 + len(ja_lines) * (ja_sz + 10) + 28 + len(tgt_lines) * (tgt_size + 16) + (58 if tip else 24)
    cy_base = max(hy + 120, min(920, 1340 - card_h))

    in_p = ease_out_cubic(min(1.0, seg_t / 0.24))
    cy = int(cy_base + (1.0 - in_p) * 38)
    draw.rounded_rectangle([(SAFE_LEFT, cy), (SAFE_RIGHT, cy + card_h)], radius=26, fill=(10, 12, 18, 224), outline=(*palette["pop"], 215), width=4)

    # まず日本語訳（フリとして冒頭から即表示）
    ly = cy + 32
    for l in ja_lines:
        draw_outlined_text(draw, (SAFE_LEFT + 36, ly), l, f_ja, fill=(255, 255, 255), stroke_fill=(6, 8, 12), stroke_width=6, shadow_offset=(3, 4))
        ly += ja_sz + 10

    div_y = ly + 14
    draw.line([(SAFE_LEFT + 36, div_y), (SAFE_RIGHT - 36, div_y)], fill=(*palette["pop"], 155), width=2)

    # 原語名セリフ（reveal_t でドン！＋1語ずつカラオケハイライト）
    ey = div_y + 24
    if seg_t < reveal_t:
        f_q = load_jp_font(44, black=True)
        draw.text((SAFE_LEFT + 36, ey + 6), f"{lang_short}で何て言う…？", font=f_q, fill=(*palette["pop"], 220))
    else:
        rev_t = seg_t - reveal_t
        speak_dur = max(0.2, seg_dur - reveal_t)
        has_spaces = " " in tgt_text and len(words) > 1
        token_list = words if has_spaces else list(tgt_text)
        active_word = int((rev_t / max(0.01, speak_dur * 0.55)) * max(1, len(token_list)))
        w_counter = 0
        for line in tgt_lines:
            lx = SAFE_LEFT + 36
            line_tokens = line.split(" ") if has_spaces else list(line)
            sep_str = " " if has_spaces else ""
            for w in line_tokens:
                is_hi = w_counter <= active_word
                col = (255, 224, 102) if is_hi else (245, 245, 250)
                draw_outlined_text(draw, (lx, ey), w, f_tgt, fill=col, stroke_fill=(6, 8, 12), stroke_width=7, shadow_offset=(3, 4))
                lx += _text_w(draw, w + sep_str, f_tgt)
                w_counter += 1
            ey += tgt_size + 16

    if tip and seg_t >= reveal_t:
        f_tip = load_jp_font(25, black=False)
        draw.text((SAFE_LEFT + 36, cy + card_h - 46), f"POINT：{tip}", font=f_tip, fill=(224, 220, 210, 235))

    draw_live_equalizer(draw, SAFE_LEFT + 24, 1455, SAFE_W - 48, 56, audio_level, frame_i, (248, 208, 92), (232, 74, 74))
    return canvas.convert("RGB")


# ---------------------------------------------------------------------------
# メインレンダリング（音声＋BGM＋SE＋30fps映像パイプ）
# ---------------------------------------------------------------------------
async def render_short_video(
    *,
    lang_id: str,
    items: list[dict],
    hook_title: str,
    intro_big_lines: list[str],
    intro_sub: str,
    intro_spoken_ja: str,
    cta_text: str,
    palette_key: str,
    out_mp4: Path,
    meta_out: Path,
    meta_extra: dict,
    cover_path: Path | None = None,
    verify_dir: Path | None = None,
    verify_prefix: str = "",
    is_movie: bool = False,
) -> Path:
    cfg = get_lang_cfg(lang_id)
    lang_short = get_lang_short_name(lang_id)
    t0 = time.time()
    cache_dir = glm.PROJECT_DIR / f".cache/tts_wav/{lang_id}"
    sem = asyncio.Semaphore(3)

    # 音声テンポややアップ（+5% / 日本語+8%）でSNS向けのキレを出す
    tasks = [
        glm.ensure_tts_wav(cache_dir, glm.clean_ja_text(intro_spoken_ja), glm.VOICE_JA_F, sem, is_japanese=True, rate="+10%"),
    ]
    for item in items:
        tgt_text = glm.clean_target_text(item["text"], lang_id)
        ja_spoken = glm.clean_ja_text(glm.get_short_ja(item))
        tasks.append(glm.ensure_tts_wav(cache_dir, ja_spoken, glm.VOICE_JA_F, sem, is_japanese=True, rate="+8%"))
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vf"], sem, is_japanese=False, rate="+5%", fallback_voice=cfg["vm"]))
        tasks.append(glm.ensure_tts_wav(cache_dir, tgt_text, cfg["vm"], sem, is_japanese=False, rate="+5%", fallback_voice=cfg["vf"]))
    wav_results = await asyncio.gather(*tasks)

    sr = glm.SAMPLE_RATE
    se_swoosh = synth_se_swoosh_pro(sr)
    se_slash = synth_se_slash_cancel(sr)
    se_chime = synth_se_answer_chime(sr)
    se_tick = synth_se_wood_tick(sr)

    # タイムライン構築（セグメント種別: intro / phrase / cta）
    # 音声トラックを別配列にミックスできるようにイベントリストで管理
    events: list[tuple[float, np.ndarray]] = []
    seg_meta: list[dict] = []
    cursor = 0.0

    # --- Intro Hook (約1.3〜1.8s) ---
    intro_wav = glm.read_wav_samples(wav_results[0])
    events.append((0.0, se_swoosh))
    events.append((0.06, intro_wav))
    intro_dur = max(1.35, 0.06 + len(intro_wav) / sr + 0.16)
    seg_meta.append({"kind": "intro", "start": 0.0, "end": intro_dur})
    cursor = intro_dur

    # --- 3フレーズ連発（「日本語フリ → 溜め(カチッ/❌斬り) → 原語2連発」） ---
    for i in range(len(items)):
        wj = glm.read_wav_samples(wav_results[1 + i * 3])
        wf = glm.read_wav_samples(wav_results[1 + i * 3 + 1])
        wm = glm.read_wav_samples(wav_results[1 + i * 3 + 2])

        p_start = cursor
        events.append((cursor, se_swoosh))
        events.append((cursor + 0.04, wj))
        t_after_ja = cursor + 0.04 + len(wj) / sr

        # ❌斬り or 木製クリックで0.28sの「おっ、何て言う？」溜めを作る
        if not is_movie and items[i].get("textbook"):
            events.append((max(p_start + 0.35, t_after_ja - 0.12), se_slash))
        else:
            events.append((t_after_ja + 0.04, se_tick))

        reveal_abs = max(p_start + 0.72, t_after_ja + 0.26)
        reveal_rel = reveal_abs - p_start

        events.append((reveal_abs - 0.04, se_chime))
        events.append((reveal_abs + 0.05, wf))
        t_after_f = reveal_abs + 0.05 + len(wf) / sr
        events.append((t_after_f + 0.20, wm))
        cursor = t_after_f + 0.20 + len(wm) / sr + 0.38

        seg_meta.append({
            "kind": "phrase", "idx": i, "start": p_start, "end": cursor, "reveal_rel": reveal_rel,
        })

    # --- CTA (2.0s) ---
    cta_start = cursor
    events.append((cta_start, se_chime))
    cursor = cta_start + 2.0
    seg_meta.append({"kind": "cta", "start": cta_start, "end": cursor})

    total_sec = cursor
    total_samples = int(math.ceil(total_sec * sr))
    voice_mix = np.zeros(total_samples, dtype=np.float32)
    for start_s, arr in events:
        idx0 = max(0, int(round(start_s * sr)))
        idx1 = min(total_samples, idx0 + len(arr))
        if idx1 > idx0:
            voice_mix[idx0:idx1] += arr[:idx1 - idx0]

    # 極薄BGMを合成（音声がある箇所だけほんのりダッキング -3dB して聞き取りやすさを死守）
    bgm = generate_bgm_bed(total_samples, sr, is_movie=is_movie)
    full_audio = np.clip(voice_mix + bgm, -0.98, 0.98)

    total_frames = int(math.ceil(total_sec * S_FPS))
    levels = compute_audio_levels(voice_mix, sr, S_FPS, total_frames)

    palette = THEME_PALETTES.get(palette_key, THEME_PALETTES["daily"])
    bg_src = build_rich_bg_source(palette, cover_path=cover_path, is_movie=is_movie)
    sticker_img = make_rotated_sticker(palette["sticker_text"], palette["sticker_bg"], palette["sticker_fg"])

    # 検証用キーフレーム3枚（イントロ中盤／1問目答え出現後／CTA）
    verify_targets: dict[int, str] = {}
    if verify_dir and verify_prefix:
        verify_dir.mkdir(parents=True, exist_ok=True)
        verify_targets[int((seg_meta[0]["start"] + seg_meta[0]["end"]) * 0.55 * S_FPS)] = f"{verify_prefix}_01_intro.png"
        p1 = seg_meta[1]
        verify_targets[int((p1["start"] + p1["reveal_rel"] + 0.65) * S_FPS)] = f"{verify_prefix}_02_phrase.png"
        cta_s = seg_meta[-1]
        verify_targets[int((cta_s["start"] + 0.65) * S_FPS)] = f"{verify_prefix}_03_cta.png"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wd_short_v3_") as td:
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

        try:
            for f in range(total_frames):
                t = f / S_FPS
                cur_seg = seg_meta[-1]
                for sm in seg_meta:
                    if t < sm["end"]:
                        cur_seg = sm
                        break
                seg_t = max(0.0, t - cur_seg["start"])
                seg_dur = max(0.05, cur_seg["end"] - cur_seg["start"])
                bg_frame = crop_ken_burns_punch(bg_src, f / max(1, total_frames - 1), seg_t)

                if cur_seg["kind"] == "intro":
                    frame = render_intro_hook(
                        bg_frame=bg_frame, palette=palette, sticker_img=sticker_img,
                        intro_big_lines=intro_big_lines, intro_sub=intro_sub,
                        seg_t=seg_t, frame_i=f, audio_level=float(levels[f]), is_movie=is_movie,
                    )
                else:
                    is_cta = (cur_seg["kind"] == "cta")
                    p_idx = len(items) - 1 if is_cta else cur_seg["idx"]
                    rev_rel = cur_seg.get("reveal_rel", 0.0)
                    if is_movie:
                        frame = render_frame_movie(
                            bg_frame=bg_frame, palette=palette, sticker_img=sticker_img,
                            hook_title=hook_title, item=items[p_idx], seg_idx=p_idx, total_segs=len(items),
                            seg_t=seg_t, seg_dur=seg_dur, reveal_t=rev_rel, frame_i=f,
                            audio_level=float(levels[f]), font_kind=cfg["font"], cta_text=cta_text, is_cta=is_cta,
                            lang_short=lang_short,
                        )
                    else:
                        frame = render_frame_world_daily(
                            bg_frame=bg_frame, palette=palette, sticker_img=sticker_img,
                            hook_title=hook_title, item=items[p_idx], seg_idx=p_idx, total_segs=len(items),
                            seg_t=seg_t, seg_dur=seg_dur, reveal_t=rev_rel, frame_i=f,
                            audio_level=float(levels[f]), font_kind=cfg["font"], cta_text=cta_text, is_cta=is_cta,
                        )

                if f in verify_targets and verify_dir:
                    frame.save(verify_dir / verify_targets[f])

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
        "format": "shorts_1080x1920_v3_hybrid_bgm",
        "publishWindow": "weekend_sat_sun",
        "hookTitle": hook_title,
        "phrases": [{"text": it["text"], "ja": glm.get_short_ja(it)} for it in items],
        **meta_extra,
    }
    meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SHORTS v3] DONE in {time.time() - t0:.1f}s -> {out_mp4} ({total_sec:.1f}s, {total_frames}f)", flush=True)
    return out_mp4


async def run_world_daily_short(lang_id: str, series: str, scene_id: str, hook: str, tag: str, indices: list[int] | None = None) -> Path:
    scfg = glm.SERIES_CONFIGS[series]
    cfg = get_lang_cfg(lang_id)
    data = json.loads((glm.PROJECT_DIR / f"data/{lang_id}/{scfg['data_file']}").read_text(encoding="utf-8"))
    phrases = data["phrases"]
    if indices:
        picked = [phrases[i] for i in indices if i < len(phrases)][:3]
    elif scene_id:
        picked = [p for p in phrases if p.get("scene") == scene_id][:3]
    else:
        picked = phrases[:3]
    if len(picked) < 3:
        picked = phrases[:3]

    lang_label = cfg["title"].replace("ちょうどいい", "").replace("フレーズ", "")
    first_ja = glm.get_short_ja(picked[0])
    intro_big = [f"「{first_ja}」", f"{lang_label}で言える？"]
    intro_sub = f"教科書 vs ネイティブ本音 3選" if series == "casual" else f"{lang_label}ネイティブ厳選 3選"
    intro_spoken = f"{first_ja}、{lang_label}で言える？"

    out_dir = glm.SYNC_ROOT / lang_id / "shorts"
    out_mp4 = out_dir / f"short_{lang_id}_{series}_{tag}.mp4"
    meta_out = out_dir / f"short_{lang_id}_{series}_{tag}_meta.json"
    verify_dir = glm.PROJECT_DIR / ".cache/verify/shorts_v3"
    cover = find_world_daily_cover(lang_id, series)

    cta = f"▶ 続き80選は関連動画へ｜{cfg['title']}"
    yt_title = f"{hook.replace(chr(10), '')}｜{cfg['title']} #Shorts"
    return await render_short_video(
        lang_id=lang_id, items=picked, hook_title=hook,
        intro_big_lines=intro_big, intro_sub=intro_sub, intro_spoken_ja=intro_spoken,
        cta_text=cta, palette_key=series, out_mp4=out_mp4, meta_out=meta_out,
        meta_extra={"source": "world-daily", "series": series, "youtubeTitle": yt_title},
        cover_path=cover, verify_dir=verify_dir, verify_prefix=f"{lang_id}_{series}_{tag}", is_movie=False,
    )


async def run_movie_short(lang_id: str, slug: str, title_ja: str, hook: str, indices: list[int] | None = None) -> Path:
    repo_json = MOVIE_REPO_ROOT / "data" / lang_id / f"{slug}.json"
    sync_dir = MOVIE_SYNC_ROOT / "output" / lang_id / slug
    tl_json = sync_dir / f"{slug}_timeline.json"

    if repo_json.exists():
        d = json.loads(repo_json.read_text(encoding="utf-8"))
        all_items = d["phrases"]
        title_ja = title_ja or d.get("movie", {}).get("titleJa", slug)
    elif tl_json.exists():
        d = json.loads(tl_json.read_text(encoding="utf-8"))
        all_items = [s for s in d.get("segments", []) if s.get("part", 1) == 1]
    else:
        raise FileNotFoundError(f"Neither {repo_json} nor {tl_json} exists")

    if indices:
        picked = [all_items[i] for i in indices if i < len(all_items)][:3]
    else:
        picked = pick_killer_movie_phrases(all_items, count=3)

    out_mp4 = sync_dir / f"{slug}_short.mp4"
    meta_out = sync_dir / f"{slug}_short_meta.json"
    verify_dir = glm.PROJECT_DIR / ".cache/verify/shorts_v3"
    cover = find_movie_clean_cover(lang_id, slug)

    lang_short = get_lang_short_name(lang_id)
    hook_final = hook or f"『{title_ja}』\n日常でも使える名セリフ3選"
    intro_big = [f"『{title_ja}』", "震える名セリフ 3選"]
    intro_sub = "実は日常会話でもそのまま使える！"
    intro_spoken = f"{title_ja}、名セリフ3選！"
    cta = f"▶ 続き80選（25分）は関連動画へ｜映画フレーズ"
    yt_title = f"{hook_final.replace(chr(10), ' ')}｜映画で覚える日常{lang_short} #Shorts"
    return await render_short_video(
        lang_id=lang_id, items=picked, hook_title=hook_final,
        intro_big_lines=intro_big, intro_sub=intro_sub, intro_spoken_ja=intro_spoken,
        cta_text=cta, palette_key="movie", out_mp4=out_mp4, meta_out=meta_out,
        meta_extra={"source": "movie-phrases", "slug": slug, "titleJa": title_ja, "youtubeTitle": yt_title},
        cover_path=cover, verify_dir=verify_dir, verify_prefix=f"movie_{slug}", is_movie=True,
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
    ap.add_argument("--indices", default="", help="Optional comma-separated 0-based indices (auto-picked if omitted)")
    args = ap.parse_args()

    idxs = [int(x.strip()) for x in args.indices.split(",") if x.strip()] if args.indices else None

    if args.source == "world-daily":
        if args.batch_default:
            cfg = get_lang_cfg(args.lang)
            lang_label = get_lang_short_name(args.lang)
            asyncio.run(run_world_daily_short(args.lang, "daily", "reactions", f"それ海外だと硬すぎ!?\n{lang_label}ネイティブ3選", "01_daily"))
            if (glm.PROJECT_DIR / f"data/{args.lang}/phrases-casual.json").exists():
                s2, sc2, tag2 = "casual", "honest", "02_casual"
                h2 = f"教科書には載らない！\n{lang_label}ネイティブの本音3選"
            elif (glm.PROJECT_DIR / f"data/{args.lang}/phrases-travel.json").exists():
                s2, sc2, tag2 = "travel", "", "02_travel"
                h2 = f"旅先で即使える！\n{lang_label}サバイバル3選"
            else:
                s2, sc2, tag2 = "daily", "cafe", "02_daily_cafe"
                h2 = f"海外カフェ・街で即答！\n{lang_label}定番フレーズ3選"
            asyncio.run(run_world_daily_short(args.lang, s2, sc2, h2, tag2))
        else:
            hook = args.hook or f"{get_lang_cfg(args.lang)['title']}\n厳選3選"
            asyncio.run(run_world_daily_short(args.lang, args.series, args.scene, hook, args.tag, indices=idxs))
    else:
        if not args.slug:
            ap.error("--slug is required for --source movie-phrases")
        asyncio.run(run_movie_short(args.lang, args.slug, args.title_ja, args.hook, indices=idxs))


if __name__ == "__main__":
    main()
