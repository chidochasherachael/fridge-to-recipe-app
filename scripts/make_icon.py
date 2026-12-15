"""Draw the home-screen icon (an open fridge full of food, in the app's colours) into static/.

Usage: uv run python scripts/make_icon.py
Drawn at 1024 px and scaled down, so the edges stay smooth. No transparency: iOS fills
see-through corners with black, and rounds the corners itself.
"""
import math
import random

from PIL import Image, ImageDraw

from fridge_to_recipe.config import REPO_ROOT

S = 1024
PAPRIKA, CREAM, GREEN, INK = "#C43D1B", "#FFF3DC", "#3D7A37", "#1C3326"
SAFFRON, SAUCE, CARROT = "#F0A81C", "#C9361A", "#F08A24"


def fried_egg(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, rnd: random.Random) -> None:
    """A lumpy white with a golden yolk and a shine."""
    for _ in range(7):
        a = rnd.uniform(0, 2 * math.pi)
        rr = r * rnd.uniform(0.62, 0.8)
        x, y = cx + r * 0.28 * math.cos(a), cy + r * 0.28 * math.sin(a)
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill="#FFFDF6")
    y = r * 0.42
    d.ellipse((cx - y, cy - y, cx + y, cy + y), fill=SAFFRON)
    d.ellipse((cx - y * 0.5, cy - y * 0.62, cx - y * 0.05, cy - y * 0.2), fill="#FFD86A")


def draw() -> Image.Image:
    rnd = random.Random(3)
    im = Image.new("RGB", (S, S), PAPRIKA)
    d = ImageDraw.Draw(im)
    # the fridge, lit up inside, with two shelves
    d.rounded_rectangle((250, 150, 690, 880), 60, fill=CREAM)
    d.rounded_rectangle((290, 190, 650, 840), 30, fill="#FFE7B5")
    for y in (400, 620):
        d.rounded_rectangle((290, y, 650, y + 16), 8, fill="#EBD5AE")
    # top shelf: a tomato, an egg, a wedge of cheese
    d.ellipse((315, 290, 425, 400), fill=SAUCE)
    d.polygon([(370, 285), (352, 300), (388, 300)], fill=GREEN)
    d.ellipse((445, 300, 530, 400), fill="#FFFDF6")
    d.polygon([(550, 400), (640, 400), (640, 320)], fill=SAFFRON)
    # middle shelf: milk, a head of broccoli, two carrots
    d.rounded_rectangle((315, 470, 400, 620), 18, fill="#FFFFFF")
    d.rectangle((315, 470, 400, 500), fill="#7FB3D5")
    d.ellipse((420, 520, 520, 620), fill=GREEN)
    d.ellipse((440, 500, 500, 560), fill="#5A9E4B")
    d.polygon([(545, 610), (575, 470), (600, 610)], fill=CARROT)
    d.polygon([(590, 610), (615, 490), (640, 610)], fill=CARROT)
    # bottom shelf: the finished meal, a bowl with an egg on top
    d.pieslice((330, 690, 610, 860), 0, 180, fill=INK)
    d.ellipse((330, 735, 610, 795), fill=SAUCE)
    fried_egg(d, 470, 760, 45, rnd)
    # the door, swung open to the right, with its handle and a recipe card
    d.polygon([(690, 150), (880, 230), (880, 800), (690, 880)], fill="#F4E4C4")
    d.polygon([(700, 180), (860, 245), (860, 785), (700, 850)], fill="#FFF8EA")
    d.line((725, 470, 725, 600), fill=GREEN, width=22)
    d.polygon([(765, 300), (840, 330), (840, 450), (765, 425)], fill="#FFFFFF")
    for i in range(3):
        d.line((775, 345 + i * 28, 830, 368 + i * 28), fill="#C9B48A", width=8)
    return im


def main() -> None:
    big = draw()
    for size in (180, 512):
        big.resize((size, size), Image.LANCZOS).save(REPO_ROOT / "static" / f"icon-{size}.png", optimize=True)
        print(f"wrote static/icon-{size}.png")


if __name__ == "__main__":
    main()
