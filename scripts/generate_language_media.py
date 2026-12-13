#!/usr/bin/env python3
"""
World Daily 全17言語対応 汎用メディア一括生成エンジン
- 入力: /Users/arasuke/AntigravityProjects/01_プロジェクト/world-daily-app/data/<lang>/phrases.json
- 出力: /Users/arasuke/Sync/AntigravityProjects/world-daily-app/<lang>/
    - audio-daily/ : シーン別8本 + 全80フレーズ通し版MP3 + タイムラインJSON
    - video-daily/ : Full HD動画(1920x1080, 30fps, H.264+AAC) + YouTubeチャプター.txt
- 音声仕様: 確定済みv1仕様（冒頭説明なし・チャイムなし、現地語メイン -15 LUFS / 日本語控えめ -21 LUFS）
- 使い方:
    python generate_language_media.py --lang es-mx
    python generate_language_media.py --lang zh-tw
    python generate_language_media.py --lang es-mx --audio-only
"""

from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import hashlib
import json
import math
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FFMPEG = "/Users/arasuke/.gemini/antigravity/bin/ffmpeg"
FFPROBE = "/Users/arasuke/.gemini/antigravity/bin/ffprobe"
PROJECT_DIR = Path("/Users/arasuke/AntigravityProjects/01_プロジェクト/world-daily-app")
SYNC_ROOT = Path("/Users/arasuke/Sync/AntigravityProjects/world-daily-app")

VOICE_JA_F = "ja-JP-NanamiNeural"
SAMPLE_RATE = 44100
WIDTH = 1920
HEIGHT = 1080
FPS = 30
WORKERS = 4

FONT_LATIN_BOLD = ("/System/Library/Fonts/Avenir Next.ttc", 0)
FONT_LATIN_DEMI = ("/System/Library/Fonts/Avenir Next.ttc", 2)
FONT_LATIN_MED = ("/System/Library/Fonts/Avenir Next.ttc", 5)
FONT_CJK_MED = ("/System/Library/Fonts/STHeiti Medium.ttc", 0)
FONT_KO_BOLD = ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 6)
FONT_KO_MED = ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 2)
FONT_JA_W6 = ("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", 0)
FONT_JA_W4 = ("/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc", 0)
FONT_JA_W3 = ("/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc", 0)
FONT_UNI = ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", 0)
FONT_KHMER = ("/System/Library/Fonts/Supplemental/Khmer Sangam MN.ttf", 0)

# 全17言語のネイティブ男女TTS＆動画設定
LANG_CONFIGS: dict[str, dict] = {
    "en":    {"title": "ちょうどいい英語フレーズ", "pill": "EN", "vf": "en-US-AvaMultilingualNeural", "vm": "en-US-AndrewMultilingualNeural", "font": "latin"},
    "en-gb": {"title": "ちょうどいいイギリス英語フレーズ", "pill": "UK", "vf": "en-GB-SoniaNeural", "vm": "en-GB-RyanNeural", "font": "latin"},
    "ko":    {"title": "ちょうどいい韓国語フレーズ", "pill": "KO", "vf": "ko-KR-SunHiNeural", "vm": "ko-KR-HyunsuMultilingualNeural", "font": "ko"},
    "zh-tw": {"title": "ちょうどいい台湾華語フレーズ", "pill": "TW", "vf": "zh-TW-HsiaoChenNeural", "vm": "zh-TW-HsiaoYuNeural", "font": "cjk"},
    "zh-cn": {"title": "ちょうどいい中国語フレーズ", "pill": "CN", "vf": "zh-CN-XiaoxiaoNeural", "vm": "zh-CN-YunxiNeural", "font": "cjk"},
    "zh-hk": {"title": "ちょうどいい香港広東語フレーズ", "pill": "HK", "vf": "zh-HK-HiuMaanNeural", "vm": "zh-HK-WanLungNeural", "font": "cjk"},
    "es-mx": {"title": "ちょうどいいメキシコスペイン語", "pill": "MX", "vf": "es-MX-DaliaNeural", "vm": "es-MX-JorgeNeural", "font": "latin"},
    "es-es": {"title": "ちょうどいいスペイン語フレーズ", "pill": "ES", "vf": "es-ES-ElviraNeural", "vm": "es-ES-AlvaroNeural", "font": "latin"},
    "fr":    {"title": "ちょうどいいフランス語フレーズ", "pill": "FR", "vf": "fr-FR-DeniseNeural", "vm": "fr-FR-HenriNeural", "font": "latin"},
    "it":    {"title": "ちょうどいいイタリア語フレーズ", "pill": "IT", "vf": "it-IT-ElsaNeural", "vm": "it-IT-DiegoNeural", "font": "latin"},
    "de":    {"title": "ちょうどいいドイツ語フレーズ", "pill": "DE", "vf": "de-DE-KatjaNeural", "vm": "de-DE-ConradNeural", "font": "latin"},
    "pt-br": {"title": "ちょうどいいブラジルポルトガル語", "pill": "BR", "vf": "pt-BR-FranciscaNeural", "vm": "pt-BR-AntonioNeural", "font": "latin"},
    "th":    {"title": "ちょうどいいタイ語フレーズ", "pill": "TH", "vf": "th-TH-PremwadeeNeural", "vm": "th-TH-NiwatNeural", "font": "uni"},
    "vi":    {"title": "ちょうどいいベトナム語フレーズ", "pill": "VI", "vf": "vi-VN-HoaiMyNeural", "vm": "vi-VN-NamMinhNeural", "font": "uni"},
    "id":    {"title": "ちょうどいいインドネシア語フレーズ", "pill": "ID", "vf": "id-ID-GadisNeural", "vm": "id-ID-ArdiNeural", "font": "latin"},
    "fil":   {"title": "ちょうどいいフィリピン語フレーズ", "pill": "PH", "vf": "fil-PH-BlessicaNeural", "vm": "fil-PH-AngeloNeural", "font": "latin"},
    "km":    {"title": "ちょうどいいカンボジア語フレーズ", "pill": "KH", "vf": "km-KH-SreymomNeural", "vm": "km-KH-PisethNeural", "font": "khmer"},
}


def load_font(spec: tuple[str, int], size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(spec[0], size, index=spec[1])


def primary_font_spec(font_kind: str) -> tuple[str, int]:
    if font_kind == "cjk":
        return FONT_CJK_MED
    if font_kind == "ko":
        return FONT_KO_BOLD
    if font_kind == "khmer":
        return FONT_KHMER
    if font_kind == "uni":
        return FONT_UNI
    return FONT_LATIN_BOLD


def secondary_font_spec(font_kind: str) -> tuple[str, int]:
    if font_kind == "cjk":
        return FONT_CJK_MED
    if font_kind == "ko":
        return FONT_KO_MED
    if font_kind == "khmer":
        return FONT_KHMER
    if font_kind == "uni":
        return FONT_UNI
    return FONT_JA_W4


def is_special_script(ch: str, font_kind: str) -> bool:
    cp = ord(ch)
    if font_kind == "ko":
        return (0xAC00 <= cp <= 0xD7A3) or (0x1100 <= cp <= 0x11FF) or (0x3130 <= cp <= 0x318F)
    if font_kind == "cjk":
        return 0x4E00 <= cp <= 0x9FFF
    if font_kind == "khmer":
        return 0x1780 <= cp <= 0x17FF
    if font_kind == "uni":
        return (0x0E00 <= cp <= 0x0E7F) or (0x1E00 <= cp <= 0x1EFF)
    return False


def split_runs(text: str, font_kind: str) -> list[tuple[bool, str]]:
    if not text:
        return []
    runs: list[tuple[bool, str]] = []
    cur = is_special_script(text[0], font_kind)
    buf = [text[0]]
    for ch in text[1:]:
        flag = is_special_script(ch, font_kind)
        if flag == cur:
            buf.append(ch)
        else:
            runs.append((cur, "".join(buf)))
            cur = flag
            buf = [ch]
    runs.append((cur, "".join(buf)))
    return runs


def measure_mixed(draw: ImageDraw.ImageDraw, text: str, ja_f: ImageFont.FreeTypeFont, sp_f: ImageFont.FreeTypeFont, font_kind: str) -> float:
    total = 0.0
    for flag, seg in split_runs(text, font_kind):
        total += draw.textlength(seg, font=(sp_f if flag else ja_f))
    return total


def draw_mixed(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, ja_f: ImageFont.FreeTypeFont, sp_f: ImageFont.FreeTypeFont, font_kind: str, fill: tuple[int, int, int, int]) -> None:
    x = float(xy[0])
    y = xy[1]
    for flag, seg in split_runs(text, font_kind):
        f = sp_f if flag else ja_f
        y_off = 1 if (flag and font_kind in ("ko", "cjk")) else 0
        draw.text((int(round(x)), y + y_off), seg, font=f, fill=fill)
        x += draw.textlength(seg, font=f)


def fit_mixed(draw: ImageDraw.ImageDraw, text: str, ja_spec: tuple[str, int], sp_spec: tuple[str, int], font_kind: str, max_size: int, min_size: int, max_width: int, step: int = 1):
    for size in range(max_size, min_size - 1, -step):
        jf = load_font(ja_spec, size)
        sf = load_font(sp_spec, size)
        if measure_mixed(draw, text, jf, sf, font_kind) <= max_width:
            return jf, sf
    return load_font(ja_spec, min_size), load_font(sp_spec, min_size)


def wrap_mixed(draw: ImageDraw.ImageDraw, text: str, ja_f: ImageFont.FreeTypeFont, sp_f: ImageFont.FreeTypeFont, font_kind: str, max_width: int, max_lines: int = 2) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text:
        test = cur + ch
        if measure_mixed(draw, test, ja_f, sp_f, font_kind) <= max_width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    elif cur and len(lines) == max_lines:
        lines[-1] = lines[-1][:-1] + "…"
    return lines


def fit_text_font(draw: ImageDraw.ImageDraw, text: str, spec: tuple[str, int], max_size: int, min_size: int, max_width: int, step: int = 2) -> ImageFont.FreeTypeFont:
    for size in range(max_size, min_size - 1, -step):
        font = load_font(spec, size)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            return font
    return load_font(spec, min_size)


def clean_ja_text(text: str) -> str:
    text = text.replace("／", "、").replace(" / ", "、").replace("/", "、")
    text = re.sub(r"（([^）]+)）", r"、\1", text)
    text = re.sub(r"\(([^)]+)\)", r"、\1", text)
    text = re.sub(r"、+", "、", text).strip("、 ")
    return text


def clean_target_text(text: str, lang_id: str) -> str:
    if "/" not in text and "／" not in text:
        return text
    sep = "、" if lang_id in ("zh-tw", "zh-cn", "zh-hk") else ", "
    return re.sub(r"\s*[/／]\s*", sep, text)


def run_ffmpeg(args: list[str]) -> None:
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def get_wav_duration(path: Path) -> float:
    res = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


def make_silence(path: Path, sec: float) -> None:
    run_ffmpeg(["-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono", "-t", f"{sec:.2f}", "-c:a", "pcm_s16le", str(path)])


async def ensure_tts_wav(cache_dir: Path, text: str, voice: str, sem: asyncio.Semaphore, is_japanese: bool = False, rate: str = "+0%", fallback_voice: str | None = None) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    key_src = f"v1|{voice}|{rate}|{'ja' if is_japanese else 'tgt'}|{text}"
    h = hashlib.sha1(key_src.encode("utf-8")).hexdigest()[:16]
    wav_path = cache_dir / f"{h}.wav"
    if wav_path.exists() and wav_path.stat().st_size > 1000:
        return wav_path

    mp3_tmp = cache_dir / f"{h}.raw.mp3"
    async with sem:
        voices_to_try = [voice] + ([fallback_voice] if fallback_voice and fallback_voice != voice else [])
        last_err = None
        success = False
        for v_try in voices_to_try:
            for attempt in range(6):
                try:
                    await asyncio.wait_for(edge_tts.Communicate(text=text, voice=v_try, rate=rate).save(str(mp3_tmp)), timeout=25.0)
                    await asyncio.sleep(0.40)
                    success = True
                    break
                except Exception as e:
                    last_err = e
                    mp3_tmp.unlink(missing_ok=True)
                    await asyncio.sleep(2.0 * (attempt + 1))
            if success:
                break
        if not success:
            raise RuntimeError(f"TTS failed for '{text}' ({voice}): {last_err}") from last_err

    if is_japanese:
        af = "silenceremove=start_periods=1:start_threshold=-50dB,highshelf=f=4500:g=-3.5,loudnorm=I=-21:TP=-2.0:LRA=9"
    else:
        af = "silenceremove=start_periods=1:start_threshold=-50dB,loudnorm=I=-15:TP=-1.5:LRA=11"
    run_ffmpeg(["-i", str(mp3_tmp), "-af", af, "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(wav_path)])
    mp3_tmp.unlink(missing_ok=True)
    return wav_path


def concat_mp3(wavs: list[Path], out: Path, title: str, album: str, track: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        for w in wavs:
            escaped = str(w).replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")
        lst = Path(f.name)
    try:
        run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(lst),
            "-af", "alimiter=limit=0.95",
            "-c:a", "libmp3lame", "-b:a", "192k",
            "-metadata", f"title={title}",
            "-metadata", "artist=World Daily",
            "-metadata", f"album={album}",
            "-metadata", f"track={track}",
            str(out),
        ])
    finally:
        lst.unlink(missing_ok=True)


def read_wav_samples(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def format_timestamp(sec: float) -> str:
    s = int(round(sec))
    m, r = divmod(s, 60)
    return f"{m:02d}:{r:02d}"


def build_base_background(accent_rgb: tuple[int, int, int]) -> Image.Image:
    y = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]
    top_col = np.array([17, 22, 30], dtype=np.float32)
    bot_col = np.array([12, 15, 22], dtype=np.float32)
    grad = top_col[None, None, :] * (1.0 - y[:, :, None]) + bot_col[None, None, :] * y[:, :, None]
    dx = (x - 0.5) * 1.4
    dy = (y - 0.48) * 1.4
    vignette = np.clip(1.0 - 0.28 * (dx * dx + dy * dy), 0.72, 1.0)[:, :, None]
    base = Image.fromarray(np.clip(grad * vignette, 0, 255).astype(np.uint8)).convert("RGBA")
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([WIDTH - 700, -320, WIDTH + 220, 560], fill=(*accent_rgb, 24))
    gd.ellipse([-300, HEIGHT - 460, 580, HEIGHT + 320], fill=(245, 180, 90, 16))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=140))
    return Image.alpha_composite(base, glow)


def make_orb_sprite(radius: int, rgb: tuple[int, int, int], alpha: int) -> Image.Image:
    pad = radius
    size = radius * 2 + pad * 2
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([pad, pad, pad + radius * 2, pad + radius * 2], fill=(*rgb, alpha))
    return img.filter(ImageFilter.GaussianBlur(radius=int(radius * 0.65)))


def compute_audio_envelopes(samples: np.ndarray, total_frames: int) -> np.ndarray:
    spf = SAMPLE_RATE / FPS
    env = np.zeros(total_frames, dtype=np.float32)
    for f in range(total_frames):
        s0 = int(f * spf)
        s1 = min(len(samples), int((f + 1) * spf))
        if s1 > s0:
            chunk = samples[s0:s1]
            env[f] = min(1.0, float(np.sqrt(np.mean(chunk * chunk))) * 4.5)
    smooth = np.zeros_like(env)
    val = 0.0
    for i in range(total_frames):
        target = env[i]
        val = (val * 0.45 + target * 0.55) if target > val else (val * 0.78 + target * 0.22)
        smooth[i] = val
    return smooth


def render_scene_chunk(task: dict) -> dict:
    scene_idx = task["scene_idx"]
    scene_info = task["scene_info"]
    entries = task["entries"]
    f_start = task["frame_start"]
    f_end = task["frame_end"]
    total_sec = task["total_sec"]
    envelopes = task["envelopes"]
    chunk_mp4 = Path(task["chunk_mp4"])
    snap_path = Path(task["snap_path"]) if task.get("snap_path") else None
    brand_title = task["brand_title"]
    pill_prefix = task["pill_prefix"]
    font_kind = task["font_kind"]

    accent_rgb = hex_to_rgb(scene_info.get("color", "#10b981"))
    ja_accent_rgb = (148, 163, 184)
    base_bg = build_base_background(accent_rgb)
    orb1 = make_orb_sprite(220, accent_rgb, 26)
    orb2 = make_orb_sprite(190, (245, 190, 110), 18)

    p_spec = primary_font_spec(font_kind)
    s_spec = secondary_font_spec(font_kind)

    f_brand = load_font(FONT_JA_W6, 26)
    f_scene = load_font(FONT_JA_W4, 24)
    f_counter = load_font(FONT_LATIN_DEMI, 28)
    f_pill = load_font(FONT_JA_W6, 20)
    f_label = load_font(FONT_JA_W6, 21)
    f_reading = load_font(FONT_LATIN_MED, 28)
    f_nuance_ja = load_font(FONT_JA_W3, 24)
    f_nuance_sp = load_font(s_spec, 24)

    tmp_draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    brand_w = int(tmp_draw.textlength(brand_title, font=f_brand))
    sep_x = 124 + brand_w + 26

    layout_cache = {}
    for e in entries:
        item = e["item"]
        pid = item["id"]
        main_font = fit_text_font(tmp_draw, item["text"], p_spec, 104, 52, 1520, step=4)
        ja_font = fit_text_font(tmp_draw, item["ja"], FONT_JA_W4, 42, 28, 1520, step=2)
        tip_ja_f, tip_sp_f = fit_mixed(tmp_draw, item["pronunciationTip"], FONT_JA_W4, s_spec, font_kind, 25, 17, 1035, step=1)
        alts = item.get("alt") or []
        alt_str = "  /  ".join(alts[:2]) if alts else ""
        alt_ja_f, alt_sp_f = fit_mixed(tmp_draw, alt_str, FONT_JA_W4, s_spec, font_kind, 22, 16, 1035, step=1) if alt_str else (load_font(FONT_JA_W4, 22), load_font(s_spec, 22))
        nuance_lines = wrap_mixed(tmp_draw, item["nuance"], f_nuance_ja, f_nuance_sp, font_kind, 1035, max_lines=2)
        layout_cache[pid] = {
            "main_font": main_font,
            "ja_font": ja_font,
            "tip_ja_f": tip_ja_f,
            "tip_sp_f": tip_sp_f,
            "alt_str": alt_str,
            "alt_ja_f": alt_ja_f,
            "alt_sp_f": alt_sp_f,
            "nuance_lines": nuance_lines,
        }

    ffmpeg_cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        str(chunk_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    t0_wall = time.time()
    snapped = False
    snap_target_t = entries[0]["steps"]["t2"][0] + 0.5 if entries else 0.0

    for frame_idx in range(f_start, f_end):
        t = frame_idx / FPS
        active = entries[0]
        for i, entry in enumerate(entries):
            next_start = entries[i + 1]["start"] if i + 1 < len(entries) else total_sec + 10.0
            if t < next_start - 0.12:
                active = entry
                break
            active = entry

        item = active["item"]
        steps = active["steps"]
        p_start = active["start"]
        p_end = active["end"]
        p_dur = max(0.01, p_end - p_start)
        lay = layout_cache[item["id"]]

        local_t = t - p_start
        enter_alpha = ease_out_cubic((local_t + 0.12) / 0.32)
        slide_y = int((1.0 - enter_alpha) * 26)

        cur_step = None
        for k in ("t1", "ja", "t2", "t3"):
            s0, s1 = steps[k]
            if s0 - 0.05 <= t <= s1 + 0.12:
                cur_step = k
                break

        ja_alpha = ease_out_cubic((t - (steps["ja"][0] - 0.15)) / 0.30)
        note_alpha = ease_out_cubic((t - (steps["t2"][0] - 0.25)) / 0.40)

        frame = base_bg.copy()
        ox1 = int(280 + math.sin(t * 0.28) * 110)
        oy1 = int(160 + math.cos(t * 0.22) * 65)
        ox2 = int(1240 + math.cos(t * 0.24) * 120)
        oy2 = int(520 + math.sin(t * 0.19) * 70)
        frame.alpha_composite(orb1, (ox1 - orb1.width // 2, oy1 - orb1.height // 2))
        frame.alpha_composite(orb2, (ox2 - orb2.width // 2, oy2 - orb2.height // 2))

        overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)

        # 上部ヘッダー
        od.ellipse([92, 74, 108, 90], fill=(*accent_rgb, 235))
        od.text((124, 67), brand_title, font=f_brand, fill=(235, 240, 247, 235))
        od.line([(sep_x, 70), (sep_x, 94)], fill=(255, 255, 255, 45), width=2)
        od.text((sep_x + 22, 69), f"{scene_idx:02d}  {scene_info['title']}", font=f_scene, fill=(168, 180, 198, 220))

        counter_txt = f"{active['index']:02d}  /  {active['total']:02d}"
        cb = od.textbbox((0, 0), counter_txt, font=f_counter)
        od.text((WIDTH - 92 - (cb[2] - cb[0]), 66), counter_txt, font=f_counter, fill=(185, 196, 212, 225))
        od.line([(92, 126), (WIDTH - 92, 126)], fill=(255, 255, 255, 18), width=1)

        # ステップピル
        step_defs = [("t1", f"{pill_prefix} 1"), ("ja", "日本語"), ("t2", f"{pill_prefix} 2"), ("t3", f"{pill_prefix} 3")]
        pill_w, pill_h, pill_gap = 126, 40, 18
        total_pw = len(step_defs) * pill_w + (len(step_defs) - 1) * pill_gap
        px0 = (WIDTH - total_pw) // 2
        py0 = 192

        for s_i, (s_key, s_label) in enumerate(step_defs):
            px = px0 + s_i * (pill_w + pill_gap)
            is_cur = cur_step == s_key
            is_done = t > steps[s_key][1] + 0.12
            if is_cur:
                fill_col = (*accent_rgb, 48) if s_key != "ja" else (148, 163, 184, 52)
                border_col = (*accent_rgb, 230) if s_key != "ja" else (203, 213, 225, 210)
                txt_col = (248, 250, 252, 255)
            elif is_done:
                fill_col, border_col, txt_col = (255, 255, 255, 14), (255, 255, 255, 42), (180, 192, 208, 195)
            else:
                fill_col, border_col, txt_col = (255, 255, 255, 7), (255, 255, 255, 24), (120, 134, 152, 150)

            od.rounded_rectangle([px, py0, px + pill_w, py0 + pill_h], radius=20, fill=fill_col, outline=border_col, width=2 if is_cur else 1)
            tb = od.textbbox((0, 0), s_label, font=f_pill)
            od.text((px + (pill_w - (tb[2] - tb[0])) // 2, py0 + (pill_h - (tb[3] - tb[1])) // 2 - 2), s_label, font=f_pill, fill=txt_col)

        # メインフレーズ（ピンイン等 reading がある場合は上に少し寄せて併記）
        reading_val = item.get("reading")
        has_reading = isinstance(reading_val, str) and bool(reading_val.strip())
        main_font = lay["main_font"]
        main_text = item["text"]
        mb = od.textbbox((0, 0), main_text, font=main_font)
        mx = (WIDTH - (mb[2] - mb[0])) // 2
        my = (296 if has_reading else 326) + (104 - main_font.size) // 2 + slide_y

        en_a = int(255 * enter_alpha)
        if cur_step in ("t1", "t2", "t3"):
            od.text((mx, my + 3), main_text, font=main_font, fill=(*accent_rgb, int(45 * enter_alpha)))
            od.text((mx, my), main_text, font=main_font, fill=(250, 252, 255, en_a))
        else:
            od.text((mx, my), main_text, font=main_font, fill=(224, 232, 242, en_a))

        if has_reading:
            rt = item["reading"]
            rb = od.textbbox((0, 0), rt, font=f_reading)
            rx = (WIDTH - (rb[2] - rb[0])) // 2
            od.text((rx, 424 + slide_y), rt, font=f_reading, fill=(*accent_rgb, int(215 * enter_alpha)))

        # 日本語訳
        if ja_alpha > 0.01:
            ja_font = lay["ja_font"]
            ja_text = item["ja"]
            jb = od.textbbox((0, 0), ja_text, font=ja_font)
            jx = (WIDTH - (jb[2] - jb[0])) // 2
            jy = (488 if has_reading else 486) + (42 - ja_font.size) // 2 + int((1.0 - ja_alpha) * 14)
            ja_color = (226, 234, 244, int(230 * ja_alpha)) if cur_step == "ja" else (164, 178, 196, int(205 * ja_alpha))
            od.text((jx, jy), ja_text, font=ja_font, fill=ja_color)

        # 音声ビジュアライザー
        amp = float(envelopes[frame_idx - f_start])
        n_bars, bar_w, bar_gap = 29, 5, 11
        vx0 = (WIDTH - (n_bars * bar_w + (n_bars - 1) * bar_gap)) // 2
        vy_center = 604
        bar_rgb = ja_accent_rgb if cur_step == "ja" else accent_rgb
        for b_i in range(n_bars):
            dist = abs(b_i - (n_bars - 1) / 2.0) / ((n_bars - 1) / 2.0)
            bell = math.cos(dist * math.pi * 0.5) ** 1.4
            wave_mod = 0.68 + 0.32 * math.sin(t * 11.0 + b_i * 0.72)
            bh = int(6 + (54 * amp * bell * wave_mod))
            bx = vx0 + b_i * (bar_w + bar_gap)
            alpha_b = int(65 + 165 * min(1.0, amp * 1.4) * bell)
            od.rounded_rectangle([bx, vy_center - bh // 2, bx + bar_w, vy_center + bh // 2], radius=3, fill=(*bar_rgb, alpha_b))

        # 下部キュレーションカード
        if note_alpha > 0.01:
            card_w, card_h = 1280, 236
            cx0 = (WIDTH - card_w) // 2
            cy0 = 684 + int((1.0 - note_alpha) * 18)
            od.rounded_rectangle([cx0, cy0, cx0 + card_w, cy0 + card_h], radius=22, fill=(24, 31, 43, int(195 * note_alpha)), outline=(255, 255, 255, int(28 * note_alpha)), width=1)
            od.rounded_rectangle([cx0 + 24, cy0 + 28, cx0 + 29, cy0 + card_h - 28], radius=3, fill=(*accent_rgb, int(210 * note_alpha)))

            od.text((cx0 + 54, cy0 + 28), "発音のコツ", font=f_label, fill=(*accent_rgb, int(235 * note_alpha)))
            tip_ja_f, tip_sp_f = lay["tip_ja_f"], lay["tip_sp_f"]
            draw_mixed(od, (cx0 + 186, cy0 + 26 + (25 - tip_ja_f.size) // 2), item["pronunciationTip"], tip_ja_f, tip_sp_f, font_kind, (235, 241, 248, int(240 * note_alpha)))

            od.line([(cx0 + 54, cy0 + 76), (cx0 + card_w - 44, cy0 + 76)], fill=(255, 255, 255, int(18 * note_alpha)), width=1)
            od.text((cx0 + 54, cy0 + 96), "ニュアンス", font=f_label, fill=(168, 182, 200, int(225 * note_alpha)))
            for li, line in enumerate(lay["nuance_lines"]):
                draw_mixed(od, (cx0 + 186, cy0 + 94 + li * 34), line, f_nuance_ja, f_nuance_sp, font_kind, (203, 213, 225, int(230 * note_alpha)))

            if lay["alt_str"]:
                alt_ja_f, alt_sp_f = lay["alt_ja_f"], lay["alt_sp_f"]
                od.text((cx0 + 54, cy0 + 178), "別の言い方", font=f_label, fill=(148, 163, 184, int(205 * note_alpha)))
                draw_mixed(od, (cx0 + 186, cy0 + 178 + (22 - alt_ja_f.size) // 2), lay["alt_str"], alt_ja_f, alt_sp_f, font_kind, (186, 200, 218, int(220 * note_alpha)))

        # プログレスバー
        pbar_w = 420
        pbar_x = (WIDTH - pbar_w) // 2
        pbar_y = 976
        p_prog = max(0.0, min(1.0, (t - p_start) / p_dur))
        od.rounded_rectangle([pbar_x, pbar_y, pbar_x + pbar_w, pbar_y + 6], radius=3, fill=(255, 255, 255, 24))
        if p_prog > 0.01:
            od.rounded_rectangle([pbar_x, pbar_y, pbar_x + max(6, int(pbar_w * p_prog)), pbar_y + 6], radius=3, fill=(*accent_rgb, 210))

        tot_prog = max(0.0, min(1.0, t / max(0.01, total_sec)))
        od.rectangle([0, HEIGHT - 4, int(WIDTH * tot_prog), HEIGHT], fill=(*accent_rgb, 180))

        composed = Image.alpha_composite(frame, overlay).convert("RGB")
        if snap_path is not None and not snapped and t >= snap_target_t:
            snapped = True
            composed.save(snap_path)
        proc.stdin.write(composed.tobytes())

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg chunk {scene_idx} failed with exit code {ret}")
    return {"scene_idx": scene_idx, "title": scene_info["title"], "frames": f_end - f_start, "elapsed": time.time() - t0_wall}


async def run_for_language(lang_id: str, audio_only: bool = False) -> None:
    if lang_id not in LANG_CONFIGS:
        raise ValueError(f"Unsupported lang_id: {lang_id}")
    cfg = LANG_CONFIGS[lang_id]
    t0 = time.time()

    data = json.loads((PROJECT_DIR / f"data/{lang_id}/phrases.json").read_text(encoding="utf-8"))
    scenes = list(data["scenes"])
    phrases = list(data["phrases"])
    # 英語(US/UK)以外はゼロからの超基本10選をチャプター1として先頭に収録（計90選）
    if lang_id not in ("en", "en-gb") and data.get("basics"):
        basics_scene = {
            "id": "basics",
            "title": "まずはこれだけ！超基本",
            "icon": "🔰",
            "color": "#10b981",
            "desc": "最初に覚えたい定番の挨拶・必須ワード10選",
        }
        scenes = [basics_scene] + scenes
        phrases = list(data["basics"]) + phrases
    total_count = len(phrases)
    total_scenes = len(scenes)

    cache_dir = PROJECT_DIR / f".cache/tts_wav/{lang_id}"
    audio_out_dir = SYNC_ROOT / lang_id / "audio-daily"
    video_out_dir = SYNC_ROOT / lang_id / "video-daily"
    audio_out_dir.mkdir(parents=True, exist_ok=True)
    video_out_dir.mkdir(parents=True, exist_ok=True)

    sem = asyncio.Semaphore(1)
    print(f"[{lang_id}] Generating TTS WAV cache for {len(phrases)} phrases ({cfg['vf']} / {cfg['vm']})...", flush=True)
    tasks = []
    for p in phrases:
        tgt_text = clean_target_text(p["text"], lang_id)
        tasks.append(ensure_tts_wav(cache_dir, tgt_text, cfg["vf"], sem, is_japanese=False, rate="-5%", fallback_voice=cfg["vm"]))
        tasks.append(ensure_tts_wav(cache_dir, clean_ja_text(p["ja"]), VOICE_JA_F, sem, is_japanese=True, rate="+0%"))
        tasks.append(ensure_tts_wav(cache_dir, tgt_text, cfg["vm"], sem, is_japanese=False, rate="+0%", fallback_voice=cfg["vf"]))
    wav_results = await asyncio.gather(*tasks)
    phrase_wavs = {p["id"]: (wav_results[i * 3], wav_results[i * 3 + 1], wav_results[i * 3 + 2]) for i, p in enumerate(phrases)}

    # 1. Build MP3s (8 scenes + full 80) + timeline JSON
    with tempfile.TemporaryDirectory(prefix=f"wd_mp3_{lang_id}_") as td:
        tmp = Path(td)
        sil_lead, sil_45, sil_70, sil_110, sil_end = tmp / "s030.wav", tmp / "s045.wav", tmp / "s070.wav", tmp / "s110.wav", tmp / "s050.wav"
        make_silence(sil_lead, 0.30)
        make_silence(sil_45, 0.45)
        make_silence(sil_70, 0.70)
        make_silence(sil_110, 1.10)
        make_silence(sil_end, 0.50)

        all_wavs: list[Path] = [sil_lead]
        timeline_items = []
        cursor = 0.30

        for s_idx, sc in enumerate(scenes, start=1):
            sc_phrases = [p for p in phrases if p["scene"] == sc["id"]]
            sc_wavs: list[Path] = [sil_lead]
            for p_idx, p in enumerate(sc_phrases):
                wf, wj, wm = phrase_wavs[p["id"]]
                df, dj, dm = get_wav_duration(wf), get_wav_duration(wj), get_wav_duration(wm)
                seq = [wf, sil_45, wj, sil_45, wm, sil_70, wf]
                dur = df + 0.45 + dj + 0.45 + dm + 0.70 + df
                sc_wavs.extend(seq)
                if p_idx < len(sc_phrases) - 1:
                    sc_wavs.append(sil_110)
                timeline_items.append({
                    "id": p["id"], "scene": sc["id"], "sceneTitle": sc["title"],
                    "text": p["text"], "ja": p["ja"], "start": round(cursor, 3), "end": round(cursor + dur, 3),
                })
                all_wavs.extend(seq)
                all_wavs.append(sil_110)
                cursor += dur + 1.10

            sc_wavs.append(sil_end)
            sc_out = audio_out_dir / f"{s_idx:02d}_{sc['id']}.mp3"
            concat_mp3(sc_wavs, sc_out, f"{s_idx:02d} {sc['title']}", cfg["title"], f"{s_idx}/{len(scenes)}")

        all_wavs.append(sil_end)
        cursor += 0.50
        all_mp3 = audio_out_dir / f"00_daily_phrases_all_{total_count}.mp3"
        concat_mp3(all_wavs, all_mp3, f"{cfg['title']} 全{total_count}選", cfg["title"], f"0/{total_scenes}")
        (audio_out_dir / f"00_daily_phrases_all_{total_count}_timeline.json").write_text(
            json.dumps({"lang": lang_id, "audioFile": all_mp3.name, "totalDurationSec": round(cursor, 3), "items": timeline_items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"[{lang_id}] MP3s ready in {time.time() - t0:.1f}s -> {all_mp3} ({cursor/60:.2f} min)", flush=True)

    if audio_only:
        return

    # 2. Build Full HD video (4 parallel workers)
    audio_chunks: list[np.ndarray] = []
    scene_blocks: list[dict] = []
    v_cursor = 0.0
    g_idx = 0

    def add_sil(sec: float) -> None:
        nonlocal v_cursor
        n = int(round(sec * SAMPLE_RATE))
        audio_chunks.append(np.zeros(n, dtype=np.float32))
        v_cursor += n / SAMPLE_RATE

    def add_wav(path: Path) -> tuple[float, float]:
        nonlocal v_cursor
        arr = read_wav_samples(path)
        t_s = v_cursor
        audio_chunks.append(arr)
        v_cursor += len(arr) / SAMPLE_RATE
        return (t_s, v_cursor)

    add_sil(0.35)
    for s_idx, sc in enumerate(scenes, 1):
        s_items = [p for p in phrases if p["scene"] == sc["id"]]
        sc_start = v_cursor
        entries = []
        for p_i, item in enumerate(s_items):
            g_idx += 1
            wf, wj, wm = phrase_wavs[item["id"]]
            p_start = v_cursor
            t1 = add_wav(wf)
            add_sil(0.45)
            ja_t = add_wav(wj)
            add_sil(0.45)
            t2 = add_wav(wm)
            add_sil(0.70)
            t3 = add_wav(wf)
            p_end = v_cursor
            entries.append({"index": g_idx, "total": len(phrases), "item": item, "start": p_start, "end": p_end, "steps": {"t1": t1, "ja": ja_t, "t2": t2, "t3": t3}})
            if p_i < len(s_items) - 1:
                add_sil(1.10)
        add_sil(1.60 if s_idx < len(scenes) else 0.90)
        scene_blocks.append({"scene_idx": s_idx, "scene_info": sc, "start": sc_start, "end": v_cursor, "entries": entries})

    full_audio = np.concatenate(audio_chunks)
    total_sec = len(full_audio) / SAMPLE_RATE
    total_frames = int(math.ceil(total_sec * FPS))
    envelopes = compute_audio_envelopes(full_audio, total_frames)

    snap_dir = Path(f"/Users/arasuke/.gemini/antigravity/brain/5feb4ee0-0f58-4a60-919c-9d1006ede783/scratch/verify_{lang_id}")
    snap_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"wd_vid_{lang_id}_") as td:
        tmp = Path(td)
        master_wav = tmp / "master.wav"
        pcm16 = np.clip(full_audio * 32767.0, -32768, 32767).astype(np.int16)
        with wave.open(str(master_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm16.tobytes())

        v_tasks = []
        chunk_paths = []
        prev_f = 0
        for i, blk in enumerate(scene_blocks):
            f_s = prev_f
            f_e = total_frames if i == len(scene_blocks) - 1 else int(round(blk["end"] * FPS))
            prev_f = f_e
            cp = tmp / f"chunk_{blk['scene_idx']:02d}.mp4"
            chunk_paths.append(cp)
            v_tasks.append({
                "scene_idx": blk["scene_idx"], "scene_info": blk["scene_info"], "entries": blk["entries"],
                "frame_start": f_s, "frame_end": f_e, "total_sec": total_sec,
                "envelopes": envelopes[f_s:f_e], "chunk_mp4": str(cp),
                "snap_path": str(snap_dir / f"scene_{blk['scene_idx']:02d}.png") if blk["scene_idx"] in (1, 3, 8) else "",
                "brand_title": cfg["title"], "pill_prefix": cfg["pill"], "font_kind": cfg["font"],
            })

        print(f"[{lang_id}] Rendering Full HD video ({total_sec/60:.2f} min, {total_frames} frames, workers={WORKERS})...", flush=True)
        with concurrent.futures.ProcessPoolExecutor(max_workers=WORKERS) as ex:
            futs = [ex.submit(render_scene_chunk, vt) for vt in v_tasks]
            for fut in concurrent.futures.as_completed(futs):
                r = fut.result()
                print(f"  [{lang_id} Scene {r['scene_idx']:02d}/{total_scenes:02d}] {r['title']} ({r['frames']}f in {r['elapsed']:.1f}s)", flush=True)

        concat_list = tmp / "concat.txt"
        concat_list.write_text("\n".join(f"file '{cp}'" for cp in chunk_paths) + "\n", encoding="utf-8")
        out_mp4 = video_out_dir / f"00_daily_phrases_all_{total_count}.mp4"
        run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-i", str(master_wav), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ])

    chap_lines = [f"【{cfg['title']} 全{total_count}選｜チャプター】", ""]
    for blk in scene_blocks:
        ts = "00:00" if blk["scene_idx"] == 1 else format_timestamp(blk["start"])
        chap_lines.append(f"{ts} {blk['scene_idx']:02d} {blk['scene_info']['title']}")
    chap_lines.append("")
    chap_path = video_out_dir / f"00_daily_phrases_all_{total_count}_chapters.txt"
    chap_path.write_text("\n".join(chap_lines), encoding="utf-8")
    print(f"[{lang_id}] ALL DONE in {time.time() - t0:.1f}s -> {out_mp4}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", required=True, help="Language ID (e.g. es-mx, zh-tw, zh-cn, th, vi, km...)")
    ap.add_argument("--audio-only", action="store_true", help="Generate MP3s only (skip video)")
    args = ap.parse_args()
    asyncio.run(run_for_language(args.lang, audio_only=args.audio_only))


if __name__ == "__main__":
    main()
