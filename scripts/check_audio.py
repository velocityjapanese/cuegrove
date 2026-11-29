import json
import os
import numpy as np
import soundfile as sf
from scipy import signal

t = json.load(open('output/preview_4242_timeline.json', encoding='utf-8'))
x, sr = sf.read('output/preview_4242.wav', dtype='float32', always_2d=True)
m = x.mean(1)
print('duration', len(m) / sr)
for s in t['sections']:
    a = int(s['start'] * sr); b = int(s['end'] * sr)
    seg = m[a:b]
    print(f"{s['index']} {s['role']:9s} {s['start']:6.1f}-{s['end']:6.1f} "
          f"rms={20*np.log10(np.sqrt(np.mean(seg**2))+1e-9):6.1f} dBFS "
          f"peak={20*np.log10(np.max(np.abs(seg))+1e-9):6.1f}")
f, P = signal.welch(m, sr, nperseg=8192)
edges = [(20,60),(60,120),(120,250),(250,500),(500,1000),(1000,2000),(2000,4000),(4000,8000),(8000,16000),(16000,22000)]
tot = np.sum(P)
for lo, hi in edges:
    idx = (f >= lo) & (f < hi)
    e = np.sum(P[idx])
    print(f"{lo:5d}-{hi:5d} Hz: {10*np.log10(e/tot+1e-12):6.1f} dB rel")
if os.path.exists('output/preview_4242_dry.wav'):
    d, sr2 = sf.read('output/preview_4242_dry.wav', dtype='float32', always_2d=True)
    dm = d.mean(1)
    print('dry peak', np.max(np.abs(dm)))
    for s in t['sections']:
        a = int(s['start'] * sr2); b = int(s['end'] * sr2)
        seg = dm[a:b]
        print(f"  dry {s['role']:9s} rms={20*np.log10(np.sqrt(np.mean(seg**2))+1e-9):6.1f} peak={20*np.log10(np.max(np.abs(seg))+1e-9):6.1f}")
