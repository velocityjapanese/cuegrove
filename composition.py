"""Seeded electronic composer for CueGrove.

Produces one continuous DJ set: 6 movements per ~15 minutes, each movement
assigned to deck A or B. The output is a timeline JSON that drives both the
custom synth engine and the console renderer.
"""
import json
import math
import os
import random

from config import (CONSOLE_STYLES, FPS, OUTPUT_DIR, PALETTE_ORDER,
                    STYLE_ORDER, STYLE_PALETTES)

TONIC_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5,
    "F#": 6, "Gb": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11,
}

MODES = {
    "aeolian": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "ionian": [0, 2, 4, 5, 7, 9, 11],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
}

ROLE_DEFS = {
    "opening":   {"energy": 0.34, "weight": 0.13, "bpm": -1},
    "build":     {"energy": 0.58, "weight": 0.17, "bpm": 0},
    "groove":    {"energy": 0.78, "weight": 0.20, "bpm": 1},
    "interlude": {"energy": 0.32, "weight": 0.11, "bpm": -3},
    "breakdown": {"energy": 0.42, "weight": 0.13, "bpm": -2},
    "drop":      {"energy": 1.00, "weight": 0.20, "bpm": 2},
    "peak":      {"energy": 1.08, "weight": 0.18, "bpm": 3},
    "outro":     {"energy": 0.30, "weight": 0.11, "bpm": -1},
}

ROLE_TEMPLATES = [
    ["opening", "build", "groove", "breakdown", "drop", "outro"],
    ["opening", "groove", "build", "drop", "breakdown", "peak", "outro"],
    ["opening", "build", "peak", "breakdown", "drop", "outro"],
    ["opening", "groove", "interlude", "drop", "breakdown", "peak", "outro"],
    ["opening", "build", "groove", "drop", "interlude", "peak", "outro"],
]

SECTION_LABELS = {
    "opening": "Opening", "build": "Build", "groove": "Groove",
    "interlude": "Interlude", "breakdown": "Breakdown", "drop": "Drop",
    "peak": "Peak Time", "outro": "Outro",
}

CONSOLE_LAYOUTS = {
    "club": "Club Standard",
    "rotary": "Rotary Booth",
    "vinyl": "Vinyl Booth",
}
LAYOUT_WEIGHTS = [5, 3, 2]

# ---------------------------------------------------------------------------
# Subgenres. The seed picks one per set; every one has its own tempo range,
# drum grammar, bass articulation, chord rhythm and swing.
# ---------------------------------------------------------------------------
SUBGENRES = {
    "melodic_house": {
        "label": "Melodic House", "bpm": (120, 124), "swing": 0.0,
        "groove": "four", "bass": "offbeat_roll", "chord_bars": 1,
        "lead": 1.0, "acid": 0.0, "pad_ninth": 0.35,
        "modes": [("aeolian", 5), ("dorian", 4), ("ionian", 1)],
    },
    "deep_house": {
        "label": "Deep House", "bpm": (116, 122), "swing": 0.006,
        "groove": "deep", "bass": "offbeat", "chord_bars": 1,
        "lead": 0.8, "acid": 0.0, "pad_ninth": 0.25,
        "modes": [("aeolian", 5), ("dorian", 5)],
    },
    "progressive": {
        "label": "Progressive House", "bpm": (122, 126), "swing": 0.0,
        "groove": "four", "bass": "rolling", "chord_bars": 2,
        "lead": 0.9, "acid": 0.0, "pad_ninth": 0.4,
        "modes": [("dorian", 5), ("aeolian", 4), ("ionian", 1)],
    },
    "lofi_house": {
        "label": "Lo-Fi House", "bpm": (108, 114), "swing": 0.022,
        "groove": "lofi", "bass": "offbeat", "chord_bars": 2,
        "lead": 0.6, "acid": 0.0, "pad_ninth": 0.5,
        "modes": [("aeolian", 5), ("dorian", 4), ("ionian", 1)],
    },
    "garage": {
        "label": "Future Garage", "bpm": (128, 134), "swing": 0.028,
        "groove": "garage", "bass": "garage", "chord_bars": 2,
        "lead": 0.7, "acid": 0.0, "pad_ninth": 0.45,
        "modes": [("aeolian", 7), ("dorian", 3)],
    },
    "techno": {
        "label": "Melodic Techno", "bpm": (126, 132), "swing": 0.0,
        "groove": "techno", "bass": "driving", "chord_bars": 1,
        "lead": 0.55, "acid": 0.35, "pad_ninth": 0.2,
        "modes": [("dorian", 5), ("aeolian", 5)],
    },
    "breakbeat": {
        "label": "Progressive Breaks", "bpm": (120, 126), "swing": 0.012,
        "groove": "breakbeat", "bass": "breakbeat", "chord_bars": 2,
        "lead": 0.7, "acid": 0.1, "pad_ninth": 0.4,
        "modes": [("dorian", 5), ("aeolian", 5)],
    },
    "electro": {
        "label": "Electro House", "bpm": (118, 124), "swing": 0.0,
        "groove": "electro", "bass": "electro", "chord_bars": 1,
        "lead": 0.8, "acid": 0.2, "pad_ninth": 0.25,
        "modes": [("aeolian", 5), ("dorian", 4), ("lydian", 1)],
    },
}
SUBGENRE_WEIGHTS = [24, 20, 14, 10, 9, 8, 8, 7]

# 16th-note drum grammars. Kick/clap/snare are on-grid; 16th shuffles are
# delayed by the subgenre's swing value.
GROOVES = {
    "four": {
        "kick": [0, 4, 8, 12], "clap": [4, 12], "snare": [],
        "hat": [2, 6, 10, 14], "open": [6, 14], "rim": [7, 15],
    },
    "deep": {
        "kick": [0, 4, 8, 12], "clap": [4, 12], "snare": [],
        "hat": [2, 6, 10, 14], "open": [14], "rim": [7],
    },
    "lofi": {
        "kick": [0, 4, 8, 12], "clap": [4, 12], "snare": [14],
        "hat": [2, 6, 10, 14], "open": [14], "rim": [15],
    },
    "garage": {
        "kick": [0, 3, 4, 7, 8, 10, 12], "clap": [4, 12], "snare": [14],
        "hat": [0, 2, 3, 6, 8, 10, 11, 14], "open": [6], "rim": [5, 13],
    },
    "techno": {
        "kick": [0, 4, 8, 12], "clap": [4, 12], "snare": [],
        "hat": [2, 6, 10, 14], "open": [14], "rim": [7, 15],
    },
    "breakbeat": {
        "kick": [0, 3, 6, 8, 11, 14], "clap": [4, 12], "snare": [7, 15],
        "hat": [0, 2, 4, 6, 8, 10, 12, 14], "open": [6, 14], "rim": [5, 13],
    },
    "electro": {
        "kick": [0, 3, 7, 8, 11, 14], "clap": [4, 12], "snare": [],
        "hat": [2, 6, 10, 14], "open": [14], "rim": [5, 13],
    },
}

BASS_PATTERNS = {
    "offbeat": [2, 6, 10, 14],
    "offbeat_roll": [2, 3, 6, 7, 10, 11, 14, 15],
    "rolling": [0, 2, 3, 6, 8, 10, 11, 14],
    "garage": [0, 3, 6, 10, 11, 14],
    "driving": [0, 2, 4, 6, 8, 10, 12, 14],
    "breakbeat": [0, 3, 6, 8, 11, 14],
    "electro": [0, 3, 7, 10, 11, 14],
}

PLUCK_PATTERNS = {
    "four": [2, 6, 10, 14],
    "deep": [2, 6, 10, 14],
    "lofi": [0, 3, 6, 10, 12, 14],
    "garage": [2, 5, 8, 11, 14],
    "techno": [0, 2, 4, 6, 8, 10, 12, 14],
    "breakbeat": [0, 3, 6, 10, 12, 14],
    "electro": [2, 4, 7, 10, 12, 14],
}

MINOR_TRANSITIONS = {
    0: [5, 3, 4, 6], 5: [3, 4, 0, 6], 3: [4, 0, 5, 2],
    4: [0, 5, 3, 6], 6: [0, 3, 4, 5], 2: [5, 4, 0, 6],
    1: [4, 0, 5, 3],
}
MAJOR_TRANSITIONS = {
    0: [5, 3, 4, 6], 5: [3, 4, 0, 1], 3: [4, 0, 5, 1],
    4: [0, 5, 3, 1], 6: [0, 3, 4, 5], 2: [5, 4, 0, 1],
    1: [4, 0, 5, 3],
}

TITLE_A = [
    "Neon", "Velvet", "Midnight", "Silver", "Chrome", "Golden", "Electric",
    "Lunar", "Crystal", "Scarlet", "Violet", "Ocean", "Static", "Amber",
    "Glass", "Solar", "Polar", "Satin", "Cosmic", "Tidal", "Ivory", "Nova",
    "Hidden", "Fading", "Burning", "Endless", "Distant", "Paris", "Tokyo",
]
TITLE_B = [
    "District", "Horizon", "Transit", "Circuit", "Avenue", "Current",
    "Skyline", "Mirage", "Garden", "Reverie", "Pulse", "Drive", "Empire",
    "Waves", "Lights", "Rooms", "Motion", "Rivers", "Arcade", "Silhouette",
    "Fever", "Sequence", "Bloom", "Signal", "Voyage", "Terrace", "Daydream",
]
TITLE_C = [
    "After Hours", "Slow Motion", "Night Shift", "Open Skies", "Low Tide",
    "Soft Focus", "Neon Rain", "First Light", "Blue Hour", "Gold Dust",
]

SET_A = ["Afterglow", "Nightfall", "Neon", "Midnight", "Golden Hour",
         "Silver", "Velvet", "Chrome", "Aurora", "Electric", "Tidal", "Lucid"]
SET_B = ["Sessions", "Transmissions", "Nights", "Motions", "Currents",
         "Horizons", "Rituals", "Departures", "Drives", "Frequencies"]

KEY_OFFSETS = [0, 7, 5, 3, 10, 8, 0, 5, 2, 7, 3, 10, 0, 8, 5, 3]


def _scale_pitch(tonic, intervals, degree, octave):
    return tonic + 12 * (octave + 1) + intervals[degree % 7] + 12 * (degree // 7)


def _scale_pitches(tonic, intervals, lo, hi):
    out = []
    for octave in range(1, 8):
        for d in range(7):
            p = _scale_pitch(tonic, intervals, d, octave)
            if lo <= p <= hi:
                out.append(p)
    return sorted(set(out))


def _nearest(values, target):
    return min(values, key=lambda v: abs(v - target))


def _chord_tones(tonic, intervals, degree, octave=3, seventh=True, ninth=False):
    count = 4 if seventh else 3
    tones = []
    for k in range(count):
        tones.append(_scale_pitch(tonic, intervals, degree + 2 * k, octave))
    if ninth:
        tones.append(_scale_pitch(tonic, intervals, degree + 8, octave))
    return tones


def _voice_lead(prev, chord, lo=45, hi=79):
    """Shift chord octaves to sit close to the previous voicing."""
    if not prev:
        return [min(hi, max(lo, p)) for p in chord]
    out = []
    for p in chord:
        choice = p
        best = abs(p - prev[len(out) % len(prev)])
        for shift in (-24, -12, 0, 12, 24):
            q = p + shift
            if lo <= q <= hi and abs(q - prev[len(out) % len(prev)]) < best:
                best = abs(q - prev[len(out) % len(prev)])
                choice = q
        out.append(choice)
    return out


def _make_lead_motif(rng):
    """A breathable 4-bar vocal-ish phrase: (beat, duration, degree)."""
    rhythms = [
        [(0, 1.5), (1.5, 0.75), (2.5, 1.5), (4, 1.0), (5, 1.5), (6.5, 1.25)],
        [(0, 2.0), (2, 1.0), (3.25, 0.75), (4.5, 1.5), (6, 0.75), (7, 1.0)],
        [(0, 1.0), (1, 1.0), (2, 2.0), (4, 0.75), (4.75, 0.75), (5.5, 1.0), (7, 0.75)],
        [(0, 0.75), (0.75, 0.75), (1.5, 2.25), (4, 1.5), (5.5, 0.5), (6, 1.5)],
        [(0, 2.0), (2.5, 0.5), (3, 1.0), (4.5, 2.0), (6.5, 1.0)],
        [(0, 1.75), (2, 0.75), (3, 0.75), (4, 1.0), (5, 1.5), (7, 0.75)],
    ]
    rhythm = rng.choice(rhythms)
    contour = rng.choice([
        [0, 2, 1, 4, 3, 1, 0, -2],
        [0, 4, 3, 1, 2, 0, 4, 2],
        [0, 1, 2, 4, 2, 3, 1, 0],
        [4, 3, 2, 0, 1, 2, 4, 3],
        [0, 3, 4, 2, 1, 0, 2, -1],
        [2, 4, 3, 0, 1, 3, 4, 2],
    ])
    return [(beat, dur, contour[i % len(contour)])
            for i, (beat, dur) in enumerate(rhythm)]


def _make_progression(rng, mode_name, length=4):
    """Generate a functional progression instead of picking from a short list."""
    if mode_name == "ionian" or mode_name == "lydian":
        table = MAJOR_TRANSITIONS
    else:
        table = MINOR_TRANSITIONS
    prog = [0]
    for i in range(1, length):
        choices = table.get(prog[-1], [0, 3, 4, 5])
        weights = [1.0 + (0.6 if d in (3, 4, 5) else 0.0) for d in choices]
        if prog[-1] in choices:
            weights[choices.index(prog[-1])] *= 0.15
        nxt = rng.choices(choices, weights=weights)[0]
        prog.append(nxt)
    if length >= 4 and rng.random() < 0.55:
        prog[-1] = 0
    return prog


def _make_track_title(rng, avoid):
    avoid = set(avoid)
    for _ in range(80):
        roll = rng.random()
        if roll < 0.72:
            title = f"{rng.choice(TITLE_A)} {rng.choice(TITLE_B)}"
        else:
            title = f"{rng.choice(TITLE_A)} {rng.choice(TITLE_C)}"
        if title not in avoid:
            avoid.add(title)
            return title, avoid
    return f"{rng.choice(TITLE_A)} {rng.choice(TITLE_B)} {rng.randrange(2, 99)}", avoid


def _make_set_title(rng, avoid):
    avoid = set(avoid)
    for _ in range(40):
        title = f"{rng.choice(SET_A)} {rng.choice(SET_B)}"
        if title not in avoid:
            return title
    return f"{rng.choice(SET_A)} {rng.choice(SET_B)} Vol. {rng.randrange(2, 9)}"


def _band_for(role):
    return {
        "opening": [0.30, 0.34, 0.38, 0.42, 0.44, 0.46],
        "build": [0.48, 0.52, 0.56, 0.60, 0.64, 0.68],
        "groove": [0.72, 0.74, 0.76, 0.78, 0.80, 0.82],
        "interlude": [0.34, 0.32, 0.36, 0.40, 0.46, 0.52],
        "breakdown": [0.52, 0.46, 0.40, 0.42, 0.50, 0.62],
        "drop": [0.92, 0.96, 1.00, 1.00, 0.98, 0.95],
        "peak": [0.96, 1.00, 1.05, 1.05, 1.02, 0.98],
        "outro": [0.44, 0.40, 0.36, 0.32, 0.28, 0.26],
    }[role]


def _add_note(notes, start, dur, pitch, vel, inst, pan=0.0):
    if dur <= 0.02:
        return
    notes.append({
        "start": round(start, 4), "end": round(start + dur, 4),
        "pitch": int(pitch), "vel": int(max(8, min(127, vel))),
        "inst": inst, "pan": round(max(-0.85, min(0.85, pan)), 3),
    })


def _add_drum(drums, start, name, vel=100, pan=0.0, dur=0.0):
    drums.append({
        "start": round(start, 4), "drum": name,
        "vel": int(max(10, min(127, vel))), "pan": round(pan, 3),
        "dur": round(dur, 4),
    })


def _build_plan(rng, target_minutes, console_style=None, subgenre=None,
                console_layout=None):
    cycles = max(1, int(round(target_minutes / 15.0)))
    role_seq = []
    for _ in range(cycles):
        role_seq.extend(rng.choice(ROLE_TEMPLATES))
    total_sec = target_minutes * 60.0
    weights = [ROLE_DEFS[r]["weight"] for r in role_seq]
    wsum = sum(weights)
    weights = [w / wsum for w in weights]

    sub_key = subgenre if subgenre in SUBGENRES else rng.choices(
        list(SUBGENRES), weights=SUBGENRE_WEIGHTS)[0]
    sub = SUBGENRES[sub_key]
    daily_styles = ["noir_copper", "bone_burgundy", "graphite_ice",
                    "studio", "retro"]
    style_key = (console_style if console_style in STYLE_ORDER
                 else rng.choices(daily_styles, weights=[4, 3, 3, 1, 1])[0])
    layout_key = (console_layout if console_layout in CONSOLE_LAYOUTS
                  else rng.choices(list(CONSOLE_LAYOUTS), weights=LAYOUT_WEIGHTS)[0])

    tonic_name = rng.choice(["A", "D", "E", "F", "G", "Bb", "C", "B"])
    tonic = TONIC_PC[tonic_name]
    mode = rng.choices([m for m, _ in sub["modes"]],
                       weights=[w for _, w in sub["modes"]])[0]

    palettes = []
    palette_pool = STYLE_PALETTES.get(style_key, PALETTE_ORDER)
    for _ in range(cycles):
        order = list(palette_pool)
        rng.shuffle(order)
        palettes.extend(order)
    while len(palettes) < len(role_seq):
        order = list(palette_pool)
        rng.shuffle(order)
        palettes.extend(order)

    titles = []
    used = set()
    for _ in role_seq:
        title, used = _make_track_title(rng, used)
        titles.append(title)

    sections = []
    for i, role_name in enumerate(role_seq):
        role = ROLE_DEFS[role_name]
        bpm = max(100, min(138, rng.randint(*sub["bpm"]) + role["bpm"]))
        bar_sec = 4 * 60.0 / bpm
        target = total_sec * weights[i]
        bars = max(16, int(round(target / bar_sec / 8.0)) * 8)
        sec_tonic = (tonic + KEY_OFFSETS[i % len(KEY_OFFSETS)]) % 12
        if i == 0:
            sec_tonic = tonic
        sec_mode = mode
        if i > 0 and rng.random() < 0.25:
            sec_mode = rng.choice(["aeolian", "dorian", "ionian"])
        intervals = MODES[sec_mode]
        prog = _make_progression(rng, sec_mode, rng.choice([4, 4, 4, 8]))
        sections.append({
            "index": i, "role": role_name, "bars": bars, "bpm": bpm,
            "tonic": sec_tonic, "mode": sec_mode, "intervals": intervals,
            "prog": prog, "palette": palettes[i],
            "energy": role["energy"], "title": titles[i],
            "key_name": f"{_pc_name(sec_tonic)} {sec_mode}",
            "subgenre": sub_key, "console_style": style_key,
            "console_layout": layout_key,
        })

    # Keep the total duration honest: absorb rounding drift in the outro.
    total_bars_sec = sum(s["bars"] * 4 * 60.0 / s["bpm"] for s in sections)
    drift = total_sec - total_bars_sec
    last = sections[-1]
    last_bar_sec = 4 * 60.0 / last["bpm"]
    adjust = int(round(drift / last_bar_sec / 8.0)) * 8
    if abs(adjust) >= 8:
        last["bars"] = max(16, last["bars"] + adjust)

    return tonic_name, mode, sections, sub_key, style_key, layout_key


def _pc_name(pc):
    names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    return names[pc % 12]


def _role_layers(role, bar, bars, energy):
    """Which musical layers are alive in this bar."""
    p = bar / max(1, bars)
    if role == "opening":
        return {
            "kick": True, "clap": bar >= 16, "hat": bar >= 4, "openhat": bar >= 8,
            "shaker": True, "bass": bar >= 8, "pad": True,
            "pluck": bar >= 24, "ep": False, "lead": False, "bell": False,
        }
    if role == "build":
        return {
            "kick": True, "clap": True, "hat": True, "openhat": True,
            "shaker": True, "bass": True, "pad": True, "pluck": True,
            "ep": bar >= 8, "lead": p > 0.62, "bell": False,
        }
    if role == "groove":
        return {
            "kick": True, "clap": True, "hat": True, "openhat": True,
            "shaker": True, "bass": True, "pad": True, "pluck": True,
            "ep": True, "lead": True, "bell": False,
        }
    if role == "interlude":
        return {
            "kick": False, "clap": False, "hat": p > 0.45, "openhat": False,
            "shaker": p > 0.35, "bass": False, "pad": True,
            "pluck": True, "ep": False, "lead": True, "bell": True,
        }
    if role == "breakdown":
        kick = bar >= max(8, int(bars * 0.55))
        return {
            "kick": kick, "clap": bar >= max(12, int(bars * 0.65)),
            "hat": bar >= 4, "openhat": kick, "shaker": bar >= 4,
            "bass": bar >= max(8, int(bars * 0.45)), "pad": True,
            "pluck": True, "ep": True, "lead": True, "bell": True,
        }
    if role in ("drop", "peak"):
        return {
            "kick": True, "clap": True, "hat": True, "openhat": True,
            "shaker": True, "bass": True, "pad": True, "pluck": True,
            "ep": True, "lead": True, "bell": p > 0.5,
            "acid": True,
        }
    # outro
    return {
        "kick": True, "clap": p < 0.55, "hat": True, "openhat": p < 0.65,
        "shaker": p < 0.7, "bass": True, "pad": True,
        "pluck": p < 0.5, "ep": p < 0.4, "lead": False, "bell": False,
    }


def _generate_section(section, rng, notes, drums, section_start, global_offset):
    tonic = section["tonic"]
    intervals = section["intervals"]
    bpm = section["bpm"]
    spb = 60.0 / bpm
    bars = section["bars"]
    role = section["role"]
    prog = section["prog"]
    energy = section["energy"]
    bands = _band_for(role)
    sub = SUBGENRES.get(section.get("subgenre", "melodic_house"),
                        SUBGENRES["melodic_house"])
    groove = GROOVES[sub["groove"]]
    swing = sub["swing"]
    bass_pattern = BASS_PATTERNS[sub["bass"]]
    chord_bars = sub["chord_bars"]
    if role in ("breakdown", "outro", "interlude"):
        chord_bars = 2
    pad_ninth = rng.random() < sub["pad_ninth"]

    def step_time(step, swung=True):
        t = step * spb / 4.0
        if swung and swing and step % 2 == 1:
            t += swing * spb
        return t

    lead_motif = _make_lead_motif(rng)
    lead_transpose = rng.choice([0, 2, -2, 3])
    prev_voicing = None
    next_voicing = None

    for bar in range(bars):
        layers = _role_layers(role, bar, bars, energy)
        e = bands[min(len(bands) - 1, int(bar / max(1, bars) * len(bands)))]
        bar_beat = bar * 4
        bar_sec = section_start + bar_beat * spb

        # ---- harmony ----
        chord_deg = prog[(bar // chord_bars) % len(prog)]
        if role == "outro" and bar >= bars - 2:
            chord_deg = 0       # resolve the set onto the tonic
        chord_changed = (bar % chord_bars == 0) or next_voicing is None
        if chord_changed:
            prev_voicing = next_voicing
            next_voicing = _voice_lead(
                prev_voicing, _chord_tones(tonic, intervals, chord_deg, 3,
                                           seventh=True, ninth=pad_ninth), 45, 76)
            chord_end = min(bars, bar + chord_bars)
            pad_len = (chord_end - bar) * 4 * spb * 0.99
            for j, p in enumerate(next_voicing):
                pan = (-0.45, 0.45, -0.25, 0.25, 0.0)[j % 5]
                vel = 40 + e * 30 + rng.randint(-3, 3)
                if role == "breakdown":
                    vel += 5
                _add_note(notes, bar_sec, pad_len, p, vel, "pad", pan)
            if role in ("interlude", "breakdown"):
                sub_pitch = next_voicing[0] - 12
                while sub_pitch < 28:
                    sub_pitch += 12
                while sub_pitch > 43:
                    sub_pitch -= 12
                _add_note(notes, bar_sec, pad_len * 0.94, sub_pitch,
                          24 + e * 10, "sub", 0.0)

        # ---- bass ----
        root = 12 * 2 + tonic
        while root < 33:
            root += 12
        while root > 45:
            root -= 12
        if layers["bass"]:
            pattern = list(bass_pattern)
            if role in ("breakdown", "interlude"):
                pattern = [2, 6, 10, 14]
            if role == "opening" and bar < 16:
                pattern = [2, 10]
            for si, step in enumerate(pattern):
                pitch = root
                if step in (14, 15) and bar % 4 == 3:
                    pitch = root + 12
                elif si % 4 == 3 and rng.random() < 0.30:
                    pitch = root + 7
                elif sub["bass"] in ("driving", "electro") and si % 2 == 1:
                    pitch = root + (12 if bar % 2 else 0)
                if role == "breakdown" and bar % 4 == 0 and step != 2:
                    continue
                vel = 52 + e * 30 + (8 if step in (2, 10) else 0) + rng.randint(-3, 3)
                dur = (0.15 if role in ("drop", "peak", "build") else 0.22) + spb * 0.05
                _add_note(notes, bar_sec + step_time(step), dur, pitch,
                          vel, "bass", 0.0)

        # ---- acid line ----
        if (sub["acid"] > 0 and layers.get("acid") and layers["bass"]
                and rng.random() < sub["acid"]):
            acid_steps = [0, 2, 3, 6, 8, 10, 11, 14]
            acid_degrees = [0, 0, 2, 4, 0, 6, 4, 2, 7, 4]
            for step in acid_steps:
                deg = rng.choice(acid_degrees)
                pitch = _scale_pitch(tonic, intervals, deg, 2)
                while pitch < 36:
                    pitch += 12
                while pitch > 64:
                    pitch -= 12
                _add_note(notes, bar_sec + step_time(step),
                          0.11 + spb * 0.03, pitch,
                          38 + e * 28 + rng.randint(-4, 4), "acid",
                          pan=rng.uniform(-0.2, 0.2))

        # ---- drums ----
        if layers["kick"]:
            for step in groove["kick"]:
                _add_drum(drums, bar_sec + step * spb / 4.0, "kick",
                          96 + (7 if step == 0 else 0) + rng.randint(-2, 2))
        if layers["clap"]:
            for step in groove["clap"]:
                _add_drum(drums, bar_sec + step * spb / 4.0, "clap",
                          72 + e * 18 + rng.randint(-3, 3), pan=0.05)
        if layers["clap"] and groove["snare"]:
            for step in groove["snare"]:
                _add_drum(drums, bar_sec + step * spb / 4.0, "snare",
                          58 + e * 20 + rng.randint(-3, 3), pan=-0.12)
        if layers["hat"]:
            for step in groove["hat"]:
                _add_drum(drums, bar_sec + step_time(step), "hat",
                          58 + e * 24 + rng.randint(-4, 4),
                          pan=0.22 if step % 8 == 2 else -0.18)
            if role in ("drop", "peak", "groove") and e > 0.68:
                for step in (1, 3, 5, 7, 9, 11, 13, 15):
                    if step in groove["hat"]:
                        continue
                    _add_drum(drums, bar_sec + step_time(step), "hat",
                              28 + e * 13 + rng.randint(-3, 3),
                              pan=0.35 if step % 4 else -0.35)
        if layers["openhat"]:
            for step in groove["open"]:
                if bar % 2 == 1 or sub["groove"] == "techno":
                    _add_drum(drums, bar_sec + step_time(step), "openhat",
                              52 + e * 20, pan=-0.12)
        if layers["shaker"]:
            for step in range(16):
                if step in (0, 4, 8, 12) and role not in ("breakdown", "interlude"):
                    continue
                vel = 22 + e * 16 + (10 if step % 4 == 2 else 0) + rng.randint(-4, 4)
                _add_drum(drums, bar_sec + step_time(step), "shaker", vel,
                          pan=0.5 if step % 2 else -0.5)
        if layers["clap"] and groove["rim"] and bar % 2 == 1:
            for step in groove["rim"]:
                _add_drum(drums, bar_sec + step_time(step), "rim",
                          34 + e * 18 + rng.randint(-3, 3), pan=0.3)
        if role == "interlude" and bar % 2 == 0:
            _add_drum(drums, bar_sec, "kick", 48 + e * 10)
            _add_drum(drums, bar_sec + 2 * spb, "kick", 40 + e * 8)

        # ---- pluck / arp ----
        if layers["pluck"]:
            chord = _chord_tones(tonic, intervals, chord_deg, 4, seventh=True, ninth=True)
            pool = sorted(set(chord + [p + 12 for p in chord if p + 12 <= 92]))
            if role in ("breakdown", "interlude"):
                steps = [0, 2, 4, 6, 8, 10, 12, 14]
                base_vel = 36 + e * 18
            elif role in ("drop", "peak", "groove") and e > 0.7:
                steps = PLUCK_PATTERNS[sub["groove"]]
                base_vel = 44 + e * 24
            else:
                steps = PLUCK_PATTERNS[sub["groove"]]
                base_vel = 40 + e * 18
            direction = 1 if (bar // 2) % 2 == 0 else -1
            for si, step in enumerate(steps):
                if role == "opening" and bar < 24:
                    continue
                idx = (si * direction + bar) % len(pool)
                pitch = pool[idx]
                if role == "breakdown" and si % 3 == 0:
                    pitch += 12
                vel = base_vel + (8 if step in (0, 8) else 0) + rng.randint(-4, 4)
                _add_note(notes, bar_sec + step_time(step),
                          0.16 + spb * 0.06, pitch, vel, "pluck",
                          pan=0.35 if si % 2 else -0.35)

        # ---- electric-piano stabs ----
        if layers["ep"]:
            chord = _chord_tones(tonic, intervals, chord_deg, 3, seventh=False)
            stab_steps = (2, 6, 10, 14) if role in ("drop", "peak") and e > 0.9 else (6, 14)
            for step in stab_steps:
                if rng.random() < 0.20:
                    continue
                for j, p in enumerate(chord[:3]):
                    _add_note(notes, bar_sec + step_time(step),
                              0.32 + spb * 0.10, p + 12,
                              34 + e * 26 + rng.randint(-4, 4), "ep",
                              pan=(-0.3, 0.0, 0.3)[j % 3])

        # ---- lead motif ----
        # A statement/response pair in full-energy sections, and a single
        # statement in breakdowns. Keeping the last four bars of each block
        # open gives the arpeggio room to breathe.
        play_lead = bar % 8 == 4
        if role in ("groove", "drop", "peak") and energy > 0.7 and bar % 8 == 0:
            play_lead = True
        if layers["lead"] and play_lead:
            transpose = lead_transpose if (bar // 8) % 2 else 0
            if bar % 8 == 0:
                transpose = 0
            for beat, dur, degree in lead_motif:
                t = bar_sec + beat * spb
                deg = degree + transpose
                pitch = _scale_pitch(tonic, intervals, deg, 5)
                if pitch < 60:
                    pitch += 12
                if pitch > 88:
                    pitch -= 12
                _add_note(notes, t, dur * spb * 1.08, pitch,
                          54 + e * 28 + rng.randint(-4, 4), "lead",
                          pan=rng.uniform(-0.15, 0.15))

        # ---- bell accents ----
        if layers["bell"] and bar % 4 in (0, 2):
            chord = _chord_tones(tonic, intervals, chord_deg, 5, seventh=False)
            for j, p in enumerate(chord[:2]):
                _add_note(notes, bar_sec + (1 + j * 2) * spb,
                          1.2 * spb, p, 34 + e * 16, "bell",
                          pan=-0.4 if j else 0.4)

        # ---- fills / transitions ----
        if bar == bars - 1:
            for k, step in enumerate([8, 10, 11, 12, 13, 14, 15]):
                _add_drum(drums, bar_sec + step * spb / 4.0, "rim",
                          42 + k * 9, pan=0.15)
        if bar % 16 == 0 and role in ("drop", "peak", "groove", "build") and bar > 0:
            _add_drum(drums, bar_sec, "crash", 54 + e * 20, pan=0.25)

    # Section-level transitions and texture
    if role in ("build", "breakdown", "interlude"):
        riser_start = section_start + max(0, bars - 8) * 4 * spb
        riser_dur = min(8 * 4 * spb, 24.0)
        _add_drum(drums, riser_start, "riser", 88 + (8 if role == "build" else 0),
                  dur=riser_dur)
    if role in ("drop", "peak"):
        _add_drum(drums, section_start, "impact", 108 if role == "drop" else 116, dur=1.8)
        _add_drum(drums, section_start, "crash", 88, pan=0.3)
        down_start = section_start + (bars - 2) * 4 * spb
        _add_drum(drums, down_start, "downlifter", 72, dur=4 * spb)
    if role == "opening":
        _add_drum(drums, section_start, "impact", 54, dur=1.3)
    if role == "outro":
        _add_drum(drums, section_start + (bars - 1) * 4 * spb, "downlifter",
                  46, dur=4 * spb)


def compose(target_minutes=15, seed=None, output_dir=None, base_name=None,
            avoid_titles=(), console_style=None, subgenre=None,
            console_layout=None):
    if seed is None:
        seed = random.SystemRandom().randrange(1, 2 ** 31)
    rng = random.Random(seed)
    output_dir = output_dir or OUTPUT_DIR
    os.makedirs(output_dir, exist_ok=True)
    base_name = base_name or f"cuegrove_{seed}"

    tonic_name, mode, sections, sub_key, style_key, layout_key = _build_plan(
        rng, target_minutes, console_style=console_style, subgenre=subgenre,
        console_layout=console_layout)
    set_title = _make_set_title(rng, avoid_titles)
    base_bpm = int(round(sum(s["bpm"] for s in sections) / len(sections)))

    notes, drums = [], []
    cursor = 0.0
    timeline_sections = []
    chapters = []
    for i, sec in enumerate(sections):
        _generate_section(sec, rng, notes, drums, cursor, 0.0)
        sec_sec = sec["bars"] * 4 * 60.0 / sec["bpm"]
        end = cursor + sec_sec
        start_frame = round(cursor * FPS)
        end_frame = round(end * FPS)
        deck = "A" if i % 2 == 0 else "B"
        nxt = sections[i + 1] if i + 1 < len(sections) else None
        timeline_sections.append({
            "index": i,
            "name": f"{i + 1:02d} · {sec['title']}",
            "title": sec["title"],
            "role": sec["role"],
            "role_label": SECTION_LABELS[sec["role"]],
            "start": round(cursor, 4),
            "end": round(end, 4),
            "start_frame": start_frame,
            "frames": end_frame - start_frame,
            "bpm": sec["bpm"],
            "palette": sec["palette"],
            "energy": sec["energy"],
            "key": sec["key_name"],
            "deck": deck,
            "next_title": nxt["title"] if nxt else "Set Complete",
            "next_key": nxt["key_name"] if nxt else "END OF SET",
            "next_bpm": nxt["bpm"] if nxt else sec["bpm"],
            "next_deck": ("B" if deck == "A" else "A") if nxt else deck,
        })
        chapters.append({
            "time": _mmss(cursor),
            "title": f"{i + 1:02d} · {sec['title']} — {sec['key_name']}",
        })
        cursor = end

    total_sec = cursor
    notes.sort(key=lambda n: (n["start"], n["pitch"]))
    drums.sort(key=lambda d: d["start"])
    for n in notes:
        n["end"] = max(n["end"], n["start"] + 0.03)

    timeline = {
        "version": 1,
        "seed": seed,
        "title": set_title,
        "channel": "CueGrove",
        "key": f"{tonic_name} {mode}",
        "base_bpm": base_bpm,
        "subgenre": sub_key,
        "subgenre_label": SUBGENRES[sub_key]["label"],
        "console_style": style_key,
        "console_style_label": CONSOLE_STYLES[style_key]["label"],
        "console_layout": layout_key,
        "console_layout_label": CONSOLE_LAYOUTS[layout_key],
        "duration": round(total_sec, 3),
        "fps": FPS,
        "sections": timeline_sections,
        "notes": notes,
        "drums": drums,
    }
    timeline_path = os.path.join(output_dir, f"{base_name}_timeline.json")
    with open(timeline_path, "w", encoding="utf-8") as f:
        json.dump(timeline, f, separators=(",", ":"))

    print(f"[compose] seed={seed}  {set_title}  "
          f"({SUBGENRES[sub_key]['label']} · {CONSOLE_STYLES[style_key]['label']} "
          f"{CONSOLE_LAYOUTS[layout_key]} · {len(sections)} movements, "
          f"{len(notes)} notes, {len(drums)} drum hits, {total_sec/60:.1f} min)")

    return {
        "seed": seed,
        "title": set_title,
        "key": timeline["key"],
        "duration": total_sec,
        "subgenre": sub_key,
        "subgenre_label": SUBGENRES[sub_key]["label"],
        "console_style": style_key,
        "console_style_label": CONSOLE_STYLES[style_key]["label"],
        "console_layout": layout_key,
        "console_layout_label": CONSOLE_LAYOUTS[layout_key],
        "timeline_path": timeline_path,
        "chapters": chapters,
        "sections": timeline_sections,
    }


def _mmss(seconds):
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


if __name__ == "__main__":
    import sys
    mins = 3
    sd = None
    style = None
    sub = None
    layout = None
    if "--minutes" in sys.argv:
        mins = int(sys.argv[sys.argv.index("--minutes") + 1])
    if "--seed" in sys.argv:
        sd = int(sys.argv[sys.argv.index("--seed") + 1])
    if "--style" in sys.argv:
        style = sys.argv[sys.argv.index("--style") + 1]
    if "--subgenre" in sys.argv:
        sub = sys.argv[sys.argv.index("--subgenre") + 1]
    if "--layout" in sys.argv:
        layout = sys.argv[sys.argv.index("--layout") + 1]
    compose(mins, sd, base_name=f"preview_{sd or 'auto'}",
            console_style=style, subgenre=sub, console_layout=layout)
