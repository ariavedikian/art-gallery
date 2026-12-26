"""
Turn one photo of a work into the files the site serves.

    python prepare_photo.py artworks/carzou/Aurora.jpg aurora
    python prepare_photo.py artworks/carzou/Venice.jpg venise 5,2 94,2 93,97 5,98

Writes static/images/works/aurora.jpg and its smaller copies, then prints
what the work's row in database/seed.sql needs. The photo goes through the
same code as an admin upload, so it is re-encoded from its pixels and the
camera's metadata (GPS position, serial number) is left behind.

The second form crops to the frame and straightens it. The four points are the
frame's corners in the photo: top left, top right, bottom right, bottom left,
each as "across,down" in percent of the photo's width and height.

A larger photo is first shrunk until its shorter side is SHORT_SIDE pixels.
The original in artworks/ is only read, never changed.

A name is used once: to replace a photo, delete its files and run this again.
"""

import io
import math
import re
import sys
import types
from pathlib import Path

import app
from PIL import Image, ImageOps

NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")

# The size of the first photos (Stage 21). A 24-megapixel phone photo is ten
# times the bytes for detail no page shows: the widest rendition is 2400px.
SHORT_SIDE = 2100


def straightened(image, corners):
    """The part of the photo inside four corners, as an upright rectangle.

    A frame photographed slightly from the side is not a rectangle in the
    photo: its far edge is shorter. A plain crop would leave slivers of wall,
    so this undoes the perspective instead. For each pixel of the result it
    works out which point of the photo to read, with the eight numbers that
    carry a rectangle's corners exactly onto the four given ones.
    """
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points = [
        (x / 100 * image.width, y / 100 * image.height) for x, y in corners]

    # The result is as wide and tall as the frame's opposite edges, averaged.
    top, right, bottom, left = (
        math.dist(points[i], points[(i + 1) % 4]) for i in range(4))
    width, height = round((top + bottom) / 2), round((left + right) / 2)

    ax, ay, bx, by = x1 - x2, y1 - y2, x3 - x2, y3 - y2
    sx, sy = x0 - x1 + x2 - x3, y0 - y1 + y2 - y3
    area = ax * by - bx * ay
    g, h = (sx * by - bx * sy) / area, (ax * sy - sx * ay) / area
    return image.transform((width, height), Image.Transform.PERSPECTIVE, (
        (x1 - x0 + g * x1) / width, (x3 - x0 + h * x3) / height, x0,
        (y1 - y0 + g * y1) / width, (y3 - y0 + h * y3) / height, y0,
        g / width, h / height), Image.Resampling.BICUBIC)


def shrunk(photo, corners=None):
    """The photo as a file object, no larger than the site needs."""
    with Image.open(photo) as image:
        if not corners and min(image.size) <= SHORT_SIDE:
            return io.BytesIO(Path(photo).read_bytes())
        # Turned upright before the EXIF note that says "rotate" is lost.
        upright = ImageOps.exif_transpose(image).convert("RGB")
        if corners:
            upright = straightened(upright, corners)
        scale = min(1, SHORT_SIDE / min(upright.size))
        size = tuple(round(side * scale) for side in upright.size)
        buffer = io.BytesIO()
        # Best quality: prepare_upload() encodes it once more after this. The
        # colour profile must come along, or the colours shift.
        upright.resize(size, Image.Resampling.LANCZOS).save(
            buffer, "JPEG", quality=100, subsampling=0,
            icc_profile=image.info.get("icc_profile"))
    buffer.seek(0)
    return buffer


def prepare(photo, name, corners=None):
    if not NAME.fullmatch(name):
        sys.exit("The name must be lowercase letters, digits and hyphens: la-reine-masquee")

    upload, problem = app.prepare_upload(types.SimpleNamespace(stream=shrunk(photo, corners)))
    if problem:
        sys.exit(problem)

    stored = f"works/{name}{upload['suffix']}"
    files = {stored: upload["data"]}
    files.update({app.rendition_path(stored, width): data
                  for width, data in upload["renditions"].items()})

    folder = Path(app.app.static_folder) / "images"
    (folder / "works").mkdir(exist_ok=True)
    for path, data in files.items():
        # "x": refuse to overwrite, so a mistyped name cannot replace a photo.
        with open(folder / path, "xb") as target:
            target.write(data)

    width, height = upload["size"]
    print(f"Wrote {len(files)} files. In seed.sql: '{stored}', {width}, {height}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 7):
        sys.exit(__doc__)
    try:
        corners = [tuple(map(float, point.split(","))) for point in sys.argv[3:]]
        if any(len(point) != 2 or not all(0 <= side <= 100 for side in point)
               for point in corners):
            raise ValueError
    except ValueError:
        sys.exit("Each corner is two numbers from 0 to 100: 5,2")
    prepare(sys.argv[1], sys.argv[2], corners)
