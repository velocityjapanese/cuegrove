"""Generate CueGrove channel avatar, banner and branding copy."""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)
from config import CHANNEL_NAME  # noqa: E402

BRAND = os.path.join(PROJECT, "branding")
FONT_DIR = os.path.join(PROJECT, "assets", "fonts")
CYAN = (64, 196, 255)
PINK = (247, 121, 190)
WARM = (255, 183, 120)


def font(size, serif=False, weight=700):
    path = os.path.join(FONT_DIR, "CormorantGaramond.ttf" if serif else "Inter.ttf")
    f = ImageFont.truetype(path, size)
    try:
        axes = f.get_variation_axes()
        vals = []
        for a in axes:
            name = a.get("name", "")
            if isinstance(name, bytes):
                name = name.decode("utf-8", "ignore")
            name = name.lower()
            if "weight" in name or name == "wght":
                vals.append(weight)
            elif "optical" in name or name == "opsz":
                vals.append(float(size))
            else:
                vals.append(a.get("default", 0))
        f.set_variation_by_axes(vals)
    except Exception:
        pass
    return f


def tracked(d, xy, text, f, fill, tracking=0, anchor="la"):
    x, y = xy
    width = d.textlength(text, font=f) + tracking * max(0, len(text) - 1)
    if anchor[0] == "m":
        x -= width / 2
    elif anchor[0] == "r":
        x -= width
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + tracking


def avatar():
    size = 800
    img = Image.new("RGBA", (size, size), (5, 8, 14, 255))
    d = ImageDraw.Draw(img)
    for r in range(size // 2, 0, -2):
        t = 1 - r / (size / 2)
        col = (int(8 + 12 * t), int(12 + 18 * t), int(22 + 30 * t))
        d.ellipse((size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r), fill=col)
    for k in range(60):
        import math
        a = math.radians(k * 6)
        r0 = size * 0.43
        r1 = size * (0.455 if k % 5 == 0 else 0.445)
        col = tuple(int(CYAN[i] * (1 - k / 60) + PINK[i] * (k / 60)) for i in range(3))
        d.line((size / 2 + math.cos(a) * r0, size / 2 + math.sin(a) * r0,
                size / 2 + math.cos(a) * r1, size / 2 + math.sin(a) * r1),
               fill=col + (220,), width=4 if k % 5 == 0 else 2)
    logo = Image.open(os.path.join(PROJECT, "assets", "logo.png")).convert("RGBA")
    logo = logo.resize((560, 560), Image.Resampling.LANCZOS)
    img.alpha_composite(logo, ((size - 560) // 2, (size - 560) // 2))
    d.ellipse((24, 24, size - 24, size - 24), outline=(255, 255, 255, 34), width=2)
    img.convert("RGB").save(os.path.join(BRAND, "channel_avatar_800.png"))


def _bokeh(w, h, seed=12):
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), dtype=np.float32)
    top = np.array((4, 7, 14), dtype=np.float32)
    bot = np.array((10, 16, 32), dtype=np.float32)
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None] ** 1.3
    img += top[None, None, :] * (1 - t) + bot[None, None, :] * t
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for _ in range(30):
        bx, by = rng.uniform(0, w), rng.uniform(0, h * 0.65)
        rad = rng.uniform(40, 220)
        rr = np.sqrt(((xx - bx) / rad) ** 2 + ((yy - by) / rad) ** 2)
        col = PINK if rng.random() < 0.3 else CYAN
        img += np.array(col, dtype=np.float32) * (np.clip(1 - rr, 0, 1) ** 2.6)[:, :, None] * 0.06
    img *= (1 - 0.45 * np.clip(np.sqrt(((xx - w * .5) / (w * .65)) ** 2 +
                                       ((yy - h * .3) / (h * .7)) ** 2) - .2, 0, 1) ** 1.4)[:, :, None]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def banner():
    W, H = 2048, 1152
    canvas = _bokeh(W, H)
    d = ImageDraw.Draw(canvas)
    # neon framing tubes
    for x, col in ((92, CYAN), (W - 92, PINK)):
        d.rounded_rectangle((x - 4, 80, x + 4, 560), radius=4, fill=col + (70,))
    glow = canvas.filter(ImageFilter.GaussianBlur(18))
    canvas.alpha_composite(glow)

    # console strip from the real render
    hero_candidates = [
        os.path.join(PROJECT, "output", "_cuegrove_noir.png"),
        os.path.join(PROJECT, "output", "_scene_v5_studio.png"),
        os.path.join(PROJECT, "output", "_scene_preview.png"),
    ]
    hero = next((p for p in hero_candidates if os.path.exists(p)), None)
    if hero:
        scene = Image.open(hero).convert("RGB")
        crop = scene.crop((0, 410, scene.width, scene.height))
        crop = crop.resize((W, int(W * crop.height / crop.width)), Image.Resampling.LANCZOS)
        strip = crop.crop((0, 0, W, 570))
        strip = strip.convert("RGBA")
        alpha = Image.new("L", strip.size, 255)
        ad = ImageDraw.Draw(alpha)
        for y in range(0, 140):
            ad.line((0, y, W, y), fill=int(255 * (y / 140) ** 1.35))
        strip.putalpha(alpha)
        canvas.alpha_composite(strip, (0, H - 570))
        shade = Image.new("RGBA", (W, 150), (0, 0, 0, 0))
        sd2 = ImageDraw.Draw(shade)
        for y in range(150):
            sd2.line((0, y, W, y), fill=(3, 5, 9, int(210 * (1 - y / 150) ** 1.4)))
        canvas.alpha_composite(shade, (0, H - 590))

    # dark veil behind the wordmark
    veil = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    vd = ImageDraw.Draw(veil)
    for y in range(120, 700):
        a = int(200 * (1 - abs(y - 390) / 310) ** 1.2) if abs(y - 390) < 310 else 0
        vd.line((0, y, W, y), fill=(3, 5, 9, a))
    canvas.alpha_composite(veil)

    d = ImageDraw.Draw(canvas)
    tracked(d, (W / 2, 382), CHANNEL_NAME.upper(), font(104), (248, 250, 255, 255),
            tracking=12, anchor="ma")
    tracked(d, (W / 2, 502), "ELECTRONIC DJ SETS  ·  LIVE CONSOLE", font(24),
            CYAN + (235,), tracking=5, anchor="ma")
    tracked(d, (W / 2, 548), "NEW SET + NEW CONSOLE FINISH EVERY DAY", font(14),
            (190, 200, 216, 215), tracking=3, anchor="ma")
    d.line((W / 2 - 300, 596, W / 2 + 300, 596), fill=CYAN + (90,), width=2)
    canvas.convert("RGB").save(os.path.join(BRAND, "channel_banner_2048x1152.jpg"),
                               quality=94)


def copy_files():
    desc = (
        f"{CHANNEL_NAME} — original electronic DJ sets, mixed live on a fully animated "
        "two-deck console. Every upload is a different set: deep house, melodic house, "
        "progressive, lo-fi house, future garage, melodic techno, breaks and electro.\n\n"
        "Every sound is synthesised from scratch: warm analog-style pads, rolling bass, "
        "glass plucks, acid lines and crisp drum programming. Every upload also gets a "
        "different console finish — noir copper, bone burgundy, graphite ice, "
        "walnut studio or retro brass — "
        "with rotating jog wheels, scrolling waveforms, live VU meters and a master "
        "spectrum. No stock footage, no sample packs, no third-party recordings.\n\n"
        "A new 15-minute live-console set every day. Perfect for focus, coding, late-night "
        "drives, study sessions and unwinding.\n\n"
        "All music and visuals are original to this channel.\n\n"
        "#djset #housemusic #deephousemix #melodichouse #techno #garage #electronicmusic "
        "#studymusic #focusmusic #cuegrove #livemix #djconsole"
    )
    open(os.path.join(BRAND, "channel_description.txt"), "w", encoding="utf-8").write(desc)
    keywords = (
        "melodic house, deep house, progressive house, lo-fi house, future garage, "
        "melodic techno, breakbeat, electro, dj set, dj mix, live dj set, house music, "
        "electronic music, dj console, study music, focus music, background music, "
        "instrumental music, original music, long form mix, cuegrove, late night drive, "
        "coding music"
    )
    open(os.path.join(BRAND, "channel_keywords.txt"), "w", encoding="utf-8").write(keywords)


if __name__ == "__main__":
    os.makedirs(BRAND, exist_ok=True)
    avatar()
    banner()
    copy_files()
    print("branding written to", BRAND)
