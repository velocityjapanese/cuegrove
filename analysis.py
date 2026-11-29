"""Audio analysis used by the console renderer.

Produces per-video-frame RMS/spectrum arrays and a 100 Hz three-band waveform
that drives the deck displays, VU meters and the bottom LED analyser.
"""
import os

import numpy as np
import soundfile as sf
from scipy import signal

from config import FPS, SAMPLE_RATE as SR

N_BANDS = 56
FRAME_HOP = SR // FPS
FRAME_WIN = 2048
WAVE_HZ = 100


def analyze(wav_path, out_npz, fps=FPS):
    print(f"[analysis] reading {os.path.basename(wav_path)}")
    data, sr = sf.read(wav_path, dtype="float32", always_2d=True)
    if sr != SR:
        raise RuntimeError(f"expected {SR} Hz, got {sr}")
    mono = data.mean(axis=1).astype(np.float32)

    duration = len(mono) / SR
    n_frames = max(1, int(np.ceil(duration * fps)))
    hop = SR // fps
    win = np.hanning(FRAME_WIN).astype(np.float32)

    bands = np.zeros((n_frames, N_BANDS), dtype=np.float32)
    rms = np.zeros(n_frames, dtype=np.float32)
    rms_l = np.zeros(n_frames, dtype=np.float32)
    rms_r = np.zeros(n_frames, dtype=np.float32)
    freqs = np.fft.rfftfreq(FRAME_WIN, 1.0 / SR)
    edges = np.geomspace(38.0, 16000.0, N_BANDS + 1)
    band_idx = []
    for k in range(N_BANDS):
        lo, hi = edges[k], edges[k + 1]
        idx = np.where((freqs >= lo) & (freqs < hi))[0]
        if len(idx) == 0:
            idx = np.array([int(np.argmin(np.abs(freqs - (lo + hi) / 2)))])
        band_idx.append(idx)

    chunk = 600
    for start in range(0, n_frames, chunk):
        end = min(n_frames, start + chunk)
        block = np.zeros((end - start, FRAME_WIN), dtype=np.float32)
        for j in range(start, end):
            i0 = j * hop
            if i0 + FRAME_WIN <= len(mono):
                block[j - start] = mono[i0:i0 + FRAME_WIN]
            else:
                tail = mono[i0:]
                block[j - start, :len(tail)] = tail
        rms[start:end] = np.sqrt(np.mean(block ** 2, axis=1))
        for j in range(start, end):
            i0 = j * hop
            if i0 + FRAME_WIN <= len(mono):
                lb = data[i0:i0 + FRAME_WIN, 0]
                rb = data[i0:i0 + FRAME_WIN, 1]
            else:
                lb = data[i0:, 0]
                rb = data[i0:, 1]
            rms_l[j] = np.sqrt(np.mean(lb ** 2))
            rms_r[j] = np.sqrt(np.mean(rb ** 2))
        spec = np.abs(np.fft.rfft(block * win, axis=1))
        for k, idx in enumerate(band_idx):
            bands[start:end, k] = spec[:, idx].mean(axis=1)
        if start and start % 3600 == 0:
            print(f"    analysis {start}/{n_frames} frames")

    # Normalise conservative percentiles so one loud drop doesn't dim the set.
    band_ref = np.percentile(bands, 99.3) or 1.0
    bands = np.log1p(bands * 28.0 / band_ref)
    bands = np.clip(bands / 1.9, 0, 1)
    bands_u8 = (bands * 255).astype(np.uint8)

    rms_ref = np.percentile(rms, 99.5) or 1.0
    rms_n = np.clip(rms / rms_ref, 0, 1.25).astype(np.float16)
    rms_l_n = np.clip(rms_l / rms_ref, 0, 1.25).astype(np.float16)
    rms_r_n = np.clip(rms_r / rms_ref, 0, 1.25).astype(np.float16)

    # 100 Hz three-band waveform for the deck screens.
    step = SR // WAVE_HZ
    n_wave = int(np.ceil(len(mono) / step))
    pad = n_wave * step - len(mono)
    padded = np.pad(mono, (0, max(0, pad)))
    blocks = padded[:n_wave * step].reshape(n_wave, step)
    peak = np.max(np.abs(blocks), axis=1)

    nyq = SR / 2.0
    sos_low = signal.butter(2, 200 / nyq, "lowpass", output="sos")
    sos_mid = signal.butter(2, [200 / nyq, 2400 / nyq], "bandpass", output="sos")
    sos_high = signal.butter(2, 2400 / nyq, "highpass", output="sos")
    low = signal.sosfilt(sos_low, mono).astype(np.float32)
    mid = signal.sosfilt(sos_mid, mono).astype(np.float32)
    high = signal.sosfilt(sos_high, mono).astype(np.float32)
    need = max(0, n_wave * step - len(mono))
    if need:
        low = np.pad(low, (0, need))
        mid = np.pad(mid, (0, need))
        high = np.pad(high, (0, need))
    low_b = np.sqrt(np.mean(low[:n_wave * step].reshape(n_wave, step) ** 2, axis=1))
    mid_b = np.sqrt(np.mean(mid[:n_wave * step].reshape(n_wave, step) ** 2, axis=1))
    high_b = np.sqrt(np.mean(high[:n_wave * step].reshape(n_wave, step) ** 2, axis=1))

    p_ref = np.percentile(peak, 99.0) or 1.0
    l_ref = np.percentile(low_b, 99.0) or 1.0
    m_ref = np.percentile(mid_b, 99.0) or 1.0
    h_ref = np.percentile(high_b, 99.0) or 1.0
    wave = {
        "peak": np.clip(peak / p_ref, 0, 1).astype(np.float16),
        "low": np.clip(low_b / l_ref, 0, 1).astype(np.float16),
        "mid": np.clip(mid_b / m_ref, 0, 1).astype(np.float16),
        "high": np.clip(high_b / h_ref, 0, 1).astype(np.float16),
    }

    os.makedirs(os.path.dirname(out_npz), exist_ok=True)
    np.savez_compressed(out_npz, bands=bands_u8, rms=rms_n,
                        rms_l=rms_l_n, rms_r=rms_r_n,
                        wave_peak=wave["peak"], wave_low=wave["low"],
                        wave_mid=wave["mid"], wave_high=wave["high"],
                        duration=np.float32(duration), fps=np.int32(fps),
                        wave_hz=np.int32(WAVE_HZ))
    print(f"[analysis] {n_frames} frames, {N_BANDS} bands -> {os.path.basename(out_npz)}")
    return out_npz
