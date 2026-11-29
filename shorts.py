"""CueGrove vertical Shorts.

Each Short is built on a dedicated 1080x1920 DJ console (not a crop of the
horizontal video): its own deck, jog wheel, mixer, pads, VU meters, scrolling
waveform and live spectrum. The standalone Shorts workflow feeds this renderer
from its own original mini-set; the helpers also accept a long-form set when a
matched cut is wanted.
"""
import argparse
import json
import os

from config import CHANNEL_NAME, OUTPUT_DIR
from render.short_console import render as render_short

SHORT_SECONDS = 45


def _pick_section(meta):
    sections = meta.get("sections") or []
    for role in ("peak", "drop", "climax"):
        section = next((s for s in sections if s.get("role") == role), None)
        if section:
            return section
    if sections:
        return sections[min(2, len(sections) - 1)]
    return {
        "index": 0,
        "title": meta.get("title", "CueGrove Live Set"),
        "role": "peak",
        "role_label": "Live",
        "start": 0.0,
        "end": float(meta.get("duration", SHORT_SECONDS)),
        "bpm": meta.get("base_bpm", 122),
        "palette": "ember",
        "energy": 0.85,
        "key": meta.get("key", "F dorian"),
        "deck": "A",
    }


def _clip_start(meta, section, seconds=SHORT_SECONDS):
    start = section.get("start", 0.0) + 8.0
    if start + seconds > section.get("end", start + seconds):
        start = max(section.get("start", 0.0),
                    section.get("end", start + seconds) - seconds)
    duration = float(meta.get("duration", start + seconds))
    if start + seconds > duration:
        start = max(0.0, duration - seconds)
    return start


def create_short(video_path, meta_path, out_path, seconds=SHORT_SECONDS):
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    section = _pick_section(meta)
    start = _clip_start(meta, section, seconds)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    print(f"[short] {seconds}s from {start:.1f}s · {section['title']} · "
          f"deck {section.get('deck', 'A')} · portrait console")
    render_short(video_path, meta, out_path, start, section, seconds)
    print(f"[short] saved {out_path}")
    return out_path


def upload_short(short_path, long_video_id, set_title, meta, channel_url=None):
    from publish_youtube import upload_to_youtube

    section = _pick_section(meta)
    track_title = section.get("title", "CueGrove Live")
    sub = (meta.get("subgenre_label") or "Melodic House").lower()
    title = f"{track_title} · 45s {sub.title()} Live Cut | {CHANNEL_NAME} #Shorts"
    title = title[:100]
    if long_video_id:
        body = (f"45-second live cut from \"{set_title}\" on the {CHANNEL_NAME} "
                f"console.\n\nFull 15-minute set: https://youtu.be/{long_video_id}")
    else:
        body = (f"45-second original live cut from \"{set_title}\" on the "
                f"{CHANNEL_NAME} portrait console.\n\n"
                f"More full sets: {channel_url or 'https://www.youtube.com/@cuegrove'}")
    desc = (
        f"{body}\n\n"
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
        vid, title, _ = upload_short(args.out, args.long_id,
                                     meta.get("title", "CueGrove"), meta)
        print(f"[short] uploaded https://youtu.be/{vid}")


if __name__ == "__main__":
    main()
