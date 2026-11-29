"""High-CTR 1280x720 thumbnail built from a real console frame."""
import json
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from config import CHANNEL_NAME, FFMPEG, FINAL_EXPORT_DIR, FONT_DIR, OUTPUT_DIR

TW, TH = 1280, 720
_font_cache = {}


def _font(kind, size):
    key = (kind, size)
    if key in _font_cache:
        return _font_cache[key]
    path = os.path.join(FONT_DIR, "CormorantGaramond.ttf" if kind == "serif" else "Inter.ttf")
    f = ImageFont.truetype(path, size)
    try:
        axes = f.get_variation_axes()
        vals = []
        for axis in axes:
            name = axis.get("name", "")
            if isinstance(name, bytes):
                name = name.decode("utf-8", "ignore")
            name = name.lower()
            if "weight" in name or name == "wght":
                vals.append(700 if kind != "serif" else 500)
            elif "optical" in name or name == "opsz":
                vals.append(float(size))
            else:
                vals.append(axis.get("default", 0))
        f.set_variation_by_axes(vals)
    except Exception:
        pass
    _font_cache[key] = f
    return f


def _text(draw, xy, s, font, fill, anchor=None, tracking=0):
    if not s:
        return
    x, y = xy
    if not tracking:
        draw.text((x, y), s, font=font, fill=fill, anchor=anchor)
        return
    width = draw.textlength(s, font=font) + tracking * max(0, len(s) - 1)
    if anchor and anchor[0] == "m":
        x -= width / 2
    elif anchor and anchor[0] == "r":
        x -= width
    for ch in s:
        draw.text((x, y), ch, font=font, fill=fill, anchor="la")
        x += draw.textlength(ch, font=font) + tracking


def _load_meta(video_path):
    stem = os.path.splitext(video_path)[0]
    for p in (stem + "_meta.json",
              os.path.join(FINAL_EXPORT_DIR, os.path.basename(stem) + "_meta.json")):
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return {}


def _hero_section(meta):
    sections = meta.get("sections") or []
    for role in ("peak", "drop", "climax"):
        for s in sections:
            if s.get("role") == role:
                return s
    return sections[min(2, len(sections) - 1)] if sections else None


def _hero(video_path, meta):
    stem = os.path.splitext(video_path)[0]
    for cand in (stem + "_hero.jpg",
                 os.path.join(FINAL_EXPORT_DIR, os.path.basename(stem) + "_hero.jpg")):
        if os.path.exists(cand):
            return cand, False
    section = _hero_section(meta)
    duration = float(meta.get("duration", 0) or 0)
    if section:
        t = section["start"] + min(24.0, (section["end"] - section["start"]) * 0.4)
    else:
        t = duration * 0.45 if duration else 20.0
    out = os.path.join(OUTPUT_DIR, "_thumb_raw.jpg")
    subprocess.run([FFMPEG, "-y", "-v", "error", "-ss", f"{max(1.0, t):.2f}",
                    "-i", video_path, "-frames:v", "1", "-q:v", "2", out], check=False)
    return out, True


def _split_title(title):
    words = title.upper().split()
    if len(words) < 2:
        return title.upper(), ""
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        score = abs(len(a) - len(b))
        if best is None or score < best[0]:
            best = (score, a, b)
    return best[1], best[2]


def _fit(draw, lines, max_w, start=74, minimum=40):
    size = start
    while size > minimum:
        f = _font("sans", size)
        if all(draw.textlength(ln, font=f) <= max_w for ln in lines if ln):
            return f, size
        size -= 2
    return _font("sans", minimum), minimum


def create_thumbnail(video_path, output_thumb_path, minutes=None, episode=None,
                     hook_dict=None):
    os.makedirs(os.path.dirname(os.path.abspath(output_thumb_path)), exist_ok=True)
    meta = _load_meta(video_path)
    hero_path, temp = _hero(video_path, meta)
    if not os.path.exists(hero_path):
        raise FileNotFoundError(f"Could not find a hero frame for {video_path}")
    print(f"[thumbnail] hero: {os.path.basename(hero_path)}")

    if minutes is None:
        minutes = max(1, round(meta.get("duration", 0) / 60) or 15)
    if episode is None:
        episode = int(meta.get("episode", 1))

    hero_section = _hero_section(meta) or {}
    pal_name = hero_section.get("palette") or "aurora"
    from render.scene import PALETTES
    pal = PALETTES.get(pal_name, PALETTES["aurora"])

    img = Image.open(hero_path).convert("RGB")
    scale = max(TW / img.width, TH / img.height)
    img = img.resize((int(img.width * scale + 0.5), int(img.height * scale + 0.5)),
                     Image.Resampling.LANCZOS)
    left = (img.width - TW) // 2
    top = (img.height - TH) // 2
    img = img.crop((left, top, left + TW, top + TH))
    img = ImageEnhance.Color(img).enhance(1.18)
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = ImageEnhance.Brightness(img).enhance(1.02)

    overlay = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    # opaque top strip hides the HUD baked into the hero frame
    d.rectangle((0, 0, TW, 108), fill=(4, 6, 10, 255))
    for y in range(108, 190):
        a = int(250 * (1 - (y - 108) / 82.0) ** 1.15)
        d.line([(0, y), (TW, y)], fill=(4, 6, 10, a))
    for y in range(330, TH):
        a = int(252 * ((y - 330) / (TH - 330)) ** 1.05)
        d.line([(0, y), (TW, y)], fill=(4, 5, 9, a))
    # left-side vignette for the text block
    for x in range(0, 760):
        a = int(120 * (1 - x / 760.0) ** 1.45)
        d.line([(x, 300), (x, TH)], fill=(3, 4, 8, a))

    # brand row
    logo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "logo.png")
    lx, ly, ls = 46, 32, 44
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA").resize((ls, ls), Image.Resampling.LANCZOS)
        mask = Image.new("L", (ls, ls), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, ls - 1, ls - 1), fill=255)
        circ = Image.new("RGBA", (ls, ls), (0, 0, 0, 0))
        circ.paste(logo, (0, 0), mask=mask)
        overlay.alpha_composite(circ, (lx, ly))
    _text(d, (lx + ls + 13, ly + 2), CHANNEL_NAME.upper(), _font("sans", 24),
          (248, 250, 255, 255), tracking=2.6)
    _text(d, (lx + ls + 14, ly + 32),
          f"{(meta.get('subgenre_label') or 'Melodic House').upper()} · "
          f"{(meta.get('console_style_label') or 'Obsidian').upper()} CONSOLE",
          _font("sans", 9), pal["accent"] + (230,), tracking=1.8)

    # top-right badges
    badge_y = 36
    chips = [("LIVE DJ SET", (255, 74, 78, 255)), (f"{minutes} MIN", pal["accent"] + (255,))]
    x = TW - 46
    for label, col in reversed(chips):
        w = int(d.textlength(label, font=_font("sans", 12))) + 30
        x -= w
        d.rounded_rectangle((x, badge_y, x + w, badge_y + 28), radius=6,
                            fill=(8, 10, 16, 225), outline=col, width=2)
        if label == "LIVE DJ SET":
            d.ellipse((x + 11, badge_y + 10, x + 19, badge_y + 18), fill=col)
            _text(d, (x + 25, badge_y + 7), label, _font("sans", 11),
                  (245, 247, 252, 255), tracking=0.8)
        else:
            _text(d, (x + 12, badge_y + 7), label, _font("sans", 11),
                  (245, 247, 252, 255), tracking=0.8)
        x -= 9
    subgenre = (meta.get("subgenre_label") or "Melodic House").upper()
    console = (meta.get("console_style_label") or "Obsidian").upper()
    layout = (meta.get("console_layout_label") or "Club Standard").upper()
    _text(d, (TW - 46, 74), f"EP. {episode:02d}  ·  {layout}",
          _font("sans", 10), (214, 220, 232, 210), anchor="ra", tracking=1.2)

    # text block
    title = (hook_dict or {}).get("title") or meta.get("title") or f"{CHANNEL_NAME} Sessions"
    t1, t2 = _split_title(title)
    kicker = (hook_dict or {}).get("kicker") or f"{minutes} MIN {subgenre} MIX"
    kx, ky = 54, 428
    kw = int(d.textlength(kicker, font=_font("sans", 13))) + 30
    d.rounded_rectangle((kx, ky, kx + kw, ky + 30), radius=5,
                        fill=pal["accent"] + (245,))
    _text(d, (kx + 15, ky + 7), kicker, _font("sans", 12), (7, 9, 13, 255), tracking=1.0)

    lines = [t1, t2]
    font, size = _fit(d, lines, max_w=1120, start=80, minimum=42)
    ty = ky + 50
    for i, line in enumerate(lines):
        if not line:
            continue
        y = ty + i * int(size * 0.98)
        for ox, oy in ((-3, -3), (3, -3), (-3, 3), (3, 3), (0, 7), (0, 11)):
            _text(d, (56 + ox, y + oy), line, font, (0, 0, 0, 242))
        fill = (255, 255, 255, 255) if i == 0 else pal["accent"] + (255,)
        _text(d, (56, y), line, font, fill)

    _text(d, (TW - 46, 92), "ORIGINAL MUSIC  ·  NO SAMPLES  ·  1080P",
          _font("sans", 9), pal["accent"] + (175,), anchor="ra", tracking=1.5)

    # accent edge and corner ticks
    d.rectangle([(0, 0), (TW - 1, TH - 1)], outline=pal["accent"] + (130,), width=3)
    for cx, cy, dx, dy in ((18, 18, 1, 1), (TW - 18, 18, -1, 1),
                           (18, TH - 18, 1, -1), (TW - 18, TH - 18, -1, -1)):
        d.line([(cx, cy), (cx + dx * 26, cy)], fill=pal["accent"] + (220,), width=2)
        d.line([(cx, cy), (cx, cy + dy * 26)], fill=pal["accent"] + (220,), width=2)

    final = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    final.save(output_thumb_path, "JPEG", quality=93)
    if temp and os.path.exists(hero_path):
        os.remove(hero_path)
    print(f"[thumbnail] saved: {output_thumb_path}")
    return output_thumb_path


if __name__ == "__main__":
    import sys
    create_thumbnail(sys.argv[1], sys.argv[2])
