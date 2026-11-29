"""CueGrove orchestrator: compose -> synth -> analyse -> console render -> mux."""
import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

from analysis import analyze
from composition import SUBGENRES, compose
from config import FINAL_EXPORT_DIR, FPS, OUTPUT_DIR, WORK_DIR
from render.console import render_section
from render.master import assemble
from synth import render_audio

HISTORY_FILE = os.path.join(OUTPUT_DIR, "longform_history.json")


def generate_longform_video(minutes=15, seed=None, title=None, output_filename=None,
                            resume=False, workers=2, avoid_titles=None,
                            console_style=None, subgenre=None, console_layout=None):
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(WORK_DIR, exist_ok=True)
    os.makedirs(FINAL_EXPORT_DIR, exist_ok=True)
    work_dir = os.path.join(WORK_DIR, stamp)
    os.makedirs(work_dir, exist_ok=True)
    base_name = f"cuegrove_{stamp}"

    print("\n" + "=" * 68)
    print(f"[CUEGROVE] {minutes}-minute live console mix  (seed={seed or 'random'})")
    print("=" * 68)

    t0 = time.time()
    history = _read_history()
    titles = {h.get("title") for h in history if h.get("title")} | set(avoid_titles or ())
    comp = compose(minutes, seed=seed, output_dir=OUTPUT_DIR, base_name=base_name,
                   avoid_titles=titles, console_style=console_style,
                   subgenre=subgenre, console_layout=console_layout)
    set_title = title or comp["title"]
    timeline = json.load(open(comp["timeline_path"], encoding="utf-8"))
    sections = timeline["sections"]

    print(f"\n>>> 1/5  Composed: {set_title}  ({timeline['key']}, "
          f"{timeline['duration']/60:.1f} min, {len(timeline['notes'])} notes)")

    audio_path = os.path.join(OUTPUT_DIR, f"{base_name}.wav")
    render_audio(comp["timeline_path"], audio_path, work_dir)
    print(f">>> 2/5  Audio mastered: {os.path.basename(audio_path)}")

    analysis_path = os.path.join(OUTPUT_DIR, f"{base_name}_analysis.npz")
    analyze(audio_path, analysis_path)
    print(f">>> 3/5  Visual analysis: {os.path.basename(analysis_path)}")

    print(f">>> 4/5  Rendering {len(sections)} console sections ({workers} workers)...")
    tasks = [(s, timeline, analysis_path, work_dir, comp["seed"], resume)
             for s in sections]
    section_files = [None] * len(sections)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(render_section, t): t[0]["index"] for t in tasks}
        for fut in as_completed(futures):
            idx = futures[fut]
            path, skipped = fut.result()
            section_files[idx] = path
            print(f"    section {idx + 1}/{len(sections)} "
                  f"{'reused' if skipped else 'rendered'}: {os.path.basename(path)}")

    if output_filename:
        final_mp4 = os.path.join(OUTPUT_DIR, output_filename)
    else:
        final_mp4 = os.path.join(OUTPUT_DIR, f"{base_name}_16x9.mp4")
    hero_path = final_mp4.replace(".mp4", "_hero.jpg")
    climax = next((s for s in sections if s["role"] == "peak"), None)
    if climax is None:
        climax = next((s for s in sections if s["role"] == "drop"),
                      sections[min(2, len(sections) - 1)])
    hero_time = climax["start"] + min(28.0, (climax["end"] - climax["start"]) * 0.45)

    print(">>> 5/5  Assembling master...")
    info = assemble(section_files, audio_path, final_mp4, work_dir,
                    hero_time=hero_time, hero_path=hero_path)

    export_copy = os.path.join(FINAL_EXPORT_DIR, os.path.basename(final_mp4))
    shutil.copy2(final_mp4, export_copy)
    shutil.copy2(hero_path, os.path.join(FINAL_EXPORT_DIR, os.path.basename(hero_path)))

    meta = {
        "title": set_title,
        "channel": "CueGrove",
        "seed": comp["seed"],
        "key": timeline["key"],
        "base_bpm": timeline["base_bpm"],
        "duration": timeline["duration"],
        "episode": len(history) + 1,
        "subgenre": timeline.get("subgenre"),
        "subgenre_label": timeline.get("subgenre_label"),
        "console_style": timeline.get("console_style"),
        "console_style_label": timeline.get("console_style_label"),
        "console_layout": timeline.get("console_layout"),
        "console_layout_label": timeline.get("console_layout_label"),
        "sections": sections,
        "chapters": comp["chapters"],
        "attribution": (
            "Original music and visuals. Every sound is synthesised from scratch "
            "for CueGrove; no third-party samples or recordings are used."
        ),
    }
    meta_path = final_mp4.replace(".mp4", "_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    shutil.copy2(meta_path, os.path.join(FINAL_EXPORT_DIR, os.path.basename(meta_path)))

    chapters_path = final_mp4.replace(".mp4", "_chapters.txt")
    with open(chapters_path, "w", encoding="utf-8") as f:
        f.write(f"=== {set_title} ===\n\n")
        for ch in comp["chapters"]:
            f.write(f"{ch['time']} {ch['title']}\n")
    shutil.copy2(chapters_path,
                 os.path.join(FINAL_EXPORT_DIR, os.path.basename(chapters_path)))
    shutil.copy2(comp["timeline_path"],
                 os.path.join(FINAL_EXPORT_DIR, os.path.basename(comp["timeline_path"])))

    elapsed = time.time() - t0
    _append_history({
        "timestamp": stamp, "seed": comp["seed"], "title": set_title,
        "key": timeline["key"], "minutes": round(timeline["duration"] / 60, 2),
        "output_file": final_mp4, "render_seconds": round(elapsed, 1),
    })

    print("\n" + "=" * 68)
    print(f"[DONE] {set_title}  ({elapsed/60:.1f} min render)")
    print(f"  video     : {final_mp4}")
    print(f"  hero frame: {hero_path}")
    print(f"  chapters  : {chapters_path}")
    print("=" * 68 + "\n")
    return final_mp4


def run_smoke(seed=42):
    """Render 3 seconds of the first section to verify motion and encoding."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    work_dir = os.path.join(WORK_DIR, f"smoke_{stamp}")
    os.makedirs(work_dir, exist_ok=True)
    comp = compose(3, seed=seed, output_dir=OUTPUT_DIR, base_name=f"smoke_{seed}")
    timeline = json.load(open(comp["timeline_path"], encoding="utf-8"))
    section = dict(timeline["sections"][0])
    section["index"] = 99
    section["frames"] = 90
    section["end"] = section["start"] + 3.0

    # deterministic dummy analysis long enough for the 3 second clip
    import numpy as np
    n = 1000
    z = os.path.join(OUTPUT_DIR, "smoke_analysis.npz")
    bands = np.zeros((n, 56), dtype=np.uint8)
    bands[:, :8] = 180
    wave = np.abs(np.sin(np.arange(n) / 6.0)).astype(np.float16)
    np.savez_compressed(z, bands=bands,
                        rms=np.full(n, 0.6, dtype=np.float16),
                        rms_l=np.full(n, 0.6, dtype=np.float16),
                        rms_r=np.full(n, 0.6, dtype=np.float16),
                        wave_peak=wave, wave_low=wave, wave_mid=wave, wave_high=wave,
                        duration=np.float32(10.0), fps=np.int32(FPS),
                        wave_hz=np.int32(100))
    path, _ = render_section((section, timeline, z, work_dir, seed, False))

    import subprocess
    from config import FFMPEG
    md5 = subprocess.run(
        [FFMPEG, "-v", "error", "-i", path,
         "-vf", "crop=iw:ih*580/1080:0:430", "-frames:v", "46",
         "-f", "framemd5", "-"], capture_output=True, text=True)
    hashes = [ln.split(",")[-1].strip() for ln in md5.stdout.splitlines()
              if not ln.startswith("#")]
    if len(hashes) < 10 or len(set(hashes)) < len(hashes) - 1:
        raise RuntimeError("smoke test: console frames repeat (animation frozen)")
    print(f"[smoke] {len(hashes)} console frames sampled, {len(set(hashes))} unique -> motion OK")
    print(f"[smoke] PASS: {path}")
    return path


def _read_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


def _append_history(record):
    history = _read_history()
    history.append(record)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)


def main():
    ap = argparse.ArgumentParser(description="CueGrove live DJ console generator")
    ap.add_argument("--minutes", type=int, default=15)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--title")
    ap.add_argument("--output")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--style", choices=["obsidian", "chrome", "studio", "retro",
                                        "neon", "noir_copper", "bone_burgundy",
                                        "graphite_ice"])
    ap.add_argument("--subgenre", choices=list(SUBGENRES))
    ap.add_argument("--layout", choices=["club", "rotary", "vinyl"])
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()

    if args.smoke:
        run_smoke(args.seed or 42)
        return

    generate_longform_video(minutes=args.minutes, title=args.title, seed=args.seed,
                            output_filename=args.output, workers=args.workers,
                            console_style=args.style, subgenre=args.subgenre,
                            console_layout=args.layout)


if __name__ == "__main__":
    main()
