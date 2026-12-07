"""Prepare Android project assets (grounded Herbalife catalog JSON, launcher icons, and TV banner)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
ANDROID_DIR = ROOT / "herbaraj_android"
RES_DIR = ANDROID_DIR / "app" / "src" / "main" / "res"
ASSETS_DIR = ANDROID_DIR / "app" / "src" / "main" / "assets"


def export_grounded_catalog() -> Path:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    from herbaraj.knowledge.catalog_parser import list_catalog_categories, list_catalog_products

    cards = list_catalog_products()
    clean_cards = []
    for c in cards:
        clean_cards.append({
            "id": c.get("id", ""),
            "name": c.get("name", ""),
            "category": c.get("category", "Core Nutrition"),
            "short_description": c.get("short_description", ""),
            "detailed_description": c.get("detailed_description", ""),
            "nutrition_highlights": c.get("nutrition_highlights", ""),
            "ingredients": c.get("ingredients", ""),
            "usage_guidance": c.get("usage_guidance", ""),
            "preparation": c.get("preparation", ""),
            "allergen_information": c.get("allergen_information", ""),
            "source_reference": c.get("source_reference", ""),
            "page_number": c.get("page_number"),
        })
    payload = {
        "categories": list_catalog_categories(clean_cards),
        "products": clean_cards,
    }
    out = ASSETS_DIR / "catalog.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Exported {len(clean_cards)} grounded catalog products -> {out}")
    return out


def generate_android_icons_and_banner() -> None:
    ico_path = ROOT / "config" / "jarvis.ico"
    base_icon = Image.open(ico_path).convert("RGBA") if ico_path.exists() else Image.new("RGBA", (512, 512), "#0F2A1D")

    densities = {
        "mipmap-mdpi": 48,
        "mipmap-hdpi": 72,
        "mipmap-xhdpi": 96,
        "mipmap-xxhdpi": 144,
        "mipmap-xxxhdpi": 192,
    }
    for folder, px in densities.items():
        d = RES_DIR / folder
        d.mkdir(parents=True, exist_ok=True)
        # Botanical rounded tile behind the emblem
        canvas = Image.new("RGBA", (px, px), (15, 42, 29, 255))
        fg = base_icon.resize((int(px * 0.78), int(px * 0.78)), Image.Resampling.LANCZOS)
        off = (px - fg.width) // 2
        canvas.paste(fg, (off, off), fg)
        canvas.save(d / "ic_launcher.png", "PNG")
        canvas.save(d / "ic_launcher_round.png", "PNG")

    # Android TV Leanback Banner: exactly 320x180 PNG
    draw_dir = RES_DIR / "drawable"
    draw_dir.mkdir(parents=True, exist_ok=True)
    w, h = 320, 180
    banner = Image.new("RGBA", (w, h), "#0F2A1D")
    draw = ImageDraw.Draw(banner)
    for x in range(w):
        t = x / max(1, w - 1)
        r = int(15 + (55 - 15) * t)
        g = int(42 + (85 - 42) * t)
        b = int(29 + (52 - 29) * t)
        draw.line([(x, 0), (x, h)], fill=(r, g, b, 255))

    emblem = base_icon.resize((92, 92), Image.Resampling.LANCZOS)
    banner.paste(emblem, (28, (h - 92) // 2), emblem)

    try:
        title_font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 30)
        sub_font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 14)
    except Exception:
        title_font = ImageFont.load_default()
        sub_font = ImageFont.load_default()

    draw.text((136, 56), "HerbaRAJ", fill="#FFFFFF", font=title_font)
    draw.text((138, 96), "Wellness AI · Mobile & TV", fill="#E3EED4", font=sub_font)
    banner.save(draw_dir / "tv_banner.png", "PNG")
    print(f"Generated Android mipmap icons and 320x180 TV banner in {RES_DIR}")


if __name__ == "__main__":
    export_grounded_catalog()
    generate_android_icons_and_banner()
