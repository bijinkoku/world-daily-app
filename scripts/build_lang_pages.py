#!/usr/bin/env python3
"""
Generate dedicated single-language entry directories (/<lang>/index.html and /<lang>/manifest.json)
from root index.html and data/languages.json.

Usage:
  python3 scripts/build_lang_pages.py
"""

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_HTML = ROOT / "index.html"
LANGUAGES_JSON = ROOT / "data" / "languages.json"

LANG_APP_NAMES = {
    "en": "英語フレーズ",
    "en-gb": "イギリス英語フレーズ",
    "ko": "韓国語フレーズ",
    "zh-tw": "台湾華語フレーズ",
    "zh-cn": "中国語フレーズ",
    "zh-hk": "香港広東語フレーズ",
    "es-mx": "スペイン語(MX)フレーズ",
    "es-es": "スペイン語フレーズ",
    "fr": "フランス語フレーズ",
    "it": "イタリア語フレーズ",
    "de": "ドイツ語フレーズ",
    "pt-br": "ポルトガル語フレーズ",
    "th": "タイ語フレーズ",
    "vi": "ベトナム語フレーズ",
    "id": "インドネシア語フレーズ",
    "fil": "フィリピン語フレーズ",
    "km": "カンボジア語フレーズ",
    "en-au": "オーストラリア英語フレーズ",
    "ms": "マレー語フレーズ",
    "tr": "トルコ語フレーズ",
    "nl": "オランダ語フレーズ",
    "pt-pt": "欧州ポルトガル語フレーズ",
    "el": "ギリシャ語フレーズ",
    "fi": "フィンランド語フレーズ",
    "sv": "スウェーデン語フレーズ",
    "nb": "ノルウェー語フレーズ",
    "da": "デンマーク語フレーズ",
    "cs": "チェコ語フレーズ",
    "pl": "ポーランド語フレーズ",
    "hu": "ハンガリー語フレーズ",
}


def get_app_name(lang: dict) -> str:
    lang_id = lang["id"]
    if lang_id in LANG_APP_NAMES:
        return LANG_APP_NAMES[lang_id]
    base = lang.get("shortName") or lang.get("name") or lang_id
    return f"{base}フレーズ"


def resolve_icon_paths(lang_id: str) -> dict:
    """Use language-specific icons if icons/<lang_id>/ exists, otherwise fallback to shared /icons/."""
    lang_icon_dir = ROOT / "icons" / lang_id
    def pick(filename: str) -> str:
        if (lang_icon_dir / filename).exists():
            return f"/icons/{lang_id}/{filename}"
        return f"/icons/{filename}"
    return {
        "svg": pick("icon.svg"),
        "png192": pick("icon-192.png"),
        "png512": pick("icon-512.png"),
        "apple": pick("apple-touch-icon.png"),
    }


def build_manifest(lang: dict, app_name: str, icons: dict) -> dict:
    lang_id = lang["id"]
    lang_name = lang.get("name", app_name)
    tagline = lang.get("tagline", f"{lang_name}の日常フレーズ学習アプリ")
    return {
        "id": f"/{lang_id}/",
        "name": f"{app_name} — ちょうどいい日常会話",
        "short_name": app_name,
        "description": f"{lang_name}のネイティブ日常フレーズ＆3往復ミニ会話。{tagline}",
        "start_url": f"/{lang_id}/",
        "scope": f"/{lang_id}/",
        "display": "standalone",
        "background_color": "#0b1120",
        "theme_color": "#0f172a",
        "orientation": "portrait-primary",
        "icons": [
            {
                "src": icons["png192"],
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": icons["png512"],
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": icons["svg"],
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
        ],
    }


def build_html(template: str, lang: dict, app_name: str, icons: dict) -> str:
    lang_id = lang["id"]
    lang_name = lang.get("name", app_name)
    flag = lang.get("flag", "")
    native_name = lang.get("nativeName") or lang_name
    tagline = lang.get("tagline") or f"ちょうどいい{lang_name}の日常フレーズ × 瞬発力 × 発音チェック"
    badge_text = f"{flag} {native_name}".strip()

    desc = f"{lang_name}のネイティブ日常フレーズ＆3往復ミニ会話。発音チェック・瞬発力トレ・連続聞き流し対応の無料学習アプリ。"
    og_title = f"{app_name} — ちょうどいい日常会話"
    og_desc = f"{tagline}。ネイティブ感覚の{lang_name}日常フレーズ＆3往復ミニ会話。"

    out = template
    out = out.replace('<html lang="ja">', f'<html lang="ja" data-fixed-lang="{html.escape(lang_id, quote=True)}">', 1)
    out = out.replace(
        '<meta name="description" content="ちょうどいい日常英語フレーズ＆3往復ミニ会話。発音チェック・瞬発力トレ・連続聞き流し対応の無料学習アプリ。" />',
        f'<meta name="description" content="{html.escape(desc, quote=True)}" />',
        1,
    )
    out = out.replace(
        '<meta property="og:title" content="英語フレーズ — ちょうどいい日常会話" />',
        f'<meta property="og:title" content="{html.escape(og_title, quote=True)}" />',
        1,
    )
    out = out.replace(
        '<meta property="og:description" content="ネイティブ感覚の日常英語フレーズ＆3往復ミニ会話。発音チェック・瞬発力トレ・連続聞き流し対応。" />',
        f'<meta property="og:description" content="{html.escape(og_desc, quote=True)}" />',
        1,
    )
    out = out.replace(
        '<meta name="apple-mobile-web-app-title" content="英語フレーズ" />',
        f'<meta name="apple-mobile-web-app-title" content="{html.escape(app_name, quote=True)}" />',
        1,
    )
    out = out.replace(
        "<title>英語フレーズ — ちょうどいい日常会話</title>",
        f"<title>{html.escape(og_title)}</title>",
        1,
    )
    out = out.replace(
        '<link rel="manifest" href="/manifest.json" />',
        f'<link rel="manifest" href="/{lang_id}/manifest.json" />',
        1,
    )
    out = out.replace('/icons/icon.svg', icons["svg"])
    out = out.replace('/icons/apple-touch-icon.png', icons["apple"])
    out = out.replace('/icons/icon-192.png', icons["png192"])
    out = out.replace(
        '<h1 id="brandTitle" class="brand-title"><span class="brand-name">英語フレーズ</span></h1>',
        f'<h1 id="brandTitle" class="brand-title"><span class="brand-name">{html.escape(app_name)}</span></h1>',
        1,
    )
    out = out.replace(
        '<span id="langBadge" class="lang-region-badge">🇺🇸 English (US)</span>',
        f'<span id="langBadge" class="lang-region-badge">{html.escape(badge_text)}</span>',
        1,
    )
    out = out.replace(
        '<p id="brandSub" class="brand-sub">ちょうどいい日常英語 × 瞬発力 × 発音チェック</p>',
        f'<p id="brandSub" class="brand-sub">{html.escape(tagline)}</p>',
        1,
    )
    out = out.replace(
        'alt="英語フレーズ"',
        f'alt="{html.escape(app_name, quote=True)}"',
    )
    out = out.replace(
        '<p class="install-modal-sub">英語フレーズ をアプリとして快適に使えます</p>',
        f'<p class="install-modal-sub">{html.escape(app_name)} をアプリとして快適に使えます</p>',
        1,
    )
    return out


def main():
    template = TEMPLATE_HTML.read_text(encoding="utf-8")
    data = json.loads(LANGUAGES_JSON.read_text(encoding="utf-8"))
    languages = data.get("languages", [])

    generated = []
    for lang in languages:
        lang_id = lang["id"]
        app_name = get_app_name(lang)
        icons = resolve_icon_paths(lang_id)

        out_dir = ROOT / lang_id
        out_dir.mkdir(parents=True, exist_ok=True)

        manifest_obj = build_manifest(lang, app_name, icons)
        (out_dir / "manifest.json").write_text(
            json.dumps(manifest_obj, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        html_str = build_html(template, lang, app_name, icons)
        (out_dir / "index.html").write_text(html_str, encoding="utf-8")
        generated.append((lang_id, app_name))

    print(f"Generated {len(generated)} dedicated language directories:")
    for lang_id, app_name in generated:
        print(f"  /{lang_id}/  -> {app_name}")


if __name__ == "__main__":
    main()
