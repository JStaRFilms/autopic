"""Stage 1: local landmark masks and edge-aware frequency separation."""

from pathlib import Path
import threading, os
import numpy as np
import cv2 as cv

DEFAULT = {
    "Smooth": 40,
    "Texture": 85,
    "Even tone": 30,
    "Shine": 25,
    "Blemishes": 0,
    "Under eyes": 0,
}
_lock = threading.Lock()
_model = None
OVAL = [
    10,
    338,
    297,
    332,
    284,
    251,
    389,
    356,
    454,
    323,
    361,
    288,
    397,
    365,
    379,
    378,
    400,
    377,
    152,
    148,
    176,
    149,
    150,
    136,
    172,
    58,
    132,
    93,
    234,
    127,
    162,
    21,
    54,
    103,
    67,
    109,
]
PROTECT = [
    [33, 133, 145, 159, 70, 63, 105, 66, 107, 46, 55, 52, 53, 246],
    [362, 263, 374, 386, 300, 293, 334, 296, 336, 276, 285, 282, 283, 466],
    [
        61,
        146,
        91,
        181,
        84,
        17,
        314,
        405,
        321,
        375,
        291,
        409,
        270,
        269,
        267,
        0,
        37,
        39,
        40,
        185,
    ],
    [98, 97, 2, 326, 327, 294, 278, 344, 115, 48, 64],
]


def landmarks(rgb):
    global _model
    os.environ.setdefault("MPLBACKEND", "Agg")
    import mediapipe as mp

    with _lock:
        if _model is None:
            vision = mp.tasks.vision
            opts = vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(
                    model_asset_buffer=Path("face_landmarker.task").read_bytes()
                ),
                num_faces=1,
                min_face_detection_confidence=0.45,
                min_face_presence_confidence=0.5,
            )
            _model = vision.FaceLandmarker.create_from_options(opts)
        h, w = rgb.shape[:2]
        boxes = []
        faces = []
        for scale in (1, 0.56):
            size = round(w * scale), round(h * scale)
            det = cv.FaceDetectorYN.create("face.onnx", "", size, 0.57)
            found = det.detect(cv.cvtColor(cv.resize(rgb, size), cv.COLOR_RGB2BGR))[1]
            if found is None:
                continue
            for candidate in found:
                candidate[:14] /= scale
                boxes.append(candidate)
        for x, y, b, c, *land in boxes:
            if b < 30:
                continue
            expected = np.array(land[:6]).reshape(3, 2)
            if any(
                np.linalg.norm(q[[468, 473]].mean(0) * [w, h] - expected[:2].mean(0))
                < 0.18 * b
                for q in faces
            ):
                continue
            best = None
            score = 0.28
            # Overlapping crops can both return the nearer face. Re-score tighter,
            # mirrored and shifted crops by their alignment with this detector box.
            for pad, shift, flip in [
                (0.38, 0, False),
                (0.22, 0.12, False),
                (0.18, -0.12, True),
                (0.30, 0, True),
                (0.12, 0, False),
                (0.22, 0.23, True),
                (0.28, -0.2, False),
                (0.36, 0.22, False),
            ]:
                x0 = max(0, int(x + (shift - pad) * b))
                x1 = min(w, int(x + (1 + shift + pad) * b))
                y0 = max(0, int(y - pad * c))
                y1 = min(h, int(y + (1 + pad) * c))
                crop = rgb[y0:y1, x0:x1]
                if crop.size == 0:
                    continue
                crop = np.ascontiguousarray(crop[:, ::-1] if flip else crop)
                found = _model.detect(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=crop)
                ).face_landmarks
                if not found:
                    continue
                pts = np.array(
                    [
                        [
                            x0 + (1 - p.x if flip else p.x) * (x1 - x0),
                            y0 + p.y * (y1 - y0),
                        ]
                        for p in found[0]
                    ],
                    "f",
                )
                keys = pts[[473, 468, 1] if flip else [468, 473, 1]]
                err = np.linalg.norm(keys - expected, axis=1).mean() / b
                if err >= score:
                    continue
                pts /= np.array([w, h], "f")
                if any(
                    np.linalg.norm((pts[OVAL].mean(0) - q[OVAL].mean(0)) * [w, h])
                    < 0.39 * b
                    for q in faces
                ):
                    continue
                best = pts
                score = err
                if err < 0.09:
                    break
            if best is not None:
                faces.append(best)
    return sorted(faces, key=lambda f: f[OVAL, 0].mean())


def blur(a, s):
    # Approximate broad Gaussian bands at a reduced scale on high-res portraits.
    if s < 5:
        return cv.GaussianBlur(a, (0, 0), max(0.45, s))
    h, w = a.shape[:2]
    small = cv.resize(a, None, fx=3 / s, fy=3 / s, interpolation=cv.INTER_AREA)
    return cv.resize(
        cv.GaussianBlur(small, (0, 0), 3), (w, h), interpolation=cv.INTER_LINEAR
    )


def face_pass(data, points, settings):
    h, w = data.shape[:2]
    xy = np.rint(points * [w, h]).astype("int32")
    x, y, b, c = cv.boundingRect(xy[OVAL])
    s = min(b, c)
    if s < 30:
        return None
    x0 = max(0, x)
    y0 = max(0, y)
    sl = np.s_[y0 : min(y + c, h), x0 : min(x + b, w)]
    xy -= [x0, y0]
    a = data[sl].astype("f")
    limit = np.iinfo(data.dtype).max
    # Process normalized local display-like values, then invert to source precision.
    a /= limit
    white = max(0.005, float(np.percentile(a, 97)))
    a = np.sqrt(a / white)
    lum = a @ np.array([0.2126, 0.7152, 0.0722], "f")
    m = np.zeros_like(lum)
    cv.fillPoly(m, [xy[OVAL]], 1)
    for region in PROTECT:
        cv.fillConvexPoly(m, cv.convexHull(xy[region]), 0)
    radius = max(1, round(s * 0.018))
    m = cv.erode(
        m,
        cv.getStructuringElement(cv.MORPH_ELLIPSE, (2 * radius + 1,) * 2),
        borderValue=0,
    )
    if m.sum() < 20:
        return None
    # Estimate chromaticity from this face rather than using a fixed skin hue.
    chroma = a / (lum[:, :, None] + 0.035)
    samples = m > 0.5
    center = np.median(chroma[samples], axis=0)
    delta = np.linalg.norm(chroma - center, axis=2)
    ref = max(0.05, float(np.median(lum[samples])))
    edge = abs(lum - blur(lum, s * 0.008))
    m *= (
        np.clip((0.29 - delta) / 0.16, 0, 1)
        * np.clip((lum / ref - 0.47) * 3, 0, 1)
        * np.clip(1 - edge / 0.105, 0, 1)
    )
    m = blur(m, s * 0.009).clip(0, 1)
    weight = m[:, :, None]
    fine = blur(a, max(0.65, s * 0.002))
    low = blur(fine, s * 0.016)
    # Reduce smoothing across strong local edges. Retain the fine residual.
    var = np.maximum(0, blur(lum * lum, s * 0.016) - blur(lum, s * 0.016) ** 2)
    flat = 0.004 / (0.004 + var)
    soften = settings["Smooth"] * 0.01
    texture = settings["Texture"] * 0.01
    corr = (low - fine) * (soften * flat[:, :, None]) + (fine - a) * (
        soften * (1 - texture)
    )
    tone = blur(chroma, s * 0.042) - chroma
    corr += tone.clip(-0.08, 0.08) * lum[:, :, None] * (settings["Even tone"] * 0.007)
    shine = np.maximum(lum - max(ref * 1.12, float(np.percentile(lum[samples], 82))), 0)
    corr -= shine[:, :, None] * (settings["Shine"] * 0.007)
    if settings["Blemishes"] and s >= 85:
        # Compact dark or reddish deviations, never large contours or isolated pores.
        spot = blur(lum, s * 0.004)
        dark = blur(lum, s * 0.018) - spot
        red = chroma[:, :, 0] - chroma[:, :, 1]
        redness = blur(red, s * 0.005) - blur(red, s * 0.02)
        candidates = np.uint8(
            ((dark > 0.026) | ((redness > 0.045) & (dark > 0.006))) & (m > 0.42)
        )
        num, labels, stats, _ = cv.connectedComponentsWithStats(candidates)
        bw, bh, area = stats[:, 2:].T
        good = (
            (area >= max(3, s * s * 0.000025))
            & (area < s * s * 0.0012)
            & (np.maximum(bw, bh) < s * 0.047)
            & (np.maximum(bw, bh) < 2.6 * np.minimum(bw, bh))
        )
        good[0] = False
        spots = blur(good[labels].astype("f"), s * 0.003)
        corr += (
            np.clip(low - a, -0.08, 0.10)
            * spots[:, :, None]
            * (settings["Blemishes"] * 0.007)
        )
    if settings["Under eyes"]:
        under = np.zeros_like(m)
        for outer, inner, lower, cheek in [(33, 133, 145, 205), (263, 362, 374, 425)]:
            vec = xy[inner] - xy[outer]
            width = np.linalg.norm(vec)
            if width < s * 0.075:
                continue
            center = xy[lower] * 0.71 + xy[cheek] * 0.29
            cv.ellipse(
                under,
                tuple(np.rint(center).astype(int)),
                (max(1, int(width * 0.56)), max(1, int(width * 0.24))),
                float(np.degrees(np.arctan2(vec[1], vec[0]))),
                0,
                360,
                1,
                -1,
            )
        shade = np.clip(blur(lum, s * 0.08) - lum + 0.025, 0, 0.135)
        corr += (blur(under, s * 0.021) * shade * (settings["Under eyes"] * 0.007))[
            :, :, None
        ]
    m[m < 1 / 255] = 0
    result = (np.maximum(a + weight * corr, 0) ** 2 * white * limit).clip(0, limit)
    result[m == 0] = data[sl][m == 0]
    return sl, m, np.rint(result).astype(data.dtype)


_segmenter = None


def body_pass(data, small, faces, settings, amount, mask):
    global _segmenter
    import mediapipe as mp

    with _lock:
        if _segmenter is None:
            v = mp.tasks.vision
            opts = v.ImageSegmenterOptions(
                base_options=mp.tasks.BaseOptions(
                    model_asset_buffer=Path("body_skin.tflite").read_bytes()
                ),
                output_confidence_masks=True,
            )
            _segmenter = v.ImageSegmenter.create_from_options(opts)
        res = _segmenter.segment(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(small))
        )
        index = _segmenter.labels.index("body-skin")
        prob = res.confidence_masks[index].numpy_view().squeeze().copy()
    h, w = data.shape[:2]
    sh, sw = prob.shape
    matte = np.clip((prob - 0.42) / 0.38, 0, 1)
    for pts in faces:
        cv.fillPoly(matte, [np.rint(pts[OVAL] * [sw, sh]).astype("int32")], 0)
    matte = blur(cv.erode(matte, np.ones((3, 3), np.uint8)), 1.3)
    weights = cv.resize(np.uint8(matte * 255), (w, h))
    # Strips with overlap keep the full-resolution memory cost bounded.
    sigma = max(1.2, max(w, h) * 0.002)
    margin = round(5 * sigma)
    limit = np.iinfo(data.dtype).max
    tail = None
    for y in range(0, h, 384):
        end = min(h, y + 384)
        start = max(0, y - margin)
        stop = min(h, end + margin)
        a = data[start:stop].astype("f")
        if tail is not None:
            a[: y - start] = tail
        tail = a[end - start - margin : end - start].copy()
        if not weights[y:end].any():
            continue
        a /= limit
        mid = blur(a, max(0.6, sigma * 0.18))
        low = blur(mid, sigma)
        diff = low - mid
        lum = diff.mean(2, keepdims=True)
        strength = (
            (weights[start:stop, :, None] / 255.0)
            * (amount * 0.01)
            / (1 + (abs(lum) / 0.04) ** 2)
        )
        change = (
            diff * (settings["Smooth"] * 0.009)
            + (mid - a) * (1 - settings["Texture"] * 0.01) * 0.45
        )
        change += (diff - lum) * (settings["Even tone"] * 0.005) + np.minimum(
            lum, 0
        ) * (settings["Shine"] * 0.005)
        cut = slice(y - start, end - start)
        data[y:end] = np.rint(
            np.clip(a[cut] + strength[cut] * change[cut], 0, 1) * limit
        ).astype(data.dtype)
    if mask is not None:
        np.maximum(mask, weights, out=mask)


def refine(data, recipe, inspector=None):
    if not recipe or not (recipe.get("enabled") or inspector is not None):
        return data
    h, w = data.shape[:2]
    scale = min(1.0, 1280 / max(w, h))
    small = cv.resize(data, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
    if data.dtype == np.uint16:
        small = np.uint8(
            255 * np.sqrt(np.clip(small / max(1, np.percentile(small, 99.7)), 0, 1))
        )
    faces = landmarks(small)
    mask = np.zeros((h, w), np.uint8) if inspector is not None else None
    if recipe.get("body", 0) > 0 and recipe.get("enabled"):
        body_pass(
            data,
            small,
            faces,
            dict(DEFAULT, **recipe.get("all", {})),
            recipe["body"],
            mask,
        )
    centers = [q[OVAL].mean(0) for q in faces]
    for i, pts in enumerate(faces):
        opts = dict(DEFAULT, **recipe.get("all", {}))
        # Per-frame overrides only match their saved normalized landmark location.
        for override in recipe.get("faces", []):
            anchors = centers if "center" in override else [q[1] for q in faces]
            at = override.get("center", override["at"])
            distances = [np.linalg.norm(pt - at) for pt in anchors]
            if distances[i] < 0.035 and i == np.argmin(distances):
                opts.update(override["values"])
                break
        part = face_pass(data, pts, opts)
        if part is None:
            continue
        sl, m, result = part
        if recipe.get("enabled"):
            data[sl] = result
        if mask is not None:
            mask[sl] = np.maximum(mask[sl], np.uint8(m * 255))
    if inspector is not None:
        inspector.update(
            mask=mask,
            faces=[p[1].tolist() for p in faces],
            centers=[p.tolist() for p in centers],
        )
    return data
