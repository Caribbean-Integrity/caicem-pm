"""Make the installed app's pictures from the logo: home-screen icons and iPhone splash screens.

    python -m pip install pillow      (once)
    python tools/make_app_images.py

Writes them to app/static/app/. Run it again after changing the logo colours below or the list
of iPhone screens (SPLASH_SIZES in app/pwa.py). The "Caicem PM" lettering uses the PT Serif font
(the same as the site's headings), downloaded once from Google Fonts' GitHub page.
"""
import os
import sys
import tempfile
import urllib.request

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app.pwa import BRAND, SPLASH_SIZES, splash_file  # noqa: E402

OUT = os.path.join(ROOT, "app", "static")
IVORY, GOLD = "#f3efe4", "#e0b307"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/ptserif/PT_Serif-Web-Regular.ttf"

# The logo: three overlapping diamonds, drawn on a 66 x 40 grid (the same as the site's header).
DIAMONDS = [([(15, 0), (30, 20), (15, 40), (0, 20)], IVORY),
            ([(29, 0), (44, 20), (29, 40), (14, 20)], GOLD),
            ([(44, 0), (62, 20), (44, 40), (26, 20)], "#dcd7cc")]


def font(size):
    path = os.path.join(tempfile.gettempdir(), "caicem-PT_Serif-Regular.ttf")
    if not os.path.exists(path):
        urllib.request.urlretrieve(FONT_URL, path)
    return ImageFont.truetype(path, size)


def draw_logo(draw, cx, cy, width):
    """The diamonds, `width` pixels wide, centred on (cx, cy)."""
    scale = width / 62
    for points, colour in DIAMONDS:
        draw.polygon([(cx + (x - 31) * scale, cy + (y - 20) * scale) for x, y in points], fill=colour)


def save(img, size, name):
    img.resize(size, Image.LANCZOS).save(os.path.join(OUT, name), optimize=True)
    print("made", name)


def icon(size, name, logo_share, rounded=False):
    big = size * 4  # draw large, then shrink, for smooth edges
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if rounded:
        d.rounded_rectangle([0, 0, big - 1, big - 1], radius=big * 0.22, fill=BRAND)
    else:
        d.rectangle([0, 0, big, big], fill=BRAND)
    draw_logo(d, big / 2, big / 2, big * logo_share)
    save(img if rounded else img.convert("RGB"), (size, size), name)


def splash(w, h, ratio):
    pw, ph = w * ratio, h * ratio
    img = Image.new("RGB", (pw, ph), BRAND)
    d = ImageDraw.Draw(img)
    logo_w = pw * 0.30
    d_cy = ph * 0.45
    draw_logo(d, pw / 2, d_cy, logo_w)
    f = font(round(pw * 0.085))
    left, right = "Caicem ", "PM"
    total = d.textlength(left + right, font=f)
    x = (pw - total) / 2
    y = d_cy + logo_w * 40 / 62 / 2 + pw * 0.06
    d.text((x, y), left, font=f, fill=IVORY)
    d.text((x + d.textlength(left, font=f), y), right, font=f, fill=GOLD)
    img.save(os.path.join(OUT, splash_file(w, h, ratio)), optimize=True)
    print("made", splash_file(w, h, ratio))


if __name__ == "__main__":
    os.makedirs(os.path.join(OUT, "app"), exist_ok=True)
    icon(192, "app/icon-192.png", 0.62, rounded=True)
    icon(512, "app/icon-512.png", 0.62, rounded=True)
    icon(512, "app/icon-maskable-512.png", 0.50)    # phones crop it to a circle or squircle
    icon(180, "app/apple-touch-icon.png", 0.62)     # iPhones round the corners themselves
    for size in SPLASH_SIZES:
        splash(*size)
