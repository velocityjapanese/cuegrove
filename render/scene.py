"""Static CueGrove console scene: two CDJ-style decks, a two-channel mixer,
studio lighting and the long-form HUD. Rendered at 2x and downsampled.
"""
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from config import (
    ASSETS_DIR, BRAND, CHANNEL_NAME, CONSOLE_STYLES, DECK_A, DECK_B, FONT_DIR, H, JOG_CX, JOG_CY,
    JOG_R, MIXER, PAD_COLS, PAD_GAP_X, PAD_GAP_Y, PAD_H, PAD_W, PAD_X0,
    PAD_Y0, PALETTES, SAMPLE_RATE, SCREEN_REL, SPECTRUM_H, SPECTRUM_Y, W,
    WAVE_H,
)

S = 2
WHITE_PCS = {0, 2, 4, 5, 7, 9, 11}
LOW_KEY, HIGH_KEY = 21, 108
_font_cache = {}

# Layout constants in 1x pixels (relative to each deck).
DECK_SCREEN = SCREEN_REL
DECK_JOG = (JOG_CX, JOG_CY, JOG_R)
DECK_PADS = (PAD_X0, PAD_Y0)
DECK_PITCH = (606, 196, 16, 244)
DECK_PLAY = (486, 224, 88, 42)
DECK_CUE = (486, 276, 88, 34)
DECK_LOOP = (486, 330, 88, 28)
DECK_BEAT = (486, 366, 88, 28)
DECK_KNOBS = ((64, 248, 25), (64, 322, 25))

MIX_SCREEN = (20, 30, 280, 92)
MIX_CH_A = (20, 130, 100, 400)   # rel mixer: x, y, width, height
MIX_CH_B = (200, 130, 100, 400)
MIX_VU_A = (132, 156, 18, 232)
MIX_VU_B = (170, 156, 18, 232)
MIX_MASTER = (160, 464, 30)
MIX_CROSS = (50, 544, 220, 10)


# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------
def _s(v):
    return int(round(v * S))


def _box(box):
    return tuple(_s(v) for v in box)


def load_font(kind, size):
    key = (kind, int(size))
    if key in _font_cache:
        return _font_cache[key]
    path = os.path.join(FONT_DIR, "CormorantGaramond.ttf" if kind == "serif" else "Inter.ttf")
    font = ImageFont.truetype(path, max(6, _s(size)))
    try:
        axes = font.get_variation_axes()
        vals = []
        for axis in axes:
            name = axis.get("name", "")
            if isinstance(name, bytes):
                name = name.decode("utf-8", "ignore")
            name = name.lower()
            if "weight" in name or name == "wght":
                vals.append(600 if kind != "serif" else 500)
            elif "optical" in name or name == "opsz":
                vals.append(float(max(8, size)))
            else:
                vals.append(axis.get("default", 0))
        font.set_variation_by_axes(vals)
    except Exception:
        pass
    _font_cache[key] = font
    return font


def C(name):
    return PALETTES[name]


def mix(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def rrect(draw, box, radius, fill=None, outline=None, width=1):
    x, y, w, h = box
    draw.rounded_rectangle((_s(x), _s(y), _s(x + w), _s(y + h)),
                           radius=_s(radius), fill=fill, outline=outline,
                           width=_s(width))


def line(draw, xy, fill, width=1):
    draw.line([_box((xy[0], xy[1], 0, 0))[:2], _box((xy[2], xy[3], 0, 0))[:2]],
              fill=fill, width=_s(width))


def text(draw, xy, s, font, fill, anchor=None, tracking=0):
    if not s:
        return
    x, y = xy
    if not tracking:
        draw.text((_s(x), _s(y)), s, font=font, fill=fill, anchor=anchor)
        return
    width = draw.textlength(s, font=font) / S + tracking * max(0, len(s) - 1)
    if anchor:
        if anchor[0] == "m":
            x -= width / 2
        elif anchor[0] == "r":
            x -= width
    cursor = _s(x)
    for ch in s:
        draw.text((cursor, _s(y)), ch, font=font, fill=fill, anchor="la")
        cursor += draw.textlength(ch, font=font) + _s(tracking)


def text_width(draw, s, font, tracking=0):
    return draw.textlength(s, font=font) / S + tracking * max(0, len(s) - 1)


def gradient_image(w, h, top, bottom, horizontal=False, noise=0.0, seed=0,
                   streak=0.0):
    w2, h2 = max(1, _s(w)), max(1, _s(h))
    top = np.array(top, dtype=np.float32)
    bottom = np.array(bottom, dtype=np.float32)
    if horizontal:
        t = np.linspace(0, 1, w2, dtype=np.float32)[None, :, None]
        arr = top[None, None, :] * (1 - t) + bottom[None, None, :] * t
        arr = np.repeat(arr, h2, axis=0)
    else:
        t = np.linspace(0, 1, h2, dtype=np.float32)[:, None, None]
        arr = top[None, None, :] * (1 - t) + bottom[None, None, :] * t
        arr = np.repeat(arr, w2, axis=1)
    rng = np.random.default_rng(seed)
    if noise:
        arr += rng.normal(0, noise, (h2, w2, 1))
    if streak:
        if horizontal:
            streak_arr = rng.normal(0, streak, (h2, 1, 1))
        else:
            streak_arr = rng.normal(0, streak, (1, w2, 1))
        arr += streak_arr
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def rounded_mask(w, h, radius):
    m = Image.new("L", (max(1, _s(w)), max(1, _s(h))), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        (0, 0, max(1, _s(w)) - 1, max(1, _s(h)) - 1),
        radius=_s(radius), fill=255)
    return m


def paste_panel(canvas, box, radius, top, bottom, seed, noise=0.5, streak=0.0,
                outline=None, outline_width=1, horizontal=False):
    x, y, w, h = box
    img = gradient_image(w, h, top, bottom, horizontal=horizontal,
                         noise=noise, seed=seed, streak=streak).convert("RGBA")
    img.putalpha(rounded_mask(w, h, radius))
    canvas.alpha_composite(img, (_s(x), _s(y)))
    if outline:
        d = ImageDraw.Draw(canvas)
        rrect(d, box, radius, outline=outline, width=outline_width)


def glow_layer(size, color, strength=1.0):
    """Small radial glow sprite (RGB premultiplied) for LEDs and backlights."""
    w2 = _s(size)
    yy, xx = np.mgrid[0:w2, 0:w2].astype(np.float32)
    c = (w2 - 1) / 2.0
    r = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / c
    alpha = np.clip(1.0 - r, 0, 1) ** 2.2 * strength
    arr = np.zeros((w2, w2, 4), dtype=np.uint8)
    arr[..., 0] = color[0]
    arr[..., 1] = color[1]
    arr[..., 2] = color[2]
    arr[..., 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def paste_glow(canvas, cx, cy, size, color, strength=1.0, screen=False):
    spr = glow_layer(size, color, strength)
    gs = spr.width
    gx = int(round(_s(cx) - gs / 2))
    gy = int(round(_s(cy) - gs / 2))
    if screen:
        region = canvas.crop((gx, gy, gx + gs, gy + gs)).convert("RGB")
        base = np.array(region, dtype=np.float32)
        arr = np.array(spr, dtype=np.float32)
        add = arr[..., :3] * (arr[..., 3:4] / 255.0)
        out = np.clip(base + add, 0, 255).astype(np.uint8)
        canvas.paste(Image.fromarray(out, "RGB").convert("RGBA"), (gx, gy))
    else:
        canvas.alpha_composite(spr, (gx, gy))


def draw_knot(draw, cx, cy, r, angle_deg, accent, label=None, style=None):
    body_top = style["knob_top"] if style else (38, 40, 46)
    body_bottom = style["knob_bottom"] if style else (12, 13, 17)
    label_col = style["text_label"] if style else (152, 158, 170)
    for k in range(11):
        a = math.radians(-135 + k * 27)
        rr = r + 5
        x0 = cx + math.cos(a) * rr
        y0 = cy + math.sin(a) * rr
        x1 = cx + math.cos(a) * (rr + (3 if k in (0, 5, 10) else 2))
        y1 = cy + math.sin(a) * (rr + (3 if k in (0, 5, 10) else 2))
        line(draw, (x0, y0, x1, y1), label_col + (135,), 1)
    rrect(draw, (cx - r - 1, cy - r - 1, 2 * r + 2, 2 * r + 2), r + 1,
          fill=(6, 7, 9, 255))
    for k in range(r, 0, -2):
        col = mix(body_bottom, body_top, 1 - k / max(1, r))
        draw.ellipse((_s(cx - k), _s(cy - k), _s(cx + k), _s(cy + k)),
                     fill=col + (255,))
    draw.ellipse((_s(cx - r + 2), _s(cy - r + 2), _s(cx + r - 2), _s(cy + r - 2)),
                 outline=shade(body_top, 1.35) + (130,), width=_s(1))
    draw.ellipse((_s(cx - r * 0.55), _s(cy - r * 0.55),
                  _s(cx + r * 0.55), _s(cy + r * 0.55)),
                 fill=shade(body_bottom, 1.1) + (255,))
    draw.ellipse((_s(cx - r * 0.5), _s(cy - r * 0.58),
                  _s(cx + r * 0.2), _s(cy + r * 0.1)),
                 fill=shade(body_top, 1.2) + (95,))
    a = math.radians(angle_deg - 90)
    draw.line((_s(cx), _s(cy), _s(cx + math.cos(a) * r * 0.78),
               _s(cy + math.sin(a) * r * 0.78)), fill=accent + (255,),
              width=_s(2))
    if label:
        text(draw, (cx, cy + r + 6), label, load_font("sans", 7),
             label_col + (210,), anchor="ma", tracking=0.8)


def _draw_tonearm(canvas, x, y, style, pal):
    """A subtle S-shaped tonearm for the vinyl-booth deck variant."""
    d = ImageDraw.Draw(canvas)
    px, py = x + 178, y + 205
    # pivot
    d.ellipse((_s(px - 13), _s(py - 13), _s(px + 13), _s(py + 13)),
              fill=style["knob_bottom"] + (255,), outline=style["edge"] + (190,),
              width=_s(1))
    d.ellipse((_s(px - 6), _s(py - 6), _s(px + 6), _s(py + 6)),
              fill=style["knob_top"] + (255,))
    # counterweight
    d.ellipse((_s(px - 24), _s(py - 7), _s(px - 12), _s(py + 5)),
              fill=shade(style["edge"], 0.6) + (255,))
    arm = [(px, py), (x + 220, y + 225), (x + 280, y + 245), (x + 334, y + 286)]
    for a, b in zip(arm, arm[1:]):
        line(d, (a[0], a[1], b[0], b[1]), (176, 184, 198, 245), 3)
        line(d, (a[0], a[1] - 1, b[0], b[1] - 1), (240, 244, 250, 120), 1)
    # headshell
    hx, hy = arm[-1]
    d.polygon([(_s(hx - 5), _s(hy - 4)), (_s(hx + 10), _s(hy)),
               (_s(hx + 4), _s(hy + 11))], fill=pal["accent"] + (210,))
    d.line((_s(hx + 8), _s(hy + 10), _s(hx + 15), _s(hy + 15)),
           fill=(230, 234, 242, 200), width=_s(1))
    text(d, (px - 2, py - 29), "VINYL", load_font("sans", 5),
         style["sublabel"] + (180,), anchor="ma", tracking=1.2)


def _draw_hardware_trim(canvas, box, style, pal, radius):
    """Style-specific hardware: wooden cheeks, neon edges, chrome bars."""
    x, y, w, h = box
    d = ImageDraw.Draw(canvas)
    label = style["label"]
    if label in ("STUDIO", "RETRO"):
        wood_top = (108, 76, 48) if label == "STUDIO" else (128, 88, 54)
        wood_bottom = (42, 28, 18) if label == "STUDIO" else (50, 32, 20)
        for cx in (x + 2, x + w - 18):
            paste_panel(canvas, (cx, y + 20, 16, h - 40), 7, wood_top, wood_bottom,
                        seed=701 + int(cx), noise=0.25, streak=0.05,
                        outline=(18, 11, 7, 190), outline_width=1)
            for gy in range(int(y + 28), int(y + h - 28), 5):
                line(d, (cx + 3, gy, cx + 13, gy + 2), (168, 122, 78, 26), 1)
    if label == "NEON":
        rrect(d, (x + 5, y + 5, w - 10, h - 10), radius - 2,
              outline=pal["accent"] + (95,), width=1)
        rrect(d, (x + 8, y + 8, w - 16, h - 16), radius - 3,
              outline=pal["accent2"] + (45,), width=1)
    if label in ("CHROME", "NOIR COPPER", "BONE BURGUNDY", "GRAPHITE ICE"):
        line(d, (x + 18, y + 13, x + w - 18, y + 13),
             style["light"] + (135,), 1)
        line(d, (x + 18, y + h - 13, x + w - 18, y + h - 13),
             style["light"] + (80,), 1)
        line(d, (x + 18, y + 15, x + w - 18, y + 15),
             style["edge"] + (80,), 1)


def draw_screw(draw, cx, cy, r=3):
    draw.ellipse((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)),
                 fill=(58, 60, 66, 255), outline=(20, 21, 24, 220), width=_s(1))
    draw.line((_s(cx - r * 0.55), _s(cy), _s(cx + r * 0.55), _s(cy)),
              fill=(24, 25, 28, 255), width=_s(1))


def draw_button(draw, box, label, accent, active=False, font_size=8, style=None):
    x, y, w, h = box
    edge = style["edge"] if style else (70, 74, 84)
    body = style["plate2_bottom"] if style else (19, 20, 24)
    rrect(draw, box, min(6, h / 2), fill=body + (255,),
          outline=(edge + (220,)) if not active else accent + (220,), width=1)
    rrect(draw, (x + 1.5, y + 1.5, w - 3, h - 3), min(5, (h - 3) / 2),
          fill=shade(body, 1.28) + (255,) if not active else shade(accent, 0.38) + (255,),
          outline=shade(edge, 0.75) + (150,), width=1)
    if active:
        paste_glow(draw._image, x + w / 2, y + h / 2, w * 0.8, accent, 0.35, screen=True)
    text(draw, (x + w / 2, y + h / 2 - 3.5), label, load_font("sans", font_size),
         (225, 230, 238, 235) if not active else (255, 255, 255, 255), anchor="ma")


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
def deck_origin(deck):
    return DECK_A["x"] if deck == "A" else DECK_B["x"], DECK_A["y"]


def deck_global(deck, rel_box):
    ox, oy = deck_origin(deck)
    return ox + rel_box[0], oy + rel_box[1], rel_box[2], rel_box[3]


def pad_boxes(deck):
    ox, oy = deck_origin(deck)
    boxes = []
    for row in range(2):
        for col in range(PAD_COLS):
            x = ox + PAD_X0 + col * (PAD_W + PAD_GAP_X)
            y = oy + PAD_Y0 + row * (PAD_H + PAD_GAP_Y)
            boxes.append((x, y, PAD_W, PAD_H))
    return boxes


def deck_parts(deck):
    ox, oy = deck_origin(deck)
    x, y = DECK_SCREEN[0], DECK_SCREEN[1]
    screen = (ox + x, oy + y, DECK_SCREEN[2], DECK_SCREEN[3])
    wave = (screen[0] + 12, screen[1] + 58, screen[2] - 24, WAVE_H)
    jx, jy, jr = DECK_JOG
    jog = (ox + jx, oy + jy, jr)
    pitch = deck_global(deck, DECK_PITCH)
    return {
        "deck": deck, "ox": ox, "oy": oy, "screen": screen, "wave": wave,
        "jog": jog, "pads": pad_boxes(deck), "pitch": pitch,
        "play": deck_global(deck, DECK_PLAY),
        "cue": deck_global(deck, DECK_CUE),
        "loop": deck_global(deck, DECK_LOOP),
        "beat": deck_global(deck, DECK_BEAT),
        "knobs": [deck_global(deck, (k[0] - k[2], k[1] - k[2], k[2] * 2, k[2] * 2))
                  for k in DECK_KNOBS],
    }


def mixer_fader_geo(side):
    ch = MIX_CH_A if side == "A" else MIX_CH_B
    return (MIXER["x"] + ch[0] + ch[2] / 2, MIXER["y"] + ch[1] + 285, 94)


def mixer_cross_geo():
    return (MIXER["x"] + MIX_CROSS[0], MIXER["y"] + MIX_CROSS[1],
            MIX_CROSS[2], MIX_CROSS[3])


def mixer_vu_geo(side):
    vu = MIX_VU_A if side == "A" else MIX_VU_B
    return (MIXER["x"] + vu[0], MIXER["y"] + vu[1], vu[2], vu[3])


def mixer_beat_geo():
    return [(MIXER["x"] + 140 + k * 15, MIXER["y"] + 408) for k in range(4)]


def mixer_parts():
    ox, oy = MIXER["x"], MIXER["y"]
    return {
        "ox": ox, "oy": oy,
        "screen": (ox + MIX_SCREEN[0], oy + MIX_SCREEN[1],
                   MIX_SCREEN[2], MIX_SCREEN[3]),
        "ch_a": (ox + MIX_CH_A[0], oy + MIX_CH_A[1], MIX_CH_A[2], MIX_CH_A[3]),
        "ch_b": (ox + MIX_CH_B[0], oy + MIX_CH_B[1], MIX_CH_B[2], MIX_CH_B[3]),
        "vu_a": (ox + MIX_VU_A[0], oy + MIX_VU_A[1], MIX_VU_A[2], MIX_VU_A[3]),
        "vu_b": (ox + MIX_VU_B[0], oy + MIX_VU_B[1], MIX_VU_B[2], MIX_VU_B[3]),
        "master": (ox + MIX_MASTER[0], oy + MIX_MASTER[1], MIX_MASTER[2]),
        "cross": (ox + MIX_CROSS[0], oy + MIX_CROSS[1], MIX_CROSS[2], MIX_CROSS[3]),
    }


# ---------------------------------------------------------------------------
# Background
# ---------------------------------------------------------------------------
WALL_BOX = (228, 132, 1464, 138)
WALL_BARS = (250, 216, 1420, 38)


def _background(pal, style):
    w2, h2 = W * S, H * S
    top = np.array(pal["bg_top"], dtype=np.float32)
    bottom = np.array(pal["bg_bottom"], dtype=np.float32)
    accent = np.array(pal["accent"], dtype=np.float32)
    accent2 = np.array(pal["accent2"], dtype=np.float32)
    y = np.linspace(0, 1, h2, dtype=np.float32)[:, None, None]
    t = np.clip(y, 0, 1) ** 1.3
    grad = (top[None, None, :] * (1 - t) + bottom[None, None, :] * t)
    img = np.repeat(grad, w2, axis=1)
    del grad

    yy, xx = np.mgrid[0:h2, 0:w2].astype(np.float32)
    rr = np.sqrt(((xx - w2 * 0.5) / (w2 * 0.62)) ** 2 +
                 ((yy - h2 * 0.18) / (h2 * 0.42)) ** 2)
    img += accent * (np.clip(1 - rr, 0, 1) ** 2.4)[:, :, None] * (0.10 + style["wall_glow"])
    rng = np.random.default_rng(71)
    for _ in range(28):
        bx = rng.uniform(0, w2)
        by = rng.uniform(h2 * 0.03, h2 * 0.36)
        rad = rng.uniform(50, 220) * S
        rr2 = np.sqrt(((xx - bx) / rad) ** 2 + ((yy - by) / rad) ** 2)
        c = accent2 if rng.random() < 0.35 else accent
        img += c * (np.clip(1 - rr2, 0, 1) ** 2.7)[:, :, None] * rng.uniform(0.04, 0.11)

    # wall treatment: wood slats for studio/retro, acoustic fins otherwise
    slat_period = (78 if style["wood"] else 92) * S
    slat = ((xx.astype(np.int32) % slat_period) < (4 * S)).astype(np.float32)
    slat_glow = np.exp(-((yy - h2 * 0.16) / (h2 * 0.22)) ** 2)[:, :, None]
    img += (np.array(style["light"], dtype=np.float32) if style["wood"] else accent) * \
        slat[:, :, None] * slat_glow * (0.035 if style["wood"] else 0.03)
    img += accent * (np.exp(-((yy - h2 * 0.03) / (h2 * 0.09)) ** 2))[:, :, None] * 0.05

    # wall -> raised booth desk
    desk_y = 270 * S
    desk_top = np.array(style["desk_top"], dtype=np.float32)
    desk_bot = np.array(style["desk_bottom"], dtype=np.float32)
    dt = np.clip((np.arange(h2, dtype=np.float32) - desk_y) / max(1, h2 - desk_y), 0, 1)
    dt = (dt ** 1.2)[:, None, None]
    desk = desk_top[None, None, :] * (1 - dt) + desk_bot[None, None, :] * dt
    mask = (yy >= desk_y)[:, :, None]
    img = np.where(mask, desk + accent * 0.015, img)
    edge = np.exp(-((yy - desk_y) / (2.5 * S)) ** 2)[:, :, None]
    img += np.array(style["light"], dtype=np.float32) * edge * 0.14

    vign = 1.0 - 0.42 * np.clip(rr - 0.26, 0, 1) ** 1.4
    img *= vign[:, :, None]
    n_dust = 260
    dx = rng.integers(0, w2, n_dust)
    dy = rng.integers(0, int(h2 * 0.44), n_dust)
    bright = rng.uniform(10, 40, n_dust)
    for i in range(n_dust):
        img[dy[i], dx[i]] += bright[i]

    img = np.clip(img, 0, 255).astype(np.uint8)
    canvas = Image.fromarray(img, "RGB").convert("RGBA")
    _draw_wall_lighting(canvas, pal, style)
    return canvas


def _draw_speaker(canvas, box, style, pal, flip=False):
    x, y, w, h = box
    d = ImageDraw.Draw(canvas)
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((_s(x - 8), _s(y + 6), _s(x + w + 8), _s(y + h + 18)),
                         radius=_s(14), fill=(0, 0, 0, 175))
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(_s(12))))
    paste_panel(canvas, (x, y, w, h), 12, shade(style["speaker"], 1.18),
                shade(style["speaker"], 0.55), seed=500 + (7 if flip else 0),
                noise=0.35, streak=0.12, outline=style["edge"] + (95,),
                outline_width=1)
    # baffle
    paste_panel(canvas, (x + 7, y + 7, w - 14, h - 14), 8,
                shade(style["speaker"], 0.9), shade(style["speaker"], 0.45),
                seed=505 + (7 if flip else 0), noise=0.3, streak=0.08,
                outline=(20, 21, 26, 180), outline_width=1)
    cx = x + w / 2
    wy = y + h * 0.63
    wr = w * 0.24
    # grille cloth
    for gy in range(int(y + 10), int(y + h - 10), 3):
        line(d, (x + 12, gy, x + w - 12, gy), (8, 9, 12, 36), 1)
    d.ellipse((_s(cx - wr - 4), _s(wy - wr - 4), _s(cx + wr + 4), _s(wy + wr + 4)),
              fill=(7, 8, 11, 255), outline=shade(style["edge"], 0.55) + (70,),
              width=_s(1))
    for k in range(int(wr), 3, -3):
        f = 0.15 + 0.32 * (1 - k / wr)
        d.ellipse((_s(cx - k), _s(wy - k), _s(cx + k), _s(wy + k)),
                  fill=(int(17 * f + 6), int(18 * f + 7), int(22 * f + 8), 255))
    d.ellipse((_s(cx - wr * 0.52), _s(wy - wr * 0.52),
               _s(cx + wr * 0.52), _s(wy + wr * 0.52)),
              fill=(13, 14, 18, 255), outline=(48, 52, 62, 120), width=_s(1))
    d.ellipse((_s(cx - wr * 0.2), _s(wy - wr * 0.2),
               _s(cx + wr * 0.2), _s(wy + wr * 0.2)), fill=pal["accent"] + (70,))
    # tweeter and port
    ty = y + h * 0.23
    tr = w * 0.085
    d.ellipse((_s(cx - tr), _s(ty - tr), _s(cx + tr), _s(ty + tr)),
              fill=(8, 9, 12, 255), outline=shade(style["edge"], 0.6) + (65,),
              width=_s(1))
    d.ellipse((_s(cx - tr * 0.45), _s(ty - tr * 0.45),
               _s(cx + tr * 0.45), _s(ty + tr * 0.45)), fill=pal["accent2"] + (60,))
    d.rounded_rectangle((_s(cx - w * 0.16), _s(y + h * 0.86),
                         _s(cx + w * 0.16), _s(y + h * 0.90)), radius=_s(3),
                        fill=(6, 7, 10, 255))
    text(d, (cx, y + h - 14), f"{BRAND}  ·  BOOTH", load_font("sans", 5.5),
         style["text_label"] + (170,), anchor="ma", tracking=1.0)


def _draw_wall_lighting(canvas, pal, style):
    """LED backdrop, booth monitors and framing neon."""
    d = ImageDraw.Draw(canvas)
    # LED wall frame
    x, y, w, h = WALL_BOX
    paste_panel(canvas, (x, y, w, h), 10, (9, 12, 18), (4, 6, 10), seed=303,
                noise=0.4, streak=0.05, outline=style["edge"] + (110,),
                outline_width=1)
    rrect(d, (x + 4, y + 4, w - 8, h - 8), 7, outline=pal["accent"] + (48,), width=1)
    text(d, (W / 2, y + 12), BRAND, load_font("sans", 30),
         (242, 247, 255, 220), anchor="ma", tracking=8)
    text(d, (W / 2, y + 48), "LIVE FROM THE BOOTH  ·  ORIGINAL SETS EVERY DAY",
         load_font("sans", 6.5), pal["accent"] + (190,), anchor="ma", tracking=2.6)
    # dim decorative bars; the renderer brightens these every frame
    bx, by, bw, bh = WALL_BARS
    rng = np.random.default_rng(99)
    for k in range(38):
        xx = bx + k * bw / 38
        hh = bh * (0.18 + 0.72 * (rng.random() ** 1.7))
        d.rectangle((_s(xx), _s(by + bh - hh), _s(xx + bw / 38 - 5), _s(by + bh)),
                    fill=pal["accent"] + (30,))
    d.line((_s(bx), _s(by + bh + 2), _s(bx + bw), _s(by + bh + 2)),
           fill=pal["accent"] + (55,), width=_s(1))

    _draw_speaker(canvas, (55, 140, 140, 150), style, pal)
    _draw_speaker(canvas, (W - 195, 140, 140, 150), style, pal, flip=True)

    # framing neon tubes
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for x0, col in ((38, pal["accent"]), (W - 38, pal["accent2"])):
        rrect(ld, (x0 - 3, 110, 6, 270), 3, fill=col + (110,))
        rrect(ld, (x0 - 8, 104, 16, 8), 2, fill=(20, 22, 28, 255),
              outline=col + (120,), width=1)
        rrect(ld, (x0 - 8, 378, 16, 8), 2, fill=(20, 22, 28, 255),
              outline=col + (120,), width=1)
    canvas.alpha_composite(layer.filter(ImageFilter.GaussianBlur(8 * S)))
    canvas.alpha_composite(layer)


# ---------------------------------------------------------------------------
# HUD
# ---------------------------------------------------------------------------
def _draw_brand(canvas, pal, section, timeline, style):
    draw = ImageDraw.Draw(canvas)
    logo_path = os.path.join(ASSETS_DIR, "logo.png")
    lx, ly, size = 70, 34, 50
    if os.path.exists(logo_path):
        logo = Image.open(logo_path).convert("RGBA").resize((_s(size), _s(size)),
                                                            Image.Resampling.LANCZOS)
        mask = Image.new("L", (_s(size), _s(size)), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, _s(size) - 1, _s(size) - 1), fill=255)
        circ = Image.new("RGBA", (_s(size), _s(size)), (0, 0, 0, 0))
        circ.paste(logo, (0, 0), mask=mask)
        canvas.alpha_composite(circ, (_s(lx), _s(ly)))
        draw.ellipse((_s(lx - 2), _s(ly - 2), _s(lx + size + 2), _s(ly + size + 2)),
                     outline=pal["accent"] + (110,), width=_s(1))
    text(draw, (lx + size + 16, ly + 2), BRAND, load_font("sans", 26),
         (245, 248, 255, 255), tracking=3)
    sub = timeline.get("subgenre_label", "MELODIC HOUSE").upper()
    sty = timeline.get("console_style_label", "OBSIDIAN")
    lay = timeline.get("console_layout_label", "Club Standard").upper()
    text(draw, (lx + size + 17, ly + 34), f"{sub}  ·  {sty}  ·  {lay}",
         load_font("sans", 8), pal["accent"] + (220,), tracking=1.8)

    # centre: current movement
    cx = W / 2
    label = f"MOVEMENT {section['index'] + 1:02d} / {len(timeline['sections']):02d}"
    text(draw, (cx, 34), label, load_font("sans", 8), pal["accent"] + (205,),
         anchor="ma", tracking=2.4)
    text(draw, (cx, 46), section["title"], load_font("serif", 31),
         (246, 248, 255, 255), anchor="ma")
    text(draw, (cx, 89), f"{section['key'].upper()}  ·  {section['bpm']} BPM  ·  {section['role_label'].upper()}",
         load_font("sans", 8), (200, 208, 222, 195), anchor="ma", tracking=1.8)

    # right: live badge
    rx = W - 70
    badge = "LIVE SET"
    bw = 92
    rrect(draw, (rx - bw, 38, bw, 26), 6, fill=(8, 10, 15, 205),
          outline=pal["accent"] + (140,), width=1)
    draw.ellipse((_s(rx - bw + 12), _s(48), _s(rx - bw + 20), _s(56)),
                 fill=(255, 70, 74, 255))
    text(draw, (rx - bw + 28, 46), badge, load_font("sans", 8),
         (238, 242, 248, 235), tracking=1.4)
    text(draw, (rx, 78), f"EP. {int(timeline.get('episode', 1)):02d}  ·  {len(timeline['sections'])} TRACKS",
         load_font("sans", 8), (206, 212, 224, 190), anchor="ra", tracking=1.6)
    text(draw, (rx, 96), "1080P · 48 KHZ · STEREO", load_font("sans", 7),
         pal["accent"] + (150,), anchor="ra", tracking=1.3)
    text(draw, (rx, 110), f"{sty} SERIES", load_font("sans", 6),
         style["text_label"] + (170,), anchor="ra", tracking=1.6)

    # set progress line
    y = 124
    draw.line((_s(70), _s(y), _s(W - 70), _s(y)), fill=(255, 255, 255, 28), width=_s(1))
    frac = 0.0
    total = max(0.001, timeline.get("duration", 1))
    frac = max(0.0, min(1.0, section["start"] / total))
    if frac > 0.001:
        draw.line((_s(70), _s(y), _s(70 + (W - 140) * frac), _s(y)),
                  fill=pal["accent"] + (150,), width=_s(1.6))
        draw.ellipse((_s(70 + (W - 140) * frac - 2), _s(y - 2),
                      _s(70 + (W - 140) * frac + 2), _s(y + 2)),
                     fill=pal["accent"] + (230,))


# ---------------------------------------------------------------------------
# Deck
# ---------------------------------------------------------------------------
def _draw_screen_content(draw, box, section, is_active, pal, analysis, timeline,
                         next_sec):
    x, y, w, h = box
    # inner black glass
    rrect(draw, (x + 1, y + 1, w - 2, h - 2), 7, fill=(4, 7, 12, 255))
    # header
    label = "NOW PLAYING" if is_active else "LOADED · NEXT"
    text(draw, (x + 14, y + 8), label, load_font("sans", 7),
         pal["accent"] + (220,) if is_active else (144, 152, 168, 190), tracking=1.5)
    bpm = section["bpm"] if is_active else section["next_bpm"]
    text(draw, (x + w - 14, y + 8), f"{bpm:.1f} BPM", load_font("sans", 7),
         (210, 218, 232, 215), anchor="ra", tracking=0.8)

    title = section["title"] if is_active else section["next_title"]
    key = section["key"] if is_active else section["next_key"]
    text(draw, (x + 14, y + 21), title, load_font("sans", 16),
         (242, 247, 255, 255) if is_active else (190, 198, 212, 235))
    text(draw, (x + 14, y + 42), f"{key.upper()}   ·   TRACK {section['index'] + 1:02d}",
         load_font("sans", 7), pal["accent"] + (200,), tracking=1.0)

    # waveform well
    wx, wy, ww, wh = x + 12, y + 58, w - 24, WAVE_H
    rrect(draw, (wx, wy, ww, wh), 4, fill=(2, 5, 9, 255),
          outline=(44, 50, 62, 120), width=1)
    # grid
    for k in range(1, 8):
        gx = wx + ww * k / 8
        draw.line((_s(gx), _s(wy + 2), _s(gx), _s(wy + wh - 2)),
                  fill=(120, 130, 145, 18), width=_s(1))
    draw.line((_s(wx + 2), _s(wy + wh / 2), _s(wx + ww - 2), _s(wy + wh / 2)),
              fill=(120, 130, 145, 24), width=_s(1))

    # static preview waveform for inactive / background for active
    if analysis is not None:
        _draw_wave_preview(draw, (wx + 2, wy + 2, ww - 4, wh - 4), analysis,
                           section if is_active else next_sec, pal, is_active)
    # playhead for active deck
    if is_active:
        px = wx + ww * 0.33
        draw.line((_s(px), _s(wy + 2), _s(px), _s(wy + wh - 3)),
                  fill=(255, 250, 240, 235), width=_s(1))
        draw.polygon([(_s(px - 3), _s(wy + 1)), (_s(px + 3), _s(wy + 1)),
                      (_s(px), _s(wy + 6))], fill=(255, 250, 240, 235))
    # footer
    text(draw, (x + 14, y + h - 10), "00:00", load_font("sans", 7),
         (214, 222, 236, 210), tracking=0.8)
    right = f"{section['role_label'].upper()}  ·  {section['energy']*100:.0f}% ENERGY"
    text(draw, (x + w - 14, y + h - 10), right, load_font("sans", 7),
         (154, 164, 182, 195), anchor="ra", tracking=0.8)


def _draw_wave_preview(draw, box, analysis, sec, pal, active):
    x, y, w, h = box
    wave_hz = int(analysis.get("wave_hz", 100))
    mids = analysis["wave_mid"]
    start = max(0, int(sec["start"] * wave_hz))
    end = min(len(mids), int(sec["end"] * wave_hz))
    if end <= start:
        return
    span = end - start
    cols = max(1, int(w))
    cy = y + h / 2
    color_low = tuple(int(c * 0.72) for c in pal["warm"])
    color_mid = tuple(int(c * 0.85) for c in pal["accent"])
    color_high = tuple(int(c * 0.92) for c in pal["accent2"])
    for i in range(cols):
        a = start + int(i * span / cols)
        b = start + max(1, int((i + 1) * span / cols))
        b = min(end, max(a + 1, b))
        low = float(np.max(analysis["wave_low"][a:b]))
        mid = float(np.max(analysis["wave_mid"][a:b]))
        high = float(np.max(analysis["wave_high"][a:b]))
        hh = max(1.0, (mid * 0.82 + high * 0.30) * h * 0.34)
        alpha = 210 if active else 85
        # stacked three-colour waveform (subtle spectral tint)
        draw.line((_s(x + i), _s(cy - hh), _s(x + i), _s(cy + hh)),
                  fill=color_mid + (alpha,), width=_s(1))
        draw.line((_s(x + i), _s(cy - low * h * 0.32), _s(x + i),
                   _s(cy + low * h * 0.32)), fill=color_low + (alpha,), width=_s(1))
        draw.line((_s(x + i), _s(cy - high * h * 0.24), _s(x + i),
                   _s(cy + high * h * 0.24)), fill=color_high + (alpha,), width=_s(1))
    # beat grid
    spb = 60.0 / sec["bpm"]
    t = math.ceil(sec["start"] / spb) * spb
    while t < sec["end"]:
        gx = x + (t - sec["start"]) / max(0.001, sec["end"] - sec["start"]) * w
        draw.line((_s(gx), _s(y), _s(gx), _s(y + h)),
                  fill=(140, 150, 166, 14 if active else 8), width=_s(1))
        t += spb * 4


def _draw_deck(canvas, deck, section, is_active, pal, analysis, timeline, next_sec,
               style, layout="club"):
    x, y, w, h = deck_origin(deck) + (DECK_A["w"], DECK_A["h"])
    draw = ImageDraw.Draw(canvas)
    accent = pal["deck_a"] if deck == "A" else pal["deck_b"]

    # body
    paste_panel(canvas, (x, y, w, h), 24, style["body_top"], style["body_bottom"],
                seed=10 + ord(deck), noise=0.5, streak=0.34,
                outline=style["edge"] + (195,), outline_width=1)
    paste_panel(canvas, (x + 7, y + 7, w - 14, h - 14), 19,
                style["plate_top"], style["plate_bottom"], seed=20 + ord(deck),
                noise=0.4, streak=0.24, outline=style["edge"] + (120,),
                outline_width=1)
    # top sheen
    sheen = gradient_image(w - 20, 70, style["light"], style["body_bottom"],
                           noise=0.18, seed=30, horizontal=False)
    sheen = sheen.convert("RGBA")
    sheen.putalpha(Image.new("L", sheen.size, 34))
    canvas.alpha_composite(sheen, (_s(x + 10), _s(y + 9)))
    _draw_hardware_trim(canvas, (x, y, w, h), style, pal, 20)

    # corner screws
    for sx, sy in ((12, 12), (w - 12, 12), (12, h - 12), (w - 12, h - 12)):
        draw_screw(draw, x + sx, y + sy, 3.5)

    # screen bezel
    bx, by, bw, bh = DECK_SCREEN
    rrect(draw, (x + bx - 6, y + by - 6, bw + 12, bh + 12), 12,
          fill=(7, 8, 11, 255), outline=style["edge"] + (190,), width=1)
    _draw_screen_content(draw, deck_global(deck, DECK_SCREEN), section,
                         is_active, pal, analysis, timeline, next_sec)
    # glass reflection over screen
    glass = Image.new("RGBA", (_s(bw), _s(bh)), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass)
    gd.polygon([(0, 0), (_s(bw * 0.62), 0), (0, _s(bh * 0.85))],
               fill=(255, 255, 255, 10))
    canvas.alpha_composite(glass, (_s(x + bx), _s(y + by)))

    # deck branding
    text(draw, (x + 28, y + 182), BRAND, load_font("sans", 8),
         style["text_label"] + (195,), tracking=2.2)
    text(draw, (x + 28, y + 194), "PD-4  PROFESSIONAL MULTI PLAYER",
         load_font("sans", 6), style["sublabel"] + (175,), tracking=1.0)
    # deck letter chip
    rrect(draw, (x + 28, y + 216, 34, 34), 7, fill=(10, 12, 17, 230),
          outline=accent + (210,), width=1)
    text(draw, (x + 45, y + 220), deck, load_font("sans", 17),
         accent + (245,), anchor="ma")
    text(draw, (x + 70, y + 220), "DECK", load_font("sans", 6),
         style["text_label"] + (205,), tracking=1.4)
    text(draw, (x + 70, y + 230), "33⅓ RPM", load_font("sans", 7),
         style["text"] + (205,), tracking=0.6)

    # jog
    jr = JOG_R
    cx = x + JOG_CX
    cy = y + JOG_CY
    # shadow
    shadow = Image.new("RGBA", (_s(jr * 2 + 40), _s(jr * 2 + 40)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.ellipse((_s(20), _s(22), _s(jr * 2 + 20), _s(jr * 2 + 20)),
               fill=(0, 0, 0, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(_s(10)))
    canvas.alpha_composite(shadow, (_s(cx - jr - 20), _s(cy - jr - 18)))
    # outer ring
    draw.ellipse((_s(cx - jr - 8), _s(cy - jr - 8), _s(cx + jr + 8), _s(cy + jr + 8)),
                 fill=(10, 11, 15, 255), outline=(72, 76, 88, 160), width=_s(1))
    for k in range(jr + 4, jr - 10, -2):
        f = 0.16 + 0.22 * (1 - (jr - k) / 14)
        draw.ellipse((_s(cx - k), _s(cy - k), _s(cx + k), _s(cy + k)),
                     fill=(int(34 * f + 8), int(36 * f + 9), int(42 * f + 11), 255))
    # LED ring
    for deg in range(0, 360, 6):
        a = math.radians(deg)
        r0 = jr + 2
        x0 = cx + math.cos(a) * r0
        y0 = cy + math.sin(a) * r0
        x1 = cx + math.cos(a) * (r0 + (5 if deg % 30 == 0 else 3))
        y1 = cy + math.sin(a) * (r0 + (5 if deg % 30 == 0 else 3))
        line(draw, (x0, y0, x1, y1),
             accent + ((110 if deg % 30 else 220),), 1 if deg % 30 else 1.4)
    # platter
    draw.ellipse((_s(cx - jr + 12), _s(cy - jr + 12), _s(cx + jr - 12), _s(cy + jr - 12)),
                 fill=(19, 20, 25, 255), outline=(64, 68, 80, 170), width=_s(1))
    # rotating grooves live in the dynamic layer; add the static dark ring
    for k in range(jr - 16, jr - 58, -3):
        draw.ellipse((_s(cx - k), _s(cy - k), _s(cx + k), _s(cy + k)),
                     outline=(44, 47, 56, 90), width=_s(1))
    # centre label
    cr = 74
    draw.ellipse((_s(cx - cr), _s(cy - cr), _s(cx + cr), _s(cy + cr)),
                 fill=(8, 10, 15, 255), outline=accent + (130,), width=_s(1))
    for k in range(cr - 3, 0, -3):
        f = 0.2 + 0.3 * (1 - k / cr)
        draw.ellipse((_s(cx - k), _s(cy - k), _s(cx + k), _s(cy + k)),
                     fill=(int(20 * f + 7), int(22 * f + 8), int(28 * f + 10), 255))
    logo_path = os.path.join(ASSETS_DIR, "logo.png")
    if os.path.exists(logo_path):
        ls = 34
        logo = Image.open(logo_path).convert("RGBA").resize((_s(ls), _s(ls)),
                                                            Image.Resampling.LANCZOS)
        mask = Image.new("L", (_s(ls), _s(ls)), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, _s(ls) - 1, _s(ls) - 1), fill=255)
        circ = Image.new("RGBA", (_s(ls), _s(ls)), (0, 0, 0, 0))
        circ.paste(logo, (0, 0), mask=mask)
        canvas.alpha_composite(circ, (_s(cx - ls / 2), _s(cy - 24)))
    text(draw, (cx, cy + 12), BRAND, load_font("sans", 8),
         (216, 226, 240, 220), anchor="ma", tracking=1.6)
    text(draw, (cx, cy + 24), "PD-4", load_font("sans", 6),
         (120, 130, 148, 190), anchor="ma", tracking=1.4)
    text(draw, (cx, cy + 40), section["title"] if is_active else section["next_title"],
         load_font("sans", 6.5), accent + (190,) if is_active else (120, 128, 144, 140),
         anchor="ma", tracking=0.8)

    if layout == "vinyl":
        _draw_tonearm(canvas, x, y, style, pal)

    # play / cue / loop / beat
    play = deck_global(deck, DECK_PLAY)
    cue = deck_global(deck, DECK_CUE)
    loop = deck_global(deck, DECK_LOOP)
    beat = deck_global(deck, DECK_BEAT)
    rrect(draw, play, 7, fill=(13, 15, 20, 255), outline=(60, 64, 76, 180), width=1)
    draw.polygon([(_s(play[0] + 34), _s(play[1] + 12)),
                  (_s(play[0] + 34), _s(play[1] + 30)),
                  (_s(play[0] + 52), _s(play[1] + 21))],
                 fill=(86, 240, 158, 235) if is_active else (70, 90, 84, 160))
    text(draw, (play[0] + 58, play[1] + 14), "PLAY", load_font("sans", 7),
         (210, 220, 232, 210), tracking=0.8)
    rrect(draw, cue, 6, fill=(22, 15, 12, 255), outline=(120, 78, 44, 180), width=1)
    text(draw, (cue[0] + 8, cue[1] + 8), "CUE", load_font("sans", 7),
         (255, 176, 112, 220), tracking=0.8)
    line(draw, (cue[0] + 30, cue[1] + 16, cue[0] + 38, cue[1] + 16),
         (255, 176, 112, 200), 2)
    draw_button(draw, loop, "LOOP", accent, active=False, style=style)
    draw_button(draw, beat, "BEAT", accent, active=False, style=style)

    # pitch fader
    px, py, pw, ph = deck_global(deck, DECK_PITCH)
    rrect(draw, (px + pw / 2 - 3, py, 6, ph), 3, fill=(8, 9, 12, 255),
          outline=(58, 62, 72, 160), width=1)
    for k in range(9):
        yy = py + ph * k / 8
        line(draw, (px - 6, yy, px + 2, yy), (110, 118, 132, 130), 1)
        if k in (0, 4, 8):
            text(draw, (px - 10, yy - 4), ["+8", "0", "-8"][0 if k == 0 else 1 if k == 4 else 2],
                 load_font("sans", 5.5), (150, 158, 172, 170), anchor="ra")
    # pitch cap is dynamic; tiny static cap at centre for the off state
    rrect(draw, (px - 2, py + ph / 2 - 6, pw + 4, 12), 3,
          fill=(62, 66, 76, 255), outline=(130, 136, 150, 180), width=1)
    text(draw, (px + pw / 2, py + ph + 6), "TEMPO", load_font("sans", 5.5),
         (140, 148, 162, 180), anchor="ma", tracking=1.0)

    # pads
    for i, pb in enumerate(pad_boxes(deck)):
        rrect(draw, pb, 5, fill=(9, 10, 14, 255), outline=style["edge"] + (185,), width=1)
        rrect(draw, (pb[0] + 2, pb[1] + 2, pb[2] - 4, pb[3] - 4), 4,
              fill=shade(style["plate2_top"], 0.88) + (255,),
              outline=style["edge"] + (90,), width=1)
        text(draw, (pb[0] + 9, pb[1] + 9), f"{i + 1}", load_font("sans", 6.5),
             style["text_label"] + (205,))
        text(draw, (pb[0] + pb[2] - 8, pb[1] + 9),
             ("KICK", "CLAP", "HAT", "OPEN", "SHAKE", "RIM", "ARP", "LEAD")[i],
             load_font("sans", 6), style["sublabel"] + (190,), anchor="ra",
             tracking=0.6)
    text(draw, (x + 30, y + 498), "PERFORMANCE PADS", load_font("sans", 5.5),
         style["sublabel"] + (180,), tracking=1.2)

    # bottom browser / USB strip
    line(draw, (x + 24, y + 576, x + w - 24, y + 576),
         style["edge"] + (80,), 1)
    draw_knot(draw, x + 60, y + 594, 14, 15, accent, None, style)
    text(draw, (x + 82, y + 586), "BROWSE", load_font("sans", 6),
         style["text_label"] + (195,), tracking=1.0)
    draw_button(draw, (x + 138, y + 582, 56, 24), "BACK", accent,
                active=False, style=style)
    draw_button(draw, (x + 200, y + 582, 56, 24), "LOAD", accent,
                active=is_active, style=style)
    rrect(draw, (x + 266, y + 588, 42, 12), 3, fill=(5, 6, 9, 255),
          outline=style["edge"] + (120,), width=1)
    text(draw, (x + 287, y + 590), "USB", load_font("sans", 4.8),
         style["sublabel"] + (180,), anchor="ma")
    text(draw, (x + 322, y + 586), f"{BRAND}  PD-4  ·  33⅓ RPM",
         load_font("sans", 5.2), style["sublabel"] + (170,), tracking=0.7)

    # small knobs left
    for (kx, ky, kr) in DECK_KNOBS:
        draw_knot(draw, x + kx, y + ky, kr, 20, accent, None, style)
        text(draw, (x + kx, y + ky + kr + 7), "GAIN" if ky < 300 else "FILTER",
             load_font("sans", 5.5), style["text_label"] + (185,),
             anchor="ma", tracking=0.7)


# ---------------------------------------------------------------------------
# Mixer
# ---------------------------------------------------------------------------
def _draw_mixer(canvas, section, pal, timeline, style, layout="club"):
    x, y, w, h = MIXER["x"], MIXER["y"], MIXER["w"], MIXER["h"]
    draw = ImageDraw.Draw(canvas)
    accent = pal["accent"]
    accent2 = pal["accent2"]

    paste_panel(canvas, (x, y, w, h), 24, style["body_top"], style["body_bottom"],
                seed=101, noise=0.5, streak=0.32, outline=style["edge"] + (195,),
                outline_width=1)
    paste_panel(canvas, (x + 7, y + 7, w - 14, h - 14), 19,
                style["plate_top"], style["plate_bottom"], seed=102, noise=0.4,
                streak=0.22, outline=style["edge"] + (120,), outline_width=1)
    _draw_hardware_trim(canvas, (x, y, w, h), style, pal, 20)
    for sx, sy in ((12, 12), (w - 12, 12), (12, h - 12), (w - 12, h - 12)):
        draw_screw(draw, x + sx, y + sy, 3.5)

    # top screen
    mx, my, mw, mh = MIX_SCREEN
    rrect(draw, (x + mx - 5, y + my - 5, mw + 10, mh + 10), 10,
          fill=(7, 8, 11, 255), outline=style["edge"] + (185,), width=1)
    rrect(draw, (x + mx, y + my, mw, mh), 6, fill=(5, 8, 13, 255))
    text(draw, (x + mx + 12, y + my + 7), BRAND, load_font("sans", 7),
         accent + (220,), tracking=2.0)
    text(draw, (x + mx + mw - 12, y + my + 7), "PD-4", load_font("sans", 6),
         (150, 158, 174, 185), anchor="ra", tracking=1.2)
    text(draw, (x + mx + 12, y + my + 21), timeline.get("title", "Open Sessions"),
         load_font("sans", 11), (240, 245, 255, 255))
    text(draw, (x + mx + 12, y + my + 40),
         f"{timeline.get('subgenre_label', 'Melodic House').upper()}  ·  "
         f"{timeline.get('console_style_label', 'Obsidian').upper()}  ·  "
         f"{timeline.get('console_layout_label', 'Club Standard').upper()}",
         load_font("sans", 5.2), (168, 178, 194, 200), tracking=1.0)
    text(draw, (x + mx + 12, y + my + 55), f"{section['key'].upper()}  ·  {section['bpm']} BPM",
         load_font("sans", 6.5), accent2 + (215,), tracking=1.0)
    text(draw, (x + mx + 12, y + my + 70), f"SESSION {int(timeline.get('episode', 1)):02d}  ·  TRACK {section['index'] + 1:02d}/{len(timeline['sections']):02d}",
         load_font("sans", 5.5), (140, 150, 166, 180), tracking=0.8)
    # tiny master meter in screen
    for k in range(18):
        xx = x + mx + mw - 18
        yy = y + my + mh - 10 - k * 3
        if k < 12:
            col = (72, 220, 128, 205) if k < 9 else (255, 198, 72, 205)
        else:
            col = (255, 82, 74, 220)
        draw.rectangle((_s(xx), _s(yy - 1.5), _s(xx + 6), _s(yy)), fill=col)
    glass = Image.new("RGBA", (_s(mw), _s(mh)), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass)
    gd.polygon([(0, 0), (_s(mw * 0.7), 0), (0, _s(mh * 0.9))],
               fill=(255, 255, 255, 9))
    canvas.alpha_composite(glass, (_s(x + mx), _s(y + my)))

    # channel strips
    for side, ch in (("A", MIX_CH_A), ("B", MIX_CH_B)):
        cx, cy, cw, chh = ch
        rrect(draw, (x + cx, y + cy, cw, chh), 8,
              fill=shade(style["plate2_bottom"], 0.92) + (245,),
              outline=style["edge"] + (140,), width=1)
        col = pal["deck_a"] if side == "A" else pal["deck_b"]
        text(draw, (x + cx + 10, y + cy + 8), side, load_font("sans", 12),
             col + (245,), tracking=0.5)
        text(draw, (x + cx + 10, y + cy + 24), f"CH {1 if side == 'A' else 2}",
             load_font("sans", 5.5), style["sublabel"] + (195,), tracking=1.0)
        # cue
        rrect(draw, (x + cx + cw - 26, y + cy + 8, 18, 12), 3,
              fill=(10, 11, 14, 255), outline=col + (140,), width=1)
        text(draw, (x + cx + cw - 17, y + cy + 10), "CUE", load_font("sans", 4.2),
             col + (205,), anchor="ma")
        # trim + EQ + filter knobs
        draw_knot(draw, x + cx + cw / 2, y + cy + 48, 17, 30, col, "TRIM", style)
        for j, label in enumerate(("HI", "MID", "LOW")):
            draw_knot(draw, x + cx + cw / 2, y + cy + 96 + j * 44, 14,
                      -25 + j * 22, col, label, style)
        draw_knot(draw, x + cx + cw / 2, y + cy + 242, 16, 10, col, "FILTER", style)
        # level control: rotary knob on the rotary booth, linear fader otherwise
        fx = x + cx + cw / 2
        fy = y + cy + 285
        fh = 94
        if layout == "rotary":
            draw_knot(draw, fx, fy + 42, 24, 22, col, "LEVEL", style)
            text(draw, (fx, fy + 82), "ROTARY", load_font("sans", 4.8),
                 style["sublabel"] + (170,), anchor="ma", tracking=1.2)
        else:
            rrect(draw, (fx - 2, fy, 4, fh), 2, fill=(6, 7, 10, 255),
                  outline=style["edge"] + (160,), width=1)
            for k in range(9):
                yy = fy + fh * k / 8
                draw.line((_s(fx - 9), _s(yy), _s(fx - 4), _s(yy)),
                          fill=style["sublabel"] + (120,), width=_s(1))
            text(draw, (fx, y + cy + 390), "LEVEL", load_font("sans", 5),
                 style["sublabel"] + (185,), anchor="ma", tracking=0.8)

    # VU meters
    for side, vu in (("A", MIX_VU_A), ("B", MIX_VU_B)):
        vx, vy, vw, vh = vu
        rrect(draw, (x + vx - 4, y + vy - 6, vw + 8, vh + 12), 5,
              fill=(6, 7, 10, 255), outline=(44, 48, 58, 160), width=1)
        col = pal["deck_a"] if side == "A" else pal["deck_b"]
        text(draw, (x + vx + vw / 2, y + vy - 17), side, load_font("sans", 6),
             col + (200,), anchor="ma")
        for k in range(18):
            yy = y + vy + vh - k * (vh / 18)
            if k < 11:
                c = (38, 78, 56, 34)
            elif k < 14:
                c = (92, 72, 32, 38)
            else:
                c = (92, 34, 32, 42)
            draw.rectangle((_s(x + vx + 2), _s(yy - 7), _s(x + vx + vw - 2), _s(yy - 3)),
                           fill=c)

    # beat LEDs
    for k in range(4):
        bx = x + 140 + k * 15
        by = y + 408
        draw.ellipse((_s(bx), _s(by), _s(bx + 9), _s(by + 9)),
                     fill=(28, 32, 42, 255), outline=accent + (120,), width=_s(1))
    text(draw, (x + 160, y + 422), "BEAT", load_font("sans", 5),
         style["sublabel"] + (180,), anchor="ma", tracking=1.0)

    # master
    mx2, my2, mr = x + MIX_MASTER[0], y + MIX_MASTER[1], MIX_MASTER[2]
    draw_knot(draw, mx2, my2, mr, 35, accent, None, style)
    text(draw, (mx2, my2 + mr + 8), "MASTER", load_font("sans", 5.5),
         style["text_label"] + (190,), anchor="ma", tracking=1.0)

    # crossfader
    cx, cy, cw, chh = MIX_CROSS
    rrect(draw, (x + cx, y + cy - 3, cw, chh + 6), 6, fill=(6, 7, 10, 255),
          outline=(46, 50, 60, 160), width=1)
    draw.line((_s(x + cx + cw / 2), _s(y + cy - 8), _s(x + cx + cw / 2),
               _s(y + cy + chh + 8)), fill=accent + (110,), width=_s(1))
    text(draw, (x + cx - 4, y + cy - 4), "A", load_font("sans", 7),
         style["text_label"] + (210,), anchor="ra")
    text(draw, (x + cx + cw + 6, y + cy - 4), "B", load_font("sans", 7),
         style["text_label"] + (210,))
    text(draw, (x + cx + cw / 2, y + cy + 18), "CROSSFADER", load_font("sans", 5),
         style["sublabel"] + (185,), anchor="ma", tracking=1.2)

    # FX section fills the lower mixer panel
    text(draw, (x + 20, y + 578), "FX", load_font("sans", 6),
         accent + (210,), tracking=1.4)
    for j, label in enumerate(("ECHO", "REVERB", "FILTER", "CRUSH")):
        draw_knot(draw, x + 62 + j * 52, y + 586, 11, -20 + j * 14,
                  accent2 if j % 2 else accent, label, style)
    text(draw, (x + w - 20, y + 576), "HALL · TAPE · SPACE",
         load_font("sans", 4.8), style["sublabel"] + (165,), anchor="ra",
         tracking=0.8)

    # bottom labels
    text(draw, (x + 20, y + h - 20), "PD-4  ·  2-CHANNEL PERFORMANCE MIXER",
         load_font("sans", 5.2), style["sublabel"] + (180,), tracking=0.8)
    text(draw, (x + w - 20, y + h - 20), f"{BRAND} AUDIO",
         load_font("sans", 5.2), accent + (165,), anchor="ra", tracking=1.0)


# ---------------------------------------------------------------------------
# Bottom spectrum frame
# ---------------------------------------------------------------------------
def _draw_spectrum_frame(canvas, pal, style):
    draw = ImageDraw.Draw(canvas)
    x0, x1 = 70, W - 70
    y = SPECTRUM_Y
    rrect(draw, (x0, y, x1 - x0, SPECTRUM_H), 5, fill=(4, 6, 10, 235),
          outline=style["edge"] + (130,), width=1)
    # separator ticks
    for k in range(1, 32):
        gx = x0 + (x1 - x0) * k / 32
        draw.line((_s(gx), _s(y + 2), _s(gx), _s(y + SPECTRUM_H - 3)),
                  fill=(130, 140, 156, 22), width=_s(1))
    text(draw, (x0 + 12, y + 9), "MASTER OUT", load_font("sans", 5.5),
         pal["accent"] + (150,), tracking=1.2)
    text(draw, (x1 - 12, y + 9), "48 KHZ · 24 BIT", load_font("sans", 5),
         (120, 128, 144, 155), anchor="ra", tracking=1.0)
    # bottom line
    text(draw, (70, H - 14), f"{BRAND}  ·  ORIGINAL ELECTRONIC SETS",
         load_font("sans", 5.5), style["sublabel"] + (175,), tracking=1.4)
    text(draw, (W - 70, H - 14), "LIVE CONSOLE VISUALS  ·  NO SAMPLES",
         load_font("sans", 5.5), style["sublabel"] + (175,), anchor="ra", tracking=1.0)


# ---------------------------------------------------------------------------
# Public build
# ---------------------------------------------------------------------------
def build_static(section, timeline, analysis, out_path):
    pal = C(section["palette"])
    style = CONSOLE_STYLES.get(timeline.get("console_style", "obsidian"),
                               CONSOLE_STYLES["obsidian"])
    canvas = _background(pal, style)

    # desk shadow under the raised console
    shadow = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((_s(90), _s(292), _s(W - 90), _s(1004)), radius=_s(34),
                         fill=(0, 0, 0, 185))
    shadow = shadow.filter(ImageFilter.GaussianBlur(_s(24)))
    canvas.alpha_composite(shadow)
    # coloured spill under the gear
    spill = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    spd = ImageDraw.Draw(spill)
    for side_x, col in ((300, pal["deck_a"]), (1620, pal["deck_b"])):
        spd.ellipse((_s(side_x - 320), _s(900), _s(side_x + 320), _s(1065)),
                    fill=col + (42,))
    spill = spill.filter(ImageFilter.GaussianBlur(_s(46)))
    canvas.alpha_composite(spill)

    layout = timeline.get("console_layout", "club")
    next_sec = timeline["sections"][(section["index"] + 1) % len(timeline["sections"])]
    _draw_deck(canvas, "A", section, section["deck"] == "A", pal, analysis, timeline,
               next_sec if section["deck"] != "A" else timeline["sections"][min(
                   len(timeline["sections"]) - 1, section["index"] + 1)], style, layout)
    _draw_deck(canvas, "B", section, section["deck"] == "B", pal, analysis, timeline,
               next_sec if section["deck"] != "B" else timeline["sections"][min(
                   len(timeline["sections"]) - 1, section["index"] + 1)], style, layout)
    _draw_mixer(canvas, section, pal, timeline, style, layout)

    # raised booth fascia under the decks
    draw = ImageDraw.Draw(canvas)
    if style["wood"]:
        fascia_top, fascia_bottom = (72, 49, 31), (24, 16, 11)
    else:
        fascia_top = shade(style["plate_top"], 0.92)
        fascia_bottom = shade(style["plate_bottom"], 0.92)
    paste_panel(canvas, (100, 940, W - 200, 58), 10, fascia_top,
                fascia_bottom, seed=808, noise=0.35, streak=0.10,
                outline=style["edge"] + (100,), outline_width=1)
    text(draw, (128, 954), BRAND, load_font("sans", 9),
         style["text"] + (210,), tracking=3.0)
    text(draw, (128, 972), "LIVE CONSOLE  ·  ORIGINAL ELECTRONIC SETS",
         load_font("sans", 5.5), style["sublabel"] + (190,), tracking=1.4)
    text(draw, (W - 128, 962), timeline.get("title", CHANNEL_NAME).upper(),
         load_font("serif", 20), style["text_label"] + (205,), anchor="ra")
    line(draw, (112, 986, W - 112, 986), pal["accent"] + (95,), 1)

    # broad booth key light over the hardware
    light = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(light)
    for yy in range(300, 942):
        a = int(12 * math.sin(math.pi * (yy - 300) / 642.0) + 4)
        ld.line((_s(90), _s(yy), _s(W - 90), _s(yy)), fill=style["light"] + (a,))
    canvas.alpha_composite(light)

    _draw_spectrum_frame(canvas, pal, style)
    _draw_brand(canvas, pal, section, timeline, style)

    # output post: grain + slight bloom
    out = canvas.convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
    arr = np.array(out, dtype=np.float32)
    rng = np.random.default_rng(int(timeline.get("seed", 1)) + section["index"])
    arr += rng.normal(0, 1.25, arr.shape[:2])[:, :, None]
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path, "PNG", compress_level=2)
    return out


if __name__ == "__main__":
    import json
    import sys
    from analysis import analyze
    from config import OUTPUT_DIR

    timeline_path = sys.argv[1] if len(sys.argv) > 1 else "output/preview_4242_timeline.json"
    timeline = json.load(open(timeline_path, encoding="utf-8"))
    with np.load("output/preview_4242_analysis.npz") as z:
        analysis = {k: z[k] for k in z.files}
    out = build_static(timeline["sections"][2], timeline, analysis,
                       os.path.join(OUTPUT_DIR, "_scene_preview.png"))
    print(out.size)
