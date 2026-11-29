"""Shared constants, geometry and palettes for the CueGrove long-form bot."""
import os
import shutil

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(PROJECT_DIR, "output")
WORK_DIR = os.path.join(OUTPUT_DIR, "work")
FINAL_EXPORT_DIR = os.path.join(os.path.dirname(PROJECT_DIR), "FINAL_EXPORTED_VIDEOS")
ASSETS_DIR = os.path.join(PROJECT_DIR, "assets")
FONT_DIR = os.path.join(ASSETS_DIR, "fonts")

CHANNEL_NAME = (os.getenv("CHANNEL_NAME") or "CueGrove").strip() or "CueGrove"
CHANNEL_HANDLE = (os.getenv("CHANNEL_HANDLE") or "@cuegrove").strip() or "@cuegrove"
BRAND = CHANNEL_NAME.upper()
SAMPLE_RATE = 48000

# ---------------------------------------------------------------------------
# Video / scene
# ---------------------------------------------------------------------------
W, H = 1920, 1080
FPS = 30
BASE_BPM = 122

# Console geometry (1x pixels). The static base is drawn at 2x and downsampled.
DECK_W, DECK_H, DECK_Y = 640, 640, 300
DECK_A_X, DECK_B_X = 140, 1140
MIXER_X, MIXER_W = 800, 320

DECK_A = {"x": DECK_A_X, "y": DECK_Y, "w": DECK_W, "h": DECK_H}
DECK_B = {"x": DECK_B_X, "y": DECK_Y, "w": DECK_W, "h": DECK_H}
MIXER = {"x": MIXER_X, "y": DECK_Y, "w": MIXER_W, "h": DECK_H}

# Relative deck layout
JOG_R = 148
JOG_CX, JOG_CY = DECK_W // 2, 330
SCREEN_REL = (30, 34, 580, 132)
WAVE_H = 74
PAD_COLS, PAD_ROWS = 4, 2
PAD_W, PAD_H = 132, 30
PAD_X0, PAD_Y0 = 30, 506
PAD_GAP_X, PAD_GAP_Y = 10, 8

# HUD
HUD_TOP = 42
SPECTRUM_Y = 1006
SPECTRUM_H = 32

# ---------------------------------------------------------------------------
# Palettes. RGB. Each section rotates through these.
# ---------------------------------------------------------------------------
PALETTES = {
    "aurora": {
        "bg_top": (3, 5, 13), "bg_bottom": (11, 18, 40),
        "accent": (80, 200, 255), "accent2": (247, 121, 190),
        "warm": (255, 172, 104), "title": (235, 246, 255),
        "led": (64, 196, 255), "deck_a": (64, 196, 255), "deck_b": (247, 121, 190),
    },
    "ember": {
        "bg_top": (8, 4, 3), "bg_bottom": (38, 18, 9),
        "accent": (255, 161, 84), "accent2": (255, 94, 74),
        "warm": (255, 214, 150), "title": (255, 243, 228),
        "led": (255, 150, 70), "deck_a": (255, 161, 84), "deck_b": (255, 94, 74),
    },
    "violet": {
        "bg_top": (6, 4, 14), "bg_bottom": (29, 14, 52),
        "accent": (167, 139, 250), "accent2": (240, 171, 252),
        "warm": (255, 192, 144), "title": (245, 238, 255),
        "led": (176, 140, 255), "deck_a": (176, 140, 255), "deck_b": (240, 171, 252),
    },
    "ice": {
        "bg_top": (2, 7, 13), "bg_bottom": (9, 30, 48),
        "accent": (125, 211, 252), "accent2": (224, 242, 254),
        "warm": (255, 186, 128), "title": (236, 250, 255),
        "led": (125, 211, 252), "deck_a": (125, 211, 252), "deck_b": (224, 242, 254),
    },
    "lime": {
        "bg_top": (3, 8, 7), "bg_bottom": (10, 36, 30),
        "accent": (163, 230, 53), "accent2": (45, 212, 191),
        "warm": (255, 200, 120), "title": (238, 255, 240),
        "led": (163, 230, 53), "deck_a": (163, 230, 53), "deck_b": (45, 212, 191),
    },
    "rose": {
        "bg_top": (11, 4, 9), "bg_bottom": (46, 15, 33),
        "accent": (251, 113, 133), "accent2": (253, 164, 175),
        "warm": (255, 200, 140), "title": (255, 240, 244),
        "led": (251, 113, 133), "deck_a": (251, 113, 133), "deck_b": (253, 164, 175),
    },
}
PALETTE_ORDER = ["aurora", "ember", "violet", "ice", "lime", "rose"]

# ---------------------------------------------------------------------------
# Console hardware styles. The seed picks one every day so the booth does not
# look identical twice. Screens stay dark for readability; the finishes,
# background and lighting change around them.
# ---------------------------------------------------------------------------
CONSOLE_STYLES = {
    "obsidian": {
        "label": "OBSIDIAN",
        "body_top": (58, 62, 73), "body_bottom": (20, 22, 29),
        "plate_top": (42, 45, 54), "plate_bottom": (26, 28, 35),
        "plate2_top": (31, 33, 41), "plate2_bottom": (18, 19, 25),
        "text": (238, 244, 253), "text_label": (190, 198, 212), "sublabel": (150, 158, 174),
        "edge": (104, 110, 126), "knob_top": (62, 66, 78), "knob_bottom": (24, 26, 33),
        "desk_top": (34, 27, 22), "desk_bottom": (8, 8, 11),
        "wall_glow": 0.10, "light": (200, 216, 238), "speaker": (24, 26, 32),
        "wood": False, "chrome": False,
    },
    "chrome": {
        "label": "CHROME",
        "body_top": (132, 138, 150), "body_bottom": (62, 66, 76),
        "plate_top": (64, 68, 79), "plate_bottom": (37, 40, 48),
        "plate2_top": (52, 55, 64), "plate2_bottom": (30, 32, 39),
        "text": (252, 253, 255), "text_label": (224, 229, 238), "sublabel": (190, 197, 210),
        "edge": (236, 240, 248), "knob_top": (126, 131, 143), "knob_bottom": (52, 55, 64),
        "desk_top": (48, 47, 48), "desk_bottom": (13, 14, 17),
        "wall_glow": 0.18, "light": (230, 238, 250), "speaker": (54, 57, 65),
        "wood": False, "chrome": True,
    },
    "studio": {
        "label": "STUDIO",
        "body_top": (88, 86, 83), "body_bottom": (43, 42, 41),
        "plate_top": (56, 54, 52), "plate_bottom": (33, 32, 31),
        "plate2_top": (44, 43, 42), "plate2_bottom": (27, 26, 26),
        "text": (255, 248, 238), "text_label": (214, 204, 190), "sublabel": (172, 163, 150),
        "edge": (178, 156, 122), "knob_top": (92, 82, 70), "knob_bottom": (36, 32, 28),
        "desk_top": (74, 52, 35), "desk_bottom": (20, 15, 12),
        "wall_glow": 0.13, "light": (255, 219, 175), "speaker": (52, 40, 31),
        "wood": True, "chrome": False,
    },
    "retro": {
        "label": "RETRO",
        "body_top": (168, 166, 158), "body_bottom": (94, 91, 85),
        "plate_top": (70, 58, 50), "plate_bottom": (40, 33, 28),
        "plate2_top": (58, 48, 41), "plate2_bottom": (34, 28, 24),
        "text": (255, 246, 232), "text_label": (226, 210, 186), "sublabel": (186, 171, 148),
        "edge": (220, 184, 122), "knob_top": (112, 98, 80), "knob_bottom": (44, 37, 30),
        "desk_top": (66, 45, 29), "desk_bottom": (18, 13, 10),
        "wall_glow": 0.12, "light": (255, 204, 148), "speaker": (55, 40, 29),
        "wood": True, "chrome": False,
    },
    "neon": {
        "label": "NEON",
        "body_top": (56, 39, 88), "body_bottom": (20, 14, 34),
        "plate_top": (46, 34, 70), "plate_bottom": (25, 18, 40),
        "plate2_top": (37, 28, 58), "plate2_bottom": (20, 15, 32),
        "text": (250, 244, 255), "text_label": (220, 204, 244), "sublabel": (173, 158, 198),
        "edge": (240, 150, 230), "knob_top": (74, 54, 105), "knob_bottom": (28, 20, 42),
        "desk_top": (35, 24, 48), "desk_bottom": (9, 7, 14),
        "wall_glow": 0.20, "light": (250, 178, 255), "speaker": (30, 22, 45),
        "wood": False, "chrome": False,
    },
    "noir_copper": {
        "label": "NOIR COPPER",
        "body_top": (54, 56, 62), "body_bottom": (19, 20, 25),
        "plate_top": (41, 43, 50), "plate_bottom": (24, 25, 31),
        "plate2_top": (33, 34, 40), "plate2_bottom": (19, 20, 25),
        "text": (250, 246, 238), "text_label": (226, 211, 188), "sublabel": (178, 166, 148),
        "edge": (196, 132, 84), "knob_top": (88, 65, 45), "knob_bottom": (34, 27, 21),
        "desk_top": (42, 30, 22), "desk_bottom": (12, 9, 7),
        "wall_glow": 0.16, "light": (255, 214, 170), "speaker": (34, 30, 28),
        "wood": False, "chrome": False,
    },
    "bone_burgundy": {
        "label": "BONE BURGUNDY",
        "body_top": (206, 198, 184), "body_bottom": (145, 135, 121),
        "plate_top": (66, 43, 43), "plate_bottom": (38, 24, 24),
        "plate2_top": (54, 37, 37), "plate2_bottom": (31, 22, 22),
        "text": (255, 250, 242), "text_label": (238, 222, 202), "sublabel": (198, 178, 156),
        "edge": (198, 150, 94), "knob_top": (120, 96, 78), "knob_bottom": (46, 36, 30),
        "desk_top": (52, 36, 28), "desk_bottom": (16, 11, 9),
        "wall_glow": 0.17, "light": (255, 232, 200), "speaker": (70, 58, 48),
        "wood": False, "chrome": False,
    },
    "graphite_ice": {
        "label": "GRAPHITE ICE",
        "body_top": (86, 92, 104), "body_bottom": (36, 40, 48),
        "plate_top": (52, 58, 70), "plate_bottom": (30, 34, 42),
        "plate2_top": (42, 47, 57), "plate2_bottom": (25, 28, 35),
        "text": (238, 246, 255), "text_label": (205, 218, 235), "sublabel": (156, 171, 192),
        "edge": (172, 208, 238), "knob_top": (92, 102, 118), "knob_bottom": (38, 42, 50),
        "desk_top": (40, 43, 50), "desk_bottom": (11, 13, 17),
        "wall_glow": 0.17, "light": (220, 236, 255), "speaker": (46, 50, 58),
        "wood": False, "chrome": False,
    },
}
STYLE_ORDER = ["obsidian", "chrome", "studio", "retro", "neon",
               "noir_copper", "bone_burgundy", "graphite_ice"]

# Curated light palettes per hardware finish so the booth always looks
# colour-coordinated rather than random.
STYLE_PALETTES = {
    "obsidian": ["aurora", "ice", "violet", "ember", "rose", "lime"],
    "chrome": ["aurora", "ice", "rose", "violet", "lime", "ember"],
    "studio": ["ember", "rose", "aurora", "ice", "lime", "violet"],
    "retro": ["ember", "rose", "ice", "aurora", "violet", "lime"],
    "neon": ["violet", "rose", "aurora", "ice", "lime", "ember"],
    "noir_copper": ["ember", "rose", "ice", "aurora", "violet", "ember"],
    "bone_burgundy": ["rose", "ember", "violet", "aurora", "ice", "rose"],
    "graphite_ice": ["aurora", "ice", "violet", "rose", "ember", "aurora"],
}

# Meter colours
METER_GREEN = (72, 220, 128)
METER_AMBER = (255, 198, 72)
METER_RED = (255, 82, 74)


# ---------------------------------------------------------------------------
# External tools
# ---------------------------------------------------------------------------
def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    local = os.path.join(PROJECT_DIR, "bin", "ffmpeg", "ffmpeg.exe")
    return local if os.path.exists(local) else "ffmpeg"


def find_ffprobe():
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    local = os.path.join(PROJECT_DIR, "bin", "ffmpeg", "ffprobe.exe")
    return local if os.path.exists(local) else "ffprobe"


FFMPEG = find_ffmpeg()
FFPROBE = find_ffprobe()

