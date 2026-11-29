"""CueGrove synth engine.

Everything is synthesised from oscillators and noise: no sample packs, no
soundfonts. The goal is a warm, wide melodic-house palette: detuned saw pads,
rounded sub bass, glassy plucks, FM keys and punchy analogue-style drums.
"""
import json
import math
import os

import numpy as np
import soundfile as sf
from scipy import signal

from config import FFMPEG, SAMPLE_RATE as SR

TWO_PI = 2.0 * math.pi

# ---------------------------------------------------------------------------
# Wavetables
# ---------------------------------------------------------------------------
_TABLE_SIZE = 4096
_TABLE_CACHE = {}
_HARMONICS = [400, 300, 220, 160, 120, 90, 64, 48, 36, 28, 20, 14, 10, 7, 5, 3, 2]


def _saw_table(harmonics):
    key = ("saw", harmonics)
    if key in _TABLE_CACHE:
        return _TABLE_CACHE[key]
    t = np.arange(_TABLE_SIZE, dtype=np.float32) / _TABLE_SIZE
    table = np.zeros(_TABLE_SIZE, dtype=np.float32)
    for h in range(1, harmonics + 1):
        table += np.sin(TWO_PI * h * t, dtype=np.float32) / h
    table *= 0.5 / max(1.0, np.max(np.abs(table)))
    _TABLE_CACHE[key] = table
    return table


def _square_table(harmonics):
    key = ("square", harmonics)
    if key in _TABLE_CACHE:
        return _TABLE_CACHE[key]
    t = np.arange(_TABLE_SIZE, dtype=np.float32) / _TABLE_SIZE
    table = np.zeros(_TABLE_SIZE, dtype=np.float32)
    sign = 1
    for h in range(1, harmonics + 1, 2):
        table += sign * np.sin(TWO_PI * h * t, dtype=np.float32) / h
        sign = -sign
    table *= 0.7 / max(1.0, np.max(np.abs(table)))
    _TABLE_CACHE[key] = table
    return table


def _harmonics_for(freq):
    limit = int(17000.0 / max(20.0, freq))
    for h in _HARMONICS:
        if h <= limit:
            return h
    return 2


def _osc(table, freq, n, phase0=0.0):
    inc = freq * _TABLE_SIZE / SR
    idx = (phase0 + np.arange(n, dtype=np.float64) * inc) % _TABLE_SIZE
    i0 = idx.astype(np.int64)
    frac = (idx - i0).astype(np.float32)
    a = table.take(i0, mode="wrap")
    b = table.take((i0 + 1) % _TABLE_SIZE, mode="wrap")
    return a + frac * (b - a)


def _saw(freq, n, phase0=0.0):
    return _osc(_saw_table(_harmonics_for(freq)), freq, n, phase0)


def _square(freq, n, phase0=0.0):
    return _osc(_square_table(max(2, _harmonics_for(freq) // 2)), freq, n, phase0)


def _sine(freq, n, phase0=0.0):
    t = np.arange(n, dtype=np.float32) / SR
    return np.sin(TWO_PI * freq * t + phase0, dtype=np.float32)


def _env(n, attack, decay, sustain, release, hold):
    """ADSR-ish envelope. `hold` marks where the release starts."""
    env = np.ones(n, dtype=np.float32) * sustain
    a = max(1, int(attack * SR))
    d = max(1, int(decay * SR))
    if a < n:
        env[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32)
    d_end = min(n, a + d)
    if d_end > a:
        env[a:d_end] = np.linspace(1.0, sustain, d_end - a, dtype=np.float32)
    r0 = max(0, min(n - 1, int(hold)))
    r = max(1, n - r0)
    start = env[r0] if r0 < n else 0.0
    env[r0:] = np.linspace(start, 0.0, r, dtype=np.float32)
    return env


def _midi_hz(pitch):
    return 440.0 * (2.0 ** ((pitch - 69) / 12.0))


def _pan_gains(pan):
    # constant-power pan
    p = (max(-1.0, min(1.0, pan)) + 1.0) * 0.25 * math.pi
    return math.cos(p), math.sin(p)


# ---------------------------------------------------------------------------
# Note synthesis
# ---------------------------------------------------------------------------
def _render_note(bus, note, rng):
    inst = note["inst"]
    freq = _midi_hz(note["pitch"])
    dur = max(0.03, float(note["end"] - note["start"]))
    vel = note["vel"] / 127.0
    pan = note.get("pan", 0.0)

    if inst == "pad":
        attack, decay, sustain, release = 0.55, 0.9, 0.82, 1.35
        total = dur + release
        n = int(total * SR)
        hold = int(dur * SR)
        if n < 64:
            return
        env = _env(n, attack, decay, sustain, release, hold)
        voice = np.zeros(n, dtype=np.float32)
        for cents, gain in ((-8.0, 0.55), (0.0, 0.68), (7.0, 0.55)):
            f = freq * (2.0 ** (cents / 1200.0))
            voice += _saw(f, n, rng.uniform(0, _TABLE_SIZE)) * gain
        # A quiet octave above adds air without thickening the low mids.
        voice += _saw(freq * 2.0, n, rng.uniform(0, _TABLE_SIZE)) * 0.16
        voice *= env * (0.22 + 0.5 * vel)
        gain = 0.38

    elif inst == "sub":
        total = dur + 0.5
        n = int(total * SR)
        env = _env(n, 0.02, 0.3, 0.7, 0.45, int(dur * SR))
        voice = _sine(freq, n, rng.uniform(0, TWO_PI)) * env * (0.3 + 0.6 * vel)
        gain = 0.22

    elif inst == "bass":
        total = dur + 0.14
        n = int(total * SR)
        env = _env(n, 0.004, 0.16, 0.62, 0.10, int(dur * SR))
        voice = _saw(freq, n, rng.uniform(0, _TABLE_SIZE)) * 0.62
        voice += _sine(freq * 0.5, n, rng.uniform(0, TWO_PI)) * 0.36
        voice += _sine(freq, n) * 0.20
        voice = np.tanh(voice * (1.4 + vel)) * env * (0.35 + 0.65 * vel)
        gain = 0.42

    elif inst == "pluck":
        total = dur + 0.35
        n = int(total * SR)
        env = _env(n, 0.002, 0.22, 0.05, 0.30, int(dur * SR))
        voice = _saw(freq, n, rng.uniform(0, _TABLE_SIZE)) * 0.62
        voice += _saw(freq * 1.005, n, rng.uniform(0, _TABLE_SIZE)) * 0.38
        voice += _sine(freq * 2.0, n) * 0.10
        voice *= env * (0.25 + 0.75 * vel)
        gain = 0.28

    elif inst == "ep":
        total = dur + 0.5
        n = int(total * SR)
        env = _env(n, 0.004, 0.5, 0.10, 0.45, int(dur * SR))
        t = np.arange(n, dtype=np.float32) / SR
        mod_env = np.exp(-t / 0.28, dtype=np.float32)
        mod = np.sin(TWO_PI * freq * 2.01 * t + rng.uniform(0, TWO_PI)) * mod_env * 1.45
        voice = np.sin(TWO_PI * freq * t + mod, dtype=np.float32)
        voice += 0.28 * np.sin(TWO_PI * freq * 2.0 * t, dtype=np.float32)
        voice *= env * (0.3 + 0.7 * vel)
        gain = 0.22

    elif inst == "lead":
        total = dur + 0.55
        n = int(total * SR)
        env = _env(n, 0.07, 0.4, 0.78, 0.5, int(dur * SR))
        voice = _saw(freq, n, rng.uniform(0, _TABLE_SIZE)) * 0.62
        voice += _saw(freq * 1.008, n, rng.uniform(0, _TABLE_SIZE)) * 0.42
        voice += _square(freq * 0.5, n, rng.uniform(0, _TABLE_SIZE)) * 0.12
        voice *= env * (0.3 + 0.7 * vel)
        gain = 0.26

    elif inst == "acid":
        total = dur + 0.16
        n = int(total * SR)
        env = _env(n, 0.003, 0.13, 0.24, 0.12, int(dur * SR))
        voice = _saw(freq, n, rng.uniform(0, _TABLE_SIZE)) * 0.72
        voice += _square(freq * 1.005, n, rng.uniform(0, _TABLE_SIZE)) * 0.30
        voice = np.tanh(voice * (1.6 + vel * 1.2)) * env * (0.3 + 0.7 * vel)
        gain = 0.34

    elif inst == "bell":
        total = dur + 1.0
        n = int(total * SR)
        env = _env(n, 0.002, 1.0, 0.0, 1.0, int(dur * SR))
        t = np.arange(n, dtype=np.float32) / SR
        mod = np.sin(TWO_PI * freq * 3.01 * t + rng.uniform(0, TWO_PI)) * np.exp(-t / 0.5) * 1.1
        voice = np.sin(TWO_PI * freq * t + mod, dtype=np.float32)
        voice += 0.25 * np.sin(TWO_PI * freq * 2.0 * t, dtype=np.float32)
        voice *= env * (0.25 + 0.75 * vel)
        gain = 0.18

    else:
        return

    i0 = int(round(note["start"] * SR))
    if i0 < 0:
        cut = -i0
        voice = voice[cut:]
        i0 = 0
    if i0 >= len(bus):
        return
    if i0 + len(voice) > len(bus):
        voice = voice[:len(bus) - i0]
    gl, gr = _pan_gains(pan)
    mono = voice.astype(np.float32) * gain
    bus[i0:i0 + len(mono), 0] += mono * gl
    bus[i0:i0 + len(mono), 1] += mono * gr


# ---------------------------------------------------------------------------
# Drums and FX
# ---------------------------------------------------------------------------
_DRUM_CACHE = {}


def _drum_sample(name, rng):
    if name in _DRUM_CACHE:
        return _DRUM_CACHE[name]

    if name == "kick":
        n = int(0.46 * SR)
        t = np.arange(n, dtype=np.float32) / SR
        f = 47.0 + 108.0 * np.exp(-t / 0.038)
        phase = TWO_PI * np.cumsum(f, dtype=np.float32) / SR
        body = np.sin(phase, dtype=np.float32) * np.exp(-t / 0.15)
        click = rng.standard_normal(n).astype(np.float32) * np.exp(-t / 0.004) * 0.20
        sample = np.tanh((body + click) * 1.7) * 0.90

    elif name == "snare":
        n = int(0.26 * SR)
        noise = rng.standard_normal(n).astype(np.float32)
        b, a = signal.butter(2, [1400 / (SR / 2), 7200 / (SR / 2)], "bandpass")
        noise = signal.lfilter(b, a, noise).astype(np.float32)
        t = np.arange(n, dtype=np.float32) / SR
        noise *= np.exp(-t / 0.075)
        body = np.sin(TWO_PI * 190 * t) * np.exp(-t / 0.045) * 0.4
        sample = (noise * 0.8 + body).astype(np.float32)

    elif name == "clap":
        n = int(0.38 * SR)
        out = np.zeros(n, dtype=np.float32)
        for k, off in enumerate((0.0, 0.010, 0.019, 0.028)):
            i = int(off * SR)
            m = n - i
            if m <= 0:
                break
            burst = rng.standard_normal(m).astype(np.float32) * np.exp(
                -np.arange(m, dtype=np.float32) / SR / (0.055 - k * 0.008))
            out[i:] += burst * (0.9 - k * 0.13)
        b, a = signal.butter(2, [900 / (SR / 2), 4200 / (SR / 2)], "bandpass")
        out = signal.lfilter(b, a, out).astype(np.float32)
        body = np.sin(TWO_PI * 185 * np.arange(n) / SR) * np.exp(
            -np.arange(n, dtype=np.float32) / SR / 0.06)
        sample = out * 0.8 + body.astype(np.float32) * 0.25

    elif name in ("hat", "openhat"):
        length = 0.075 if name == "hat" else 0.33
        n = int(length * SR)
        noise = rng.standard_normal(n).astype(np.float32)
        b, a = signal.butter(2, 6800 / (SR / 2), "highpass")
        noise = signal.lfilter(b, a, noise).astype(np.float32)
        t = np.arange(n, dtype=np.float32) / SR
        sample = noise * np.exp(-t / (0.030 if name == "hat" else 0.12)) * (0.55 if name == "hat" else 0.60)

    elif name == "shaker":
        n = int(0.12 * SR)
        noise = rng.standard_normal(n).astype(np.float32)
        b, a = signal.butter(2, [4200 / (SR / 2), 11000 / (SR / 2)], "bandpass")
        noise = signal.lfilter(b, a, noise).astype(np.float32)
        t = np.arange(n, dtype=np.float32) / SR
        sample = noise * np.exp(-t / 0.045) * 0.45

    elif name == "rim":
        n = int(0.10 * SR)
        t = np.arange(n, dtype=np.float32) / SR
        click = rng.standard_normal(n).astype(np.float32) * np.exp(-t / 0.004) * 0.5
        tone = np.sin(TWO_PI * 1720 * t) * np.exp(-t / 0.018) * 0.5
        sample = (click + tone).astype(np.float32)

    elif name == "crash":
        n = int(2.2 * SR)
        noise = rng.standard_normal(n).astype(np.float32)
        b, a = signal.butter(2, 3800 / (SR / 2), "highpass")
        noise = signal.lfilter(b, a, noise).astype(np.float32)
        t = np.arange(n, dtype=np.float32) / SR
        sample = noise * np.exp(-t / 0.55) * 0.50

    else:
        sample = np.zeros(16, dtype=np.float32)

    _DRUM_CACHE[name] = sample
    return sample


def _add_drum(bus, event, rng):
    name = event["drum"]
    vel = event["vel"] / 127.0
    i0 = int(round(event["start"] * SR))
    if i0 >= len(bus):
        return
    if name in ("riser", "impact", "downlifter"):
        _add_fx(bus, event, rng)
        return
    sample = _drum_sample(name, rng)
    gl, gr = _pan_gains(event.get("pan", 0.0))
    gain = vel * 0.95
    n = min(len(sample), len(bus) - i0)
    bus[i0:i0 + n, 0] += sample[:n] * gain * gl
    bus[i0:i0 + n, 1] += sample[:n] * gain * gr


def _add_fx(bus, event, rng):
    name = event["drum"]
    dur = float(event.get("dur") or {"riser": 16.0, "impact": 1.8,
                                      "downlifter": 4.0}[name])
    n = int(dur * SR)
    i0 = int(round(event["start"] * SR))
    if i0 >= len(bus):
        return
    n = min(n, len(bus) - i0)
    t = np.arange(n, dtype=np.float32) / SR
    vel = event["vel"] / 127.0
    noise = rng.standard_normal(n).astype(np.float32)
    if name == "riser":
        progress = np.linspace(0.0, 1.0, n, dtype=np.float32)
        cutoff = 220.0 * (2.0 ** (progress * 6.2))
        # One time-varying lowpass is expensive; blend a dark and bright copy.
        b, a = signal.butter(2, 2200 / (SR / 2), "lowpass")
        dark = signal.lfilter(b, a, noise).astype(np.float32)
        b, a = signal.butter(2, 9000 / (SR / 2), "lowpass")
        bright = signal.lfilter(b, a, noise).astype(np.float32)
        blend = np.clip(progress ** 1.6, 0, 1)
        sweep = dark * (1 - blend) + bright * blend
        sweep *= progress ** 1.5 * 0.9
        sweep += np.sin(TWO_PI * (180.0 + 900.0 * progress ** 2) * t) * progress ** 2 * 0.12
        # last-minute dropout makes the drop land harder
        fade = np.clip((0.97 - progress) / 0.03, 0, 1)
        sweep *= fade
        sample = sweep
    elif name == "impact":
        f = 38.0 + 48.0 * np.exp(-t / 0.18)
        boom = np.sin(TWO_PI * np.cumsum(f, dtype=np.float32) / SR) * np.exp(-t / 0.55)
        hit = rng.standard_normal(n).astype(np.float32) * np.exp(-t / 0.022) * 0.5
        sample = np.tanh((boom * 0.9 + hit) * 1.4)
    else:  # downlifter
        progress = np.linspace(0.0, 1.0, n, dtype=np.float32)
        f = 700.0 * (0.08 ** progress)
        tone = np.sin(TWO_PI * np.cumsum(f, dtype=np.float32) / SR)
        noise_env = np.exp(-progress * 3.0)
        b, a = signal.butter(2, 3500 / (SR / 2), "lowpass")
        noise = signal.lfilter(b, a, noise).astype(np.float32)
        sample = (tone * 0.35 + noise * 0.35) * noise_env

    level = vel * (0.75 if name == "riser" else 0.8)
    gl, gr = _pan_gains(event.get("pan", 0.0))
    bus[i0:i0 + n, 0] += sample[:n] * level * gl
    bus[i0:i0 + n, 1] += sample[:n] * level * gr


# ---------------------------------------------------------------------------
# Bus processing
# ---------------------------------------------------------------------------
def _filter_bus(bus, kind, cutoff, order=2):
    nyq = SR / 2.0
    if kind == "lowpass":
        sos = signal.butter(order, min(0.98, cutoff / nyq), "lowpass", output="sos")
    elif kind == "highpass":
        sos = signal.butter(order, max(0.001, cutoff / nyq), "highpass", output="sos")
    else:
        sos = signal.butter(order, [max(0.001, cutoff[0] / nyq),
                                    min(0.98, cutoff[1] / nyq)], "bandpass", output="sos")
    bus[:, 0] = signal.sosfilt(sos, bus[:, 0]).astype(np.float32)
    bus[:, 1] = signal.sosfilt(sos, bus[:, 1]).astype(np.float32)


def _delay(bus, seconds, mix, cross=True):
    d = int(seconds * SR)
    if d <= 0 or d >= len(bus):
        return
    src_l = bus[:-d, 0].copy()
    src_r = bus[:-d, 1].copy()
    if cross:
        bus[d:, 0] += src_r * mix
        bus[d:, 1] += src_l * mix
    else:
        bus[d:, 0] += src_l * mix
        bus[d:, 1] += src_r * mix


def _sidechain(bus, kicks, depth, recovery=0.13):
    n = len(bus)
    env = np.ones(n, dtype=np.float32)
    win = int(0.5 * SR)
    tt = np.arange(win, dtype=np.float32) / SR
    for t in kicks:
        i0 = int(t * SR)
        if i0 < 0 or i0 >= n:
            continue
        i1 = min(n, i0 + win)
        dip = 1.0 - depth * np.exp(-tt[:i1 - i0] / recovery)
        np.minimum(env[i0:i1], dip, out=env[i0:i1])
    bus[:, 0] *= env
    bus[:, 1] *= env


def _apply_bus_fx(bus, inst):
    if inst == "pad":
        _filter_bus(bus, "highpass", 110)
        _filter_bus(bus, "lowpass", 3600, order=2)
        _delay(bus, 0.375, 0.12, cross=True)
    elif inst == "sub":
        _filter_bus(bus, "lowpass", 120)
    elif inst == "bass":
        _filter_bus(bus, "lowpass", 620)
        _filter_bus(bus, "highpass", 38)
    elif inst == "pluck":
        _filter_bus(bus, "highpass", 220)
        _filter_bus(bus, "lowpass", 6500)
        _delay(bus, 0.246, 0.20, cross=True)
        _delay(bus, 0.369, 0.11, cross=True)
    elif inst == "ep":
        _filter_bus(bus, "lowpass", 4800)
        _delay(bus, 0.307, 0.08, cross=False)
    elif inst == "lead":
        _filter_bus(bus, "highpass", 260)
        _filter_bus(bus, "lowpass", 7600)
        _delay(bus, 0.369, 0.22, cross=True)
    elif inst == "bell":
        _filter_bus(bus, "highpass", 500)
        _delay(bus, 0.492, 0.24, cross=True)
    elif inst == "acid":
        _filter_bus(bus, "highpass", 90)
        _filter_bus(bus, "lowpass", 3000)
        _delay(bus, 0.185, 0.18, cross=True)


def _bus_gain(inst):
    return {
        "pad": 0.95, "sub": 0.30, "bass": 0.66, "pluck": 0.98,
        "ep": 0.88, "lead": 0.92, "bell": 0.66, "acid": 0.62,
    }.get(inst, 0.6)


def _sidechain_depth(inst):
    return {"pad": 0.26, "sub": 0.45, "bass": 0.50, "pluck": 0.30,
            "ep": 0.22, "lead": 0.12, "bell": 0.10, "acid": 0.32}.get(inst, 0.0)


# ---------------------------------------------------------------------------
# Main render
# ---------------------------------------------------------------------------
def synthesize(timeline, out_wav, work_dir=None):
    duration = float(timeline["duration"]) + 2.5
    n = int(duration * SR)
    print(f"[synth] allocating {duration/60:.1f} min stereo master "
          f"({n * 2 * 4 / 1e6:.0f} MB)")
    master = np.zeros((n, 2), dtype=np.float32)
    rng = np.random.default_rng(int(timeline.get("seed", 1)))

    kicks = [d["start"] for d in timeline["drums"] if d["drum"] == "kick"]
    print(f"[synth] drums: {len(timeline['drums'])} hits, {len(kicks)} kicks")
    for event in timeline["drums"]:
        _add_drum(master, event, rng)

    by_inst = {}
    for note in timeline["notes"]:
        by_inst.setdefault(note["inst"], []).append(note)

    for inst in ("sub", "bass", "pad", "pluck", "ep", "lead", "bell", "acid"):
        group = by_inst.get(inst) or []
        if not group:
            continue
        bus = np.zeros((n, 2), dtype=np.float32)
        for k, note in enumerate(group):
            _render_note(bus, note, rng)
            if k and k % 4000 == 0:
                print(f"    {inst}: {k}/{len(group)} notes")
        _apply_bus_fx(bus, inst)
        if inst in ("pad", "bass", "pluck", "ep", "sub", "lead", "bell", "acid"):
            _sidechain(bus, kicks, _sidechain_depth(inst))
        master += bus * _bus_gain(inst)
        del bus
        print(f"[synth] {inst:6s} rendered ({len(group)} notes)")

    # Very quiet pink-noise floor to glue the digital voices together.
    floor = rng.standard_normal(n).astype(np.float32) * 0.0022
    b, a = signal.butter(1, 900 / (SR / 2), "lowpass")
    floor = signal.lfilter(b, a, floor).astype(np.float32)
    master[:, 0] += floor
    master[:, 1] += np.roll(floor, 311)

    peak = float(np.max(np.abs(master))) or 1.0
    print(f"[synth] pre-master peak {peak:.3f}; writing float32")
    master *= min(1.0, 1.15 / peak)

    os.makedirs(work_dir or os.path.dirname(out_wav), exist_ok=True)
    raw = out_wav.replace(".wav", "_dry.wav")
    sf.write(raw, master, SR, subtype="FLOAT")
    del master
    return raw


def master_audio(raw_wav, out_wav, work_dir):
    ir = _ensure_hall(os.path.join(work_dir, "pulse_hall_1.8s.wav"), 1.8)
    processed = out_wav.replace(".wav", "_proc.wav")

    chain = (
        "[0:a]highpass=f=28,lowpass=f=18500,"
        "equalizer=f=70:t=q:w=0.7:g=0.2,"
        "equalizer=f=310:t=q:w=1.0:g=-0.6,"
        "equalizer=f=1500:t=q:w=1.1:g=0.7,"
        "equalizer=f=3200:t=q:w=1.1:g=0.9,"
        "equalizer=f=8200:t=q:w=1.0:g=0.6,"
        "acompressor=threshold=0.24:ratio=2.0:attack=18:release=240:knee=6:makeup=1.15,"
        "aformat=sample_fmts=fltp:channel_layouts=stereo,asplit[dry][conv];"
        "[1:a]aformat=sample_fmts=fltp:channel_layouts=mono[ir];"
        "[conv][ir]afir=dry=1:wet=1:gtype=none:irnorm=-1:irfmt=mono:irlink=1:maxir=3,"
        "volume=0.16[wv];"
        "[dry][wv]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        "stereowiden=delay=13:feedback=0.10:crossfeed=0.16:drymix=0.88,"
        "alimiter=limit=0.95:attack=4:release=70:level=0,"
        "aresample=48000:resampler=soxr:precision=28"
    )
    _run([FFMPEG, "-y", "-v", "error", "-i", raw_wav, "-i", ir,
          "-filter_complex", chain, "-c:a", "pcm_f32le", processed],
         "tone/hall mastering")

    measured = _measure_loudness(processed)
    apply_chain = (
        "loudnorm=I=-14:TP=-1.0:LRA=9"
        f":measured_I={measured['input_i']}:measured_LRA={measured['input_lra']}"
        f":measured_TP={measured['input_tp']}:measured_thresh={measured['input_thresh']}"
        f":offset={measured['target_offset']}:linear=true,"
        "aresample=48000:resampler=soxr:precision=28"
    )
    _run([FFMPEG, "-y", "-v", "error", "-i", processed,
          "-af", apply_chain, "-c:a", "pcm_s24le", out_wav],
         "loudness normalisation")
    print(f"[master] {os.path.basename(out_wav)}: "
          f"{measured['input_i']} LUFS -> -14 LUFS")
    return out_wav


def _ensure_hall(path, seconds):
    if os.path.exists(path):
        return path
    rng = np.random.default_rng(23)
    n = int(seconds * SR)
    t = np.arange(n, dtype=np.float64) / SR
    noise = rng.standard_normal(n)
    k = max(8, int(0.02 * SR))
    low = np.convolve(noise, np.ones(k) / k, mode="same")
    high = noise - low
    ir = low * np.exp(-t * 2.7) * 0.95 + high * np.exp(-t * 6.5) * 0.25
    attack = int(0.03 * SR)
    ir[:attack] *= np.linspace(0.0, 1.0, attack) ** 1.4
    fade = int(0.35 * SR)
    ir[-fade:] *= np.linspace(1.0, 0.0, fade)
    ir /= np.sqrt(np.sum(ir ** 2)) + 1e-12
    import struct
    data = np.asarray(ir, dtype="<f4").tobytes()
    with open(path, "wb") as f:
        f.write(b"RIFF")
        f.write(struct.pack("<I", 36 + len(data)))
        f.write(b"WAVE")
        f.write(b"fmt ")
        f.write(struct.pack("<IHHIIHH", 16, 3, 1, SR, SR * 4, 4, 32))
        f.write(b"data")
        f.write(struct.pack("<I", len(data)))
        f.write(data)
    return path


def _measure_loudness(path):
    import re
    res = _run([FFMPEG, "-hide_banner", "-nostats", "-i", path,
                "-af", "loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json",
                "-f", "null", "-"], "loudness measurement", capture=True)
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", res.stderr, re.S)
    if not match:
        raise RuntimeError("Could not measure loudness:\n" + res.stderr[-1500:])
    return json.loads(match.group(0))


def _run(cmd, label, capture=False):
    import subprocess
    res = subprocess.run(cmd, capture_output=capture, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed during {label}:\n{res.stderr[-2000:]}")
    return res


def render_audio(timeline_path, output_wav, work_dir):
    with open(timeline_path, encoding="utf-8") as f:
        timeline = json.load(f)
    os.makedirs(work_dir, exist_ok=True)
    raw = synthesize(timeline, output_wav, work_dir)
    master_audio(raw, output_wav, work_dir)
    if not os.getenv("KEEP_STEMS", "").lower() in ("1", "true", "yes"):
        for path in (raw, output_wav.replace(".wav", "_proc.wav")):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass
    return output_wav
