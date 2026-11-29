import json
import sys

import numpy as np
import soundfile as sf
from scipy import signal

meta_path = sys.argv[1]
audio_path = sys.argv[2]
meta = json.load(open(meta_path, encoding="utf-8"))
x, sr = sf.read(audio_path, dtype="float32", always_2d=True)
m = x.mean(1)
print("duration", len(m) / sr, "peak", 20 * np.log10(np.max(np.abs(x)) + 1e-9))
for s in meta["sections"]:
    a = int(s["start"] * sr); b = int(s["end"] * sr)
    seg = m[a:b]
    print(f"{s['index']} {s['role']:9s} {s['start']:6.1f}-{s['end']:6.1f} "
          f"rms={20*np.log10(np.sqrt(np.mean(seg**2))+1e-9):6.1f} "
          f"peak={20*np.log10(np.max(np.abs(seg))+1e-9):6.1f}")
f, P = signal.welch(m, sr, nperseg=8192)
edges = [(20,60),(60,120),(120,250),(250,500),(500,1000),(1000,2000),(2000,4000),(4000,8000),(8000,16000),(16000,22000)]
tot = np.sum(P)
for lo, hi in edges:
    idx = (f >= lo) & (f < hi)
    print(f"{lo:5d}-{hi:5d} Hz: {10*np.log10(np.sum(P[idx])/tot+1e-12):6.1f} dB rel")
