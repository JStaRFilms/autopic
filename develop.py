import os

os.environ["OMP_NUM_THREADS"] = "3"
import numpy as np, cv2 as cv
from PIL import ImageCms

cv.setNumThreads(3)
icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
det = cv.FaceDetectorYN.create("face.onnx", "", (640, 640), 0.78)


def grade(a, opts, look=None):
    h, w = a.shape[:2]
    scale = 768 / max(w, h)
    W, H = round(w * scale), round(h * scale)
    sm = cv.resize(a, (W, H), interpolation=cv.INTER_AREA).astype("f") / 65535
    # Conservative neutral estimate, rejecting saturated channels and strongly colored objects.
    m = sm.mean(2)
    neutral = sm[
        (m > np.percentile(m, 75))
        & (sm.max(2) < 0.94)
        & (np.ptp(sm, axis=2) < m * 0.20)
    ]
    gain = np.ones(3, "f")
    if len(neutral) > 800:
        n = np.median(neutral, 0)
        gain = np.clip((n.mean() / n) ** 0.65, 0.935, 1.07)
    gain *= opts.get("rgb", [1, 1, 1])
    sm *= gain
    y = sm @ np.array([0.2126, 0.7152, 0.0722], "f")
    high = np.percentile(y, 98)
    base = np.log2(0.76 / max(high, 0.01))
    det.setInputSize((W, H))
    faces = det.detect(np.uint8(np.clip(sm[:, :, ::-1] * 2**base, 0, 1) ** 0.45 * 255))[
        1
    ]
    yy, xx = np.mgrid[0:H, 0:W].astype("f")
    mask = np.zeros_like(y)
    levels = []
    weights = []
    centers = []
    for x, t, b, c, *_ in [] if faces is None else faces:
        if b < 21:
            continue
        px = x + b * 0.5
        py = t + c * 0.52
        dist = ((xx - px) / b) ** 2 + ((yy - py) / c) ** 2
        patch = y[
            (dist < 0.135)
            & (sm[:, :, 0] > sm[:, :, 1])
            & (sm[:, :, 1] > sm[:, :, 2] * 0.85)
        ]
        if len(patch) < 40:
            continue
        levels.append(np.percentile(patch, 60))
        weights.append(b**1.5)
        centers.append([px / W, py / H])
        mask = np.maximum(mask, np.exp(-dist * 0.55))
    ev = base
    lift = 0.0
    cx, cy = 0.5, 0.46
    if levels:
        level = np.average(levels, weights=weights)
        cx, cy = np.average(centers, axis=0, weights=weights)
        diff = np.clip(np.log2(0.195 / max(0.002, level)) - base, -1.1, 1.6)
        ev += diff * 0.52
        lift = max(0, diff) * 0.26
    ev = float(np.clip(ev, -1.25, 4.5)) + opts.get("ev", 0)
    lift += opts.get("lift", 0)
    light = np.clip(
        (y[:, W // 2 :].mean() - y[:, : W // 2].mean()) / (y.mean() + 0.001),
        -0.65,
        0.65,
    )
    dx = xx / W - (0.5 + cx) * 0.5
    dy = yy / H - (0.5 + cy) * 0.5
    vign = (
        np.minimum(1, (dx**2 + dy**2) * 2)
        * (1 - light * dx)
        * (1 - mask)
        * opts.get("vignette", 0.27)
    )
    field = cv.resize(
        2 ** (ev + lift * mask - vign), (w, h), interpolation=cv.INTER_LINEAR
    )
    from finish import finish

    if look:
        out, params = look(a, gain, field, sm, mask, opts)
    else:
        out, params = finish(a, gain, field, opts.get("density", 0.065)), {}
    return out, dict(
        **params,
        ev=ev,
        gain=gain.tolist(),
        faces=len(levels),
        lift=float(lift),
        light=float(light),
        options=opts,
    )
