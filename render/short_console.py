"""Purpose-built 1080x1920 DJ console for YouTube Shorts.

This is a separate vertical instrument, not a crop of the long-form scene: a
large portrait deck, a dedicated two-channel mixer, performance pads, a master
spectrum and a 45-second scrolling waveform. Every layer that should move is
animated from the audio of the exact Short clip.
"""
import collections
import math
import os
import subprocess
import threading

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from config import (
    CONSOLE_STYLES, FFMPEG, METER_AMBER, METER_GREEN, METER_RED,
)
from render import scene
from render.console import (
    SCROLL_PX_PER_SEC, WAVE_PLAYHEAD, PipeWriter, make_fader_cap,
    make_pad_sprite, make_ring_glow, make_ring_sprite, make_text_sprite,
)

SW, SH = 1080, 1920
FPS = 30
S = 2

# Panels (all 1x canvas pixels).
DECK = (28, 310, 704, 1020)
MIX = (750, 310, 302, 1020)
SCREEN = (52, 332, 656, 240)
WAVE = (66, 422, 628, 128)

# Deck internals.
JOG_CX, JOG_CY, JOG_R = 380, 850, 172
TRANSPORT_Y = 585
PAD_X0, PAD_Y0, PAD_W, PAD_H, PAD_GX, PAD_GY = 52, 1040, 152, 48, 12, 10
PADS = [(PAD_X0 + (PAD_W + PAD_GX) * c, PAD_Y0 + (PAD_H + PAD_GY) * r,
         PAD_W, PAD_H) for r in range(2) for c in range(4)]

# Mixer internals.
MSCREEN = (766, 332, 270, 120)
CH_A = (764, 470, 126, 540)
CH_B = (918, 470, 126, 540)
VU_A = (894, 500, 9, 300)
VU_B = (905, 500, 9, 300)
CROSS = (780, 1065, 240, 12)
MASTER = (901, 1128, 30)
BEAT_X0, BEAT_Y = 872, 1024
FX_Y = 1234
SPECTRUM = (40, 1360, 1000, 260)


def _s(v):
    return int(round(v * S))


def _rrect(draw, box, radius, fill=None, outline=None, width=1):
    x, y, w, h = box
    draw.rounded_rectangle((_s(x), _s(y), _s(x + w), _s(y + h)),
                           radius=_s(radius), fill=fill, outline=outline,
                           width=_s(width))


def _text(draw, xy, s, font, fill, anchor=None, tracking=0):
    scene.text(draw, xy, s, font, fill, anchor=anchor, tracking=tracking)


def _font(kind, size):
    return scene.load_font(kind, size)


def _style(meta):
    return CONSOLE_STYLES.get(meta.get("console_style", "noir_copper"),
                              CONSOLE_STYLES["noir_copper"])


def _pal(meta, section):
    return scene.C(section.get("palette", "ember"))


# ---------------------------------------------------------------------------
# Static background and lighting
# ---------------------------------------------------------------------------
def _background(pal, style):
    w2, h2 = SW * S, SH * S
    top = np.array(pal["bg_top"], dtype=np.float32)
    bottom = np.array(pal["bg_bottom"], dtype=np.float32)
    accent = np.array(pal["accent"], dtype=np.float32)
    accent2 = np.array(pal["accent2"], dtype=np.float32)
    y = np.linspace(0, 1, h2, dtype=np.float32)[:, None, None]
    t = y ** 1.25
    img = np.repeat(top[None, None, :] * (1 - t) + bottom[None, None, :] * t,
                    w2, axis=1)
    yy, xx = np.mgrid[0:h2, 0:w2].astype(np.float32)
    rr = np.sqrt(((xx - w2 * .5) / (w2 * .65)) ** 2 +
                 ((yy - h2 * .33) / (h2 * .55)) ** 2)
    img += accent * (np.clip(1 - rr, 0, 1) ** 2.2)[:, :, None] * .12
    rng = np.random.default_rng(404)
    for _ in range(30):
        bx, by = rng.uniform(0, w2), rng.uniform(0, h2 * .45)
        rad = rng.uniform(80, 280) * S
        r2 = np.sqrt(((xx - bx) / rad) ** 2 + ((yy - by) / rad) ** 2)
        c = accent2 if rng.random() < .35 else accent
        img += c * (np.clip(1 - r2, 0, 1) ** 2.6)[:, :, None] * rng.uniform(.03, .08)
    # wall slats
    period = 74 * S
    slat = ((xx.astype(np.int32) % period) < (3 * S)).astype(np.float32)
    img += accent * slat[:, :, None] * .018
    # desk
    desk_y = 298 * S
    dtop = np.array(style["desk_top"], dtype=np.float32)
    dbot = np.array(style["desk_bottom"], dtype=np.float32)
    dt = np.clip((np.arange(h2, dtype=np.float32) - desk_y) / max(1, h2 - desk_y), 0, 1)
    dt = (dt ** 1.2)[:, None, None]
    desk = dtop[None, None, :] * (1 - dt) + dbot[None, None, :] * dt
    img = np.where((yy >= desk_y)[:, :, None], desk + accent * .012, img)
    edge = np.exp(-((yy - desk_y) / (2.5 * S)) ** 2)[:, :, None]
    img += np.array(style["light"], dtype=np.float32) * edge * .13
    vign = 1 - .44 * np.clip(rr - .22, 0, 1) ** 1.4
    img *= vign[:, :, None]
    # dust
    for _ in range(220):
        x, y2 = rng.integers(0, w2), rng.integers(0, int(h2 * .62))
        img[y2, x] += rng.uniform(8, 36)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def _logo_circle(canvas, cx, cy, size):
    logo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "assets", "logo.png")
    if not os.path.exists(logo_path):
        return
    logo = Image.open(logo_path).convert("RGBA").resize((_s(size), _s(size)),
                                                         Image.Resampling.LANCZOS)
    mask = Image.new("L", (_s(size), _s(size)), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, _s(size) - 1, _s(size) - 1), fill=255)
    circ = Image.new("RGBA", (_s(size), _s(size)), (0, 0, 0, 0))
    circ.paste(logo, (0, 0), mask=mask)
    canvas.alpha_composite(circ, (_s(cx - size / 2), _s(cy - size / 2)))


# ---------------------------------------------------------------------------
# Deck
# ---------------------------------------------------------------------------
def _screen(draw, meta, section, active_deck, style, pal):
    x, y, w, h = SCREEN
    _rrect(draw, (x - 6, y - 6, w + 12, h + 12), 12, fill=(6, 7, 10, 255),
           outline=style["edge"] + (190,), width=1)
    _rrect(draw, (x, y, w, h), 7, fill=(4, 7, 12, 255))
    _text(draw, (x + 14, y + 8), f"DECK {active_deck}  ·  NOW PLAYING",
          _font("sans", 7), pal["accent"] + (225,), tracking=1.6)
    _text(draw, (x + w - 14, y + 8), f"{section['bpm']:.1f} BPM",
          _font("sans", 7), (220, 226, 238, 220), anchor="ra", tracking=.8)
    _text(draw, (x + 14, y + 22), section["title"], _font("sans", 18),
          (245, 248, 255, 255))
    _text(draw, (x + 14, y + 50), f"{section['key'].upper()}  ·  TRACK {section['index']+1:02d}",
          _font("sans", 7), pal["accent"] + (210,), tracking=1.2)
    wx, wy, ww, wh = WAVE
    _rrect(draw, (wx, wy, ww, wh), 4, fill=(2, 5, 9, 255),
           outline=(44, 50, 62, 130), width=1)
    for k in range(1, 10):
        gx = wx + ww * k / 10
        draw.line((_s(gx), _s(wy + 2), _s(gx), _s(wy + wh - 2)),
                  fill=(120, 130, 145, 18), width=_s(1))
    _text(draw, (x + 14, y + h - 12), "00:00 / 00:45", _font("sans", 7),
          (214, 222, 236, 225), tracking=.8)
    _text(draw, (x + w - 14, y + h - 12),
          f"{section['role_label'].upper()}  ·  {section['energy']*100:.0f}% ENERGY",
          _font("sans", 7), (160, 170, 188, 200), anchor="ra", tracking=.8)


def _jog(canvas, x, y, style, pal, layout):
    draw = ImageDraw.Draw(canvas)
    cx, cy = JOG_CX, JOG_CY
    jr = JOG_R
    shadow = Image.new("RGBA", (_s(jr * 2 + 60), _s(jr * 2 + 60)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.ellipse((_s(30), _s(32), _s(jr * 2 + 30), _s(jr * 2 + 30)), fill=(0, 0, 0, 180))
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(_s(12))),
                           (_s(cx - jr - 30), _s(cy - jr - 28)))
    # outer bezel
    draw.ellipse((_s(cx - jr - 13), _s(cy - jr - 13),
                  _s(cx + jr + 13), _s(cy + jr + 13)),
                 fill=(10, 11, 15, 255), outline=style["edge"] + (180,), width=_s(1))
    for k in range(jr + 9, jr - 4, -2):
        f = .16 + .24 * (1 - (jr + 9 - k) / 13)
        draw.ellipse((_s(cx - k), _s(cy - k), _s(cx + k), _s(cy + k)),
                     fill=(int(38 * f + 8), int(40 * f + 9), int(46 * f + 11), 255))
    # outer tick ring
    for deg in range(0, 360, 6):
        a = math.radians(deg)
        r0 = jr + 3
        r1 = r0 + (8 if deg % 30 == 0 else 4)
        scene.line(draw, (cx + math.cos(a) * r0, cy + math.sin(a) * r0,
                          cx + math.cos(a) * r1, cy + math.sin(a) * r1),
                   pal["accent"] + ((225 if deg % 30 == 0 else 95),),
                   1.6 if deg % 30 == 0 else 1)
    # brushed platter
    draw.ellipse((_s(cx - jr + 10), _s(cy - jr + 10),
                  _s(cx + jr - 10), _s(cy + jr - 10)),
                 fill=(20, 21, 26, 255), outline=(64, 68, 80, 175), width=_s(1))
    for k in range(jr - 18, jr - 70, -4):
        draw.ellipse((_s(cx - k), _s(cy - k), _s(cx + k), _s(cy + k)),
                     outline=(46, 49, 58, 85), width=_s(1))
    # centre label
    cr = 92
    draw.ellipse((_s(cx - cr), _s(cy - cr), _s(cx + cr), _s(cy + cr)),
                 fill=(8, 10, 15, 255), outline=pal["accent"] + (150,), width=_s(1))
    for k in range(cr - 3, 0, -3):
        f = .18 + .32 * (1 - k / cr)
        draw.ellipse((_s(cx - k), _s(cy - k), _s(cx + k), _s(cy + k)),
                     fill=(int(21 * f + 7), int(23 * f + 8), int(29 * f + 10), 255))
    _logo_circle(canvas, cx, cy - 22, 54)
    _text(draw, (cx, cy + 30), "CUEGROVE", _font("sans", 9),
          pal["accent"] + (225,), anchor="ma", tracking=1.5)
    _text(draw, (cx, cy + 46), f"{layout.upper()}  ·  45 SEC", _font("sans", 6),
          style["sublabel"] + (180,), anchor="ma", tracking=1.1)


def _tonearm(canvas, style, pal):
    """S-shaped arm over the platter for the vinyl-booth variant."""
    draw = ImageDraw.Draw(canvas)
    px, py = 596, 742
    draw.ellipse((_s(px - 15), _s(py - 15), _s(px + 15), _s(py + 15)),
                 fill=style["knob_bottom"] + (255,), outline=style["edge"] + (190,),
                 width=_s(1))
    draw.ellipse((_s(px - 7), _s(py - 7), _s(px + 7), _s(py + 7)),
                 fill=style["knob_top"] + (255,))
    draw.ellipse((_s(px + 6), _s(py - 10), _s(px + 21), _s(py + 5)),
                 fill=scene.shade(style["edge"], .62) + (255,))
    arm = [(px, py), (566, 792), (530, 838), (486, 892)]
    for a, b in zip(arm, arm[1:]):
        scene.line(draw, (a[0], a[1], b[0], b[1]), (172, 180, 194, 245), 3)
        scene.line(draw, (a[0], a[1] - 1, b[0], b[1] - 1),
                   (238, 242, 249, 120), 1)
    hx, hy = arm[-1]
    draw.polygon([(_s(hx - 5), _s(hy - 4)), (_s(hx + 10), _s(hy)),
                  (_s(hx + 4), _s(hy + 11))], fill=pal["accent"] + (215,))
    draw.line((_s(hx + 7), _s(hy + 10), _s(hx + 14), _s(hy + 15)),
              fill=(230, 234, 242, 200), width=_s(1))
    _text(draw, (px + 12, py - 31), "VINYL", _font("sans", 5),
          style["sublabel"] + (190,), anchor="ra", tracking=1.2)


def _deck(canvas, meta, section, active_deck, style, pal):
    x, y, w, h = DECK
    layout = meta.get("console_layout", "club")
    draw = ImageDraw.Draw(canvas)
    scene.paste_panel(canvas, DECK, 24, style["body_top"], style["body_bottom"],
                      seed=1001, noise=.5, streak=.3, outline=style["edge"] + (200,),
                      outline_width=1)
    scene.paste_panel(canvas, (x + 7, y + 7, w - 14, h - 14), 19,
                      style["plate_top"], style["plate_bottom"], seed=1002,
                      noise=.4, streak=.2, outline=style["edge"] + (120,),
                      outline_width=1)
    scene._draw_hardware_trim(canvas, DECK, style, pal, 20)
    for sx, sy in ((14, 14), (w - 14, 14), (14, h - 14), (w - 14, h - 14)):
        scene.draw_screw(draw, x + sx, y + sy, 4)
    _screen(draw, meta, section, active_deck, style, pal)

    # transport row
    _rrect(draw, (x + 20, TRANSPORT_Y - 6, w - 40, 56), 10,
           fill=(9, 10, 14, 255), outline=style["edge"] + (150,), width=1)
    for i, (label, bx) in enumerate((("PLAY", 0), ("CUE", 1), ("LOOP", 2), ("BEAT", 3))):
        bx = x + 28 + bx * 166
        active = i == 0
        scene.draw_button(draw, (bx, TRANSPORT_Y, 150, 44), label, pal["accent"],
                          active=active, font_size=8, style=style)
        if i == 0:
            draw.polygon([(_s(bx + 18), _s(TRANSPORT_Y + 14)),
                          (_s(bx + 18), _s(TRANSPORT_Y + 30)),
                          (_s(bx + 33), _s(TRANSPORT_Y + 22))],
                         fill=(225, 245, 232, 235))

    # jog platter
    _jog(canvas, x, y, style, pal, layout)

    # left-side controls
    scene.draw_knot(draw, 112, 700, 28, 24, pal["accent"], "GAIN", style)
    scene.draw_knot(draw, 112, 800, 28, -12, pal["accent"], "FILTER", style)
    scene.draw_button(draw, (62, 872, 100, 36), "KEY LOCK", pal["accent"],
                      font_size=6, style=style)

    # tempo fader on the right
    px, py, pw, ph = 686, 620, 15, 300
    _rrect(draw, (px - 10, py - 6, pw + 20, ph + 12), 8, fill=(8, 9, 13, 255),
           outline=style["edge"] + (160,), width=1)
    _rrect(draw, (px, py, pw, ph), 6, fill=(5, 6, 9, 255),
           outline=style["edge"] + (170,), width=1)
    for k in range(9):
        yy = py + ph * k / 8
        scene.line(draw, (px - 9, yy, px - 2, yy), style["sublabel"] + (130,), 1)
        if k in (0, 4, 8):
            _text(draw, (px - 14, yy - 4), ["+8", "0", "-8"][0 if k == 0 else 1 if k == 4 else 2],
                  _font("sans", 6), style["sublabel"] + (190,), anchor="ra")
    _rrect(draw, (px - 3, py + ph / 2 - 8, pw + 6, 16), 4,
           fill=(62, 66, 76, 255), outline=(130, 136, 150, 190), width=1)
    _text(draw, (px + 7, py + ph + 12), "TEMPO", _font("sans", 6),
          style["sublabel"] + (185,), anchor="ma", tracking=1)

    # performance pads
    for i, pb in enumerate(PADS):
        _rrect(draw, pb, 7, fill=(9, 10, 14, 255),
               outline=style["edge"] + (190,), width=1)
        _rrect(draw, (pb[0] + 3, pb[1] + 3, pb[2] - 6, pb[3] - 6), 5,
               fill=scene.shade(style["plate2_top"], .88) + (255,),
               outline=style["edge"] + (85,), width=1)
        _text(draw, (pb[0] + 12, pb[1] + 13), f"{i+1}", _font("sans", 8),
              style["text_label"] + (215,))
        _text(draw, (pb[0] + pb[2] - 12, pb[1] + 13),
              ("KICK", "CLAP", "HAT", "OPEN", "SHAKE", "RIM", "ARP", "LEAD")[i],
              _font("sans", 7), style["sublabel"] + (195,), anchor="ra", tracking=.8)
    _text(draw, (x + 24, PAD_Y0 + 122), "PERFORMANCE PADS  ·  8 SCENES",
          _font("sans", 6), style["sublabel"] + (185,), tracking=1.4)

    # browser strip
    line_y = 1198
    scene.line(draw, (x + 30, line_y, x + w - 30, line_y),
               style["edge"] + (85,), 1)
    scene.draw_knot(draw, 80, 1240, 18, 15, pal["accent"], None, style)
    _text(draw, (106, 1226), "BROWSE", _font("sans", 7),
          style["text_label"] + (200,), tracking=1.0)
    scene.draw_button(draw, (190, 1218, 96, 38), "BACK", pal["accent"],
                      font_size=7, style=style)
    scene.draw_button(draw, (302, 1218, 96, 38), "LOAD", pal["accent"],
                      active=True, font_size=7, style=style)
    _rrect(draw, (420, 1228, 58, 16), 4, fill=(5, 6, 9, 255),
           outline=style["edge"] + (120,), width=1)
    _text(draw, (449, 1230), "USB", _font("sans", 5.5),
          style["sublabel"] + (190,), anchor="ma")
    _text(draw, (500, 1226), "CUEGROVE  PD-V  ·  45 RPM",
          _font("sans", 6), style["sublabel"] + (180,), tracking=.8)
    _text(draw, (x + 24, y + h - 14), "VERTICAL CONSOLE  ·  SHORT CUT",
          _font("sans", 5.5), style["sublabel"] + (165,), tracking=1.2)


# ---------------------------------------------------------------------------
# Mixer
# ---------------------------------------------------------------------------
def _mixer(canvas, meta, section, active_deck, style, pal):
    x, y, w, h = MIX
    layout = meta.get("console_layout", "club")
    draw = ImageDraw.Draw(canvas)
    scene.paste_panel(canvas, MIX, 24, style["body_top"], style["body_bottom"],
                      seed=2001, noise=.5, streak=.3, outline=style["edge"] + (200,),
                      outline_width=1)
    scene.paste_panel(canvas, (x + 7, y + 7, w - 14, h - 14), 19,
                      style["plate_top"], style["plate_bottom"], seed=2002,
                      noise=.4, streak=.2, outline=style["edge"] + (120,),
                      outline_width=1)
    scene._draw_hardware_trim(canvas, MIX, style, pal, 20)
    for sx, sy in ((14, 14), (w - 14, 14), (14, h - 14), (w - 14, h - 14)):
        scene.draw_screw(draw, x + sx, y + sy, 4)

    mx, my, mw, mh = MSCREEN
    _rrect(draw, (mx - 5, my - 5, mw + 10, mh + 10), 10, fill=(7, 8, 11, 255),
           outline=style["edge"] + (185,), width=1)
    _rrect(draw, (mx, my, mw, mh), 6, fill=(5, 8, 13, 255))
    _text(draw, (mx + 12, my + 8), "CUEGROVE", _font("sans", 7),
          pal["accent"] + (225,), tracking=1.8)
    _text(draw, (mx + mw - 12, my + 8), "PD-V", _font("sans", 6),
          style["sublabel"] + (195,), anchor="ra", tracking=1.2)
    _text(draw, (mx + 12, my + 24), meta.get("title", "CueGrove Live"),
          _font("sans", 13), (242, 246, 255, 255))
    _text(draw, (mx + 12, my + 46),
          f"{meta.get('subgenre_label','Melodic House').upper()}  ·  "
          f"{meta.get('console_style_label','Noir Copper').upper()}",
          _font("sans", 5.6), (162, 172, 190, 205), tracking=.8)
    _text(draw, (mx + 12, my + 60),
          f"{section['key'].upper()}  ·  {section['bpm']} BPM  ·  "
          f"{meta.get('console_layout_label','Club Standard').upper()}",
          _font("sans", 5.3), pal["accent2"] + (210,), tracking=.7)
    _text(draw, (mx + 12, my + 76), "VERTICAL SHORT MIX  ·  45 SEC",
          _font("sans", 5.3), style["sublabel"] + (180,), tracking=.8)
    _rrect(draw, (mx + mw - 20, my + 26, 13, 84), 4, fill=(6, 8, 12, 255),
           outline=style["edge"] + (125,), width=1)

    # two channel strips + VU columns
    for side, ch, vu in (("A", CH_A, VU_A), ("B", CH_B, VU_B)):
        cx, cy, cw, chh = ch
        col = pal["deck_a"] if side == "A" else pal["deck_b"]
        active = side == active_deck
        _rrect(draw, ch, 9, fill=scene.shade(style["plate2_bottom"], .95) + (250,),
               outline=(col + (200,)) if active else style["edge"] + (145,), width=1)
        _text(draw, (cx + 11, cy + 8), side, _font("sans", 13),
              col + (245,), tracking=.5)
        _text(draw, (cx + 11, cy + 27), f"CH {1 if side=='A' else 2}",
              _font("sans", 6), style["sublabel"] + (195,), tracking=1.0)
        _rrect(draw, (cx + cw - 28, cy + 9, 18, 12), 3,
               fill=(9, 10, 14, 255), outline=col + (150,), width=1)
        _text(draw, (cx + cw - 19, cy + 11), "CUE", _font("sans", 4.4),
              col + (210,), anchor="ma")
        scene.draw_knot(draw, cx + cw / 2, cy + 62, 17, 30, col, "TRIM", style)
        for j, lab in enumerate(("HI", "MID", "LOW")):
            scene.draw_knot(draw, cx + cw / 2, cy + 122 + j * 46, 14,
                            -22 + j * 18, col, lab, style)
        scene.draw_knot(draw, cx + cw / 2, cy + 264, 16, 12, col, "FILTER", style)
        # level control
        if layout == "rotary":
            scene.draw_knot(draw, cx + cw / 2, cy + 326, 24, 18, col, "LEVEL", style)
        else:
            fx = cx + cw / 2
            fy = cy + 306
            fh = 92
            _rrect(draw, (fx - 2, fy, 4, fh), 2, fill=(6, 7, 10, 255),
                   outline=style["edge"] + (160,), width=1)
            for k in range(9):
                yy = fy + fh * k / 8
                scene.line(draw, (fx - 10, yy, fx - 4, yy),
                           style["sublabel"] + (115,), 1)
            _text(draw, (fx, cy + 414), "LEVEL", _font("sans", 5.5),
                  style["sublabel"] + (185,), anchor="ma", tracking=.8)
        # VU rails
        vx, vy, vw, vh = vu
        _rrect(draw, (vx - 3, vy - 5, vw + 6, vh + 10), 4,
               fill=(5, 6, 9, 255), outline=style["edge"] + (145,), width=1)
        _text(draw, (vx + vw / 2, vy - 16), side, _font("sans", 5.5),
              col + (195,), anchor="ma")
        for k in range(18):
            yy = vy + vh - k * (vh / 18)
            c = METER_GREEN if k < 11 else METER_AMBER if k < 14 else METER_RED
            draw.rectangle((_s(vx + 1), _s(yy - 7), _s(vx + vw - 1), _s(yy - 3)),
                           fill=c + (22,))

    # beat LEDs
    for k in range(4):
        bx, by = BEAT_X0 + k * 20, BEAT_Y
        draw.ellipse((_s(bx), _s(by), _s(bx + 10), _s(by + 10)),
                     fill=(24, 27, 36, 255), outline=pal["accent"] + (120,), width=_s(1))
    _text(draw, (x + 156, BEAT_Y + 16), "BEAT", _font("sans", 5.5),
          style["sublabel"] + (180,), anchor="ma", tracking=1)

    # crossfader
    cx, cy, cw, chh = CROSS
    _rrect(draw, (cx, cy - 5, cw, chh + 10), 7, fill=(6, 7, 10, 255),
           outline=style["edge"] + (160,), width=1)
    scene.line(draw, (cx + cw / 2, cy - 12, cx + cw / 2, cy + chh + 12),
               pal["accent"] + (95,), 1)
    _text(draw, (cx - 6, cy - 4), "A", _font("sans", 7),
          style["text_label"] + (210,), anchor="ra")
    _text(draw, (cx + cw + 8, cy - 4), "B", _font("sans", 7),
          style["text_label"] + (210,))
    _text(draw, (cx + cw / 2, cy + 25), "CROSSFADER", _font("sans", 5),
          style["sublabel"] + (180,), anchor="ma", tracking=1)

    # master
    mx2, my2, mr = MASTER
    scene.draw_knot(draw, mx2, my2, mr, 35, pal["accent"], None, style)
    _text(draw, (mx2, my2 + mr + 10), "MASTER", _font("sans", 5.5),
          style["text_label"] + (190,), anchor="ma", tracking=1)

    # FX row
    _text(draw, (x + 20, FX_Y - 34), "FX", _font("sans", 6),
          pal["accent"] + (210,), tracking=1.2)
    for j, lab in enumerate(("ECHO", "SPACE", "CRUSH")):
        scene.draw_knot(draw, x + 68 + j * 84, FX_Y, 13, -16 + j * 14,
                        pal["accent2"] if j == 1 else pal["accent"], lab, style)
    _text(draw, (x + w - 18, y + h - 16), "CUEGROVE AUDIO",
          _font("sans", 5.2), pal["accent"] + (170,), anchor="ra", tracking=1)


# ---------------------------------------------------------------------------
# Vertical chrome
# ---------------------------------------------------------------------------
def _chrome(canvas, meta, section, style, pal):
    draw = ImageDraw.Draw(canvas)
    for x0, col in ((12, pal["accent"]), (SW - 12, pal["accent2"])):
        _rrect(draw, (x0 - 2, 120, 4, 1580), 2, fill=col + (75,))

    lx, ly, ls = 48, 38, 58
    _logo_circle(canvas, lx + ls / 2, ly + ls / 2, ls)
    draw.ellipse((_s(lx - 2), _s(ly - 2), _s(lx + ls + 2), _s(ly + ls + 2)),
                 outline=pal["accent"] + (110,), width=_s(1))
    _text(draw, (lx + ls + 14, ly + 2), "CUEGROVE", _font("sans", 28),
          (248, 249, 252, 255), tracking=2.4)
    _text(draw, (lx + ls + 15, ly + 37),
          f"{meta.get('subgenre_label','Melodic House').upper()}  ·  "
          f"{meta.get('console_style_label','Noir Copper').upper()}",
          _font("sans", 7), pal["accent"] + (220,), tracking=1.4)

    bx = SW - 48
    _rrect(draw, (bx - 96, 42, 96, 24), 5, fill=(8, 10, 15, 220),
           outline=pal["accent"] + (150,), width=1)
    draw.ellipse((_s(bx - 86), _s(50), _s(bx - 78), _s(58)), fill=(255, 70, 74, 255))
    _text(draw, (bx - 70, 49), "LIVE CUT", _font("sans", 7),
          (240, 243, 248, 235), tracking=1)
    _text(draw, (bx, 74), "45 SECONDS  ·  1080 x 1920",
          _font("sans", 6), style["sublabel"] + (185,), anchor="ra", tracking=1)

    # central titles
    _text(draw, (SW / 2, 132), "NOW PLAYING  ·  VERTICAL CUT",
          _font("sans", 8), pal["accent"] + (215,), anchor="ma", tracking=2.2)
    _text(draw, (SW / 2, 152), section["title"], _font("sans", 38),
          (250, 247, 240, 255), anchor="ma", tracking=.4)
    _text(draw, (SW / 2, 200), meta.get("title", "CueGrove Live"),
          _font("serif", 25), (222, 198, 170, 255), anchor="ma")
    _text(draw, (SW / 2, 236),
          f"{section['key'].upper()}  ·  {section['bpm']} BPM  ·  "
          f"{section['role_label'].upper()}",
          _font("sans", 7), (188, 198, 214, 205), anchor="ma", tracking=1.5)
    draw.line((_s(50), _s(282), _s(SW - 50), _s(282)), fill=(255, 255, 255, 30),
              width=_s(1))
    _text(draw, (SW / 2, 292),
          f"{meta.get('console_layout_label','Club Standard').upper()}  ·  "
          f"CUEGROVE LIVE CONSOLE",
          _font("sans", 6), pal["accent"] + (165,), anchor="ma", tracking=1.2)

    # master spectrum frame
    sx, sy, sw, sh = SPECTRUM
    _rrect(draw, (sx, sy, sw, sh), 8, fill=(4, 6, 10, 235),
           outline=style["edge"] + (140,), width=1)
    _text(draw, (sx + 14, sy + 9), "MASTER SPECTRUM",
          _font("sans", 6), pal["accent"] + (195,), tracking=1.4)
    _text(draw, (sx + sw - 14, sy + 9), "LIVE  ·  45 SEC",
          _font("sans", 5.5), style["sublabel"] + (175,), anchor="ra", tracking=1)
    draw.line((_s(sx + 12), _s(sy + sh - 18), _s(sx + sw - 12), _s(sy + sh - 18)),
              fill=(120, 128, 144, 35), width=_s(1))

    # bottom CTA
    cta = meta.get("short_cta") or "FULL 15-MINUTE SET"
    cta_size = 26 if len(cta) > 20 else 30
    _text(draw, (SW / 2, 1668), cta,
          _font("sans", cta_size), (250, 247, 240, 255), anchor="ma", tracking=1.4)
    _text(draw, (SW / 2, 1714), "LINK IN DESCRIPTION",
          _font("sans", 16), pal["accent"] + (235,), anchor="ma", tracking=2.0)
    draw.line((_s(330), _s(1760), _s(SW - 330), _s(1760)),
              fill=pal["accent"] + (90,), width=_s(1))
    _text(draw, (SW / 2, 1788), "NEW ORIGINAL SET EVERY DAY",
          _font("sans", 12), (176, 184, 198, 205), anchor="ma", tracking=2)
    _text(draw, (SW / 2, 1850), f"@{meta.get('channel','CueGrove').lower()}",
          _font("sans", 15), pal["accent"] + (180,), anchor="ma", tracking=1.4)


def _build_wave(analysis, section, pal, width, height):
    """High-contrast DJ waveform: spiky peak silhouette, not a solid block."""
    hz = int(analysis.get("wave_hz", 100))
    dur = max(0.1, section["end"] - section["start"])
    n = int(dur * SCROLL_PX_PER_SEC) + width + 8
    x = np.arange(n, dtype=np.float32)
    t0 = section["start"] - WAVE_PLAYHEAD / SCROLL_PX_PER_SEC
    t = t0 + x / SCROLL_PX_PER_SEC
    idx = np.clip((t * hz).astype(np.int32), 0, len(analysis["wave_mid"]) - 1)
    valid = (t >= 0) & (t < dur)
    low = analysis["wave_low"][idx].astype(np.float32) * valid
    mid = analysis["wave_mid"][idx].astype(np.float32) * valid
    high = analysis["wave_high"][idx].astype(np.float32) * valid
    peak = analysis["wave_peak"][idx].astype(np.float32) * valid

    yy = np.arange(height, dtype=np.float32)[:, None]
    cy = (height - 1) / 2.0
    arr = np.zeros((height, n, 3), dtype=np.float32)
    arr += np.array((4, 6, 11), dtype=np.float32)
    arr += (1.0 - np.abs(yy - cy) / max(1.0, cy))[:, :, None] * 4.0

    outer = np.clip(peak * .60 + mid * .32 + low * .26, 0, 1) ** 1.45
    core = np.clip(mid * .82 + high * .22, 0, 1) ** 1.90
    hot = np.clip(peak * .72 + high * .40, 0, 1) ** 2.35
    ho = outer * (height * .47)
    hc = core * (height * .32)
    hh = hot * (height * .20)
    dist = np.abs(yy - cy)
    # soft outer glow
    glow = np.clip(1 - dist / np.maximum(ho * 1.25, 1.0), 0, 1) ** 2.2
    arr += (np.array(pal["accent"], dtype=np.float32) * .16)[None, None, :] * glow[:, :, None]
    # layered silhouette: outer body, bright core, white-hot crest
    for hgt, color, strength in ((ho, pal["accent"], .82),
                                 (hc, pal["accent2"], .97),
                                 (hh, pal["title"], .98)):
        mask = dist < hgt[None, :]
        depth = np.clip(1.0 - dist / np.maximum(hgt[None, :], 1.0), 0, 1)
        tint = (np.array(color, dtype=np.float32) * strength)[None, None, :]
        arr = np.where(mask[:, :, None], tint * (.66 + .34 * depth[:, :, None]), arr)

    # bright centre line
    arr[int(cy), :, :] = np.array(pal["title"], dtype=np.float32) * 0.92

    # beat grid
    spb = 60.0 / section["bpm"]
    first = math.ceil(t0 / spb) * spb
    beat_t = first
    while beat_t < section["end"] + 0.2:
        xx = int((beat_t - t0) * SCROLL_PX_PER_SEC)
        if 0 <= xx < n:
            bar = round((beat_t - section["start"]) / (spb * 4))
            strength = 30 if bar % 4 == 0 else 13
            arr[:, max(0, xx - 1):xx + 1, :] += strength
        beat_t += spb

    return np.clip(arr, 0, 255).astype(np.uint8)


def build_base(meta, section, out_path):
    style = _style(meta)
    pal = _pal(meta, section)
    canvas = _background(pal, style)
    _deck(canvas, meta, section, section.get("deck", "A"), style, pal)
    _mixer(canvas, meta, section, section.get("deck", "A"), style, pal)
    _chrome(canvas, meta, section, style, pal)
    out = canvas.convert("RGB").resize((SW, SH), Image.Resampling.LANCZOS)
    arr = np.array(out, dtype=np.float32)
    rng = np.random.default_rng(int(meta.get("seed", 1)) & 0x7FFFFFFF)
    arr += rng.normal(0, 1.1, arr.shape[:2])[:, :, None]
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    out.save(out_path, "PNG", compress_level=2)
    return out_path


# ---------------------------------------------------------------------------
# Audio analysis for exactly the 45-second clip
# ---------------------------------------------------------------------------
def analyze_clip(video_path, start, seconds=45, fps=FPS):
    res = subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", str(seconds),
         "-i", video_path, "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"],
        capture_output=True)
    if res.returncode != 0 or not res.stdout:
        raise RuntimeError("Could not extract Short audio")
    mono = np.frombuffer(res.stdout, dtype="<i2").astype(np.float32) / 32768.0
    sr = 48000
    n_frames = int(seconds * fps)
    win = 2048
    hop = int(sr / fps)
    window = np.hanning(win).astype(np.float32)
    freqs = np.fft.rfftfreq(win, 1 / sr)
    edges = np.geomspace(38, 16000, 57)
    band_idx = []
    for k in range(56):
        idx = np.where((freqs >= edges[k]) & (freqs < edges[k + 1]))[0]
        if len(idx) == 0:
            idx = np.array([int(np.argmin(np.abs(freqs - (edges[k] + edges[k + 1]) / 2)))])
        band_idx.append(idx)
    bands = np.zeros((n_frames, 56), dtype=np.float32)
    rms = np.zeros(n_frames, dtype=np.float32)
    for i in range(n_frames):
        i0 = i * hop
        block = np.zeros(win, dtype=np.float32)
        chunk = mono[i0:i0 + win]
        block[:len(chunk)] = chunk
        rms[i] = np.sqrt(np.mean(block ** 2))
        spec = np.abs(np.fft.rfft(block * window))
        for k, idx in enumerate(band_idx):
            bands[i, k] = spec[idx].mean()
    ref = np.percentile(bands, 99.2) or 1
    bands = np.clip(np.log1p(bands * 28 / ref) / 1.9, 0, 1)
    bands = (bands * 255).astype(np.uint8)
    rref = np.percentile(rms, 99.5) or 1
    rms = np.clip(rms / rref, 0, 1.2).astype(np.float16)
    # waveform at 100 Hz
    step = sr // 100
    nw = int(np.ceil(len(mono) / step))
    pad = nw * step - len(mono)
    padded = np.pad(mono, (0, pad))
    blocks = padded[:nw * step].reshape(nw, step)
    peak = np.max(np.abs(blocks), axis=1)
    from scipy import signal
    nyq = sr / 2
    low = signal.sosfilt(signal.butter(2, 200 / nyq, "lowpass", output="sos"), mono)
    mid = signal.sosfilt(signal.butter(2, [200 / nyq, 2400 / nyq], "bandpass",
                                      output="sos"), mono)
    high = signal.sosfilt(signal.butter(2, 2400 / nyq, "highpass", output="sos"), mono)

    def blocks_rms(a):
        return np.sqrt(np.mean(np.pad(a, (0, pad))[:nw * step].reshape(nw, step) ** 2,
                               axis=1))

    def norm(a):
        return np.clip(a / (np.percentile(a, 99) or 1), 0, 1).astype(np.float16)

    return {
        "bands": bands, "rms": rms,
        "wave_peak": norm(peak), "wave_low": norm(blocks_rms(low)),
        "wave_mid": norm(blocks_rms(mid)), "wave_high": norm(blocks_rms(high)),
        "wave_hz": 100, "fps": fps,
    }


# ---------------------------------------------------------------------------
# Per-frame animation
# ---------------------------------------------------------------------------
class ShortFrames:
    def __init__(self, meta, section, analysis, base_path, start=0.0, seconds=45):
        self.meta = meta
        self.section = section
        self.analysis = analysis
        self.start = start
        self.seconds = seconds
        self.frames_n = int(seconds * FPS)
        self.pal = _pal(meta, section)
        self.style = _style(meta)
        self.base = np.array(Image.open(base_path).convert("RGB"))
        self.active = section.get("deck", "A")
        ring = make_ring_sprite(self.pal["accent"])
        self.ring = np.array(Image.fromarray(ring, "RGBA").resize(
            (JOG_R * 2 + 8, JOG_R * 2 + 8), Image.Resampling.LANCZOS), dtype=np.uint8)
        self.ring_cache = {}
        self.ring_glow = make_ring_glow(self.pal["accent"])
        self.tonearm = None
        self.tonearm_xy = (0, 0)
        if self.meta.get("console_layout") == "vinyl":
            arm = Image.new("RGBA", (SW * S, SH * S), (0, 0, 0, 0))
            _tonearm(arm, self.style, self.pal)
            arm = arm.resize((SW, SH), Image.Resampling.LANCZOS)
            box = arm.getbbox()
            if box:
                self.tonearm = np.array(arm.crop(box), dtype=np.uint8)
                self.tonearm_xy = (box[0], box[1])
        self.pad_sprite = make_pad_sprite(self.pal["accent"], PAD_W, PAD_H)
        self.fader_cap = make_fader_cap(28, 16, self.pal["accent"])
        self.cross_cap = make_fader_cap(22, 18, self.pal["accent2"])
        self.bands = analysis["bands"]
        self.rms = analysis["rms"]
        self.wave = {
            "wave_low": analysis["wave_low"], "wave_mid": analysis["wave_mid"],
            "wave_high": analysis["wave_high"], "wave_peak": analysis["wave_peak"],
            "wave_hz": 100,
        }
        clip_sec = dict(section)
        clip_sec["start"] = 0.0
        clip_sec["end"] = seconds
        self.strip = _build_wave(self.wave, clip_sec, self.pal,
                                 WAVE[2] - 8, WAVE[3] - 8)
        self.time_sprites = {
            s: make_text_sprite(f"00:{s:02d} / 00:45", 8,
                                (216, 224, 238, 235), tracking=.6)
            for s in range(int(seconds) + 1)
        }
        self.peaks = np.zeros(56, dtype=np.float32)
        self.pad_env = np.zeros((8, self.frames_n), dtype=np.float32)
        for i in range(self.frames_n):
            b = self.bands[min(i, len(self.bands) - 1)].astype(np.float32) / 255
            low = b[:8].mean()
            mid = b[18:36].mean()
            high = b[42:56].mean()
            vals = [low, low * mid, high, high * mid, mid, low * .8,
                    (mid + high) / 2, max(mid, high)]
            for k, v in enumerate(vals):
                self.pad_env[k, i] = float(np.clip(v, 0, 1))
        self.beat_xy = [(BEAT_X0 + k * 20, BEAT_Y) for k in range(4)]

    def _t(self, i):
        return self.start + i / FPS

    def _wave(self, frame, i):
        wx, wy, ww, wh = WAVE
        x0 = int((self._t(i) - self.start) * SCROLL_PX_PER_SEC)
        crop = self.strip[:, x0:x0 + ww - 8]
        if crop.shape[1] < ww - 8:
            crop = np.pad(crop, ((0, 0), (0, ww - 8 - crop.shape[1]), (0, 0)))
        frame[wy:wy + wh - 8, wx:wx + ww - 8] = crop
        px = wx + WAVE_PLAYHEAD
        frame[wy:wy + wh - 8, px] = (250, 248, 240)
        frame[wy:wy + wh - 8, px + 1] = (180, 190, 205)

    def _ring(self, frame, i):
        ang = (self._t(i) / 1.8 * 360) % 360
        q = int(round(ang / 4)) * 4 % 360
        spr = self.ring_cache.get(q)
        if spr is None:
            spr = np.array(Image.fromarray(self.ring, "RGBA").rotate(
                -q, resample=Image.Resampling.BICUBIC), dtype=np.uint8)
            self.ring_cache[q] = spr
        cx, cy = JOG_CX, JOG_CY
        _paste(frame, spr, cx - spr.shape[1] // 2, cy - spr.shape[0] // 2, .97)
        beat = ((self._t(i) - self.section["start"]) / (60 / self.section["bpm"])) % 1
        pulse = math.exp(-beat / .14)
        if pulse > .03:
            from render.console import _add_rgba
            _add_rgba(frame, self.ring_glow, cx - self.ring_glow.shape[1] // 2,
                      cy - self.ring_glow.shape[0] // 2, .32 * pulse)

    def _pads(self, frame, i):
        from render.console import _paste_rgba
        for k, box in enumerate(PADS):
            v = float(self.pad_env[k, min(i, self.frames_n - 1)])
            if v > .05:
                _paste_rgba(frame, self.pad_sprite, box[0], box[1],
                            min(.85, .16 + v * .76))

    def _vu(self, frame, i):
        level = float(self.rms[min(i, len(self.rms) - 1)])
        for side, geo in (("A", VU_A), ("B", VU_B)):
            lv = level if side == self.active else max(.04, level * .30)
            x, y, w, h = geo
            lit = int(round(min(1.0, lv) * 18))
            seg = h / 18
            for k in range(lit):
                yy = y + h - (k + 1) * seg
                col = METER_GREEN if k < 11 else METER_AMBER if k < 14 else METER_RED
                frame[int(yy + 1):int(yy + seg - 1), x + 1:x + w - 1] = col
            pk = max(0, lit - 1)
            yy = y + h - (pk + 1) * seg
            frame[int(yy):int(yy + 1.5), x + 1:x + w - 1] = (245, 244, 230)
        # animated mini meter inside the mixer screen
        mx, my, mw, mh = MSCREEN
        lit = int(round(min(1.0, level) * 16))
        for k in range(16):
            xx, yy = mx + mw - 18, my + 106 - k * 4
            frame[yy - 2:yy, xx:xx + 8] = (9, 11, 15)
            if k < lit:
                col = METER_GREEN if k < 9 else METER_AMBER if k < 13 else METER_RED
                frame[yy - 3:yy - 1, xx + 1:xx + 7] = col
        if lit:
            yy = my + 106 - lit * 4
            frame[yy - 1:yy, mx + mw - 18:mx + mw - 10] = (245, 244, 230)

    def _faders(self, frame, i):
        from render.console import _paste_rgba
        level = float(self.rms[min(i, len(self.rms) - 1)])
        pos_a = (.80 if self.active == "A" else .24) + level * .03
        pos_b = (.80 if self.active == "B" else .24) + level * .03
        if self.meta.get("console_layout") != "rotary":
            for pos, geo in ((pos_a, (827, 776, 92)), (pos_b, (981, 776, 92))):
                x, top, h = geo
                cy = top + (1 - min(1, pos)) * (h - 16) + 8
                _paste_rgba(frame, self.fader_cap, x - 14, cy - 8, 1.0)
        cpos = -1 if self.active == "A" else 1
        x, top, w, h = CROSS
        kx = x + 11 + (cpos + 1) / 2 * (w - 22)
        _paste_rgba(frame, self.cross_cap, kx - 11, top - 6, 1.0)

    def _beat(self, frame, i):
        spb = 60 / self.section["bpm"]
        beat = int((self._t(i) - self.section["start"]) / spb) % 4
        for k, (x, y) in enumerate(self.beat_xy):
            if k == beat:
                for dy in range(3):
                    for dx in range(3):
                        _point(frame, x + 3 + dx, y + 3 + dy, self.pal["accent"], .9)
            else:
                frame[y + 3:y + 6, x + 3:x + 9] = np.minimum(
                    frame[y + 3:y + 6, x + 3:x + 9].astype(np.uint16) + 7, 255).astype(np.uint8)

    def _spectrum(self, frame, i):
        bands = self.bands[min(i, len(self.bands) - 1)]
        sx, sy, sw, sh = SPECTRUM
        x0, x1, yb, yt = sx + 16, sx + sw - 16, sy + sh - 18, sy + 24
        maxh = yb - yt
        n = len(bands)
        bw = (x1 - x0) / n
        a1 = np.array(self.pal["accent"], dtype=np.float32)
        a2 = np.array(self.pal["accent2"], dtype=np.float32)
        for k in range(n):
            h = int(round((bands[k] / 255) ** 1.35 * maxh))
            self.peaks[k] = max(self.peaks[k] * .985, h)
            if h < 1:
                continue
            bx0 = int(x0 + k * bw) + 1
            bx1 = int(x0 + (k + 1) * bw) - 1
            grad = (a1 * (1 - k / n) + a2 * (k / n)).astype(np.uint8)
            frame[yb - h:yb, bx0:bx1] = grad
            frame[yb - h:yb - h + 2, bx0:bx1] = np.minimum(
                grad.astype(np.uint16) + 50, 255).astype(np.uint8)
            pk = int(self.peaks[k])
            if pk > h + 1 and pk < maxh:
                frame[yb - pk:yb - pk + 1, bx0:bx1] = (255, 244, 222)

    def _time(self, frame, i):
        sec = min(int(self.seconds), i // FPS)
        spr = self.time_sprites[sec]
        x, y = SCREEN[0] + 14, SCREEN[1] + SCREEN[3] - 17
        frame[y - 1:y + spr.shape[0] + 1, x - 2:x + spr.shape[1] + 3] = (4, 7, 12)
        from render.console import _paste_rgba
        _paste_rgba(frame, spr, x, y, 1.0)
        wx, wy, ww, wh = WAVE
        prog = i / max(1, self.frames_n - 1)
        frame[wy + wh - 3, wx + 2:wx + 2 + int((ww - 4) * prog)] = self.pal["accent"]
        frame[280:282, 50:50 + int((SW - 100) * prog)] = self.pal["accent"]

    def frames(self):
        for i in range(self.frames_n):
            frame = self.base.copy()
            self._wave(frame, i)
            self._ring(frame, i)
            if self.tonearm is not None:
                _paste(frame, self.tonearm, self.tonearm_xy[0],
                       self.tonearm_xy[1], 1.0)
            self._pads(frame, i)
            self._vu(frame, i)
            self._faders(frame, i)
            self._beat(frame, i)
            self._spectrum(frame, i)
            self._time(frame, i)
            yield frame.tobytes()


def _paste(frame, sprite, x, y, opacity=1.0):
    from render.console import _paste_rgba
    _paste_rgba(frame, sprite, x, y, opacity)


def _point(frame, x, y, color, s=1.0):
    if 0 <= y < frame.shape[0] and 0 <= x < frame.shape[1]:
        frame[y, x] = np.minimum(frame[y, x].astype(np.uint16) + np.array(color) * s,
                                 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------
def render(video_path, meta, out_path, start, section, seconds=45):
    base = out_path.rsplit(".", 1)[0] + "_base.png"
    build_base(meta, section, base)
    analysis = analyze_clip(video_path, start, seconds)
    frames_n = int(seconds * FPS)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "warning", "-nostats",
        "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{SW}x{SH}",
        "-framerate", str(FPS), "-i", "pipe:0",
        "-ss", f"{start:.3f}", "-t", str(seconds), "-i", video_path,
        "-map", "0:v:0", "-map", "1:a:0", "-frames:v", str(frames_n),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
        "-x264-params", "keyint=60:min-keyint=60:scenecut=0",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    tail = collections.deque(maxlen=50)

    def drain():
        for line in proc.stderr:
            tail.append(line.decode("utf-8", "replace"))

    th = threading.Thread(target=drain, daemon=True)
    th.start()
    writer = PipeWriter(proc.stdin)
    try:
        for raw in ShortFrames(meta, section, analysis, base, start, seconds).frames():
            writer.write(raw)
    finally:
        writer.close()
        try:
            proc.stdin.close()
        except Exception:
            pass
    proc.wait()
    th.join(timeout=5)
    if proc.returncode != 0:
        raise RuntimeError("Short console render failed:\n" + "".join(tail)[-3000:])
    try:
        os.remove(base)
    except Exception:
        pass
    return out_path
