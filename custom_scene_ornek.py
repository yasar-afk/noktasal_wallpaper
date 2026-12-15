"""custom_scene_ornek.py - Kendi canli ASCII duvar kagidini yazmak icin ornek sablon.

Calistirmak icin:
    python ascii_wallpaper.py --scene custom_scene_ornek.py
    python ascii_wallpaper.py --scene custom_scene_ornek.py --window
"""

import numpy as np


def render(t, cols, rows):
    """Her karede cagirilir.

    Parametreler:
        t    : Gecen sure (saniye, float)
        cols : Yatay ASCII hucre sayisi
        rows : Dikey ASCII hucre sayisi

    Donus:
        (rows, cols, 3) boyutunda, 0.0 - 1.0 arasi float32 RGB NumPy dizisi.
    """
    y, x = np.mgrid[0:rows, 0:cols]
    nx = (x / max(1, cols - 1)) * 2.0 - 1.0
    ny = (y / max(1, rows - 1)) * 2.0 - 1.0

    # Merkezden yayilan neon dalga halkalari
    dist = np.sqrt(nx * nx + (ny * 1.4) ** 2)
    wave = 0.5 + 0.5 * np.sin(dist * 14.0 - t * 4.0)
    glow = np.exp(-dist * 1.6)

    r = wave * 0.25 + glow * (0.5 + 0.5 * np.sin(t))
    g = wave * 0.85 * glow
    b = np.clip(0.35 + wave * 0.65, 0.0, 1.0)

    return np.stack([r, g, b], axis=-1).astype(np.float32)
