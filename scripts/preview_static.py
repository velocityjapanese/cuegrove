import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from render.scene import build_static

tl_path = sys.argv[1]
out = sys.argv[2]
idx = int(sys.argv[3]) if len(sys.argv) > 3 else 0
timeline = json.load(open(tl_path, encoding="utf-8"))
n = int((timeline["duration"] + 5) * 100)
wave = (0.3 + 0.25 * np.abs(np.sin(np.arange(n) / 8.0))).astype(np.float16)
analysis = {
    "wave_low": wave, "wave_mid": wave, "wave_high": wave,
    "wave_peak": wave, "wave_hz": np.int32(100),
    "bands": np.full((n, 56), 120, dtype=np.uint8),
    "rms": np.full(n, 0.6, dtype=np.float16),
}
build_static(timeline["sections"][idx], timeline, analysis, out)
print(out)
