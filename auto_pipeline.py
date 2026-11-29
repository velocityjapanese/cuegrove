"""CueGrove end-to-end long-form automation.

Render one original live-console DJ set, build a thumbnail from a real frame,
generate policy-safe SEO metadata, then publish to YouTube/Facebook.
"""
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

load_dotenv()

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(PROJECT_DIR, "output")
FINAL_EXPORT_DIR = os.path.join(os.path.dirname(PROJECT_DIR), "FINAL_EXPORTED_VIDEOS")
PUBLISHED_LOG = os.path.join(PROJECT_DIR, "published_videos.json")

CHANNEL_NAME = (os.getenv("CHANNEL_NAME") or "CueGrove").strip() or "CueGrove"
POLLINATIONS_KEY = (os.getenv("POLLINATIONS_API_KEY") or "").strip()
GEN_API = "https://gen.pollinations.ai"

from bot import generate_longform_video
from thumbnail_generator import create_thumbnail
from publish_youtube import (
    add_short_link, set_video_thumbnail, upload_to_youtube,
    validate_youtube_credentials,
)
from publish_facebook import upload_to_facebook, get_facebook_credentials

_TIME_CLAIM_RE = re.compile(r"(\d+)\s*[- ]?\s*(hours?|hrs?|h|minutes?|mins?)\b", re.IGNORECASE)
_URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)
_TIMESTAMP_LINE_RE = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?\b.*$", re.MULTILINE)
_TIMESTAMP_HEADING_RE = re.compile(r"(?im)^\s*(timestamps?|chapters?)\s*:?\s*$")

_MISLEADING_TERMS = (
    "mozart", "beethoven", "chopin", "bach", "debussy", "daft punk", "deadmau5",
    "calvin harris", "tiesto", "pioneer dj", "432hz", "432 hz", "binaural",
    "subliminal", "hypnosis", "8d audio", "guaranteed", "scientifically proven",
    "instantly fall asleep",
)
_BANNED_CLAIM_TERMS = (
    "cure", "heal", "hypnosis", "subliminal", "binaural", "guaranteed",
    "scientifically proven", "instantly fall asleep", "treats anxiety",
    "treats insomnia", "medical treatment",
)


def get_published_history():
    if os.path.exists(PUBLISHED_LOG):
        try:
            with open(PUBLISHED_LOG, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


def save_published_entry(video_file, yt_id=None, fb_id=None, title="", chapters=None,
                         seed=None, piece_title=None, short_id=None):
    history = get_published_history()
    page_id = os.getenv("FB_PAGE_ID", "")
    entry = {
        "video_file": os.path.basename(video_file),
        "youtube_id": yt_id,
        "youtube_url": f"https://youtu.be/{yt_id}" if yt_id else None,
        "short_id": short_id,
        "short_url": f"https://youtu.be/{short_id}" if short_id else None,
        "facebook_id": fb_id,
        "facebook_url": f"https://www.facebook.com/{page_id}/videos/{fb_id}" if (fb_id and page_id) else None,
        "title": title,
        "piece_title": piece_title,
        "seed": seed,
        "chapters": chapters or [],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    history.append(entry)
    with open(PUBLISHED_LOG, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
    print(f"[LOG] saved {PUBLISHED_LOG}")


def load_render_meta(video_file):
    stem = os.path.splitext(os.path.abspath(video_file))[0]
    for path in (stem + "_meta.json",
                 os.path.join(FINAL_EXPORT_DIR, os.path.basename(stem) + "_meta.json")):
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"[META NOTE] {path}: {e}")
    return {}


def _title_is_safe(title, duration_mins, piece_title=None):
    if not title or len(title) > 100:
        return False
    low = title.lower()
    if "mix" not in low and "dj" not in low and "house" not in low:
        return False
    if piece_title and piece_title.lower() not in low:
        return False
    if any(term in low for term in _MISLEADING_TERMS):
        return False
    for amount, unit in _TIME_CLAIM_RE.findall(low):
        if unit.startswith(("hour", "hr", "h")):
            return False
        if int(amount) != duration_mins:
            return False
    return True


def _sanitize_ai_description(desc, chapters_formatted):
    if not isinstance(desc, str) or not desc.strip() or len(desc) > 4800:
        return None
    if _URL_RE.search(desc):
        return None
    if any(term in desc.lower() for term in _BANNED_CLAIM_TERMS):
        return None
    body = _TIMESTAMP_HEADING_RE.sub("", desc)
    body = _TIMESTAMP_LINE_RE.sub("", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if not body:
        return None
    return f"{body}\n\nTimestamps:\n{chapters_formatted}"


def _sanitize_tags(tags, fallback):
    clean, seen, total = [], set(), 0
    for tag in tags or ():
        if not isinstance(tag, str):
            continue
        tag = tag.strip().strip(",").lstrip("#").strip()
        if not tag or len(tag) > 60 or tag.lower() in seen:
            continue
        if any(term in tag.lower() for term in _MISLEADING_TERMS):
            continue
        if total + len(tag) > 500:
            break
        seen.add(tag.lower())
        clean.append(tag)
        total += len(tag)
    return clean[:15] or fallback


def generate_seo_metadata(song_title, chapters, duration_mins=15,
                          subgenre_label="Melodic House", console_style="Obsidian"):
    chapters_formatted = "\n".join(
        f"{c.get('time', '00:00')} {c.get('title', '')}" for c in chapters)
    prompt = (
        f"You are the creative director for {CHANNEL_NAME}, a YouTube channel that publishes "
        f"{duration_mins}-minute original {subgenre_label} DJ sets visualised on a realistic "
        f"{console_style.lower()}-style two-deck DJ console.\n\n"
        "STRICT GUIDELINES:\n"
        f"- The set is titled: '{song_title}'. Duration: {duration_mins} minutes.\n"
        "- Generate a high-CTR YouTube title (max 95 chars) for a long-form DJ mix, using a format like "
        f"'{duration_mins} Min {subgenre_label} Mix | {song_title} · Live DJ Console Set (1080p)'.\n"
        "- Generate an atmospheric 4-6 sentence description inviting listeners to focus, work, drive "
        "or unwind, mentioning the live console visuals and original synthesis. Ask viewers what they "
        "are working on today and invite them to subscribe.\n"
        "- Be accurate: no real artist/producer names, no health claims, no hours of music, no links.\n"
        f"- Include this exact chapter list:\n{chapters_formatted}\n\n"
        "- Include hashtags: #djset #housemusic #electronicmusic #studymusic "
        "#focusmusic #cuegrove #livemix #djconsole #originalmusic\n\n"
        "Return ONLY valid JSON with this schema:\n"
        '{"title": "<under 95 chars>", "description": "<description with timestamps>", '
        '"tags": ["dj mix", "electronic music", "live dj set", "original music"]}'
    )
    sub_tag = subgenre_label.lower()
    tags = [
        sub_tag, f"{sub_tag} mix", "dj mix", "electronic music", "live dj set",
        "dj console", "house music", "study music", "focus music", "background music",
        "instrumental music", "original music", "cuegrove", "long form mix",
        f"{console_style.lower()} console",
    ]

    if POLLINATIONS_KEY:
        try:
            print("[AI] requesting SEO metadata...")
            res = requests.post(
                f"{GEN_API}/v1/chat/completions",
                headers={"Authorization": f"Bearer {POLLINATIONS_KEY}",
                         "Content-Type": "application/json"},
                json={"model": "gemini-fast",
                      "messages": [{"role": "user", "content": prompt}],
                      "temperature": 0.7},
                timeout=25,
            )
            if res.status_code == 200:
                raw = res.json()["choices"][0]["message"]["content"].strip()
                if raw.startswith("```json"):
                    raw = raw[7:]
                if raw.startswith("```"):
                    raw = raw[3:]
                if raw.endswith("```"):
                    raw = raw[:-3]
                data = json.loads(raw.strip())
                title = (data.get("title") or "").strip()
                desc = _sanitize_ai_description(data.get("description"), chapters_formatted)
                if desc and "#" not in desc:
                    desc += ("\n\n#melodichouse #djset #housemusic #deephousemix "
                             "#electronicmusic #studymusic #focusmusic #cuegrove")
                if _title_is_safe(title, duration_mins, song_title) and desc:
                    return title, desc, _sanitize_tags(data.get("tags"), tags)
                print("[AI NOTE] metadata rejected by policy checks; using template")
        except Exception as e:
            print(f"[AI NOTE] {e}")

    print("[AI] using built-in SEO template")
    title = (f"{duration_mins} Min {subgenre_label} Mix | {song_title} · "
             f"Live DJ Console Set (1080p)")
    desc = (
        f"Step into the booth for {duration_mins} minutes of original {subgenre_label}, mixed live "
        f"on the {CHANNEL_NAME} {console_style.lower()}-style console. Warm analog-style pads, rolling bass "
        f"and crisp drum programming move through a continuous set built for focus, late-night drives "
        f"and unwinding.\n\n"
        f"✨ Featured set: {song_title}\n\n"
        f"Timestamps:\n{chapters_formatted}\n\n"
        f"🎛️ Every sound and every pixel is generated from scratch. Subscribe to {CHANNEL_NAME} "
        f"for a new live-console set.\n\n"
        f"#djset #housemusic #electronicmusic #studymusic #focusmusic #cuegrove #livemix "
        f"#djconsole #originalmusic"
    )
    return title, desc, tags


def should_publish_to_youtube(force_yt=None):
    if force_yt is True:
        return True, "manual override: YouTube forced ON"
    if force_yt is False:
        return False, "manual override: YouTube forced OFF"
    choice = os.getenv("UPLOAD_YOUTUBE", "").lower()
    if choice in ("true", "1", "yes"):
        return True, "env override: UPLOAD_YOUTUBE=true"
    if choice in ("false", "0", "no"):
        return False, "env override: UPLOAD_YOUTUBE=false"
    return True, "daily schedule: YouTube upload enabled"


def run_pipeline(minutes=15, force_yt=None, dry_run=False, video_path=None,
                 console_style=None, subgenre=None, console_layout=None):
    print("\n" + "=" * 70)
    print(f"[{CHANNEL_NAME.upper()}] LIVE CONSOLE LONG-FORM PIPELINE")
    print(f"target: {minutes} min | channel: {CHANNEL_NAME}")
    print("=" * 70 + "\n")

    upload_yt, reason = should_publish_to_youtube(force_yt)
    print(f"[SCHEDULE] {reason}")
    started = time.time()

    if upload_yt and not dry_run:
        ok, why = validate_youtube_credentials()
        print(f"[PREFLIGHT] YouTube: {why}")
        if not ok and (why.startswith("missing") or "invalid_grant" in why.lower()):
            raise SystemExit("[PREFLIGHT] YouTube credentials unusable; aborting before render.")
    try:
        fb_ok = all(get_facebook_credentials())
    except Exception:
        fb_ok = False
    print(f"[PREFLIGHT] Facebook: {'OK' if fb_ok else 'missing (skipped)'}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if video_path and os.path.exists(video_path):
        print(f"\n>>> [1/5] using existing video: {video_path}")
        video_path = os.path.abspath(video_path)
    else:
        print(f"\n>>> [1/5] rendering {minutes}-minute console set...")
        out_name = f"CueGrove_{minutes}min_{timestamp}.mp4"
        history = get_published_history()
        used_titles = {e.get("piece_title") for e in history if e.get("piece_title")}
        used_seeds = {e.get("seed") for e in history if e.get("seed") is not None}
        seed = None
        for _ in range(200):
            candidate = random.SystemRandom().randrange(1, 2 ** 31)
            if candidate not in used_seeds:
                seed = candidate
                break
        if seed is None:
            seed = random.SystemRandom().randrange(1, 2 ** 31)
        print(f"[SEED] fresh set seed: {seed} (not used in {len(used_seeds)} previous uploads)")
        video_path = generate_longform_video(
            minutes=minutes, seed=seed, output_filename=out_name,
            avoid_titles=used_titles, console_style=console_style,
            subgenre=subgenre, console_layout=console_layout)
        print(f"[TIME] render finished in {(time.time() - started) / 60:.1f} min")

    meta = load_render_meta(video_path)
    song_title = meta.get("title") or f"{minutes} Minutes of Melodic House"
    seed = meta.get("seed")
    attribution = meta.get(
        "attribution", "Original music and visuals generated from scratch for CueGrove.")
    print(f"[SET] {song_title}  |  seed={seed}")
    print(f"[CREDIT] {attribution}")

    chapters = []
    if meta.get("chapters"):
        chapters = [{"time": c["time"], "title": c["title"]} for c in meta["chapters"]]
    else:
        chapters_txt = video_path.replace(".mp4", "_chapters.txt")
        if os.path.exists(chapters_txt):
            for line in open(chapters_txt, encoding="utf-8"):
                line = line.strip()
                if line and line[0].isdigit() and ":" in line[:5]:
                    parts = line.split(" ", 1)
                    chapters.append({"time": parts[0],
                                     "title": parts[1] if len(parts) > 1 else ""})
    if not chapters:
        chapters = [{"time": "00:00", "title": "01 · Opening"}]

    print("\n>>> [2/5] creating thumbnail...")
    thumb_path = os.path.join(OUTPUT_DIR, f"thumb_{timestamp}.jpg")
    duration_mins = max(1, round(meta.get("duration", minutes * 60) / 60))
    create_thumbnail(video_path, thumb_path, minutes=duration_mins,
                     episode=len(get_published_history()) + 1)

    print("\n>>> [3/5] generating SEO metadata...")
    sub_label = meta.get("subgenre_label") or "Melodic House"
    style_label = meta.get("console_style_label") or "Obsidian"
    title, desc, tags = generate_seo_metadata(song_title, chapters, duration_mins,
                                             sub_label, style_label)
    chapter_block = "Timestamps:\n" + "\n".join(f"{c['time']} {c['title']}" for c in chapters)
    if not all(f"{c['time']} {c['title']}" in desc for c in chapters):
        desc = f"{desc}\n\n{chapter_block}"
    if attribution not in desc:
        desc = f"{desc}\n\n{attribution}"
    if len(desc) > 4950:
        desc = desc[:4950]
    print(f"  • {title}")

    if dry_run:
        print("\n[DRY RUN] finished without uploading.")
        print(f"[DRY RUN] video: {video_path}")
        print(f"[DRY RUN] thumb: {thumb_path}")
        return True

    yt_video_id = None
    if upload_yt:
        print(f"\n>>> [4/5] uploading to YouTube...")
        try:
            yt_video_id = upload_to_youtube(video_path, title, desc, tags=tags)
            if yt_video_id:
                set_video_thumbnail(yt_video_id, thumb_path)
                print(f"🎉 YouTube: https://youtu.be/{yt_video_id}")
        except Exception as e:
            print(f"[YOUTUBE NOTE] {e}")
    else:
        print("\n>>> [4/5] YouTube upload skipped per schedule")

    short_id = None
    if yt_video_id and os.getenv("UPLOAD_SHORTS", "true").lower() not in ("false", "0", "no"):
        print("\n>>> [4b/5] creating 45-second vertical Short...")
        try:
            from shorts import create_short, upload_short
            meta_path = os.path.splitext(video_path)[0] + "_meta.json"
            if not os.path.exists(meta_path):
                meta_path = os.path.join(
                    FINAL_EXPORT_DIR,
                    os.path.basename(os.path.splitext(video_path)[0]) + "_meta.json")
            if not os.path.exists(meta_path):
                meta_path = os.path.join(OUTPUT_DIR, f"_short_meta_{timestamp}.json")
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(meta, f, ensure_ascii=False)
            short_path = os.path.join(OUTPUT_DIR, f"CueGrove_Short_{timestamp}.mp4")
            create_short(video_path, meta_path, short_path, 45)
            short_id, short_title, _ = upload_short(
                short_path, yt_video_id, song_title, meta)
            if short_id:
                print(f"🎉 Short: https://youtu.be/{short_id}")
                add_short_link(yt_video_id, short_id)
        except Exception as e:
            print(f"[SHORT NOTE] {e}")

    fb_video_id = None
    print("\n>>> [5/5] uploading to Facebook...")
    try:
        res = upload_to_facebook(video_path, title, desc)
        if res:
            fb_video_id = res.get("id")
            print(f"🎉 Facebook video: {fb_video_id}")
    except Exception as e:
        print(f"[FACEBOOK NOTE] {e}")

    if yt_video_id or fb_video_id:
        save_published_entry(video_path, yt_id=yt_video_id, fb_id=fb_video_id,
                             title=title, chapters=chapters, seed=seed,
                             piece_title=song_title, short_id=short_id)
    else:
        print("[LOG] nothing published; no history entry")

    print("\n" + "=" * 70)
    print(f"[PIPELINE COMPLETE] {CHANNEL_NAME}")
    print(f"video: {video_path}")
    print(f"thumb: {thumb_path}")
    if yt_video_id:
        print(f"YouTube: https://youtu.be/{yt_video_id}")
    if short_id:
        print(f"Short  : https://youtu.be/{short_id}")
    print(f"[TIME] {(time.time() - started)/60:.1f} min")
    print("=" * 70 + "\n")

    if upload_yt and not yt_video_id:
        raise SystemExit("[ERROR] YouTube upload was due but did not succeed.")
    return True


if __name__ == "__main__":
    mins = 15
    force = None
    dry = "--dry-run" in sys.argv
    vid = None
    style = None
    sub = None
    layout = None
    if "--force-yt" in sys.argv:
        force = True
    elif "--skip-yt" in sys.argv:
        force = False
    for i, arg in enumerate(sys.argv):
        if arg == "--minutes" and i + 1 < len(sys.argv):
            mins = int(sys.argv[i + 1])
        elif arg == "--video" and i + 1 < len(sys.argv):
            vid = sys.argv[i + 1]
        elif arg == "--style" and i + 1 < len(sys.argv):
            style = sys.argv[i + 1]
        elif arg == "--subgenre" and i + 1 < len(sys.argv):
            sub = sys.argv[i + 1]
        elif arg == "--layout" and i + 1 < len(sys.argv):
            layout = sys.argv[i + 1]
    run_pipeline(minutes=mins, force_yt=force, dry_run=dry, video_path=vid,
                 console_style=style, subgenre=sub, console_layout=layout)
