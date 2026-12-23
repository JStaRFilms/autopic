from pathlib import Path
import json
import numpy as np, cv2 as cv
from finish import njit, prange
from PIL import ImageCms

cv.setNumThreads(2)
ROOT = Path("Studio")
ROOT.mkdir(exist_ok=True)

CONTROLS = {
    "LIGHT": [
        "Exposure",
        "Contrast",
        "Whites",
        "Highlights",
        "Shadows",
        "Blacks",
        "Roll-off",
    ],
    "COLOR": ["Saturation", "Vibrance", "Warmth", "Tint"],
    "FACES": ["Face light", "Face warmth", "Face color", "Skin guard"],
    "FINISH": ["Pop", "Vignette"],
}
ZERO = {k: 0 for group in CONTROLS.values() for k in group}
ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def write_json(f, data):
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8")
    tmp.replace(f)


def make_source(a, gain=None, base="RGB"):
    if gain is None:
        gain = np.ones(3, "f") / 255
    h, w = a.shape[:2]
    s = 800 / max(w, h)
    size = round(w * s), round(h * s)
    small = cv.resize(a, size, interpolation=cv.INTER_AREA).astype("f") * gain
    if base == "RAW":
        small = np.maximum(0, 1.055 * small ** (1 / 2.4) - 0.055)
    detector = cv.FaceDetectorYN.create("face.onnx", "", size, 0.72)
    boxes = detector.detect(np.uint8(np.clip(small[:, :, ::-1], 0, 1) * 255))[1]
    yy, xx = np.mgrid[: size[1], : size[0]].astype("f")
    mask = np.zeros_like(xx)
    for x, y, b, c, *_ in [] if boxes is None else boxes:
        dist = ((xx - x - 0.5 * b) / b) ** 2 + ((yy - y - 0.52 * c) / c) ** 2
        mask = np.maximum(mask, np.exp(-dist * 2.85))
    lum = small @ np.array([0.2126, 0.7152, 0.0722], "f")
    detail = lum - cv.GaussianBlur(lum, (0, 0), 8)
    maps = cv.resize(np.stack([mask, detail], 2), (w, h))
    return a, gain, maps, base == "RAW", 0 if boxes is None else len(boxes)


@njit(cache=True)
def enc(v):
    return v * 12.92 if v < 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


@njit(cache=True)
def channel(x, roll):
    if roll > 0:
        knee = 1 - 0.38 * roll
        if x > knee:
            x = knee + (x - knee) / (1 + (x - knee) / (1 - knee))
    return int(min(255.0, max(0.0, x * 255 + 0.5)))


@njit(cache=True, parallel=True)
def pixels(a, gain, maps, raw, p):
    h, w = a.shape[:2]
    out = np.empty((h, w, 3), np.uint8)
    power = 2 ** p[0]
    for i in prange(h):
        for j in range(w):
            r = a[i, j, 0] * gain[0]
            g = a[i, j, 1] * gain[1]
            b = a[i, j, 2] * gain[2]
            if raw:
                r = enc(r * power)
                g = enc(g * power)
                b = enc(b * power)
            else:
                r *= power**0.45
                g *= power**0.45
                b *= power**0.45
            y = 0.2126 * r + 0.7152 * g + 0.0722 * b
            v = min(1.0, y)
            high = min(1.0, max(0.0, (y - 0.52) / 0.44))
            high = high * high * (3 - 2 * high)
            face = maps[i, j, 0]
            mid = max(0.0, 1 - ((v - 0.48) / 0.48) ** 2)
            tone = (
                y
                + 1.88 * p[1] * v * (1 - v) * (v - 0.43)
                + p[2] * 0.22 * v**4
                + p[3] * 0.32 * high
            )
            tone += p[4] * 1.75 * v * (1 - v) ** 3 + p[5] * 0.16 * (1 - v) ** 5
            tone += p[11] * 0.28 * face * mid + p[15] * 0.82 * maps[i, j, 1] * (
                1 - 0.66 * face
            )
            tone *= 1 - p[16] * 1.35 * ((j / w - 0.5) ** 2 + (i / h - 0.5) ** 2) * (
                1 - face
            )
            d = max(r, g, b) - min(r, g, b)
            sat = d / (max(r, g, b) + 0.001)
            skin = (
                max(0.0, 1 - abs(60 * (g - b) / (d + 0.001) - 25) / 34)
                if r >= g and r >= b
                else 0.0
            )
            protect = p[14] * max(face, skin * min(1.0, d / 0.09))
            k = max(
                0.0,
                1 + (p[7] + p[8] * (1 - sat) ** 2 * 1.6) * (1 - protect) + face * p[13],
            )
            heat = 0.105 * (p[9] + face * p[12]) * mid
            tint = p[10] * 0.09 * mid
            out[i, j, 0] = channel(tone + (r - y) * k + heat + tint * 0.4, p[6])
            out[i, j, 1] = channel(tone + (g - y) * k - tint, p[6])
            out[i, j, 2] = channel(tone + (b - y) * k - heat + tint * 0.4, p[6])
    return out


def render(src, values):
    return pixels(*src[:4], np.array([values[k] / 100 for k in ZERO], dtype="float64"))
