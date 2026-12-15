#!/usr/bin/env python3
"""scenes.py - Procedural animated RGB scenes for noktasal_wallpaper.

Every scene exposes `render(t, dt)` returning a (rows, cols, 3) float32 array in 0..1.
Users can also pass any custom `.py` file defining `render(t, cols, rows)` or `Scene(cols, rows)`.
"""

import importlib.util
import os
import numpy as np


def _value_noise(h, w, scale, seed, octaves=3):
    rs = np.random.RandomState(seed)
    out = np.zeros((h, w), np.float32)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        s = max(2, int(scale / (2 ** o)))
        g = rs.rand(h // s + 2, w // s + 2).astype(np.float32)
        out += np.repeat(np.repeat(g, s, 0), s, 1)[:h, :w] * amp
        total += amp
        amp *= 0.5
    return out / max(total, 1e-6)


class MatrixScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rs = np.random.RandomState(42)
        self.speed = rs.uniform(10.0, 26.0, size=cols).astype(np.float32)
        self.offset = rs.uniform(0.0, rows * 2.0, size=cols).astype(np.float32)
        self.length = rs.uniform(max(8, rows * 0.25), max(16, rows * 0.75), size=cols).astype(np.float32)
        self.y = np.arange(rows, dtype=np.float32)[:, None]
        self.flicker = rs.rand(rows, cols).astype(np.float32)

    def render(self, t, dt):
        head = (self.offset + t * self.speed) % (self.rows + self.length)
        dist = head[None, :] - self.y
        active = (dist >= 0.0) & (dist < self.length[None, :])
        trail = np.where(active, 1.0 - (dist / self.length[None, :]), 0.0) ** 1.6
        # Subtle animated character shimmer
        shimmer = 0.78 + 0.22 * np.sin(t * 7.0 + self.flicker * 12.0)
        body = trail * shimmer
        is_head = (dist >= 0.0) & (dist < 1.3)
        rgb = np.zeros((self.rows, self.cols, 3), np.float32)
        rgb[..., 0] = np.where(is_head, 0.85, body * 0.10)
        rgb[..., 1] = np.where(is_head, 1.00, body * 0.95)
        rgb[..., 2] = np.where(is_head, 0.88, body * 0.28)
        return np.clip(rgb, 0.0, 1.0)


class PlasmaScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        y, x = np.mgrid[0:rows, 0:cols]
        self.x = (x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0
        self.y = ((y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0) * (rows * 2.0 / max(1, cols))

    def render(self, t, dt):
        v1 = np.sin(self.x * 3.5 + t * 0.9)
        v2 = np.sin(self.y * 4.2 - t * 0.7)
        v3 = np.sin((self.x + self.y) * 3.0 + t * 0.6)
        cx = self.x + 0.4 * np.sin(t * 0.4)
        cy = self.y + 0.4 * np.cos(t * 0.5)
        v4 = np.sin(np.sqrt(cx * cx + cy * cy) * 6.0 - t * 1.4)
        v = (v1 + v2 + v3 + v4) * 0.25  # -1..1
        r = 0.5 + 0.5 * np.sin(np.pi * v + 0.0 + t * 0.2)
        g = 0.5 + 0.5 * np.sin(np.pi * v + 2.1 - t * 0.15)
        b = 0.5 + 0.5 * np.sin(np.pi * v + 4.2 + t * 0.25)
        rgb = np.stack([r, g, b], axis=-1).astype(np.float32)
        return np.clip(rgb * 0.85, 0.0, 1.0)


class FireScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.heat = np.zeros((rows, cols), np.float32)
        self.rs = np.random.RandomState(7)

    def render(self, t, dt):
        # Seed embers along bottom two rows
        self.heat[-1, :] = 0.65 + 0.35 * self.rs.rand(self.cols)
        self.heat[-2, :] = np.maximum(self.heat[-2, :], 0.45 * self.rs.rand(self.cols))
        # Scroll upward & diffuse
        up = np.roll(self.heat, -1, axis=0)
        left = np.roll(up, -1, axis=1)
        right = np.roll(up, 1, axis=1)
        below = np.roll(up, -1, axis=0)
        cooling = 0.015 + 0.035 * self.rs.rand(self.rows, self.cols).astype(np.float32)
        self.heat = np.clip((up * 0.42 + left * 0.20 + right * 0.20 + below * 0.18) - cooling, 0.0, 1.0)
        h = self.heat
        r = np.clip(h * 1.7, 0.0, 1.0)
        g = np.clip((h - 0.28) * 1.5, 0.0, 1.0)
        b = np.clip((h - 0.68) * 2.5, 0.0, 1.0)
        return np.stack([r, g, b], axis=-1)


class RainScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rs = np.random.RandomState(99)
        n_drops = max(40, cols // 2)
        self.dx = rs.uniform(0, cols, n_drops).astype(np.float32)
        self.dy = rs.uniform(0, rows, n_drops).astype(np.float32)
        self.spd = rs.uniform(22.0, 44.0, n_drops).astype(np.float32)
        self.col_idx = rs.randint(0, 3, n_drops)
        self.palette = np.array([
            [0.15, 0.85, 1.00],
            [0.95, 0.25, 0.85],
            [0.45, 0.55, 1.00],
        ], np.float32)
        y = np.arange(rows, dtype=np.float32)[:, None] / max(1, rows - 1)
        self.bg = np.zeros((rows, cols, 3), np.float32)
        self.bg[..., 0] = 0.02 + 0.06 * y
        self.bg[..., 1] = 0.02 + 0.03 * y
        self.bg[..., 2] = 0.08 + 0.14 * y

    def render(self, t, dt):
        frame = self.bg.copy()
        step = max(0.001, min(dt, 0.1))
        self.dy = (self.dy + self.spd * step)
        self.dx = (self.dx + self.spd * 0.18 * step) % self.cols
        reset = self.dy >= self.rows
        self.dy[reset] -= self.rows
        for k in range(5):
            yy = (self.dy.astype(np.int32) - k) % self.rows
            xx = (self.dx.astype(np.int32) - int(k * 0.2)) % self.cols
            fade = (5 - k) / 5.0
            frame[yy, xx] = np.maximum(frame[yy, xx], self.palette[self.col_idx] * fade)
        return np.clip(frame, 0.0, 1.0)


class StarfieldScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rs = np.random.RandomState(13)
        n = max(120, (cols * rows) // 45)
        self.sx = rs.uniform(-1.0, 1.0, n).astype(np.float32)
        self.sy = rs.uniform(-1.0, 1.0, n).astype(np.float32)
        self.sz = rs.uniform(0.05, 1.0, n).astype(np.float32)
        self.tint = rs.uniform(0.7, 1.0, (n, 3)).astype(np.float32)
        self.tint[:, 2] = np.clip(self.tint[:, 2] + 0.15, 0, 1)
        self.nebula = _value_noise(rows, cols, max(rows // 3, 4), seed=5) * 0.16

    def render(self, t, dt):
        step = max(0.001, min(dt, 0.1))
        self.sz -= 0.45 * step
        dead = self.sz <= 0.03
        if dead.any():
            self.sz[dead] = 1.0
        px = ((self.sx / self.sz) * 0.5 + 0.5) * self.cols
        py = ((self.sy / self.sz) * 0.5 + 0.5) * self.rows
        ok = (px >= 0) & (px < self.cols) & (py >= 0) & (py < self.rows)
        frame = np.zeros((self.rows, self.cols, 3), np.float32)
        frame[..., 0] = self.nebula * 0.45
        frame[..., 1] = self.nebula * 0.25
        frame[..., 2] = self.nebula * 0.95
        ix = px[ok].astype(np.int32)
        iy = py[ok].astype(np.int32)
        bright = np.clip(1.15 - self.sz[ok], 0.15, 1.0)[:, None] * self.tint[ok]
        frame[iy, ix] = np.maximum(frame[iy, ix], bright)
        return np.clip(frame, 0.0, 1.0)


class CityScene:
    """Night city skyline + glowing windows + colorful fireworks."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rs = np.random.RandomState(21)
        self.rs = rs
        Y, X = np.mgrid[0:rows, 0:cols]
        self.Y = Y.astype(np.float32)
        self.X = X.astype(np.float32)

        t = self.Y / max(rows - 1, 1)
        sky = (
            np.array([0.015, 0.015, 0.05], np.float32) * (1 - t)[..., None]
            + np.array([0.07, 0.035, 0.10], np.float32) * t[..., None]
        )
        cloud = _value_noise(rows, cols, max(rows // 3, 4), seed=7)
        cloud *= np.clip(1.0 - self.Y / (rows * 0.75), 0, 1)
        sky += cloud[..., None] * np.array([0.12, 0.06, 0.20], np.float32)
        glow = np.exp(-(((rows - self.Y) / (rows * 0.24)) ** 2))
        sky += glow[..., None] * np.array([0.14, 0.05, 0.02], np.float32)

        heights = np.zeros(cols, np.int32)
        x = 0
        while x < cols:
            bw = int(rs.randint(max(4, cols // 45), max(10, cols // 18)))
            h = 0 if rs.rand() < 0.12 else int(rs.randint(rows // 6, rows // 2 + 1))
            heights[x:x + bw] = h
            x += bw
        d = (rows - 1) - self.Y
        bmask = d < heights[X.astype(np.int32)]
        bshade = 0.035 + 0.025 * _value_noise(rows, cols, 6, seed=11)
        buildings = np.stack([bshade * 0.8, bshade * 0.9, bshade * 1.3], -1)

        win = (
            ((X.astype(np.int32) % 6) <= 1)
            & ((Y.astype(np.int32) % 4) == 1)
            & (rs.rand(rows, cols) < 0.55)
            & bmask
        )
        wcol = np.array([1.0, 0.78, 0.35], np.float32) * (0.5 + 0.5 * rs.rand(rows, cols))[..., None]
        buildings = np.where(win[..., None], wcol, buildings)

        self.base = np.where(bmask[..., None], buildings, np.clip(sky, 0, 1))
        self.stars_y = rs.randint(0, max(1, int(rows * 0.55)), size=max(30, cols // 4))
        self.stars_x = rs.randint(0, cols, size=max(30, cols // 4))
        self.stars_phase = rs.uniform(0, 6.28, size=max(30, cols // 4))

        self.palette = np.array([
            [1.0, 0.35, 0.35], [1.0, 0.78, 0.28], [0.35, 1.0, 0.68],
            [0.38, 0.72, 1.0], [0.85, 0.45, 1.0], [1.0, 1.0, 1.0],
        ], np.float32)
        self.bursts = []
        self.next_burst = 0.0

    def _spawn_burst(self, t):
        cx = float(self.rs.uniform(self.cols * 0.15, self.cols * 0.85))
        cy = float(self.rs.uniform(self.rows * 0.12, self.rows * 0.48))
        n = 55
        ang = self.rs.uniform(0, 2 * np.pi, n).astype(np.float32)
        spd = self.rs.uniform(6.0, 22.0, n).astype(np.float32)
        col = self.palette[int(self.rs.randint(0, len(self.palette)))]
        self.bursts.append((t, cx, cy, ang, spd, col))

    def render(self, t, dt):
        frame = self.base.copy()
        twinkle = 0.35 + 0.45 * (0.5 + 0.5 * np.sin(t * 2.5 + self.stars_phase))
        frame[self.stars_y, self.stars_x] = np.maximum(
            frame[self.stars_y, self.stars_x], twinkle[:, None]
        )

        if t >= self.next_burst:
            self._spawn_burst(t)
            self.next_burst = t + float(self.rs.uniform(0.55, 1.35))

        alive = []
        for t0, cx, cy, ang, spd, col in self.bursts:
            age = t - t0
            if age > 1.8:
                continue
            alive.append((t0, cx, cy, ang, spd, col))
            fade = max(0.0, 1.0 - age / 1.8) ** 1.4
            px = cx + np.cos(ang) * spd * age * 1.8
            py = cy + np.sin(ang) * spd * age * 0.7 + 3.5 * (age ** 2)
            ok = (px >= 0) & (px < self.cols) & (py >= 0) & (py < self.rows)
            if ok.any():
                ix, iy = px[ok].astype(np.int32), py[ok].astype(np.int32)
                frame[iy, ix] = np.maximum(frame[iy, ix], col * fade)
        self.bursts = alive
        return np.clip(frame, 0.0, 1.0)


BUILTIN_SCENES = {
    "matrix": MatrixScene,
    "city": CityScene,
    "plasma": PlasmaScene,
    "fire": FireScene,
    "rain": RainScene,
    "starfield": StarfieldScene,
}


class _CustomWrapper:
    def __init__(self, mod, cols, rows):
        self.cols, self.rows = cols, rows
        if hasattr(mod, "Scene"):
            self.obj = mod.Scene(cols, rows)
            self.fn = None
        elif hasattr(mod, "render"):
            self.obj = None
            self.fn = mod.render
        else:
            raise ValueError("Ozel sahne dosyasinda 'render(t, cols, rows)' veya 'Scene' sinifi olmali.")

    def render(self, t, dt):
        if self.obj is not None:
            out = self.obj.render(t, dt)
        else:
            out = self.fn(t, self.cols, self.rows)
        arr = np.asarray(out, dtype=np.float32)
        if arr.shape != (self.rows, self.cols, 3):
            raise ValueError(f"Beklenen sekil {(self.rows, self.cols, 3)}, gelen {arr.shape}")
        return np.clip(arr, 0.0, 1.0)


def create_scene(spec, cols, rows):
    """Create a built-in scene by name or load a custom `.py` scene file."""
    key = spec.strip().lower()
    if key in BUILTIN_SCENES:
        return BUILTIN_SCENES[key](cols, rows)
    if os.path.exists(spec):
        sp = importlib.util.spec_from_file_location("user_ascii_scene", spec)
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        return _CustomWrapper(mod, cols, rows)
    raise SystemExit(
        f"Bilinmeyen sahne '{spec}'. Hazir sahneler: {', '.join(BUILTIN_SCENES.keys())} "
        "veya gecerli bir .py sahne dosyasi verin."
    )
