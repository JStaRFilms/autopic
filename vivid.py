from rich import *


@njit(cache=True, parallel=True)
def color(out, maps, bold, daylight=False):
    for i in prange(out.shape[0]):
        for j in range(out.shape[1]):
            r, g, b = out[i, j, 0] / 255.0, out[i, j, 1] / 255.0, out[i, j, 2] / 255.0
            y = 0.2126 * r + 0.7152 * g + 0.0722 * b
            hi = max(r, g, b)
            lo = min(r, g, b)
            d = hi - lo
            face, lift, warm = maps[i, j, 0], maps[i, j, 1], maps[i, j, 2]
            mid = max(0.0, 1 - ((y - 0.45) / 0.39) ** 2)
            # Lift the midtones of underlit faces, not whites or deep blacks.
            target = y + mid * lift
            hue = (
                max(0.0, 1 - abs(60 * (g - b) / (d + 1e-6) - 26) / 34)
                if r == hi
                else 0.0
            )
            skin = hue * min(1.0, d / 0.055)
            boost = (0.43 - 0.22 * skin - 0.10 * face) * (1 - 0.83 * d / (hi + 0.001))
            if bold:
                # Additional S curve with a protected toe and softer skin response.
                target += (
                    0.81
                    * target
                    * (1 - target)
                    * (target - 0.43)
                    * (1 - 0.57 * face)
                    * min(1.0, (1 - target) * 3.5)
                )
                boost += (0.42 - 0.18 * skin - 0.14 * face) * (
                    1 - 0.89 * d / (hi + 0.001)
                )
                warm += 0.009 * face
            if daylight:
                target += (
                    0.032 * np.exp(-(((target - 0.66) / 0.145) ** 2)) * (1 - 0.7 * face)
                )
                boost += (
                    0.32
                    * (1 - 0.8 * skin)
                    * (1 - 0.7 * face)
                    * max(0.0, 1 - d / (hi + 0.001))
                )
            scale = 1 + boost + 0.6 * lift
            red = (r - y) * scale + warm * mid
            blue = (b - y) * scale - warm * mid
            green = -(0.2126 * red + 0.0722 * blue) / 0.7152
            fit = min(
                1.0,
                (1 - target) / (max(red, green, blue) + 1e-7),
                target / (1e-7 - min(red, green, blue)),
            )
            if daylight:
                # Compress bright RGB peaks continuously rather than pinning a channel at 255.
                fit = min(1.0, target / (1e-7 - min(red, green, blue)))
                peak = target + fit * max(red, green, blue)
                if peak > 0.82:
                    e = peak - 0.82
                    ratio = (0.82 + 0.164 * np.tanh(e / 0.164)) / peak
                    target *= ratio
                    fit *= ratio
            out[i, j, 0] = round(255 * (target + fit * red))
            out[i, j, 1] = round(255 * (target + fit * green))
            out[i, j, 2] = round(255 * (target + fit * blue))


def vivid(a, gain, field, sm, mask, opts):
    h, w = mask.shape
    sample = sm * cv.resize(field, (w, h))[:, :, None]
    peak = np.percentile(sample.max(2), 99.8)
    knee = float(np.interp(peak, [0.98, 1.15, 1.65, 3], [0.9999, 0.86, 0.72, 0.59]))
    rgb = np.clip(1.055 * sample ** (1 / 2.4) - 0.055, 0, 1)
    y = rgb @ np.array([0.2126, 0.7152, 0.0722], "f")
    black, q1, q3 = np.percentile(y, [0.5, 25, 75])
    toe = float(np.clip((black - 0.035) * 1.45, 0, 0.18))
    strength = float(np.clip(1.29 - 1.15 * (q3 - q1), 0.59, 1.05))
    x = np.linspace(0, 1, 65536)
    curve = x - toe * (1 - np.exp(-x / (toe + 0.02))) * (1 - x) ** 2.15
    curve += (
        strength
        * curve
        * (1 - curve)
        * (curve - 0.36)
        * np.clip((0.92 - curve) / 0.32, 0, 1)
    )
    assert np.all(np.diff(curve) >= 0)
    det.setInputSize((w, h))
    faces = det.detect(np.uint8(rgb[:, :, ::-1] * 255))[1]
    yy, xx = np.mgrid[:h, :w].astype("f")
    maps = np.zeros((h, w, 3), "f")
    measures = []
    for left, top, b, c, *_ in [] if faces is None else faces:
        if b < 15:
            continue
        dist = ((xx - left - b * 0.5) / b) ** 2 + ((yy - top - c * 0.52) / c) ** 2
        patch = rgb[(dist < 0.14) & (y > 0.07) & (y < 0.83)]
        if len(patch) < 35:
            continue
        r, g, bl = np.median(patch, axis=0)
        level = 0.2126 * r + 0.7152 * g + 0.0722 * bl
        # Match toward a comfortable range, retaining differences in complexion.
        lift = float(np.clip((0.53 - level) * 0.42 + 0.014, 0, 0.105))
        warm = float(np.clip((0.15 - (r - bl)) * 0.16, 0, 0.024))
        soft = np.exp(-dist * 2.35)
        maps = np.maximum(maps, soft[:, :, None] * np.array([1, lift, warm], "f"))
        measures.append([round(float(level), 3), round(lift, 3), round(warm, 3)])
    for u, v, b, c in manual.get(current, []):
        dist = ((xx / w - u) / b) ** 2 + ((yy / h - v) / c) ** 2
        maps = np.maximum(
            maps, np.exp(-dist * 2)[:, :, None] * np.array([1, 0.103, 0.012], "f")
        )
    out = apply(
        a,
        gain,
        field,
        curve,
        knee,
        0.04,
        cv.resize(maps[:, :, 0] * 0.55, a.shape[1::-1]),
    )
    color(out, cv.resize(maps, a.shape[1::-1]), bold, daylight)
    return out, dict(
        bold=bold,
        daylight=daylight,
        toe=toe,
        contrast=strength,
        knee=knee,
        face_adjustments=measures,
        windows=manual.get(current, []),
    )


manual = {}
current = ""
bold = False
daylight = False
