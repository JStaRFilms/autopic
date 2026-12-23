from develop import *
from finish import njit, prange


@njit(cache=True, parallel=True)
def apply(a, gain, field, curve, knee, density, protect):
    out = np.empty(a.shape, np.uint8)
    for i in prange(a.shape[0]):
        for j in range(a.shape[1]):
            k = field[i, j] / 65535
            r = a[i, j, 0] * gain[0] * k
            g = a[i, j, 1] * gain[1] * k
            b = a[i, j, 2] * gain[2] * k
            peak = max(r, g, b)
            if peak > knee:
                e = peak - knee
                ratio = (knee + e / (1 + e / (1 - knee))) / peak
                r *= ratio
                g *= ratio
                b *= ratio
            r = srgb(r)
            g = srgb(g)
            b = srgb(b)
            y = 0.2126 * r + 0.7152 * g + 0.0722 * b
            top = max(r, g, b)
            low = min(r, g, b)
            d = top - low
            warm = 0.0
            if top == r and d > 0 and g >= b:
                warm = max(0.0, 1 - abs(60 * (g - b) / d - 26) / 32) * min(
                    1.0, d / 0.075
                )
            skin = warm * protect[i, j]
            target = curve[min(65535, int(y * 65535 + 0.5))]
            target += (y - target) * skin * 0.63
            sat = 1 + density * (1 - 0.7 * warm) * (1 - d / (top + 1e-7))
            chroma = min(
                sat * (target / (y + 1e-7)) ** 0.72,
                target / (y - low + 1e-8),
                (1 - target) / (top - y + 1e-8),
            )
            out[i, j, 0] = int(255 * (target + (r - y) * chroma) + 0.5)
            out[i, j, 1] = int(255 * (target + (g - y) * chroma) + 0.5)
            out[i, j, 2] = int(255 * (target + (b - y) * chroma) + 0.5)
    return out


@njit(cache=True)
def srgb(v):
    return 12.92 * v if v < 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def rich(a, gain, field, sm, mask, opts):
    sample = sm * cv.resize(field, sm.shape[1::-1])[:, :, None]
    peak = np.percentile(sample.max(2), 99.8)
    knee = float(np.interp(peak, [0.98, 1.15, 1.65, 3], [1.0, 0.86, 0.72, 0.59]))
    if knee == 1.0:
        knee = 0.9999
    luma = (np.maximum(sample, 0) ** (1 / 2.4) * 1.055 - 0.055) @ np.array(
        [0.2126, 0.7152, 0.0722]
    )
    black, q1, q3 = np.percentile(luma, [0.5, 25, 75])
    toe = float(np.clip((black - 0.032) * 1.22, 0, 0.145))
    contrast = float(np.clip(0.68 - 0.87 * (q3 - q1), 0.22, 0.5))
    x = np.linspace(0, 1, 65536)
    # Smooth toe, never subtract a fixed black level from deep tones.
    curve = x - toe * (1 - np.exp(-x / (toe + 0.018))) * (1 - x) ** 2.1
    curve += (
        contrast
        * curve
        * (1 - curve)
        * (curve - 0.39)
        * np.clip((0.91 - curve) / 0.25, 0, 1)
    )
    protection = cv.resize(mask, a.shape[1::-1])
    density = opts.get("density", 0.245)
    return apply(a, gain, field, curve, knee, density, protection), dict(
        black=black, toe=toe, knee=knee, contrast=contrast, density=density
    )
