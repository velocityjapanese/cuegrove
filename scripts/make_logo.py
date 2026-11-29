"""Generate the CueGrove brand mark (jog-wheel + play glyph)."""
import math
import os

from PIL import Image, ImageDraw, ImageFilter

S = 1024
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "assets", "logo.png")
CYAN = (64, 196, 255)
PINK = (247, 121, 190)


def lerp(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def main():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = S / 2
    R = S * 0.47

    # soft outer glow
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((c - R, c - R, c + R, c + R), fill=CYAN + (55,))
    glow = glow.filter(ImageFilter.GaussianBlur(28))
    img.alpha_composite(glow)

    # body
    d.ellipse((c - R, c - R, c + R, c + R), fill=(6, 9, 16, 255))
    # rim ticks
    for k in range(60):
        a = math.radians(k * 6)
        r0 = R - 22
        r1 = R - (10 if k % 5 == 0 else 16)
        col = lerp(CYAN, PINK, (k / 59.0) * 0.85)
        d.line((c + math.cos(a) * r0, c + math.sin(a) * r0,
                c + math.cos(a) * r1, c + math.sin(a) * r1),
               fill=col + (230,), width=6 if k % 5 == 0 else 3)
    # rim rings
    d.ellipse((c - R + 30, c - R + 30, c + R - 30, c + R - 30),
              outline=(70, 80, 100, 150), width=4)
    d.ellipse((c - R * 0.64, c - R * 0.64, c + R * 0.64, c + R * 0.64),
              outline=lerp(CYAN, PINK, 0.5) + (120,), width=3)
    # play triangle with gradient bands
    tw, th = S * 0.26, S * 0.30
    x0, y0 = c - tw * 0.35, c - th / 2
    for k in range(40):
        t = k / 39.0
        col = lerp(CYAN, PINK, t)
        inset = t * 2
        d.polygon([(x0 + inset, y0 + inset), (x0 + inset, y0 + th - inset),
                   (x0 + tw - inset * 0.4, c)],
                  fill=col + (255,))
    # highlight
    d.arc((c - R + 50, c - R + 50, c + R - 50, c + R - 50),
          start=200, end=320, fill=(255, 255, 255, 45), width=10)

    img = img.resize((512, 512), Image.Resampling.LANCZOS)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
