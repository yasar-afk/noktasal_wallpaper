#!/usr/bin/env python3
"""scenes.py - Rich procedural animated RGB scenes for noktasal_wallpaper.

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
        self.speed = rs.uniform(10.0, 28.0, size=cols).astype(np.float32)
        self.offset = rs.uniform(0.0, rows * 2.0, size=cols).astype(np.float32)
        self.length = rs.uniform(max(8, rows * 0.25), max(18, rows * 0.78), size=cols).astype(np.float32)
        self.y = np.arange(rows, dtype=np.float32)[:, None]
        self.flicker = rs.rand(rows, cols).astype(np.float32)
        self.bg_grid = _value_noise(rows, cols, max(rows // 4, 3), seed=19) * 0.10

    def render(self, t, dt):
        head = (self.offset + t * self.speed) % (self.rows + self.length)
        dist = head[None, :] - self.y
        active = (dist >= 0.0) & (dist < self.length[None, :])
        trail = np.where(active, 1.0 - (dist / self.length[None, :]), 0.0) ** 1.5
        shimmer = 0.78 + 0.22 * np.sin(t * 7.0 + self.flicker * 12.0)
        body = trail * shimmer
        is_head = (dist >= 0.0) & (dist < 1.35)
        rgb = np.zeros((self.rows, self.cols, 3), np.float32)
        rgb[..., 0] = np.where(is_head, 0.88, body * 0.12)
        rgb[..., 1] = np.where(is_head, 1.00, np.maximum(body * 0.96, self.bg_grid))
        rgb[..., 2] = np.where(is_head, 0.90, body * 0.30)
        return np.clip(rgb, 0.0, 1.0)


class BlackHoleScene:
    """Interstellar-style spinning accretion disk + gravitational photon ring."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        y, x = np.mgrid[0:rows, 0:cols]
        # Correct for 1:2 ASCII cell aspect ratio (rows are twice as tall as cols)
        aspect = (cols / max(1, rows)) * 0.5
        self.nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0

        self.r = np.sqrt(self.nx * self.nx + self.ny * self.ny)
        self.ang = np.arctan2(self.ny, self.nx)

        # Tilted disk projection (gives dramatic 3D perspective + top/bottom lensed arcs)
        disk_y = self.ny * 3.4
        self.disk_r = np.sqrt(self.nx * self.nx + disk_y * disk_y)
        self.disk_ang = np.arctan2(disk_y, self.nx)

        # Gravitational lensing warp around event horizon (radius ~0.26)
        r_eh = 0.25
        bend = np.exp(-((self.r - r_eh * 1.18) / 0.14) ** 2)
        self.lensed_r = np.abs(self.r - r_eh * 1.08)
        self.photon_ring = np.exp(-((self.r - (r_eh + 0.03)) / 0.032) ** 2)
        self.halo_arc = bend * (0.4 + 0.6 * np.abs(self.ny / np.maximum(self.r, 1e-4)))

        # Background stars
        rs = np.random.RandomState(101)
        self.star_mask = rs.rand(rows, cols) > 0.982
        self.star_phase = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)
        self.dust = _value_noise(rows, cols, max(rows // 3, 4), seed=33)

    def render(self, t, dt):
        r_eh = 0.25
        # Doppler beaming: left side moving toward viewer is brighter/bluer-white
        doppler = 0.72 + 0.38 * (-self.nx / np.maximum(self.r, 0.15))

        # Swirl coordinates in disk
        swirl = self.disk_ang - t * (1.8 / np.maximum(self.disk_r, 0.22))
        bands = (
            0.55
            + 0.25 * np.sin(swirl * 3.0 + self.disk_r * 16.0)
            + 0.20 * np.cos(swirl * 7.0 - self.disk_r * 28.0 + t * 2.0)
        )
        disk_env = np.exp(-((self.disk_r - 0.56) / 0.28) ** 2) * (self.disk_r > r_eh * 0.92)
        # Upper/lower gravitationally lensed halo of the back of the accretion disk
        lens_swirl = self.ang - t * 1.6
        lens_tex = 0.65 + 0.35 * np.sin(lens_swirl * 5.0 + self.r * 22.0)
        disk_intensity = np.clip((disk_env * bands + self.halo_arc * 0.55 * lens_tex) * doppler, 0.0, 1.3)

        # Hot plasma palette: deep violet-red -> orange -> bright white-gold
        heat = np.clip(disk_intensity + self.photon_ring * 0.95, 0.0, 1.4)
        cr = np.clip(heat * 1.45, 0.0, 1.0)
        cg = np.clip((heat - 0.18) * 1.15, 0.0, 1.0)
        cb = np.clip((heat - 0.52) * 1.55 + self.dust * 0.18 * (1.0 - np.exp(-self.r * 2.0)), 0.0, 1.0)

        # Background stars outside the event horizon
        twinkle = (0.45 + 0.55 * np.sin(t * 2.4 + self.star_phase)) * self.star_mask
        outside = np.clip((self.r - r_eh) / 0.04, 0.0, 1.0)
        rgb = np.stack([cr, cg, cb], axis=-1)
        rgb += twinkle[..., None] * np.array([0.85, 0.92, 1.0], np.float32)

        # Pure black event horizon core (with crisp photon edge)
        mask_bh = np.clip((self.r - (r_eh - 0.015)) / 0.02, 0.0, 1.0)
        rgb *= mask_bh[..., None]
        # Subtle deep space background noise outside so ASCII texture stays alive
        rgb = np.maximum(rgb, (self.dust[..., None] * 0.12) * outside[..., None] * np.array([0.35, 0.45, 0.95], np.float32))
        return np.clip(rgb, 0.0, 1.0)


class SynthwaveScene:
    """80s Retro Outrun: striped neon sun, jagged mountains, infinite 3D perspective grid."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        self.nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        self.horizon = 0.08  # slightly below vertical center

        # Sky gradient
        sky_t = np.clip((self.ny + 1.0) / (1.0 + self.horizon), 0.0, 1.0)
        self.sky = (
            np.array([0.10, 0.04, 0.24], np.float32) * (1.0 - sky_t)[..., None]
            + np.array([0.42, 0.08, 0.45], np.float32) * (sky_t ** 1.5)[..., None]
        )

        # Twinkling sky stars
        rs = np.random.RandomState(84)
        self.stars = (rs.rand(rows, cols) > 0.978) & (self.ny < self.horizon - 0.08)
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

        # Multi-layered jagged mountains along horizon
        x1 = np.linspace(0, 12.0, cols, dtype=np.float32)
        ridge1 = (
            0.22 * np.abs(np.sin(x1 * 0.75 + 0.3))
            + 0.10 * np.abs(np.sin(x1 * 1.9 + 1.1))
            + 0.04 * np.sin(x1 * 5.2)
        )
        # Keep center dip so the giant sun shines between peaks
        center_dip = 1.0 - 0.65 * np.exp(-((x1 - 6.0) / 2.2) ** 2)
        mtn_top = self.horizon - ridge1 * center_dip
        self.in_mtn = (self.ny >= mtn_top[:, None].T) & (self.ny <= self.horizon)
        self.mtn_edge = np.abs(self.ny - mtn_top[:, None].T) < 0.028

        # 3D ground projection coordinates
        gy = np.maximum(self.ny - self.horizon, 0.015)
        self.ground_mask = self.ny > self.horizon
        self.world_z = 0.55 / gy
        self.world_x = self.nx / gy

    def render(self, t, dt):
        frame = self.sky.copy()

        # Stars
        tw = (0.45 + 0.55 * np.sin(t * 2.5 + self.star_ph)) * self.stars
        frame += tw[..., None] * np.array([0.9, 0.95, 1.0], np.float32)

        # Giant striped retro sun
        sun_cy = self.horizon - 0.22
        sun_r = np.sqrt(self.nx ** 2 + (self.ny - sun_cy) ** 2)
        in_sun = (sun_r < 0.42) & (self.ny <= self.horizon)
        sun_t = np.clip((self.ny - (sun_cy - 0.42)) / 0.84, 0.0, 1.0)
        # Horizontal scanline cuts on lower half of sun
        cut_freq = np.sin((self.ny - sun_cy) * 65.0 - t * 1.2)
        cut_thresh = np.where(self.ny > sun_cy - 0.02, -0.15 + 0.85 * sun_t, -2.0)
        sun_mask = in_sun & (cut_freq > cut_thresh)
        sun_col = (
            np.array([1.00, 0.92, 0.30], np.float32) * (1.0 - sun_t)[..., None]
            + np.array([1.00, 0.14, 0.58], np.float32) * sun_t[..., None]
        )
        # Soft sun aura
        aura = np.exp(-((sun_r / 0.55) ** 2)) * (self.ny <= self.horizon) * 0.35
        frame += aura[..., None] * np.array([1.0, 0.22, 0.62], np.float32)
        frame = np.where(sun_mask[..., None], sun_col, frame)

        # Mountains (dark purple body + glowing cyan/pink ridge)
        mtn_body = np.array([0.08, 0.04, 0.15], np.float32)
        frame = np.where(self.in_mtn[..., None], mtn_body, frame)
        frame = np.where(self.mtn_edge[..., None], np.array([0.95, 0.28, 0.90], np.float32), frame)

        # Infinite scrolling 3D perspective neon grid below horizon
        z_scroll = self.world_z + t * 2.4
        gx = np.abs(np.sin(self.world_x * np.pi * 1.15))
        gz = np.abs(np.sin(z_scroll * np.pi * 0.9))
        line_x = np.exp(-((gx / 0.10) ** 2))
        line_z = np.exp(-((gz / 0.12) ** 2))
        grid = np.clip(np.maximum(line_x, line_z), 0.0, 1.0)
        dist_fade = np.exp(-self.world_z * 0.06)
        hor_glow = np.exp(-((self.ny - self.horizon) / 0.06) ** 2)

        ground_col = (
            np.array([0.04, 0.02, 0.12], np.float32)
            + (grid * dist_fade)[..., None] * np.array([0.12, 0.92, 1.00], np.float32)
            + (line_x * 0.45 * dist_fade)[..., None] * np.array([0.95, 0.15, 0.78], np.float32)
            + hor_glow[..., None] * np.array([1.0, 0.25, 0.75], np.float32) * 0.65
        )
        frame = np.where(self.ground_mask[..., None], ground_col, frame)
        return np.clip(frame, 0.0, 1.0)


class GalaxyScene:
    """Rotating 4-arm logarithmic spiral galaxy with glowing core and nebula clouds."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        ny = ((y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0) * 1.35

        self.r = np.sqrt(nx * nx + ny * ny)
        self.ang = np.arctan2(ny, nx)
        self.noise1 = _value_noise(rows, cols, max(rows // 3, 4), seed=17)
        self.noise2 = _value_noise(rows, cols, max(rows // 6, 3), seed=29)

        rs = np.random.RandomState(55)
        self.stars = rs.rand(rows, cols) > 0.975
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

    def render(self, t, dt):
        # Inner core rotates faster than outer arms
        rot = self.ang - t * (0.28 + 0.35 * np.exp(-self.r * 2.0))
        arms = 0.5 + 0.5 * np.cos(4.0 * rot + np.log(self.r + 0.08) * 5.2)
        arm_pow = (arms ** 2.2) * np.exp(-self.r * 1.15)
        nebula = arm_pow * (0.55 + 0.65 * self.noise1) + 0.25 * self.noise2 * np.exp(-self.r * 1.3)
        core = np.exp(-(self.r / 0.24) ** 2)

        # Warm golden core -> cyan/blue arms -> magenta/purple dust
        r = core * 1.15 + nebula * 0.45 + arm_pow * 0.35
        g = core * 0.92 + arm_pow * 0.72 + nebula * 0.22
        b = core * 0.70 + arm_pow * 1.05 + nebula * 0.65 + 0.08 * self.noise2

        tw = (0.4 + 0.6 * np.sin(t * 2.8 + self.star_ph)) * self.stars
        rgb = np.stack([r, g, b], axis=-1) + tw[..., None] * np.array([0.9, 0.95, 1.0], np.float32)
        return np.clip(rgb, 0.0, 1.0)


class OceanScene:
    """Moonlit neon ocean swells, shimmering light path, aurora sky, and foam crests."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        y, x = np.mgrid[0:rows, 0:cols]
        self.nx = (x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        self.horizon = -0.18
        self.cloud = _value_noise(rows, cols, max(rows // 3, 4), seed=61)

        rs = np.random.RandomState(73)
        self.stars = (rs.rand(rows, cols) > 0.98) & (self.ny < self.horizon)
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

    def render(self, t, dt):
        # Sky with subtle aurora ribbons
        sky_t = np.clip((self.ny + 1.0) / (1.0 + self.horizon), 0.0, 1.0)
        aurora = np.exp(-((self.ny + 0.55 + 0.14 * np.sin(self.nx * 2.6 + t * 0.5)) / 0.16) ** 2)
        aurora *= 0.5 + 0.5 * np.sin(self.nx * 5.0 - t * 0.9)
        sky = (
            np.array([0.05, 0.08, 0.18], np.float32) * (1.0 - sky_t)[..., None]
            + np.array([0.10, 0.18, 0.36], np.float32) * sky_t[..., None]
            + aurora[..., None] * np.array([0.12, 0.92, 0.65], np.float32) * 0.65
            + (self.cloud * 0.12)[..., None] * np.array([0.3, 0.45, 0.8], np.float32)
        )
        tw = (0.45 + 0.55 * np.sin(t * 2.2 + self.star_ph)) * self.stars
        sky += tw[..., None] * np.array([0.9, 0.95, 1.0], np.float32)

        # Glowing moon near horizon
        aspect = (self.cols / max(1, self.rows)) * 0.5
        mr = np.sqrt(((self.nx - 0.15) * aspect) ** 2 + (self.ny - (self.horizon - 0.24)) ** 2)
        moon = np.clip((0.14 - mr) / 0.02, 0.0, 1.0)
        moon_halo = np.exp(-((mr / 0.30) ** 2)) * 0.45
        sky += moon_halo[..., None] * np.array([0.55, 0.78, 1.0], np.float32)
        sky = np.where(moon[..., None] > 0.5, np.array([1.0, 0.97, 0.88], np.float32), sky)

        # Ocean waves (perspective depth below horizon)
        depth = np.maximum(self.ny - self.horizon, 0.012)
        z = 0.6 / depth
        wx = self.nx * (0.8 + z * 0.35)
        w1 = np.sin(wx * 5.0 + z * 2.5 - t * 2.4)
        w2 = np.sin(wx * 9.5 - z * 1.8 - t * 1.7)
        w3 = np.cos(wx * 3.2 + z * 4.2 - t * 3.1)
        wave = (w1 * 0.45 + w2 * 0.30 + w3 * 0.25)  # -1..1

        crest = np.clip((wave - 0.35) / 0.55, 0.0, 1.0) ** 1.4
        trough = np.clip(0.5 + 0.5 * wave, 0.0, 1.0)
        # Shimmering moon reflection column on waves
        moon_path = np.exp(-(((self.nx - 0.15 + wave * 0.05) / (0.08 + depth * 0.18)) ** 2))
        shimmer = moon_path * np.clip(0.45 + 0.75 * wave, 0.0, 1.0)

        water = (
            np.array([0.04, 0.14, 0.30], np.float32)
            + trough[..., None] * np.array([0.05, 0.38, 0.58], np.float32)
            + crest[..., None] * np.array([0.55, 0.95, 1.00], np.float32) * 0.85
            + shimmer[..., None] * np.array([0.95, 0.94, 0.80], np.float32) * 0.75
        )
        return np.clip(np.where((self.ny > self.horizon)[..., None], water, sky), 0.0, 1.0)


class TunnelScene:
    """Hyperspace 3D cyber tunnel rushing forward with twisting neon plasma."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        self.nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        self.r = np.maximum(np.sqrt(self.nx * self.nx + self.ny * self.ny), 0.04)
        self.ang = np.arctan2(self.ny, self.nx)
        self.inv_r = 0.75 / self.r

    def render(self, t, dt):
        u = self.inv_r + t * 2.8
        v = self.ang / np.pi + 0.18 * np.sin(self.inv_r * 1.4 - t * 1.5)

        rings = 0.5 + 0.5 * np.cos(u * 4.5)
        spokes = 0.5 + 0.5 * np.sin(v * np.pi * 8.0)
        grid = np.maximum(rings ** 4, spokes ** 5)
        plasma = 0.5 + 0.5 * np.sin(u * 1.8 + np.cos(v * np.pi * 4.0 + t))

        depth_fog = np.clip(self.r * 1.35, 0.0, 1.0)
        cr = (grid * 0.95 + plasma * 0.35) * depth_fog
        cg = (grid * 0.45 + (1.0 - plasma) * 0.55) * depth_fog
        cb = (grid * 1.00 + 0.45) * depth_fog
        # Bright portal glow right at the vanishing point
        core = np.exp(-((self.r / 0.16) ** 2))
        rgb = np.stack([cr, cg, cb], axis=-1) + core[..., None] * np.array([0.4, 0.9, 1.0], np.float32)
        return np.clip(rgb, 0.0, 1.0)


class CityScene:
    """Rich cyberpunk night skyline: aurora/moon sky, neon signs, traffic, reflections & fireworks."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rs = np.random.RandomState(21)
        self.rs = rs
        Y, X = np.mgrid[0:rows, 0:cols]
        self.Y = Y.astype(np.float32)
        self.X = X.astype(np.float32)

        # Water reflection occupies bottom 20% of the screen
        self.water_y = int(rows * 0.80)
        sky_h = max(1, self.water_y)

        # Richer sky gradient (luminance > 0.10 so ASCII characters stay visible across the whole sky!)
        t = np.clip(self.Y / sky_h, 0.0, 1.0)
        sky = (
            np.array([0.08, 0.10, 0.24], np.float32) * (1.0 - t)[..., None]
            + np.array([0.22, 0.10, 0.34], np.float32) * t[..., None]
        )
        cloud = _value_noise(rows, cols, max(rows // 3, 4), seed=7)
        cloud *= np.clip(1.0 - self.Y / (sky_h * 0.85), 0.0, 1.0)
        sky += cloud[..., None] * np.array([0.16, 0.12, 0.32], np.float32)
        horizon_glow = np.exp(-(((sky_h - self.Y) / max(2.0, sky_h * 0.22)) ** 2))
        sky += horizon_glow[..., None] * np.array([0.36, 0.14, 0.26], np.float32)

        # Glowing full moon in upper-left sky
        mx, my = cols * 0.20, sky_h * 0.22
        mr = np.sqrt(((self.X - mx) * 0.5) ** 2 + (self.Y - my) ** 2)
        moon_rad = max(3.5, rows * 0.075)
        moon_halo = np.exp(-((mr / (moon_rad * 2.8)) ** 2)) * 0.45
        sky += moon_halo[..., None] * np.array([0.65, 0.80, 1.0], np.float32)
        moon_disc = mr < moon_rad
        sky = np.where(moon_disc[..., None], np.array([1.0, 0.96, 0.85], np.float32), sky)

        # Back-layer hazy skyline silhouettes
        back_h = np.zeros(cols, np.int32)
        x = 0
        while x < cols:
            bw = int(rs.randint(max(5, cols // 35), max(12, cols // 16)))
            h = int(rs.randint(int(sky_h * 0.25), int(sky_h * 0.68)))
            back_h[x:x + bw] = h
            x += bw
        d_sky = (sky_h - 1) - self.Y
        back_mask = (d_sky >= 0) & (d_sky < back_h[X.astype(np.int32)])
        back_col = np.array([0.13, 0.11, 0.26], np.float32)
        sky = np.where(back_mask[..., None], back_col, sky)

        # Foreground detailed skyscrapers + neon rooftop trim + lit windows
        heights = np.zeros(cols, np.int32)
        b_tint = np.zeros((cols, 3), np.float32)
        neon_top = np.zeros((cols, 3), np.float32)
        x = 0
        neon_cols = np.array([[0.15, 0.95, 1.0], [1.0, 0.22, 0.78], [1.0, 0.75, 0.22]], np.float32)
        while x < cols:
            bw = int(rs.randint(max(6, cols // 30), max(14, cols // 14)))
            h = 0 if rs.rand() < 0.08 else int(rs.randint(int(sky_h * 0.18), int(sky_h * 0.56)))
            heights[x:x + bw] = h
            tint = 0.09 + 0.06 * rs.rand()
            b_tint[x:x + bw] = [tint * 0.9, tint * 0.95, tint * 1.4]
            if h > 0 and rs.rand() < 0.55:
                neon_top[x:x + bw] = neon_cols[int(rs.randint(0, len(neon_cols)))]
            x += bw

        bmask = (d_sky >= 0) & (d_sky < heights[X.astype(np.int32)])
        buildings = b_tint[X.astype(np.int32)]

        # Neon rooftop lines
        roof = (d_sky >= 0) & (np.abs(d_sky - heights[X.astype(np.int32)]) < 1.2)
        buildings = np.where(roof[..., None], np.maximum(buildings, neon_top[X.astype(np.int32)]), buildings)

        # Warm & cyan lit office/apartment windows
        win_grid = ((X.astype(np.int32) % 4) <= 1) & ((Y.astype(np.int32) % 3) == 1) & bmask
        warm = win_grid & (rs.rand(rows, cols) < 0.42)
        cyan_w = win_grid & (~warm) & (rs.rand(rows, cols) < 0.14)
        buildings = np.where(
            warm[..., None],
            np.array([1.0, 0.80, 0.38], np.float32) * (0.55 + 0.45 * rs.rand(rows, cols))[..., None],
            buildings,
        )
        buildings = np.where(
            cyan_w[..., None],
            np.array([0.25, 0.92, 1.00], np.float32) * (0.50 + 0.50 * rs.rand(rows, cols))[..., None],
            buildings,
        )

        # Bright promenade strip right above the water
        promenade = (self.Y >= sky_h - 2) & (self.Y <= sky_h)
        self.base_upper = np.where(bmask[..., None], buildings, sky)
        self.base_upper = np.where(promenade[..., None], np.array([0.35, 0.25, 0.48], np.float32), self.base_upper)

        # Stars
        self.stars_y = rs.randint(0, max(1, int(sky_h * 0.65)), size=max(45, cols // 3))
        self.stars_x = rs.randint(0, cols, size=max(45, cols // 3))
        self.stars_phase = rs.uniform(0, 6.28, size=max(45, cols // 3))

        # Moving traffic cars on promenade
        n_cars = max(10, cols // 24)
        self.car_x = rs.uniform(0, cols, n_cars).astype(np.float32)
        self.car_spd = rs.choice([-1.0, 1.0], n_cars).astype(np.float32) * rs.uniform(12.0, 26.0, n_cars).astype(np.float32)

        # Fireworks
        self.fw_palette = np.array([
            [1.0, 0.32, 0.45], [1.0, 0.85, 0.28], [0.28, 1.0, 0.72],
            [0.32, 0.78, 1.0], [0.95, 0.42, 1.0],
        ], np.float32)
        self.bursts = []
        self.next_burst = 0.0

    def _spawn_burst(self, t):
        cx = float(self.rs.uniform(self.cols * 0.18, self.cols * 0.88))
        cy = float(self.rs.uniform(self.water_y * 0.14, self.water_y * 0.48))
        n = 72
        ang = self.rs.uniform(0, 2 * np.pi, n).astype(np.float32)
        spd = self.rs.uniform(8.0, 28.0, n).astype(np.float32)
        col = self.fw_palette[int(self.rs.randint(0, len(self.fw_palette)))]
        self.bursts.append((t, cx, cy, ang, spd, col))

    def render(self, t, dt):
        frame = self.base_upper.copy()
        sky_h = self.water_y

        # Twinkling stars
        tw = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(t * 2.5 + self.stars_phase))
        frame[self.stars_y, self.stars_x] = np.maximum(frame[self.stars_y, self.stars_x], tw[:, None])

        # Moving traffic streaks along promenade
        step = max(0.001, min(dt, 0.1))
        self.car_x = (self.car_x + self.car_spd * step) % self.cols
        car_y = max(0, sky_h - 1)
        for cx, sp in zip(self.car_x, self.car_spd):
            ix = int(cx) % self.cols
            col = np.array([1.0, 0.25, 0.25], np.float32) if sp < 0 else np.array([1.0, 0.95, 0.65], np.float32)
            frame[car_y, ix] = np.maximum(frame[car_y, ix], col)
            frame[car_y, (ix - int(np.sign(sp))) % self.cols] = np.maximum(
                frame[car_y, (ix - int(np.sign(sp))) % self.cols], col * 0.55
            )

        # Multi-particle fireworks
        if t >= self.next_burst:
            self._spawn_burst(t)
            self.next_burst = t + float(self.rs.uniform(0.65, 1.4))

        alive = []
        for t0, cx, cy, ang, spd, col in self.bursts:
            age = t - t0
            if age > 2.0:
                continue
            alive.append((t0, cx, cy, ang, spd, col))
            fade = max(0.0, 1.0 - age / 2.0) ** 1.3
            px = cx + np.cos(ang) * spd * age * 1.9
            py = cy + np.sin(ang) * spd * age * 0.72 + 4.0 * (age ** 2)
            ok = (px >= 0) & (px < self.cols) & (py >= 0) & (py < sky_h)
            if ok.any():
                ix, iy = px[ok].astype(np.int32), py[ok].astype(np.int32)
                frame[iy, ix] = np.maximum(frame[iy, ix], col * fade)
        self.bursts = alive

        # Shimmering water reflection in bottom 20%
        wh = self.rows - sky_h
        if wh > 0:
            src_y = np.clip(sky_h - 1 - np.arange(wh) * 2, 0, sky_h - 1)
            refl = frame[src_y].copy()
            wy = np.arange(wh, dtype=np.float32)[:, None]
            wx = np.arange(self.cols, dtype=np.float32)[None, :]
            ripple_shift = np.round(np.sin(wy * 0.9 - t * 4.5 + wx * 0.12) * 1.6).astype(np.int32)
            col_idx = (np.arange(self.cols)[None, :] + ripple_shift) % self.cols
            refl = refl[np.arange(wh)[:, None], col_idx]
            ripple_bright = 0.55 + 0.35 * np.sin(wy * 1.3 - t * 5.0)
            frame[sky_h:] = np.clip(refl * ripple_bright[..., None] * 0.78 + np.array([0.04, 0.06, 0.14], np.float32), 0.0, 1.0)

        return np.clip(frame, 0.0, 1.0)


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
        v = (v1 + v2 + v3 + v4) * 0.25
        r = 0.5 + 0.5 * np.sin(np.pi * v + 0.0 + t * 0.2)
        g = 0.5 + 0.5 * np.sin(np.pi * v + 2.1 - t * 0.15)
        b = 0.5 + 0.5 * np.sin(np.pi * v + 4.2 + t * 0.25)
        return np.clip(np.stack([r, g, b], axis=-1).astype(np.float32) * 0.88, 0.0, 1.0)


class FireScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.heat = np.zeros((rows, cols), np.float32)
        self.rs = np.random.RandomState(7)

    def render(self, t, dt):
        self.heat[-1, :] = 0.70 + 0.30 * self.rs.rand(self.cols)
        self.heat[-2, :] = np.maximum(self.heat[-2, :], 0.50 * self.rs.rand(self.cols))
        up = np.roll(self.heat, -1, axis=0)
        left = np.roll(up, -1, axis=1)
        right = np.roll(up, 1, axis=1)
        below = np.roll(up, -1, axis=0)
        cooling = 0.012 + 0.028 * self.rs.rand(self.rows, self.cols).astype(np.float32)
        self.heat = np.clip((up * 0.44 + left * 0.20 + right * 0.20 + below * 0.16) - cooling, 0.0, 1.0)
        h = self.heat
        r = np.clip(h * 1.8, 0.0, 1.0)
        g = np.clip((h - 0.22) * 1.55, 0.0, 1.0)
        b = np.clip((h - 0.62) * 2.6, 0.0, 1.0)
        return np.stack([r, g, b], axis=-1)


class RainScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rs = np.random.RandomState(99)
        n_drops = max(60, int(cols * 0.75))
        self.dx = rs.uniform(0, cols, n_drops).astype(np.float32)
        self.dy = rs.uniform(0, rows, n_drops).astype(np.float32)
        self.spd = rs.uniform(22.0, 46.0, n_drops).astype(np.float32)
        self.col_idx = rs.randint(0, 3, n_drops)
        self.palette = np.array([
            [0.15, 0.88, 1.00],
            [0.98, 0.25, 0.88],
            [0.45, 0.60, 1.00],
        ], np.float32)
        y = np.arange(rows, dtype=np.float32)[:, None] / max(1, rows - 1)
        self.bg = np.zeros((rows, cols, 3), np.float32)
        self.bg[..., 0] = 0.06 + 0.08 * y
        self.bg[..., 1] = 0.06 + 0.04 * y
        self.bg[..., 2] = 0.14 + 0.18 * y

    def render(self, t, dt):
        frame = self.bg.copy()
        step = max(0.001, min(dt, 0.1))
        self.dy = self.dy + self.spd * step
        self.dx = (self.dx + self.spd * 0.18 * step) % self.cols
        reset = self.dy >= self.rows
        self.dy[reset] -= self.rows
        for k in range(6):
            yy = (self.dy.astype(np.int32) - k) % self.rows
            xx = (self.dx.astype(np.int32) - int(k * 0.2)) % self.cols
            fade = (6 - k) / 6.0
            frame[yy, xx] = np.maximum(frame[yy, xx], self.palette[self.col_idx] * fade)
        return np.clip(frame, 0.0, 1.0)


class StarfieldScene:
    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rs = np.random.RandomState(13)
        n = max(180, (cols * rows) // 35)
        self.sx = rs.uniform(-1.0, 1.0, n).astype(np.float32)
        self.sy = rs.uniform(-1.0, 1.0, n).astype(np.float32)
        self.sz = rs.uniform(0.05, 1.0, n).astype(np.float32)
        self.tint = rs.uniform(0.7, 1.0, (n, 3)).astype(np.float32)
        self.tint[:, 2] = np.clip(self.tint[:, 2] + 0.18, 0, 1)
        self.nebula = _value_noise(rows, cols, max(rows // 3, 4), seed=5) * 0.24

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
        frame[..., 1] = self.nebula * 0.28
        frame[..., 2] = self.nebula * 0.95
        ix = px[ok].astype(np.int32)
        iy = py[ok].astype(np.int32)
        bright = np.clip(1.15 - self.sz[ok], 0.20, 1.0)[:, None] * self.tint[ok]
        frame[iy, ix] = np.maximum(frame[iy, ix], bright)
        return np.clip(frame, 0.0, 1.0)


BUILTIN_SCENES = {
    "blackhole": BlackHoleScene,
    "synthwave": SynthwaveScene,
    "galaxy": GalaxyScene,
    "ocean": OceanScene,
    "tunnel": TunnelScene,
    "city": CityScene,
    "matrix": MatrixScene,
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
