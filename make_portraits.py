"""
Turn the grids of headshots I supplied (portraits/sources/grids/N.png) into
one round-ready profile photo per face, for the fake students in seed.py.

Each grid is a sheet of headshots (5 across; LAYOUT gives each grid's size).
grid_faces() cuts it into cells. For every face, frame() finds the face with
OpenCV's face detector (checking for eyes, so a shirt is never mistaken for a
face) and makes a square photo with the face in the middle, the same number
of face-widths across for everyone (ZOOM), so everyone looks the same
distance from the camera. That square is a little bigger than the cell, so
there's white space around every head; where it runs past the sides or top
of the cell, the photo fades softly into the white backdrop. It never runs
past the bottom, so there's no white band under anyone's shoulders. Faces the grid cuts off (the top
of the hair, or everything below the chin) are left out. finish() makes them
all the same size and a little sharper.

GRID_LABELS says who each face is for: gender, and an ethnicity that
seed.py uses to give each face a name that fits it.
Output: portraits/<man|woman|nonbinary>-NNN.jpg, and portraits/faces.json
with each photo's ethnicity.

Needs Pillow, NumPy, and OpenCV:
    pip install pillow numpy opencv-python-headless
The app and seed.py don't: they only copy the finished JPEGs.

Usage: python make_portraits.py

AI citation: generated with the help of Claude (Anthropic).
"""

import glob
import json
import os

import cv2
import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
GRIDS = os.path.join(HERE, "portraits", "sources", "grids")
OUT = os.path.join(HERE, "portraits")
KIND = {"M": "man", "W": "woman", "X": "nonbinary"}
SIZE = 640
THUMB = 320   # the small copy in portraits/thumbs/

# Columns and rows of each grid (all 5 across; 1.png has 5 rows, the rest 4).
LAYOUT = {"1.png": (5, 5)}
DEFAULT_LAYOUT = (5, 4)

# Who each face is for, one string per grid, row by row, two letters a face:
# gender (M man, W woman, X used for the nonbinary students), then the
# ethnicity seed.py matches names to (see ETHNICITY).
GRID_LABELS = {
    "1.png": "Ma Ww Ma Wa Ms  Wa Mw Ws Ma Ww  Ma Wa Mw Wa Mb  Ws Ma Wa Mw Wa  Ma Ww Ma Wh Ma",
    "2.png": "Ma Wa Ma Wa Ms  Wa Mw Wa Ma Wa  Mw Ws Ma Ww Ms  Wa Mw Wa Ma Wh",
    "3.png": "Ma Wh Ma Wa Mh  Wa Mw Ws Ma Ww  Ma Ws Mw Wa Mb  Ws Ma Xa Mh Wa",
    "4.png": "Wa Mw Ws Ma Wb  Mh Wa Mw Wa Ms  Wa Mw Ws Ma Ww  Ma Wh Mb Wa Mw",
    "5.png": "Ma Wa Mw Ws Ma  Ww Ma Wa Mw Wa  Ms Wa Mw Ww Ma  Wa Mw Wa Ma Wb",
    "6.png": "Wa Ma Ws Mw Wa  Mh Wa Mw Wa Mb  Wh Ma Wa Mh Wa  Ms Ww Ma Wh Ma",
    "7.png": "Wa Mw Ws Ma Wb  Mw Wa Ma Ww Ms  Xa Mh Wa Mw Wa  Ms Wa Mw Wa Ma",
    "8.png": "Ma Wa Mw Wa Ms  Ww Ma Ws Ma Wa  Ma Ws Mw Wa Mb  Wa Ma Wa Mh Wa",
    "9.png": "Wa Mw Ws Ma Wb  Mh Wa Mw Wa Ms  Wa Ma Wh Mw Wa  Ms Xa Ma Ww Mh",
    "10.png": "Ma Wh Ma Wa Ms  Wa Ms Wa Ma Ws  Ma Wa Mh Xa Mw  Ws Mw Wa Ma Wa",
}
ETHNICITY = {"a": "east_asian", "s": "south_asian", "b": "black", "w": "white", "h": "latino"}


# Faces for the home page tour (static/samples/), by kind and number.
SAMPLES = {"man": [25, 3, 47, 2], "woman": [34, 7, 8, 5], "nonbinary": [3, 1]}

DETECTORS = [cv2.CascadeClassifier(cv2.data.haarcascades + name) for name in
             ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml")]
EYES = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")


def find_face(image):
    """The person's face as (x, y, width, height), or None. Asks the detector
    strictly first, then less strictly, and ignores anything too small, too
    big, too far off-centre, or without eyes to be the main face (an eye, a
    neighbour, a shirt)."""
    width = image.width
    grey = cv2.equalizeHist(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY))
    for strictness in (6, 4, 2, 1):
        for detector in DETECTORS:
            faces = [f for f in detector.detectMultiScale(grey, 1.05, strictness, minSize=(width // 5,) * 2)
                     if 0.2 * width <= f[2] <= 0.7 * width and 0.25 * width <= f[0] + f[2] / 2 <= 0.75 * width
                     and has_eyes(grey, f)]
            if faces:
                return [int(v) for v in max(faces, key=lambda f: f[2])]
    return None


def has_eyes(grey, face):
    """A real face has an eye in its upper half (a shirt or chest doesn't)."""
    x, y, w, h = face
    upper = grey[y:y + h * 6 // 10, x:x + w]
    return len(EYES.detectMultiScale(upper, 1.1, 3, minSize=(w // 10,) * 2)) > 0


def person_rows(image, face_top, face_bottom):
    """The rows that belong to this person: from the face, walk up and down
    until a band of white rows (the gap before a neighbour's strip)."""
    pixels = np.asarray(image).astype(int)
    solid = (pixels.max(2) < 215) | (pixels.max(2) - pixels.min(2) > 24)   # not white backdrop
    empty = solid.mean(1) < 0.02
    height = len(empty)

    def gap(y, step, rows):
        while 0 <= y < height:
            if all(empty[y + step * k] for k in range(rows) if 0 <= y + step * k < height):
                return y
            y += step
        return None

    # Above the head even a thin white line counts (the cell above can end
    # just a few pixels over this person's hair).
    above, below = gap(face_top, -1, 1), gap(face_bottom, 1, 5)
    top = 0 if above is None or not solid[:above].mean(1).max(initial=0) > 0.02 else above + 1
    bottom = height if below is None else below
    return top, bottom


# Everyone is framed at the same distance: the square photo is this many
# face-widths wide, with the face's centre this far down it.
ZOOM = 2.2
FACE_AT = 0.5
# For people whose grid cell ends near the shoulders: how low the face may
# sit, and how far in we may zoom, so the photo still ends where the cell does.
FACE_LOWEST = 0.58
MIN_ZOOM = 1.75


def frame(image):
    """A square photo of this person, the same distance from the camera as
    everyone else (ZOOM face-widths across), with the face in the middle.
    Returns None if there's no face, if the grid cuts off the top of their
    head, or if the cell stops too high (near the chin) to fade out nicely.

    The square can be wider than the grid cell, and taller above the head, so
    there's white space around the head; where it runs past the sides or top
    of the cell, the photo fades softly into the white backdrop. It never runs
    past the bottom: the shoulders reach the bottom edge of the photo."""
    width, height = image.size
    face = find_face(image)
    if face is None:
        return None
    x, y, w, h = face
    top, bottom = person_rows(image, y, y + h)
    pixels = np.asarray(image)
    solid = (pixels.max(2) < 215) | (pixels.astype(int).max(2) - pixels.min(2) > 24)
    # A head cut off by the cell has a wide, flat top row of hair; a whole
    # head starts with just a few pixels at its crown.
    band = solid[min(top + 1, height - 1), max(0, x - w // 5):min(width, x + w + w // 5)]
    if y - top < 0.07 * h or band.mean() > 0.45:
        return None

    # The photo never runs past the bottom of the cell (that would leave a
    # white band under the shoulders). If it would, move the square up so
    # the face sits a little lower (down to FACE_LOWEST), and if that's not
    # enough, zoom in just enough to end where the cell does.
    side = round(ZOOM * w)
    face_y = y + h / 2
    if face_y + (1 - FACE_AT) * side > bottom:
        side = min(side, round((bottom - face_y) / (1 - FACE_LOWEST)))
        if side < MIN_ZOOM * w:                 # the cell stops at the chin
            return None
        y0 = bottom - side
    else:
        y0 = round(face_y - FACE_AT * side)
    x0 = round(x + w / 2 - side / 2)
    corners = np.concatenate([pixels[top:top + 12, :12].reshape(-1, 3), pixels[top:top + 12, -12:].reshape(-1, 3)])
    backdrop = np.median(corners, axis=0)

    # The square in the cell's coordinates, and how far each pixel is from
    # the edges of the part of the cell that's this person.
    ys, xs = np.mgrid[y0:y0 + side, x0:x0 + side]
    inside = (ys >= top) & (ys < bottom) & (xs >= 0) & (xs < width)
    alpha = np.ones((side, side))
    if x0 < 0:
        alpha = np.minimum(alpha, (xs + 1) / (0.05 * side))
    if x0 + side > width:
        alpha = np.minimum(alpha, (width - xs) / (0.05 * side))
    if y0 < top:
        alpha = np.minimum(alpha, (ys - top + 1) / (0.03 * side))
    alpha = np.where(inside, alpha.clip(0, 1), 0)[..., None]
    photo = np.empty((side, side, 3))
    photo[:] = backdrop
    sy, sx = ys.clip(0, height - 1), xs.clip(0, width - 1)
    photo = pixels[sy, sx] * alpha + photo * (1 - alpha)
    return Image.fromarray(photo.clip(0, 255).astype(np.uint8))


def finish(image):
    """Same size for everyone, and a little sharper."""
    image = image.resize((SIZE, SIZE), Image.LANCZOS)
    return image.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


def grid_faces():
    """Each cell of each grid, with its name and label."""
    for name, labels in GRID_LABELS.items():
        grid = Image.open(os.path.join(GRIDS, name)).convert("RGB")
        columns, rows = LAYOUT.get(name, DEFAULT_LAYOUT)
        labels = labels.split()
        if len(labels) != columns * rows:
            raise SystemExit(f"{name}: {columns * rows} faces but {len(labels)} labels")
        cell_w, cell_h = grid.width / columns, grid.height / rows
        for i, label in enumerate(labels):
            col, row = i % columns, i // columns
            box = (round(col * cell_w) + 6, round(row * cell_h) + 10,
                   round((col + 1) * cell_w) - 6, round((row + 1) * cell_h) - 10)
            yield f"{name} #{i + 1}", label, grid.crop(box)


def main():
    photos, skipped = [], []
    for name, label, image in grid_faces():
        photo = frame(image)
        if photo is None:
            skipped.append(name)
            continue
        photos.append((label, finish(photo)))

    for old in glob.glob(os.path.join(OUT, "*.jpg")):
        os.remove(old)
    counts = {}
    ethnicities = {}
    # Small copies for round pictures in lists (served by /photo in app.py), so a
    # page of ~200 faces downloads about a quarter as much.
    thumbs = os.path.join(OUT, "thumbs")
    os.makedirs(thumbs, exist_ok=True)
    for old in glob.glob(os.path.join(thumbs, "*.jpg")):
        os.remove(old)
    for label, photo in photos:
        kind = KIND[label[0]]
        counts[kind] = counts.get(kind, 0) + 1
        filename = f"{kind}-{counts[kind]:03}.jpg"
        photo.save(os.path.join(OUT, filename), quality=92)
        photo.resize((THUMB, THUMB), Image.LANCZOS).save(os.path.join(thumbs, filename), quality=85)
        ethnicities[filename] = ETHNICITY[label[1]]
    # seed.py reads this to give each face a name that fits it.
    with open(os.path.join(OUT, "faces.json"), "w") as f:
        json.dump(ethnicities, f, indent=1)

    samples = os.path.join(HERE, "static", "samples")
    os.makedirs(samples, exist_ok=True)
    for old in glob.glob(os.path.join(samples, "*.jpg")):
        os.remove(old)
    for kind, numbers in SAMPLES.items():
        for n in numbers:
            name = f"{kind}-{n:03}.jpg"
            Image.open(os.path.join(OUT, name)).resize((320, 320), Image.LANCZOS).save(
                os.path.join(samples, name), quality=90)
    print(counts, f"{sum(counts.values())} photos; left out {len(skipped)}: {', '.join(skipped)}")


if __name__ == "__main__":
    main()
