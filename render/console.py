"""Per-frame console animation, streamed as raw RGB into ffmpeg."""
import collections
import json
import math
import os
import queue
import subprocess
import threading

import numpy as np
from PIL import Image, ImageDraw

from config import (
    FFMPEG, FFPROBE, FPS, H, METER_AMBER, METER_GREEN, METER_RED, PAD_H, PAD_W,
    SPECTRUM_H, SPECTRUM_Y, W,
)
from render.scene import (
    C, JOG_R, WALL_BARS, build_static, deck_parts, load_font, mixer_beat_geo,
    mixer_cross_geo, mixer_fader_geo, mixer_vu_geo, shade,
)

SCROLL_PX_PER_SEC = 66.0
WAVE_PLAYHEAD = 176
VU_SEGMENTS = 18


# ---------------------------------------------------------------------------
# small numeric helpers
# ---------------------------------------------------------------------------
def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _paste_rgba(frame, sprite, x, y, opacity=1.0):
    if opacity <= 0.001:
        return
    h, w = sprite.shape[:2]
    x0, y0 = int(x), int(y)
    x1, y1 = x0 + w, y0 + h
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(frame.shape[1], x1), min(frame.shape[0], y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    s = sprite[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0]
    alpha = (s[:, :, 3:4].astype(np.float32) / 255.0) * opacity
    roi = frame[cy0:cy1, cx0:cx1]
    out = s[:, :, :3].astype(np.float32) * alpha + roi.astype(np.float32) * (1 - alpha)
    frame[cy0:cy1, cx0:cx1] = np.clip(out, 0, 255).astype(np.uint8)


def _add_rgba(frame, sprite, x, y, opacity=1.0):
    if opacity <= 0.001:
        return
    h, w = sprite.shape[:2]
    x0, y0 = int(x), int(y)
    x1, y1 = x0 + w, y0 + h
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(frame.shape[1], x1), min(frame.shape[0], y1)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    s = sprite[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0]
    alpha = (s[:, :, 3:4].astype(np.float32) / 255.0) * opacity
    add = s[:, :, :3].astype(np.float32) * alpha
    roi = frame[cy0:cy1, cx0:cx1].astype(np.float32) + add
    frame[cy0:cy1, cx0:cx1] = np.clip(roi, 0, 255).astype(np.uint8)


def _add_point(frame, x, y, color, strength=1.0):
    x = int(x) % W
    y = int(y)
    if y < 0 or y >= frame.shape[0]:
        return
    frame[y, x] = np.clip(frame[y, x].astype(np.float32) + np.array(color) * strength,
                          0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Sprites
# ---------------------------------------------------------------------------
def _upsample_sprite(size, draw_fn, factor=2):
    w, h = size
    img = Image.new("RGBA", (w * factor, h * factor), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(img), factor)
    img = img.resize((w, h), Image.Resampling.LANCZOS)
    return np.array(img)


def make_text_sprite(text, size, color, tracking=0.0):
    probe = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    pd = ImageDraw.Draw(probe)
    font = load_font("sans", size)
    tw = int(pd.textlength(text, font=font) + tracking * 2 * max(0, len(text) - 1))
    img = Image.new("RGBA", (max(2, tw + 8), int(size * 1.7 * 2)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cursor = 4
    for ch in text:
        d.text((cursor, 2), ch, font=font, fill=color)
        cursor += pd.textlength(ch, font=font) + tracking * 2
    return np.array(img.resize((max(1, img.width // 2), max(1, img.height // 2)),
                               Image.Resampling.LANCZOS))


def make_ring_sprite(color):
    size = JOG_R * 2 + 8
    factor = 3

    def draw(d, f):
        cx = cy = size * f / 2
        r0, r1 = (JOG_R - 52) * f, (JOG_R - 4) * f
        # dark annulus base
        d.ellipse((cx - r1, cy - r1, cx + r1, cy + r1), fill=(17, 18, 23, 255))
        d.ellipse((cx - r0, cy - r0, cx + r0, cy + r0), fill=(0, 0, 0, 0))
        # brushed radial texture
        for k in range(180):
            a = math.radians(k * 2)
            rr0 = r0 + (2 if k % 2 else 5) * f
            rr1 = r1 - (2 if k % 3 else 7) * f
            g = 44 + (k % 5) * 7
            d.line((cx + math.cos(a) * rr0, cy + math.sin(a) * rr0,
                    cx + math.cos(a) * rr1, cy + math.sin(a) * rr1),
                   fill=(g, g + 3, g + 7, 72), width=f)
        # tick ring
        for k in range(48):
            a = math.radians(k * 7.5)
            rr0 = r1 - 16 * f
            rr1 = r1 - 4 * f
            fill = color + (210,) if k % 6 == 0 else (150, 158, 172, 90)
            d.line((cx + math.cos(a) * rr0, cy + math.sin(a) * rr0,
                    cx + math.cos(a) * rr1, cy + math.sin(a) * rr1),
                   fill=fill,
                   width=(2 if k % 6 == 0 else 1) * f)
        # asymmetric specular arcs (rotation becomes visible)
        d.arc((cx - r1 + 8 * f, cy - r1 + 8 * f, cx + r1 - 8 * f, cy + r1 - 8 * f),
              start=205, end=272, fill=(205, 218, 238, 30), width=4 * f)
        d.arc((cx - r1 + 20 * f, cy - r1 + 20 * f, cx + r1 - 20 * f, cy + r1 - 20 * f),
              start=25, end=72, fill=color + (36,), width=3 * f)
        # subtle index mark
        a = math.radians(-90)
        d.line((cx + math.cos(a) * (r0 + 7 * f), cy + math.sin(a) * (r0 + 7 * f),
                cx + math.cos(a) * (r1 - 16 * f), cy + math.sin(a) * (r1 - 16 * f)),
               fill=color + (115,), width=2 * f)

    return _upsample_sprite((size, size), draw, factor)


def make_ring_glow(color):
    size = JOG_R * 2 + 56

    def draw(d, f):
        cx = cy = size * f / 2
        for k in range(16):
            rr = (JOG_R - 2 + k * 1.8) * f
            alpha = int(30 * (1 - k / 16) ** 1.7)
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr),
                      outline=color + (alpha,), width=int(2 * f))
    return _upsample_sprite((size, size), draw, 2)


def make_pad_sprite(color, w, h):
    def draw(d, f):
        ww, hh = w * f, h * f
        d.rounded_rectangle((0, 0, ww - 1, hh - 1), radius=4 * f, fill=color + (238,))
        d.rounded_rectangle((2 * f, 2 * f, ww - 2 * f, hh - 2 * f), radius=3 * f,
                            fill=tuple(min(255, int(c * 1.18) + 18) for c in color) + (235,))
        d.line((4 * f, 4 * f, ww - 4 * f, 4 * f), fill=(255, 255, 255, 90), width=f)
        d.rounded_rectangle((0, 0, ww - 1, hh - 1), radius=4 * f,
                            outline=(255, 255, 255, 110), width=f)
    return _upsample_sprite((w, h), draw, 2)


def make_fader_cap(w=28, h=16, color=(190, 196, 210)):
    def draw(d, f):
        ww, hh = w * f, h * f
        d.rounded_rectangle((0, 0, ww - 1, hh - 1), radius=3 * f,
                            fill=(54, 58, 68, 255))
        d.rounded_rectangle((1 * f, 1 * f, ww - 1 * f, hh - 1 * f), radius=2 * f,
                            fill=(76, 81, 94, 255))
        d.line((3 * f, hh // 2, ww - 3 * f, hh // 2), fill=color + (210,), width=f)
        d.line((3 * f, hh // 2 + f, ww - 3 * f, hh // 2 + f),
               fill=(22, 24, 30, 180), width=f)
    return _upsample_sprite((w, h), draw, 3)


# ---------------------------------------------------------------------------
# Waveform strip
# ---------------------------------------------------------------------------
def build_wave_strip(analysis, section, pal, width, height):
    hz = int(analysis.get("wave_hz", 100))
    dur = max(0.1, section["end"] - section["start"])
    n = int(dur * SCROLL_PX_PER_SEC) + width + 8
    x = np.arange(n, dtype=np.float32)
    t0 = section["start"] - WAVE_PLAYHEAD / SCROLL_PX_PER_SEC
    t = t0 + x / SCROLL_PX_PER_SEC
    idx = np.clip((t * hz).astype(np.int32), 0, len(analysis["wave_mid"]) - 1)
    low = analysis["wave_low"][idx].astype(np.float32)
    mid = analysis["wave_mid"][idx].astype(np.float32)
    high = analysis["wave_high"][idx].astype(np.float32)

    yy = np.arange(height, dtype=np.float32)[:, None]
    cy = (height - 1) / 2.0
    arr = np.zeros((height, n, 3), dtype=np.float32)
    arr += np.array((4, 6, 11), dtype=np.float32)
    # subtle vertical gradient
    arr += (1.0 - np.abs(yy - cy) / max(1.0, cy))[:, :, None] * 4.0

    amp = np.maximum(np.maximum(mid, low * 0.82), high * 0.72)
    spec = [(amp * height * 0.47, pal["accent"], 0.50),
            (amp * height * 0.34, pal["accent2"], 0.46),
            (low * height * 0.21, pal["warm"], 0.40)]
    for hh, color, strength in spec:
        mask = np.abs(yy - cy) < hh[None, :]
        arr += mask[:, :, None].astype(np.float32) * np.array(color)[None, None, :] * strength
    # bright zero-crossing line
    arr[int(cy), :, :] += np.array(pal["title"], dtype=np.float32) * 0.11

    # beat grid
    spb = 60.0 / section["bpm"]
    first = math.ceil(t0 / spb) * spb
    beat_t = first
    while beat_t < section["end"] + 0.2:
        xx = int((beat_t - t0) * SCROLL_PX_PER_SEC)
        if 0 <= xx < n:
            bar = round((beat_t - section["start"]) / (spb * 4))
            strength = 34 if bar % 4 == 0 else 15
            arr[:, max(0, xx - 1):xx + 1, :] += strength
        beat_t += spb

    return np.clip(arr, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Precomputed per-frame state
# ---------------------------------------------------------------------------
def build_pad_env(timeline, section, frames):
    env = np.zeros((8, frames), dtype=np.float32)
    mapping = {"kick": 0, "clap": 1, "snare": 1, "hat": 2, "openhat": 3,
               "shaker": 4, "rim": 5}
    sec_start, sec_end = section["start"], section["end"]
    for ev in timeline["drums"]:
        if ev["start"] < sec_start - 0.1 or ev["start"] > sec_end:
            continue
        pad = mapping.get(ev["drum"])
        if pad is None:
            continue
        f = int(round((ev["start"] - sec_start) * FPS))
        base = (ev["vel"] / 127.0) * 0.95
        for k in range(7):
            if 0 <= f + k < frames:
                env[pad, f + k] = max(env[pad, f + k], base * math.exp(-k / 2.4))
    for note in timeline["notes"]:
        if note["start"] < sec_start - 0.1 or note["start"] > sec_end:
            continue
        if note["inst"] == "pluck":
            pad = 6
        elif note["inst"] in ("lead", "acid", "bell"):
            pad = 7
        else:
            continue
        f = int(round((note["start"] - sec_start) * FPS))
        base = (note["vel"] / 127.0) * 0.9
        for k in range(7):
            if 0 <= f + k < frames:
                env[pad, f + k] = max(env[pad, f + k], base * math.exp(-k / 2.8))
    return env


def build_spectrum(analysis, start_frame, frames):
    bands = analysis["bands"]
    end = min(len(bands), start_frame + frames)
    if start_frame >= len(bands):
        return np.zeros((frames, bands.shape[1]), dtype=np.uint8)
    out = np.zeros((frames, bands.shape[1]), dtype=np.uint8)
    n = max(0, end - start_frame)
    out[:n] = bands[start_frame:end]
    if n < frames:
        out[n:] = bands[-1]
    return out


# ---------------------------------------------------------------------------
# Frame generator
# ---------------------------------------------------------------------------
class ConsoleFrames:
    def __init__(self, timeline, section, analysis, base_path, seed=0):
        self.timeline = timeline
        self.section = section
        self.analysis = analysis
        self.frames_n = int(section["frames"])
        self.pal = C(section["palette"])
        self.active = section["deck"]
        self.layout = timeline.get("console_layout", "club")
        self.rng = np.random.default_rng(seed + section["index"] * 9973)
        self.base = np.array(Image.open(base_path).convert("RGB"))
        self.deck_a = deck_parts("A")
        self.deck_b = deck_parts("B")
        self.active_parts = self.deck_a if self.active == "A" else self.deck_b
        self.inactive_parts = self.deck_b if self.active == "A" else self.deck_a

        wave = self.active_parts["wave"]
        self.wave_x, self.wave_y = wave[0] + 2, wave[1] + 2
        self.wave_w, self.wave_h = wave[2] - 4, wave[3] - 4
        self.strip = build_wave_strip(analysis, section, self.pal,
                                     self.wave_w, self.wave_h)

        self.ring = make_ring_sprite(self.pal["accent"] if self.active == "A"
                                     else self.pal["accent2"])
        self.ring_glow = make_ring_glow(self.pal["accent"])
        self.ring_cache = {}
        self.pad_sprite = make_pad_sprite(self.pal["accent"], PAD_W, PAD_H)
        self.pad_sprite_dim = make_pad_sprite(shade(self.pal["accent"], 0.7), PAD_W, PAD_H)
        self.fader_cap = make_fader_cap(28, 16, self.pal["accent"])
        self.cross_cap = make_fader_cap(22, 18, self.pal["accent2"])

        self.pad_env = build_pad_env(timeline, section, self.frames_n)
        self.spec = build_spectrum(analysis, int(section["start_frame"]), self.frames_n)
        self.rms = analysis["rms"]
        self.bands = analysis["bands"]

        self.time_sprites = {}
        secs = int(math.ceil(section["end"] - section["start"])) + 1
        for s in range(secs):
            txt = f"{s // 60:02d}:{s % 60:02d}"
            spr = make_text_sprite(txt, 8, (216, 224, 238, 235), tracking=0.6)
            self.time_sprites[s] = spr
        self.screen = self.active_parts["screen"]

        self.vu = 0.0
        self.peaks = np.zeros(self.spec.shape[1], dtype=np.float32)
        self.dust = [(self.rng.uniform(0, W), self.rng.uniform(0, 360),
                      self.rng.uniform(4, 16), self.rng.uniform(-8, 8),
                      self.rng.uniform(0, 6.28)) for _ in range(46)]
        self.beat_xy = mixer_beat_geo()
        self.vu_a = mixer_vu_geo("A")
        self.vu_b = mixer_vu_geo("B")
        self.fader_a = mixer_fader_geo("A")
        self.fader_b = mixer_fader_geo("B")
        self.cross = mixer_cross_geo()

    def _frame_time(self, i):
        return self.section["start"] + i / FPS

    def _draw_wave(self, frame, i):
        x0 = int(i / FPS * SCROLL_PX_PER_SEC)
        crop = self.strip[:, x0:x0 + self.wave_w]
        if crop.shape[1] != self.wave_w:
            pad = np.zeros((self.wave_h, self.wave_w, 3), dtype=np.uint8)
            pad[:, :crop.shape[1]] = crop
            crop = pad
        frame[self.wave_y:self.wave_y + self.wave_h,
              self.wave_x:self.wave_x + self.wave_w] = crop
        px = self.wave_x + WAVE_PLAYHEAD
        frame[self.wave_y + 1:self.wave_y + self.wave_h - 1, px] = (250, 248, 240)
        frame[self.wave_y + 1:self.wave_y + self.wave_h - 1, px + 1] = (180, 190, 205)
        ty = self.wave_y + 1
        frame[ty, px - 3:px + 4] = np.array(self.pal["accent"], dtype=np.uint8)

    def _draw_ring(self, frame, i):
        angle = (self._frame_time(i) * 33.333 / 60.0 * 360.0) % 360.0
        q = int(round(angle / 4.0)) * 4 % 360
        spr = self.ring_cache.get(q)
        if spr is None:
            spr = np.array(Image.fromarray(self.ring, "RGBA").rotate(
                -q, resample=Image.Resampling.BICUBIC), dtype=np.uint8)
            self.ring_cache[q] = spr
        cx, cy, _ = self.active_parts["jog"]
        x = int(cx - spr.shape[1] / 2)
        y = int(cy - spr.shape[0] / 2)
        _paste_rgba(frame, spr, x, y, 0.97)
        # soft pulse around the platter
        beat = (self._frame_time(i) - self.section["start"]) / (60.0 / self.section["bpm"])
        pulse = math.exp(-((beat % 1.0) / 0.13)) if self.active else 0.0
        if pulse > 0.02:
            gx = int(cx - self.ring_glow.shape[1] / 2)
            gy = int(cy - self.ring_glow.shape[0] / 2)
            _add_rgba(frame, self.ring_glow, gx, gy, 0.35 * pulse)

    def _draw_pads(self, frame, i):
        for deck, parts, active in (("A", self.deck_a, self.active == "A"),
                                    ("B", self.deck_b, self.active == "B")):
            for k, box in enumerate(parts["pads"]):
                val = float(self.pad_env[k, min(i, self.frames_n - 1)])
                if not active:
                    val *= 0.16
                if val > 0.02:
                    spr = self.pad_sprite if active else self.pad_sprite_dim
                    _paste_rgba(frame, spr, box[0], box[1],
                                min(0.72, 0.16 + val * 0.55))

    def _draw_vu(self, frame, i):
        # level comes from the mastered mix; active channel gets the full level
        idx = min(len(self.rms) - 1, int(self.section["start_frame"]) + i)
        target = float(self.rms[idx])
        self.vu = max(self.vu * 0.86 + target * 0.14, target * 0.92) if target > self.vu \
            else self.vu * 0.88
        level = min(1.0, self.vu * 1.12)
        for side, geo, factor in (("A", self.vu_a, 1.0 if self.active == "A" else 0.22),
                                  ("B", self.vu_b, 1.0 if self.active == "B" else 0.22)):
            lv = level if side == self.active else max(0.05, level * factor)
            lit = int(round(lv * VU_SEGMENTS))
            x, y, w, h = geo
            seg_h = h / VU_SEGMENTS
            for k in range(VU_SEGMENTS):
                if k >= lit:
                    continue
                yy = y + h - (k + 1) * seg_h
                if k < 11:
                    col = METER_GREEN
                elif k < 14:
                    col = METER_AMBER
                else:
                    col = METER_RED
                frame[int(yy + 1):int(yy + seg_h - 1), x + 2:x + w - 2] = col
            # peak hold
            pk = int(min(VU_SEGMENTS - 1, max(0, lit - 1)))
            yy = y + h - (pk + 1) * seg_h
            frame[int(yy):int(yy + 1.5), x + 2:x + w - 2] = (245, 244, 230)

    def _draw_faders(self, frame, i):
        section = self.section
        t = i / FPS
        fade = _ease(t / 3.6)
        prev = "B" if self.active == "A" else "A"
        pos_a_now = 0.82 if self.active == "A" else 0.22
        pos_a_prev = 0.82 if prev == "A" else 0.22
        pos_b_now = 1 - pos_a_now
        pos_b_prev = 1 - pos_a_prev
        pos_a = pos_a_prev + (pos_a_now - pos_a_prev) * fade
        pos_b = pos_b_prev + (pos_b_now - pos_b_prev) * fade
        if self.layout != "rotary":
            for side, pos, geo in (("A", pos_a, self.fader_a),
                                   ("B", pos_b, self.fader_b)):
                x, top, h = geo
                cy = top + (1 - pos) * (h - 16) + 8
                _paste_rgba(frame, self.fader_cap, x - 14, cy - 8, 1.0)
        # crossfader -1 (A) .. +1 (B)
        cpos_prev = -1.0 if prev == "A" else 1.0
        cpos_now = -1.0 if self.active == "A" else 1.0
        cpos = cpos_prev + (cpos_now - cpos_prev) * fade
        x, top, w, h = self.cross
        knob_x = x + 11 + (cpos + 1) / 2 * (w - 22)
        _paste_rgba(frame, self.cross_cap, knob_x - 11, top - 6, 1.0)

    def _draw_beat_leds(self, frame, i):
        spb = 60.0 / self.section["bpm"]
        beat = int((self._frame_time(i) - self.section["start"]) / spb) % 4
        phase = ((self._frame_time(i) - self.section["start"]) / spb) % 1.0
        glow = math.exp(-phase / 0.18)
        for k, (x, y) in enumerate(self.beat_xy):
            if k == beat:
                _add_point(frame, x + 4, y + 4, self.pal["accent"], 1.0)
                for dy in range(3):
                    for dx in range(3):
                        _add_point(frame, x + 2 + dx, y + 2 + dy,
                                   self.pal["accent"], 0.35 + glow * 0.4)
            else:
                frame[y + 3:y + 6, x + 2:x + 8] = np.minimum(
                    frame[y + 3:y + 6, x + 2:x + 8].astype(np.uint16) + 8, 255).astype(np.uint8)

    def _draw_wall_bars(self, frame, i):
        bands = self.spec[min(i, len(self.spec) - 1)]
        bx, by, bw, bh = WALL_BARS
        n = 38
        accent = np.array(self.pal["accent"], dtype=np.float32)
        accent2 = np.array(self.pal["accent2"], dtype=np.float32)
        for k in range(n):
            a = int(k * len(bands) / n)
            b = max(a + 1, int((k + 1) * len(bands) / n))
            v = float(np.mean(bands[a:b])) / 255.0
            h = max(1, int(v ** 1.35 * bh))
            x0 = int(bx + k * bw / n) + 1
            x1 = int(bx + (k + 1) * bw / n) - 5
            if x1 <= x0:
                continue
            grad = (accent * (1 - k / n) + accent2 * (k / n)).astype(np.uint8)
            y0 = by + bh - h
            frame[y0:by + bh, x0:x1] = grad
            frame[y0:y0 + 2, x0:x1] = np.minimum(
                grad.astype(np.uint16) + 55, 255).astype(np.uint8)
        frame[by + bh + 2:by + bh + 4, bx:bx + bw] = np.array(
            self.pal["accent"], dtype=np.uint8) // 3

    def _draw_spectrum(self, frame, i):
        bands = self.spec[min(i, len(self.spec) - 1)]
        x0, x1 = 78, W - 78
        y_bottom = SPECTRUM_Y + SPECTRUM_H - 4
        y_top = SPECTRUM_Y + 13
        maxh = y_bottom - y_top
        n = len(bands)
        bw = (x1 - x0) / n
        accent = np.array(self.pal["accent"], dtype=np.float32)
        accent2 = np.array(self.pal["accent2"], dtype=np.float32)
        for k in range(n):
            h = int(round((bands[k] / 255.0) ** 1.35 * maxh))
            self.peaks[k] = max(self.peaks[k] * 0.985, h)
            if h < 1:
                continue
            bx0 = int(x0 + k * bw) + 1
            bx1 = int(x0 + (k + 1) * bw) - 1
            # vertical accent gradient
            grad = (accent * (1 - k / n) + accent2 * (k / n)).astype(np.uint8)
            frame[y_bottom - h:y_bottom, bx0:bx1] = grad
            # hot tip
            frame[y_bottom - h:y_bottom - h + 2, bx0:bx1] = np.minimum(
                grad.astype(np.uint16) + 55, 255).astype(np.uint8)
            pk = int(self.peaks[k])
            if pk > h + 1 and pk < maxh:
                frame[y_bottom - pk:y_bottom - pk + 1, bx0:bx1] = self.pal["title"]

    def _draw_hud(self, frame, i):
        frac = (self.section["start"] + i / FPS) / max(0.001, self.timeline["duration"])
        frac = max(0.0, min(1.0, frac))
        x0, x1 = 70, W - 70
        xx = int(x0 + (x1 - x0) * frac)
        frame[123:125, x0:xx] = np.array(self.pal["accent"], dtype=np.uint8)
        frame[122:126, max(x0, xx - 2):xx + 2] = np.array(self.pal["title"], dtype=np.uint8)

    def _draw_timecode(self, frame, i):
        sec = min(len(self.time_sprites) - 1, i // FPS)
        spr = self.time_sprites[sec]
        x = self.screen[0] + 13
        y = self.screen[1] + self.screen[3] - 12
        frame[y - 2:y + spr.shape[0] + 1, x - 2:x + 38] = (4, 7, 12)
        _paste_rgba(frame, spr, x, y, 1.0)
        # thin track progress line at the foot of the waveform
        prog = i / max(1, self.frames_n - 1)
        wx, wy = self.active_parts["wave"][0], self.active_parts["wave"][1]
        ww, wh = self.active_parts["wave"][2], self.active_parts["wave"][3]
        frame[wy + wh - 2, wx + 2:wx + 2 + int((ww - 4) * prog)] = self.pal["accent"]

    def _draw_dust(self, frame, i):
        t = self._frame_time(i)
        for x0, y0, speed, drift, phase in self.dust:
            x = x0 + t * speed + math.sin(t * 0.7 + phase) * 12
            y = y0 + math.sin(t * 0.21 + phase) * 26
            x = int(x) % W
            y = int(y)
            if 0 <= y < 390:
                frame[y, x] = np.minimum(frame[y, x].astype(np.uint16) + 18, 255).astype(np.uint8)

    def frames(self):
        for i in range(self.frames_n):
            frame = self.base.copy()
            if self.section["index"] == 0 and i < 36:
                frame = (frame.astype(np.float32) * (i / 36.0)).astype(np.uint8)
            elif self.section["index"] > 0 and i < 9:
                frame = (frame.astype(np.float32) * (i / 9.0)).astype(np.uint8)
            self._draw_dust(frame, i)
            self._draw_wall_bars(frame, i)
            self._draw_wave(frame, i)
            self._draw_ring(frame, i)
            self._draw_pads(frame, i)
            self._draw_vu(frame, i)
            self._draw_faders(frame, i)
            self._draw_beat_leds(frame, i)
            self._draw_spectrum(frame, i)
            self._draw_hud(frame, i)
            self._draw_timecode(frame, i)
            yield frame.tobytes()


# ---------------------------------------------------------------------------
# Section encoding
# ---------------------------------------------------------------------------
ENC_ARGS = [
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
    "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
    "-x264-params", "aq-mode=3:keyint=60:min-keyint=60:scenecut=0",
    "-threads", "2", "-colorspace", "bt709", "-color_primaries", "bt709",
    "-color_trc", "bt709", "-color_range", "tv", "-an",
]


class PipeWriter:
    def __init__(self, stream, maxsize=4):
        self.stream = stream
        self.q = queue.Queue(maxsize=maxsize)
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def write(self, data):
        while not self.error:
            try:
                self.q.put(data, timeout=0.5)
                return
            except queue.Full:
                continue

    def close(self):
        while True:
            try:
                self.q.put(None, timeout=0.5)
                break
            except queue.Full:
                continue
        self.thread.join()

    def _run(self):
        while True:
            item = self.q.get()
            if item is None:
                break
            if self.error is not None:
                continue
            try:
                self.stream.write(item)
            except (BrokenPipeError, ValueError, OSError) as exc:
                self.error = exc


def section_paths(index, work_dir):
    stem = os.path.join(work_dir, f"s{index:02d}")
    return {"stem": stem, "base": stem + "_base.png", "out": stem + ".mp4"}


def render_section(task):
    section, timeline, analysis_path, work_dir, seed, resume = task
    paths = section_paths(section["index"], work_dir)
    if resume and _valid(paths["out"], section["frames"]):
        return paths["out"], True

    if not os.path.exists(paths["base"]):
        with np.load(analysis_path) as z:
            analysis = {k: z[k] for k in z.files}
        build_static(section, timeline, analysis, paths["base"])
    else:
        with np.load(analysis_path) as z:
            analysis = {k: z[k] for k in z.files}

    frames = int(section["frames"])
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "warning", "-nostats",
        "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{W}x{H}", "-framerate", str(FPS), "-i", "pipe:0",
        "-frames:v", str(frames), "-r", str(FPS),
        *ENC_ARGS, paths["out"],
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    tail = collections.deque(maxlen=60)

    def drain():
        for line in proc.stderr:
            tail.append(line.decode("utf-8", "replace"))

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    writer = PipeWriter(proc.stdin)
    try:
        gen = ConsoleFrames(timeline, section, analysis, paths["base"], seed)
        for k, raw in enumerate(gen.frames()):
            if k % 600 == 0:
                print(f"    s{section['index']:02d} frame {k}/{frames}", flush=True)
            writer.write(raw)
    except BrokenPipeError:
        pass
    finally:
        writer.close()
        try:
            proc.stdin.close()
        except Exception:
            pass
    proc.wait()
    reader.join(timeout=5)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg section {section['index']} failed:\n" + "".join(tail)[-3000:])
    if not _valid(paths["out"], frames):
        raise RuntimeError(f"section {section['index']} produced an invalid file")
    return paths["out"], False


def _valid(path, frames):
    if not os.path.exists(path) or os.path.getsize(path) < 2048:
        return False
    try:
        res = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=nb_frames", "-of", "csv=p=0", path],
                             capture_output=True, text=True, timeout=30)
        return int(res.stdout.strip() or 0) == frames
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Preview a single frame without encoding
# ---------------------------------------------------------------------------
def preview_frame(timeline_path, analysis_path, out_path, section_index=0, t=20.0):
    with open(timeline_path, encoding="utf-8") as f:
        timeline = json.load(f)
    section = dict(timeline["sections"][section_index])
    with np.load(analysis_path) as z:
        analysis = {k: z[k] for k in z.files}
    base = section_paths(section_index, os.path.join(os.path.dirname(out_path), "work"))["base"]
    if not os.path.exists(base):
        build_static(section, timeline, analysis, base)
    gen = ConsoleFrames(timeline, section, analysis, base, timeline["seed"])
    idx = max(0, min(gen.frames_n - 1, int(t * FPS)))
    for k, raw in enumerate(gen.frames()):
        if k == idx:
            arr = np.frombuffer(raw, dtype=np.uint8).reshape(H, W, 3)
            Image.fromarray(arr, "RGB").save(out_path, quality=95)
            print(out_path)
            return out_path
    return None


if __name__ == "__main__":
    import sys
    tl = sys.argv[1] if len(sys.argv) > 1 else "output/preview_4242_timeline.json"
    an = sys.argv[2] if len(sys.argv) > 2 else "output/preview_4242_analysis.npz"
    out = sys.argv[3] if len(sys.argv) > 3 else "output/_frame_preview.jpg"
    sec_i = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    tt = float(sys.argv[5]) if len(sys.argv) > 5 else 10.0
    preview_frame(tl, an, out, sec_i, tt)
