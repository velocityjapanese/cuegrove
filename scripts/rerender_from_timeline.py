"""Re-render sections from an existing timeline + mastered audio + analysis.

Useful after a visual-only change: skips composition, synthesis and analysis.

Usage:
    python scripts/rerender_from_timeline.py \
        --timeline output/cuegrove_..._timeline.json \
        --audio output/cuegrove_....wav \
        --analysis output/cuegrove_..._analysis.npz \
        --workers 3
"""
import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from bot import _append_history, _read_history
from config import FINAL_EXPORT_DIR, OUTPUT_DIR, WORK_DIR
from render.console import render_section
from render.master import assemble
from thumbnail_generator import create_thumbnail


def mmss(seconds):
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--analysis", required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--out", default=None)
    ap.add_argument("--label", default="15min")
    ap.add_argument("--no-thumb", action="store_true")
    args = ap.parse_args()

    timeline = json.load(open(args.timeline, encoding="utf-8"))
    sections = timeline["sections"]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    work_dir = os.path.join(WORK_DIR, "rerender_" + stamp)
    os.makedirs(work_dir, exist_ok=True)
    out = args.out or os.path.join(OUTPUT_DIR, f"CueGrove_{args.label}_{stamp}_16x9.mp4")
    print(f"[rerender] {timeline['title']} | {len(sections)} sections | workers={args.workers}")

    tasks = [(s, timeline, args.analysis, work_dir, timeline["seed"], False)
             for s in sections]
    files = [None] * len(sections)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(render_section, t): t[0]["index"] for t in tasks}
        for fut in as_completed(futs):
            idx = futs[fut]
            path, _ = fut.result()
            files[idx] = path
            print(f"  section {idx + 1}/{len(sections)}: {os.path.basename(path)}", flush=True)
    print(f"[rerender] sections done in {(time.time() - t0) / 60:.1f} min")

    climax = next((s for s in sections if s["role"] == "drop"),
                  sections[min(2, len(sections) - 1)])
    hero_time = climax["start"] + min(28.0, (climax["end"] - climax["start"]) * 0.45)
    hero = out.replace(".mp4", "_hero.jpg")
    info = assemble(files, args.audio, out, work_dir, hero_time=hero_time, hero_path=hero)

    chapters = [{"time": mmss(s["start"]),
                 "title": f"{s['index'] + 1:02d} · {s['title']} — {s['key']}"}
                for s in sections]
    history = _read_history()
    episode = len(history) + 1
    meta = {
        "title": timeline["title"],
        "channel": "CueGrove",
        "seed": timeline["seed"],
        "key": timeline["key"],
        "base_bpm": timeline["base_bpm"],
        "duration": timeline["duration"],
        "episode": episode,
        "subgenre": timeline.get("subgenre"),
        "subgenre_label": timeline.get("subgenre_label"),
        "console_style": timeline.get("console_style"),
        "console_style_label": timeline.get("console_style_label"),
        "console_layout": timeline.get("console_layout"),
        "console_layout_label": timeline.get("console_layout_label"),
        "sections": sections,
        "chapters": chapters,
        "attribution": (
            "Original music and visuals. Every sound is synthesised from scratch "
            "for CueGrove; no third-party samples or recordings are used."),
    }
    meta_path = out.replace(".mp4", "_meta.json")
    json.dump(meta, open(meta_path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    chapters_path = out.replace(".mp4", "_chapters.txt")
    with open(chapters_path, "w", encoding="utf-8") as f:
        f.write(f"=== {timeline['title']} ===\n\n")
        for ch in chapters:
            f.write(f"{ch['time']} {ch['title']}\n")

    os.makedirs(FINAL_EXPORT_DIR, exist_ok=True)
    for src in (out, hero, meta_path, chapters_path, args.timeline):
        shutil.copy2(src, os.path.join(FINAL_EXPORT_DIR, os.path.basename(src)))

    _append_history({
        "timestamp": stamp, "seed": timeline["seed"], "title": timeline["title"],
        "key": timeline["key"], "minutes": round(timeline["duration"] / 60, 2),
        "output_file": out, "render_seconds": round(time.time() - t0, 1),
    })

    if not args.no_thumb:
        thumb = os.path.join(OUTPUT_DIR, f"thumb_{stamp}.jpg")
        create_thumbnail(out, thumb, minutes=max(1, round(timeline["duration"] / 60)),
                         episode=episode)
        print(f"[rerender] thumbnail: {thumb}")

    print(f"[rerender] DONE: {out}")
    print(f"[rerender] hero  : {hero}")
    print(f"[rerender] total : {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
