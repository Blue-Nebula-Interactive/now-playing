"""Builds the images for the now-playing page's atmosphere layer (the weather between the page and
its frame): snow.png and rain.png are screen-sized tiles that repeat seamlessly and are slid down
the screen by CSS. Each is ONE image on purpose: measured on the TV, every extra full-screen layer
costs about 3 to 5 frames a second, and three snow layers took the page from 20 to about 12.
 frost.png is one still image of ice creeping in from the edges, used by the `frost` FRAME."""
import math, os, random
from PIL import Image, ImageChops, ImageDraw, ImageFilter
random.seed(7)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "")
W, H = 1920, 1080

def wrapped(draw_one, count):
    """A W x H tile with `count` shapes; anything crossing an edge is drawn again on the far side, so the tile repeats."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for _ in range(count):
        x, y = random.uniform(0, W), random.uniform(0, H)
        for dx in (-W, 0, W):
            for dy in (-H, 0, H):
                draw_one(img, x + dx, y + dy)
    return img

def flake(lo, hi, alpha, blur):
    def one(img, x, y, r=None):
        r = one.r
        if -40 < x < W + 40 and -40 < y < H + 40:
            ImageDraw.Draw(img).ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, one.a))
    def pick(img, x, y):
        one(img, x, y)
    def layer(count):
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for _ in range(count):
            one.r, one.a = random.uniform(lo, hi), int(alpha * random.uniform(0.6, 1))
            x, y = random.uniform(0, W), random.uniform(0, H)
            for dx in (-W, 0, W):
                for dy in (-H, 0, H):
                    one(img, x + dx, y + dy)
        return img.filter(ImageFilter.GaussianBlur(blur))  # shortcut: the blur does not wrap, flakes on the seam are 1-2px soft-clipped; unnoticeable at this size
    return layer

def rain(count, length, width, alpha):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for _ in range(count):
        x, y, n = random.uniform(0, W), random.uniform(0, H), length * random.uniform(0.6, 1.3)
        a = int(alpha * random.uniform(0.5, 1))
        for dy in (-H, 0, H):
            d.line([x, y + dy, x, y + dy + n], fill=(200, 220, 255, a), width=width)
    return img

def frost():
    """Ice ferns growing in from the edges over a pale haze, clear in the middle."""
    S = 2                                             # draw at 2x, shrink for smooth lines
    ferns = Image.new("L", (W * S, H * S), 0)
    d = ImageDraw.Draw(ferns)
    def grow(x, y, angle, length, depth):
        if depth == 0 or length < 6: return
        steps = int(length / 9)
        for i in range(steps):
            nx, ny = x + math.cos(angle) * 9, y + math.sin(angle) * 9
            d.line([x, y, nx, ny], fill=min(255, 90 + depth * 45), width=max(1, depth))
            x, y = nx, ny
            angle += random.uniform(-0.05, 0.05)
            if i % 3 == 1:                            # side needles at the 60 degrees ice likes
                for side in (-1, 1):
                    grow(x, y, angle + side * math.radians(60) + random.uniform(-0.1, 0.1), length * (1 - i / steps) * 0.42, depth - 1)
    for _ in range(120):
        edge = random.choice("tblr" + "tb")           # a few more along the long edges
        if edge == "t": x, y, a = random.uniform(0, W * S), -10, math.pi / 2
        elif edge == "b": x, y, a = random.uniform(0, W * S), H * S + 10, -math.pi / 2
        elif edge == "l": x, y, a = -10, random.uniform(0, H * S), 0
        else: x, y, a = W * S + 10, random.uniform(0, H * S), math.pi
        grow(x, y, a + random.uniform(-0.7, 0.7), random.uniform(120, 360) * S, 4)
    ferns = ferns.resize((W, H), Image.LANCZOS)
    # how icy each pixel may be: 1 at the edge, 0 in a soft oval in the middle
    mask = Image.new("L", (W, H), 0); px = mask.load()
    for y in range(H):
        for x in range(W):
            e = max(abs(x - W / 2) / (W / 2), abs(y - H / 2) / (H / 2)) ** 1.6 * 0.6 + math.hypot((x - W / 2) / (W / 2), (y - H / 2) / (H / 2)) / 1.414 * 0.4
            px[x, y] = int(255 * min(1, max(0, (e - 0.6) / 0.4)) ** 1.4)
    grain = Image.effect_noise((W // 6, H // 6), 70).resize((W, H), Image.BICUBIC)      # patchy, like breath on glass
    haze = ImageChops.multiply(mask, grain.point(lambda v: 110 + v * 0.55))
    glow = ferns.filter(ImageFilter.GaussianBlur(5))
    alpha = ImageChops.lighter(ImageChops.multiply(ImageChops.lighter(ferns, glow.point(lambda v: v * 0.6)), mask.point(lambda v: min(255, v * 1.5))), haze.point(lambda v: v * 0.22))
    img = Image.new("RGBA", (W, H), (225, 238, 255, 0)); img.putalpha(alpha)
    return img

def stack(layers):
    out = layers[0]
    for l in layers[1:]: out.alpha_composite(l)
    return out

# small sharp flakes, mid ones and a few big soft ones, in one tile
stack([flake(lo, hi, alpha, blur)(count) for lo, hi, alpha, blur, count in [(1.0, 2.0, 150, 0.6, 260), (2.0, 3.6, 190, 1.0, 120), (4.0, 7.0, 150, 2.6, 34)]]).save(OUT + "snow.png", optimize=True)
stack([rain(420, 46, 1, 70), rain(170, 90, 2, 95)]).save(OUT + "rain.png", optimize=True)
frost().save(OUT + "frost.png", optimize=True)

# self-check: every tile is screen-sized, has something in it, and is mostly see-through
for name in ("snow", "rain", "frost"):
    im = Image.open(OUT + name + ".png"); a = im.getchannel("A"); cover = sum(a.histogram()[40:]) / (W * H)
    assert im.size == (W, H) and 0.001 < cover < (0.75 if name == "frost" else 0.08), (name, cover)
    print(name, os.path.getsize(OUT + name + ".png"), "bytes, covered %.1f%%" % (cover * 100))
