"""Builds the Christmas light string for the now-playing page: a wire round the screen edge with
coloured bulbs hanging inward. Writes lights-base.png (wire, sockets, unlit bulbs) and
lights-1..3.png (the lit bulbs and their glow, in three groups that twinkle separately)."""
import math, os, random, sys
from PIL import Image, ImageDraw, ImageFilter
random.seed(12)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "")
PORTRAIT = sys.argv[1:] == ["portrait"]      # `make_lights.py portrait` builds lights-p-*.png for the iPad kiosk
NAME = "lights-p-" if PORTRAIT else "lights-"
W, H, S = (810, 1080, 4) if PORTRAIT else (1920, 1080, 4)   # S: draw each bulb 4x size, then shrink, for smooth edges
COLOURS = [(255, 48, 40), (40, 220, 90), (60, 130, 255), (255, 190, 30), (255, 90, 190)]
BW, BH, SOCK = 15, 25, 8                      # bulb width and height, socket height (final pixels)

def bulb(colour, lit):
    """One bulb hanging down from its socket, with room around it for the glow."""
    pad = 46; cw, ch = (BW + 2 * pad) * S, (SOCK + BH + 2 * pad) * S
    cx, top = cw // 2, pad * S
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    if lit:                                    # halo first, so the bulb sits on top of it
        halo = Image.new("RGBA", (cw, ch), (0, 0, 0, 0)); r = 22 * S; cy = top + (SOCK + BH * 0.55) * S
        ImageDraw.Draw(halo).ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour + (175,))
        img.alpha_composite(halo.filter(ImageFilter.GaussianBlur(9 * S)))
    d = ImageDraw.Draw(img)
    body = [cx - BW * S // 2, top + (SOCK - 2) * S, cx + BW * S // 2, top + (SOCK + BH) * S]
    if lit:
        d.ellipse(body, fill=colour + (255,))
        core = Image.new("RGBA", (cw, ch), (0, 0, 0, 0)); m = 4 * S
        ImageDraw.Draw(core).ellipse([body[0] + m, body[1] + m * 1.4, body[2] - m, body[3] - m * 1.2], fill=(255, 255, 240, 235))
        img.alpha_composite(core.filter(ImageFilter.GaussianBlur(2.2 * S)))
    else:
        d.ellipse(body, fill=tuple(int(c * 0.30) for c in colour) + (255,))
        d.ellipse([body[0] + 3 * S, body[1] + 5 * S, body[0] + 6 * S, body[1] + 12 * S], fill=(255, 255, 255, 70))   # glass highlight
        d.rounded_rectangle([cx - 5 * S, top, cx + 5 * S, top + SOCK * S], radius=2 * S, fill=(22, 52, 30, 255))   # socket
        d.line([cx - 5 * S, top + 3 * S, cx + 5 * S, top + 3 * S], fill=(40, 84, 50, 255), width=S)
    return img

def place(layer, sprite, x, y, angle):
    """Paste a bulb so its socket top sits at (x, y), hanging in direction `angle` (0 = down)."""
    big = sprite.rotate(-angle, resample=Image.BICUBIC, center=(sprite.width // 2, 46 * S))
    small = big.resize((big.width // S, big.height // S), Image.LANCZOS)
    ox, oy = int(x - small.width / 2), int(y - 46)
    box = (max(0, -ox), max(0, -oy), min(small.width, W - ox), min(small.height, H - oy))
    layer.alpha_composite(small.crop(box), (max(0, ox), max(0, oy)))

E, GAP = 12, 62                                # wire distance from the screen edge, spacing between bulbs
spots = []                                     # (x, y, angle the bulb hangs at)
def edge(n, at, angle): 
    for i in range(n): spots.append(at(i) + (angle + random.uniform(-16, 16),))
nx, ny = W // GAP, (H - 80) // GAP
edge(nx, lambda i: (GAP / 2 + i * (W - GAP) / (nx - 1), E), 0)                       # top, hanging down
edge(nx, lambda i: (GAP / 2 + i * (W - GAP) / (nx - 1), H - E), 180)                 # bottom, pointing up
edge(ny, lambda i: (E, 70 + i * (H - 140) / (ny - 1)), -90)                          # left, pointing right
edge(ny, lambda i: (W - E, 70 + i * (H - 140) / (ny - 1)), 90)                       # right, pointing left

base = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0)); d = ImageDraw.Draw(base)     # wire drawn 2x, then shrunk
def wire(pts):
    for a, b in zip(pts, pts[1:]):                                                   # a shallow sag between sockets
        mid = ((a[0] + b[0]) / 2 + (4 if a[0] == b[0] else 0) * (1 if a[0] < W / 2 else -1),
               (a[1] + b[1]) / 2 + (4 if a[1] == b[1] else 0) * (1 if a[1] < H / 2 else -1))
        d.line([(a[0] * 2, a[1] * 2), (mid[0] * 2, mid[1] * 2), (b[0] * 2, b[1] * 2)], fill=(20, 46, 28, 255), width=5, joint="curve")
top, bot = spots[:nx], spots[nx:2 * nx]; left, right = spots[2 * nx:2 * nx + ny], spots[2 * nx + ny:]
ring = [s[:2] for s in top] + [s[:2] for s in right] + [s[:2] for s in reversed(bot)] + [s[:2] for s in reversed(left)]
wire(ring + ring[:1])
base = base.resize((W, H), Image.LANCZOS)
layers = [Image.new("RGBA", (W, H), (0, 0, 0, 0)) for _ in range(3)]
for i, (x, y, angle) in enumerate(spots):
    colour = COLOURS[i % len(COLOURS)]
    place(base, bulb(colour, False), x, y, angle)
    place(layers[random.randrange(3)], bulb(colour, True), x, y, angle)
base.save(OUT + NAME + "base.png", optimize=True)
for n, layer in enumerate(layers): layer.save(OUT + NAME + "%d.png" % (n + 1), optimize=True)
prev = Image.new("RGBA", (W, H), (34, 28, 32, 255)); prev.alpha_composite(base)
for layer in layers: prev.alpha_composite(layer)
prev.convert("RGB").save("lights-preview.png"); prev.crop((0, 0, 640, 360)).convert("RGB").resize((1280, 720), Image.LANCZOS).save("lights-zoom.png")
print("bulbs", len(spots))
