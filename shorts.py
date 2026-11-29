"""CueGrove vertical Shorts: a 45-second cut from each long-form set.

The Short keeps the console footage, reframes it vertically over a blurred
background and adds a broadcast-style overlay. It is uploaded through the same
YouTube API; YouTube treats vertical videos under three minutes as Shorts.
"""
import argparse
import json
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from config import CHANNEL_NAME, FFMPEG, FONT_DIR, OUTPUT_DIR

SHORT_W, SHORT_H = 1080, 1920
SHORT_SECONDS = 45
_font_cache = {}


def _font(kind, size, weight=700):
    key = (kind, size, weight)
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
                vals.append(weight)
            elif "optical" in name or name == "opsz":
                vals.append(float(size))
            else:
                vals.append(axis.get("default", 0))
        f.set_variation_by_axes(vals)
    except Exception:
        pass
    _font_cache[key] = f
    return f


def _text(d, xy, s, font, fill, anchor=None, tracking=0):
    if not s:
        return
    x, y = xy
    if not tracking:
        d.text((x, y), s, font=font, fill=fill, anchor=anchor)
        return
    width = d.textlength(s, font=font) + tracking * max(0, len(s) - 1)
    if anchor and anchor[0] == "m":
        x -= width / 2
    elif anchor and anchor[0] == "r":
        x -= width
    for ch in s:
        d.text((x, y), ch, font=font, fill=fill, anchor="la")
        x += d.textlength(ch, font=font) + tracking


def _pick_clip(meta, seconds=SHORT_SECONDS):
    sections = meta.get("sections") or []
    section = None
    for role in ("peak", "drop", "climax"):
        section = next((s for s in sections if s.get("role") == role), None)
        if section:
            break
    if not section and sections:
        section = sections[min(2, len(sections) - 1)]
    if not section:
        return 0.0, "CueGrove Live Set", "A"
    start = section["start"] + 8.0
    if start + seconds > section["end"]:
        start = max(section["start"], section["end"] - seconds)
    if start + seconds > meta.get("duration", start + seconds):
        start = max(0.0, meta.get("duration", start + seconds) - seconds)
    return start, section.get("title", "CueGrove Live Set"), section.get("deck", "A")


def _waveform(video_path, start, seconds, out_path, width=980, height=170):
    """Filled waveform silhouette from the exact 45-second audio cut."""
    res = subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", str(seconds),
         "-i", video_path, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
        capture_output=True)
    if res.returncode != 0 or not res.stdout:
        return None
    data = np.frombuffer(res.stdout, dtype="<i2").astype(np.float32)
    if not len(data):
        return None
    data = np.abs(data) / 32768.0
    blocks = np.array_split(data, width)
    peaks = np.array([float(np.max(b)) if len(b) else 0.0 for b in blocks])
    peaks = peaks / (np.percentile(peaks, 97) + 1e-6)
    peaks = np.clip(peaks, 0, 1) ** 0.9
    peaks = np.convolve(peaks, np.array([0.15, 0.2, 0.3, 0.2, 0.15]), mode="same")
    peaks = peaks / (peaks.max() + 1e-6)

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cy = height / 2
    top = [(x, cy - max(1.0, v * height * 0.44)) for x, v in enumerate(peaks)]
    bot = [(x, cy + max(1.0, v * height * 0.44)) for x, v in enumerate(peaks)]
    d.polygon(top + list(reversed(bot)), fill=(196, 146, 98, 165))
    top2 = [(x, cy - max(0.5, v * height * 0.24)) for x, v in enumerate(peaks)]
    bot2 = [(x, cy + max(0.5, v * height * 0.24)) for x, v in enumerate(peaks)]
    d.polygon(top2 + list(reversed(bot2)), fill=(246, 216, 176, 215))
    d.line((0, cy, width, cy), fill=(255, 244, 222, 150), width=1)
    img.save(out_path)
    return out_path


def _overlay(meta, track_title, out_path, wave_path=None):
    img = Image.new("RGBA", (SHORT_W, SHORT_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # top and bottom cinematic gradients
    for y in range(0, 450):
        a = int(250 * (1 - y / 450.0) ** 1.1)
        d.line((0, y, SHORT_W, y), fill=(3, 5, 9, a))
    for y in range(1140, SHORT_H):
        a = int(252 * ((y - 1140) / (SHORT_H - 1140)) ** 0.8)
        d.line((0, y, SHORT_W, y), fill=(3, 5, 9, a))

    # console card border
    d.rounded_rectangle((12, 422, SHORT_W - 12, 1170), radius=18,
                        fill=(0, 0, 0, 0), outline=(196, 146, 98, 180), width=3)
    d.rounded_rectangle((22, 432, SHORT_W - 22, 1160), radius=13,
                        outline=(255, 220, 180, 40), width=1)

    logo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "assets", "logo.png")
    if os.path.exists(logo_path):
        ls = 68
        logo = Image.open(logo_path).convert("RGBA").resize((ls, ls), Image.Resampling.LANCZOS)
        mask = Image.new("L", (ls, ls), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, ls - 1, ls - 1), fill=255)
        circ = Image.new("RGBA", (ls, ls), (0, 0, 0, 0))
        circ.paste(logo, (0, 0), mask=mask)
        img.alpha_composite(circ, ((SHORT_W - ls) // 2, 26))

    _text(d, (SHORT_W / 2, 104), CHANNEL_NAME.upper(), _font("sans", 48),
          (250, 247, 240, 255), anchor="ma", tracking=4)
    sub = (meta.get("subgenre_label") or "Melodic House").upper()
    style = (meta.get("console_style_label") or "Noir Copper").upper()
    layout = (meta.get("console_layout_label") or "Club Standard").upper()
    _text(d, (SHORT_W / 2, 162), f"{sub}  ·  {style}  ·  {layout}",
          _font("sans", 14), (210, 178, 142, 240), anchor="ma", tracking=1.6)

    # kicker
    kicker = "45 SEC LIVE CUT"
    kw = d.textlength(kicker, font=_font("sans", 16)) + 30
    d.rounded_rectangle(((SHORT_W - kw) / 2, 214, (SHORT_W + kw) / 2, 248),
                        radius=5, fill=(196, 146, 98, 245))
    _text(d, (SHORT_W / 2, 222), kicker, _font("sans", 16),
          (20, 13, 8, 255), anchor="ma", tracking=1.2)

    _text(d, (SHORT_W / 2, 274), track_title.upper(), _font("sans", 42),
          (252, 250, 245, 255), anchor="ma", tracking=1.0)
    _text(d, (SHORT_W / 2, 326), meta.get("title", "CueGrove Live Set"),
          _font("serif", 36), (220, 194, 162, 255), anchor="ma")
    _text(d, (SHORT_W / 2, 374), "FULL SET ON THE CHANNEL", _font("sans", 14),
          (190, 190, 200, 220), anchor="ma", tracking=2.2)

    # bottom CTA
    _text(d, (SHORT_W / 2, 1200), "FULL 15-MINUTE SET", _font("sans", 28),
          (250, 247, 240, 255), anchor="ma", tracking=1.5)
    _text(d, (SHORT_W / 2, 1246), "LINK IN DESCRIPTION", _font("sans", 16),
          (210, 178, 142, 240), anchor="ma", tracking=2.2)
    d.line((330, 1300, SHORT_W - 330, 1300), fill=(196, 146, 98, 120), width=2)

    if wave_path and os.path.exists(wave_path):
        wave = Image.open(wave_path).convert("RGBA")
        img.alpha_composite(wave, (50, 1320))

    _text(d, (SHORT_W / 2, 1660), "NEW ORIGINAL SET EVERY DAY",
          _font("sans", 14), (185, 190, 200, 210), anchor="ma", tracking=2.0)
    _text(d, (SHORT_W / 2, 1800), f"@{CHANNEL_NAME.lower()}",
          _font("sans", 16), (196, 146, 98, 190), anchor="ma", tracking=1.5)

    # frame
    d.rectangle((0, 0, SHORT_W - 1, SHORT_H - 1),
                outline=(196, 146, 98, 120), width=3)
    img.save(out_path)
    return out_path


def create_short(video_path, meta_path, out_path, seconds=SHORT_SECONDS):
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    start, track, deck = _pick_clip(meta, seconds)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    overlay_path = out_path.replace(".mp4", "_overlay.png")
    wave_path = out_path.replace(".mp4", "_wave.png")
    _waveform(video_path, start, seconds, wave_path)
    _overlay(meta, track, overlay_path, wave_path)
    crop_x = 0 if deck == "A" else 720
    print(f"[short] {seconds}s from {start:.1f}s · {track} · deck {deck}")

    fade_out = max(0.0, seconds - 0.9)
    filter_graph = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,boxblur=26:2,eq=brightness=-0.18:saturation=1.18[bg];"
        f"[0:v]crop=1200:800:{crop_x}:260,scale=1080:720:flags=lanczos[con];"
        "[bg][con]overlay=0:430[base];"
        "[base][1:v]overlay=0:0:shortest=1,"
        f"fade=t=in:st=0:d=0.5,fade=t=out:st={fade_out:.2f}:d=0.9,"
        "format=yuv420p[v]"
    )
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "warning",
        "-ss", f"{start:.3f}", "-t", str(seconds), "-i", video_path,
        "-framerate", "30", "-loop", "1", "-i", overlay_path,
        "-filter_complex", filter_graph,
        "-map", "[v]", "-map", "0:a:0",
        "-t", str(seconds),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
        "-x264-params", "keyint=60:min-keyint=60:scenecut=0",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", out_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if os.getenv("SHORT_DEBUG"):
        print("SHORT CMD:", " ".join(cmd))
        print("SHORT STDERR:", res.stderr[-3000:])
    if res.returncode != 0:
        raise RuntimeError("Short render failed:\n" + res.stderr[-2500:])
    for path in (overlay_path, wave_path):
        try:
            os.remove(path)
        except Exception:
            pass
    print(f"[short] saved {out_path}")
    return out_path


def upload_short(short_path, long_video_id, set_title, meta):
    from publish_youtube import upload_to_youtube

    _, track_title, _ = _pick_clip(meta, SHORT_SECONDS)
    sub = (meta.get("subgenre_label") or "Melodic House").lower()
    title = f"{track_title} · 45s {sub.title()} Live Cut | {CHANNEL_NAME} #Shorts"
    title = title[:100]
    desc = (
        f"45-second live cut from \"{set_title}\" on the {CHANNEL_NAME} console.\n\n"
        f"Full 15-minute set: https://youtu.be/{long_video_id}\n\n"
        f"#Shorts #{sub.replace(' ', '')} #djset #housemusic #electronicmusic "
        f"#cuegrove #livemix #djconsole\n\n"
        "Original music and visuals. Every sound is synthesised from scratch."
    )
    vid = upload_to_youtube(short_path, title, desc,
                            tags=[sub, f"{sub} mix", "dj set", "live dj set",
                                  "dj console", "shorts", "electronic music",
                                  "cuegrove", "original music"])
    return vid, title, desc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--out", default=os.path.join(OUTPUT_DIR, "CueGrove_short_45s.mp4"))
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--long-id", default="")
    args = ap.parse_args()
    create_short(args.video, args.meta, args.out)
    if args.upload:
        with open(args.meta, encoding="utf-8") as f:
            meta = json.load(f)
        vid, title, _ = upload_short(args.out, args.long_id, meta.get("title", "CueGrove"),
                                     meta)
        print(f"[short] uploaded https://youtu.be/{vid}")


if __name__ == "__main__":
    main()
