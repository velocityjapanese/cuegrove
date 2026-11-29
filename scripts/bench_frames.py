import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import FPS
from render.console import ConsoleFrames
from render.scene import build_static

tl_path = "output/preview_4242_timeline.json"
an_path = "output/preview_4242_analysis.npz"
timeline = json.load(open(tl_path, encoding="utf-8"))
section = timeline["sections"][2]
with np.load(an_path) as z:
    analysis = {k: z[k] for k in z.files}
base = "output/work/s02_base.png"
if not os.path.exists(base):
    build_static(section, timeline, analysis, base)

gen = ConsoleFrames(timeline, section, analysis, base, timeline["seed"])
t0 = time.time()
n = 0
for raw in gen.frames():
    n += 1
    if n >= 120:
        break
dt = time.time() - t0
print(f"{n} frames in {dt:.2f}s -> {dt/n*1000:.1f} ms/frame")
print(f"estimated 15 min: {dt/n*45000/60:.1f} min single worker")
