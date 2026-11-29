"""CueGrove standalone daily Short pipeline.

This job is independent from the long-form upload. It composes a fresh
three-minute original set, synthesises the audio, then publishes only the
45-second peak cut on the dedicated 1080x1920 portrait console. The long-form
workflow never touches Shorts, and this workflow never touches long-form.
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import time
from datetime import datetime, timezone

from composition import compose
from config import CHANNEL_NAME, FFMPEG, OUTPUT_DIR
from publish_youtube import set_video_thumbnail, validate_youtube_credentials
from render.short_console import render as render_portrait
from shorts import SHORT_SECONDS, _clip_start, _pick_section, upload_short
from synth import render_audio

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
LONGFORM_LOG = os.path.join(PROJECT_DIR, "published_videos.json")
SHORTS_LOG = os.path.join(PROJECT_DIR, "published_shorts.json")
CHANNEL_URL = "https://www.youtube.com/@cuegrove"
SOURCE_MINUTES = 3


def _load(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _used_seeds():
    seeds = set()
    for entry in _load(LONGFORM_LOG) + _load(SHORTS_LOG):
        seed = entry.get("seed")
        if seed is not None:
            seeds.add(seed)
    return seeds


def _used_titles():
    titles = set()
    for entry in _load(LONGFORM_LOG) + _load(SHORTS_LOG):
        for key in ("piece_title", "title", "youtube_title"):
            value = entry.get(key)
            if value:
                titles.add(value)
    return titles


def _fresh_seed():
    used = _used_seeds()
    rng = random.SystemRandom()
    for _ in range(500):
        seed = rng.randrange(1, 2 ** 31)
        if seed not in used:
            return seed
    return rng.randrange(1, 2 ** 31)


def _save_short(entry):
    history = _load(SHORTS_LOG)
    history.append(entry)
    with open(SHORTS_LOG, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def _thumbnail(short_path, thumb_path):
    res = subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-ss", "20", "-i", short_path,
         "-frames:v", "1", "-q:v", "2", thumb_path],
        capture_output=True, text=True)
    if res.returncode != 0 or not os.path.exists(thumb_path):
        raise RuntimeError("Short thumbnail failed:\n" + res.stderr[-1500:])
    return thumb_path


def run(minutes=SOURCE_MINUTES, dry_run=False, seed=None,
        console_style=None, subgenre=None, console_layout=None):
    started = time.time()
    print("\n" + "=" * 70)
    print(f"[{CHANNEL_NAME.upper()}] STANDALONE SHORT PIPELINE")
    print(f"source: {minutes} min original set -> {SHORT_SECONDS}s portrait cut")
    print("=" * 70 + "\n")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    seed = seed or _fresh_seed()
    used_titles = _used_titles()
    base_name = f"short_{stamp}"
    comp = compose(
        minutes, seed=seed, output_dir=OUTPUT_DIR, base_name=base_name,
        avoid_titles=used_titles, console_style=console_style,
        subgenre=subgenre, console_layout=console_layout)

    timeline = json.load(open(comp["timeline_path"], encoding="utf-8"))
    sections = timeline["sections"]
    meta = {
        "title": comp["title"],
        "channel": CHANNEL_NAME,
        "seed": comp["seed"],
        "key": timeline["key"],
        "base_bpm": timeline["base_bpm"],
        "duration": timeline["duration"],
        "subgenre": timeline.get("subgenre"),
        "subgenre_label": timeline.get("subgenre_label"),
        "console_style": timeline.get("console_style"),
        "console_style_label": timeline.get("console_style_label"),
        "console_layout": timeline.get("console_layout"),
        "console_layout_label": timeline.get("console_layout_label"),
        "sections": sections,
        "short_cta": "FULL SETS ON THE CHANNEL",
        "attribution": (
            "Original music and visuals. Every sound is synthesised from scratch "
            "for CueGrove; no third-party samples or recordings are used."
        ),
    }

    section = _pick_section(meta)
    start = _clip_start(meta, section, SHORT_SECONDS)
    print(f"[SHORT] {comp['title']} · {section['title']} · "
          f"{meta['subgenre_label']} · {meta['console_style_label']} "
          f"{meta['console_layout_label']}")
    print(f"[SHORT] clip {start:.1f}s-{start + SHORT_SECONDS:.1f}s")

    work_dir = os.path.join(OUTPUT_DIR, "work", base_name)
    audio_path = os.path.join(OUTPUT_DIR, f"{base_name}.wav")
    print("\n>>> [1/4] synthesising source audio...")
    render_audio(comp["timeline_path"], audio_path, work_dir)

    short_path = os.path.join(OUTPUT_DIR, f"CueGrove_Short_{stamp}.mp4")
    thumb_path = short_path.replace(".mp4", "_thumb.jpg")
    print("\n>>> [2/4] rendering portrait console...")
    render_portrait(audio_path, meta, short_path, start, section, SHORT_SECONDS)
    _thumbnail(short_path, thumb_path)

    meta_path = short_path.replace(".mp4", "_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump({**meta, "clip_start": start, "clip_end": start + SHORT_SECONDS},
                  f, indent=2, ensure_ascii=False)

    print("\n>>> [3/4] cleaning temporary audio...")
    try:
        os.remove(audio_path)
    except Exception:
        pass
    shutil.rmtree(work_dir, ignore_errors=True)

    print(f"\n[SHORT] video: {short_path}")
    print(f"[SHORT] thumb: {thumb_path}")
    if dry_run:
        print("\n[DRY RUN] finished without uploading.")
        print(f"[DRY RUN] short: {short_path}")
        print(f"[TIME] {(time.time() - started) / 60:.1f} min")
        return True

    print("\n>>> [4/4] uploading to YouTube...")
    ok, why = validate_youtube_credentials()
    print(f"[PREFLIGHT] YouTube: {why}")
    if not ok:
        raise SystemExit("[PREFLIGHT] YouTube credentials unusable; aborting Short upload.")

    short_id, title, desc = upload_short(
        short_path, None, comp["title"], meta, channel_url=CHANNEL_URL)
    if not short_id:
        raise SystemExit("[ERROR] Short upload did not return a video id.")
    set_video_thumbnail(short_id, thumb_path)

    _save_short({
        "short_id": short_id,
        "short_url": f"https://youtu.be/{short_id}",
        "youtube_title": title,
        "piece_title": comp["title"],
        "track_title": section.get("title"),
        "seed": comp["seed"],
        "source_minutes": minutes,
        "clip_start": round(start, 3),
        "subgenre": meta.get("subgenre"),
        "console_style": meta.get("console_style"),
        "console_layout": meta.get("console_layout"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    print(f"\n[SHORT COMPLETE] https://youtu.be/{short_id}")
    print(f"[TIME] {(time.time() - started) / 60:.1f} min")
    print("=" * 70 + "\n")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=SOURCE_MINUTES,
                    help="length of the private source set (default 3)")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--style", choices=[
        "obsidian", "chrome", "studio", "retro", "neon",
        "noir_copper", "bone_burgundy", "graphite_ice"])
    ap.add_argument("--subgenre", choices=[
        "melodic_house", "deep_house", "progressive", "lofi_house",
        "garage", "techno", "breakbeat", "electro"])
    ap.add_argument("--layout", choices=["club", "rotary", "vinyl"])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    run(minutes=args.minutes, dry_run=args.dry_run, seed=args.seed,
        console_style=args.style, subgenre=args.subgenre,
        console_layout=args.layout)


if __name__ == "__main__":
    main()
