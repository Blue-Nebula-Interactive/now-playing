"""Builds static/tiki.png, the "tiki" frame: a shipwreck. Broken, weathered hull planks nailed round the
screen at slightly-off angles, a rusty anchor low on the left and an old storm lantern hanging
top right (its flame glow is a separate flickering layer in index.html).
src/planks.jpg is from polyhaven.com (CC0); the anchor and lantern are from pngimg.com (personal use only)."""
import os, random
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance, ImageChops
random.seed(11)
HERE = os.path.dirname(os.path.abspath(__file__))
W, H, T = 1920, 1080, 46                       # screen, plank thickness
wood = Image.open(HERE + "/src/planks.jpg").convert("RGB").rotate(90, expand=True)   # boards now run left to right
wood = ImageEnhance.Brightness(ImageEnhance.Color(wood).enhance(0.75)).enhance(0.8)

def plank(length):
    """One board with splintered ends, cut from a random spot in the photo."""
    y = random.randint(0, wood.height - T * 4); x = random.randint(0, wood.width - length * 4)
    board = wood.crop((x, y, x + length * 4, y + T * 4)).resize((length, T), Image.LANCZOS).convert("RGBA")
    board = ImageEnhance.Brightness(board).enhance(random.uniform(0.7, 1.1))
    mask = Image.new("L", (length, T), 0); d = ImageDraw.Draw(mask)
    def end(sign, x0):                         # a jagged break: a few teeth of random depth
        return [(x0 + sign * random.randint(0, 34), t) for t in range(0, T + 1, T // 6 or 1)]
    d.polygon(end(1, 0) + end(-1, length)[::-1], fill=255)
    board.putalpha(mask)
    for nx in (22, length - 22):               # rusted nail heads
        ImageDraw.Draw(board).ellipse([nx - 3, T // 2 - 3, nx + 3, T // 2 + 3], fill=(38, 26, 20, 255))
    return board

def row(length, keep):
    """A run of boards end to end, each a little crooked; `keep` is the chance a board is still there."""
    strip = Image.new("RGBA", (length, T + 40), (0, 0, 0, 0)); x = -random.randint(0, 150)
    while x < length:
        n = random.randint(230, 500)
        if random.random() < keep:
            b = plank(n).rotate(random.uniform(-1.6, 1.6), expand=True, resample=Image.BICUBIC)
            strip.alpha_composite(b.crop((max(0, -x), 0, min(b.width, length - x), min(b.height, T + 40))), (max(0, x), random.randint(0, 8)))
        x += n - random.randint(-14, 20)
    return strip

frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
for depth, keep in ((T - 10, 0.6), (-10, 1.0)):                      # a broken inner row first, then the solid outer row over it
    frame.alpha_composite(row(W, keep), (0, depth))                                                   # top
    frame.alpha_composite(row(W, keep * 0.8).transpose(Image.FLIP_TOP_BOTTOM), (0, H - depth - T - 40))  # bottom
    side = row(H, keep)
    frame.alpha_composite(side.rotate(90, expand=True).transpose(Image.FLIP_TOP_BOTTOM), (depth, 0))     # left
    frame.alpha_composite(row(H, keep).rotate(-90, expand=True), (W - depth - T - 40, 0))                # right

anchor = Image.open(HERE + "/src/anchor.png").convert("RGBA"); a = anchor.split()[3]
rust = ImageChops.multiply(ImageEnhance.Color(anchor).enhance(0.2), Image.new("RGBA", anchor.size, (190, 130, 95, 255)))   # the render is lilac; make it rust
rust.putalpha(a); rust.thumbnail((225, 225), Image.LANCZOS); rust = rust.rotate(-14, expand=True, resample=Image.BICUBIC)
frame.alpha_composite(rust, (-14, 640))   # leaning on the left boards, below the record and clear of the status row
lantern = Image.open(HERE + "/src/lantern.png").convert("RGBA"); lantern.thumbnail((290, 290), Image.LANCZOS)
LX, LY = W - 172, 4                            # where the lantern hangs; index.html centres the glow on its glass
frame.alpha_composite(lantern, (LX, LY))

shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
shadow.putalpha(frame.split()[3].filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 0.7)))
Image.alpha_composite(shadow, frame).save(HERE + "/static/tiki.png", optimize=True)
assert frame.getpixel((W // 2, 12))[3] == 255 and frame.getpixel((W // 2, H // 2))[3] == 0   # boards on the edge, centre clear
print("lantern glass centre: %.1fvw %.1fvh" % ((LX + lantern.width / 2) / W * 100, (LY + lantern.height * 0.72) / H * 100))
