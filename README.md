# CueGrove - Live DJ Console Long-Form + Shorts Bot

A self-contained YouTube system for **original electronic DJ sets**: a daily
long-form set on the horizontal console, plus a separate daily 45-second Short
on a dedicated portrait console. A seeded composer writes the music, a custom
synth engine renders every sound, and the renderers animate both consoles in
sync with the audio.

No sample packs, soundfonts or FluidSynth are required.

## What it makes

- 15-minute (or longer) 1920×1080 / 30 fps MP4, H.264 + AAC 48 kHz
- Two CDJ-style decks with rotating jog wheels, scrolling tri-band waveforms,
  performance pads, play/cue controls and pitch faders
- Central two-channel mixer with live VU meters, moving channel faders,
  crossfader automation, master section and beat LEDs
- Full-width master spectrum analyser, moving chapter progress and timecodes
- Seeded electronic set: 6–7 movements per 15 minutes, alternating decks,
  and different arrangement templates (opening → groove → build → drop →
  breakdown → peak → outro, with interludes)
- Eight subgenres: melodic house, deep house, progressive, lo-fi house,
  future garage, melodic techno, breaks and electro — each with its own BPM
  range, drum grammar, bass articulation, swing and chord rhythm
- Eight console finishes. The daily rotation focuses on the premium set:
  noir copper, bone burgundy, graphite ice, walnut studio and retro brass,
  with obsidian, chrome and neon available as alternates. Different booths get
  different LED walls, speaker cabinets, materials and hardware details.
- Three hardware layouts: **Club Standard** (linear mixer), **Rotary Booth**
  (large rotary level controls) and **Vinyl Booth** (tonearm and vinyl deck
  detail). Layouts rotate independently of the colour finish.
- A separate daily **45-second vertical YouTube Short**, built on a dedicated
  **1080x1920 portrait console** (its own deck, jog, mixer, pads, VU meters,
  scrolling waveform and spectrum). Shorts are their own original mini-sets,
  not crops of the long-form video.
- 1280×720 thumbnail, chapter timestamps, policy-safe SEO copy
- Optional YouTube + Facebook publishing with history tracking

## Daily variation

Every run chooses a subgenre, tempo range, key, arrangement template,
progression, groove, bass pattern, lead motif, palette and console finish from
the seed. The daily automation uses a fresh random seed, so each upload gets a
different set and a different booth. You can override the look/genre for a
specific render:

```bat
python bot.py --minutes 15 --style noir_copper --subgenre melodic_house
python bot.py --minutes 15 --style neon --subgenre techno
python bot.py --minutes 15 --style studio --subgenre deep_house
python bot.py --minutes 15 --style noir_copper --layout rotary --subgenre techno
python bot.py --minutes 15 --style retro --layout vinyl --subgenre lofi_house

python short_pipeline.py --minutes 3
python short_pipeline.py --minutes 3 --layout rotary --subgenre techno --dry-run
```

Console finishes: `noir_copper`, `bone_burgundy`, `graphite_ice`, `studio`,
`retro`, `obsidian`, `chrome`, `neon`.
Hardware layouts: `club`, `rotary`, `vinyl`.
Subgenres: `melodic_house`, `deep_house`, `progressive`, `lofi_house`,
`garage`, `techno`, `breakbeat`, `electro`.

Colourways:
- **Noir Copper** — graphite hardware, copper trim, warm ember lights
- **Bone Burgundy** — cream body, burgundy plates, gold trim, rose lights
- **Graphite Ice** — cool graphite, ice-blue trim, cyan/violet lights
- **Walnut Studio / Retro Brass** — occasional warm wood finishes

The daily pool rotates Noir Copper, Bone Burgundy, Graphite Ice and an
occasional wood finish. Every finish has its own curated light-palette family
so the LEDs, waveform and hardware never fight each other.

## Samples

- 15-minute melodic-house set on the Noir Copper console:
  `FINAL_EXPORTED_VIDEOS/CueGrove_15min_NoirCopper_20261129_210224.mp4`
- First paired 45-second Short (portrait console):
  https://youtu.be/ddt_K3rpbwA
- First standalone Short from the separate workflow:
  https://youtu.be/qqk9-88kPQQ
- Vinyl Booth 4-minute preview:
  `output/CueGrove_3min_20261130_031550.mp4`
- Colourway stills: `output/cw_noir_copper_ember_v2.png`,
  `output/cw_bone_burgundy_rose_v2.png`,
  `output/cw_graphite_ice_aurora_v2.png`

The export folder includes the matching hero frame, thumbnail and chapter file.

## Quick start

```bat
cd "D:\E agy cli\E youtube bots\cuegrove_longform_bot"
python -m pip install -r requirements.txt
python bot.py --minutes 15
```

Outputs:

```
output/cuegrove_<stamp>_16x9.mp4
output/cuegrove_<stamp>_hero.jpg
output/cuegrove_<stamp>_meta.json
output/cuegrove_<stamp>_chapters.txt
FINAL_EXPORTED_VIDEOS/   (copies)
```

Useful flags:

```bat
python bot.py --minutes 60 --workers 3
python bot.py --minutes 15 --seed 4242
python bot.py --minutes 15 --style noir_copper --subgenre melodic_house
python bot.py --smoke
```

`--seed` is deterministic: the same seed always produces the same set,
chapters and visuals.

Preview a single console frame without rendering the whole video:

```bat
python composition.py --minutes 15 --seed 90210
python -c "from synth import render_audio; render_audio('output/preview_90210_timeline.json','output/preview_90210.wav','output/work')"
python -c "from analysis import analyze; analyze('output/preview_90210.wav','output/preview_90210_analysis.npz')"
python -m render.console output/preview_90210_timeline.json output/preview_90210_analysis.npz output/frame.jpg 4 30
```

Rendering cost is roughly **8–15 minutes per 15-minute video** on a modern
16-core desktop with 3 section workers; allow 20+ minutes on a laptop. Audio
mastering and frame encoding dominate. A 60-minute set is best rendered with
`--workers 3` and plenty of disk space. For visual-only iterations,
`scripts/rerender_from_timeline.py` reuses the mastered audio and analysis and
re-renders only the console sections.

## Full pipeline (thumbnail + SEO + upload)

```bat
copy .env.example .env
python auto_pipeline.py --minutes 15 --dry-run
python auto_pipeline.py --minutes 15
```

Set `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`
(and optionally `FB_PAGE_ID` / `FB_PAGE_ACCESS_TOKEN`) in `.env`.
`--skip-yt` renders and prepares metadata without uploading.

## Channel setup

Brand assets are generated into `branding/`:

```bat
python scripts/make_brand_assets.py
```

- `channel_avatar_800.png` — upload in YouTube Studio
- `channel_banner_2048x1152.jpg` — upload manually or with the script below
- `channel_description.txt` / `channel_keywords.txt`

Mint a refresh token for the new channel by reusing any existing OAuth client:

```bat
python scripts/get_refresh_token.py --client-json "path\to\token_PianoSpheric.json" --out "path\to\token_CueGrove.json"
python scripts/update_channel_branding.py --token-json "path\to\token_CueGrove.json" --confirm-channel CueGrove --apply
python scripts/set_secrets.py --repo owner/repo --token-json "path\to\token_CueGrove.json"
```

`scripts/update_channel_branding.py` sets the description, keywords and banner.
YouTube has no API for the avatar; upload that image in Studio.

## Architecture

| File | Role |
| --- | --- |
| `composition.py` | Seeded set plan, harmony, bass, arps, lead, drum programming |
| `synth.py` | Wavetable/FM synth engine, analog-style drums, sidechain, mastering |
| `analysis.py` | Per-frame RMS/spectrum and 100 Hz three-band waveform data |
| `render/scene.py` | Static 2× console artwork (decks, mixer, lighting, HUD) |
| `render/console.py` | Per-frame animation streamed into ffmpeg |
| `render/master.py` | Section concat, audio tail/outro, mux, hero frame |
| `thumbnail_generator.py` | 1280×720 thumbnail from a real frame |
| `shorts.py` | Short section picker + YouTube Short upload |
| `render/short_console.py` | dedicated 1080x1920 portrait console renderer |
| `short_pipeline.py` | standalone Short: compose -> synth -> portrait cut |
| `auto_pipeline.py` | Render → thumbnail → SEO → YouTube/Facebook |
| `publish_youtube.py` | OAuth upload + custom thumbnail |
| `publish_facebook.py` | Resumable Facebook Page upload |

The timeline JSON is the single source of truth: both the synth and the
renderer read the same note, drum and section events, so every pad flash, VU
swing and waveform pixel is locked to the music.

## Music design

- Each set chooses a subgenre, key, tempo range, arrangement template and
  chord progression from the seed, so two uploads are never the same set
- Functional chord generation with 7th/9th voicings instead of a short fixed
  loop list; key changes between movements
- Detuned saw pads, FM electric-piano stabs, glassy plucks, rounded sub bass,
  acid lines for techno/electro and a call-and-response lead motif
- Genre-specific drum grammars: four-on-the-floor, deep/lofi, syncopated
  garage, techno 16ths, breaks, electro; plus claps, snares, shakers, rim
  fills, risers, impacts and downlifters
- Swing, humanised timing, sidechain pumping, tempo-synced stereo delays,
  convolution hall reverb and −14 LUFS loudness normalisation
- The seed space is effectively unlimited: 8 subgenres × 8 console finishes ×
  3 hardware layouts x 5 role templates × generated harmony × patterns × keys × palettes

- A separate daily Shorts workflow composes a fresh three-minute original set,
  synthesises it, and publishes only the 45-second peak cut on the portrait
  console
- No repeated seeds or set titles: `published_videos.json` and
  `published_shorts.json` are combined before each render, so long-form and
  Shorts cannot reuse the same music

## Automated publishing

Two independent GitHub Actions workflows:

- `.github/workflows/daily_pipeline.yml` - long-form only, daily at 09:00 UTC
- `.github/workflows/daily_shorts.yml` - standalone Short only, daily at 15:00 UTC

Add the secrets from `.env.example`, then trigger each workflow manually once
to verify the OAuth token. Long-form artifacts include the hero frame,
thumbnail and chapters; Shorts artifacts include the 45-second MP4, thumbnail
and metadata. A failed or skipped Short run never blocks the long-form job, and
vice versa.

## Notes

- All visuals are generated programmatically; no stock footage is used.
- Uploads are intentionally blocked if YouTube is due but fails, so the
  published history cannot silently drift.
- The renderer is CPU-heavy. NVENC is not required; libx264 `veryfast` keeps
  files small and quality high for the mostly-static console scene.
