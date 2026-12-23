import numpy as np
from numba import njit, prange, set_num_threads

set_num_threads(3)


@njit(cache=True)
def encode(v):
    v = 12.92 * v if v < 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
    return v + 0.18 * v * (1 - v) * (v - 0.48)


@njit(cache=True, parallel=True)
def finish(a, gain, field, density):
    out = np.empty(a.shape, np.uint8)
    for i in prange(a.shape[0]):
        for j in range(a.shape[1]):
            r = a[i, j, 0] * gain[0]
            g = a[i, j, 1] * gain[1]
            b = a[i, j, 2] * gain[2]
            k = field[i, j] / 65535
            peak = max(r, g, b) * k
            if peak > 0.55:
                e = peak - 0.55
                k *= (0.55 + e / (1 + e / 0.46)) / peak
            r = encode(r * k)
            g = encode(g * k)
            b = encode(b * k)
            top = max(r, g, b)
            low = min(r, g, b)
            delta = top - low
            skin = 0.0
            if top == r and delta > 0 and g >= b:
                skin = max(0.0, 1 - abs(60 * (g - b) / delta - 26) / 28)
            # HSV saturation scale at fixed hue and value.
            factor = density * low / (top + 1e-9) * (1 - skin)
            out[i, j, 0] = min(255, max(0, (r + (r - top) * factor) * 255 + 0.5))
            out[i, j, 1] = min(255, max(0, (g + (g - top) * factor) * 255 + 0.5))
            out[i, j, 2] = min(255, max(0, (b + (b - top) * factor) * 255 + 0.5))
    return out
