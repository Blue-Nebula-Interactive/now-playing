"""Builds the parrots for the now-playing page's "birds" frame: static/bird-1..4.png, each a parrot
bust on a square see-through canvas with its cut-off base on the bottom edge, so CSS can turn the
square to sit on any screen edge. Source photos are pngimg.com (personal use only), in src/."""
import os
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
S = 320  # the birds show at about 220px on a 1080p screen
for n in range(1, 5):
    im = Image.open(os.path.join(HERE, "src", "parrot-%d.png" % n)).convert("RGBA")
    im = im.crop(im.getchannel("A").getbbox())
    im.thumbnail((S, S), Image.LANCZOS)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(im, ((S - im.width) // 2, S - im.height))
    assert out.getchannel("A").crop((0, S - 2, S, S)).getbbox(), "bird %d does not reach its base" % n
    out.save(os.path.join(HERE, "static", "bird-%d.png" % n), optimize=True)
    print("bird-%d.png" % n, os.path.getsize(os.path.join(HERE, "static", "bird-%d.png" % n)), "bytes")
