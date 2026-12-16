#!/usr/bin/env python3
"""scenes.py - Physics-grounded, procedurally randomized ASCII scenes.

Every scene accepts `seed=None` (fresh random seed each run) and exposes `render(t, dt)`
returning a (rows, cols, 3) float32 RGB array in 0..1.
"""

import importlib.util
import os
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _make_rng(seed=None):
    if seed is None:
        seed = int.from_bytes(os.urandom(4), "little") ^ int(time.time_ns() & 0xFFFFFFFF)
    return np.random.RandomState(int(seed) & 0x7FFFFFFF), int(seed) & 0x7FFFFFFF


def _value_noise(h, w, scale, seed, octaves=3):
    rs = np.random.RandomState(int(seed) & 0x7FFFFFFF)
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
    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        spd_mul = rs.uniform(0.85, 1.35)
        self.speed = rs.uniform(10.0, 28.0, size=cols).astype(np.float32) * spd_mul
        self.offset = rs.uniform(0.0, rows * 2.0, size=cols).astype(np.float32)
        self.length = rs.uniform(max(8, rows * 0.22), max(18, rows * 0.80), size=cols).astype(np.float32)
        self.y = np.arange(rows, dtype=np.float32)[:, None]
        self.flicker = rs.rand(rows, cols).astype(np.float32)
        self.bg_grid = _value_noise(rows, cols, max(rows // 4, 3), seed=self.seed ^ 0x1F) * 0.10
        palettes = [
            np.array([0.12, 1.00, 0.32], np.float32),  # Classic green
            np.array([0.15, 0.95, 0.85], np.float32),  # Cyber cyan
            np.array([0.65, 0.35, 1.00], np.float32),  # Ultraviolet
        ]
        self.tint = palettes[int(rs.randint(0, len(palettes)))]

    def render(self, t, dt):
        head = (self.offset + t * self.speed) % (self.rows + self.length)
        dist = head[None, :] - self.y
        active = (dist >= 0.0) & (dist < self.length[None, :])
        trail = np.where(active, 1.0 - (dist / self.length[None, :]), 0.0) ** 1.5
        shimmer = 0.78 + 0.22 * np.sin(t * 7.0 + self.flicker * 12.0)
        body = trail * shimmer
        is_head = (dist >= 0.0) & (dist < 1.35)
        rgb = body[..., None] * self.tint + self.bg_grid[..., None] * (self.tint * 0.35)
        rgb = np.where(is_head[..., None], np.array([0.92, 1.0, 0.94], np.float32), rgb)
        return np.clip(rgb, 0.0, 1.0)


class BlackHoleScene:
    """Relativistic Gargantua-style black hole: thin tilted Keplerian disk, Einstein photon ring & Doppler beaming."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)

        # Physical parameters randomized within realistic astronomical bounds
        self.r_shadow = float(rs.uniform(0.15, 0.21))       # Black hole shadow radius (sleek, well-proportioned)
        tilt_deg = float(rs.uniform(8.0, 16.0))             # Disk inclination from edge-on
        roll_deg = float(rs.uniform(-16.0, 16.0))           # Sky orientation roll
        self.spin_dir = float(rs.choice([-1.0, 1.0]))       # Prograde or retrograde spin
        self.disk_outer = float(rs.uniform(0.95, 1.35))     # Wide outer accretion disk
        self.cx_off = float(rs.uniform(-0.18, 0.18))
        self.cy_off = float(rs.uniform(-0.08, 0.08))

        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        nx0 = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect - self.cx_off
        ny0 = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0 - self.cy_off

        # Apply sky roll angle
        cr, sr = np.cos(np.radians(roll_deg)), np.sin(np.radians(roll_deg))
        self.nx = nx0 * cr - ny0 * sr
        self.ny = nx0 * sr + ny0 * cr

        self.r = np.sqrt(self.nx * self.nx + self.ny * self.ny)
        self.ang = np.arctan2(self.ny, self.nx)

        # Thin inclined equatorial accretion disk (true perspective foreshortening 1/sin(tilt))
        sin_i = np.sin(np.radians(tilt_deg))
        disk_y = self.ny / sin_i
        self.disk_r = np.sqrt(self.nx * self.nx + disk_y * disk_y)
        self.disk_ang = np.arctan2(disk_y, self.nx)

        # Gravitational lensing of the FAR side of the disk:
        # Light passing above/below the photon sphere bends into a thin circular Einstein ring + upper/lower arches
        r_ph = self.r_shadow * 1.13
        self.photon_ring = np.exp(-((self.r - r_ph) / 0.018) ** 2)

        # Smooth lensed arch wrapping closely around the shadow (top brighter because of positive tilt)
        arch_width = self.r_shadow * 0.34
        arch_r = self.r_shadow * 1.24
        arch_env = np.exp(-((self.r - arch_r) / arch_width) ** 2)
        # Stronger over the poles (|ny|/r) and smoothly tapers near the equatorial plane
        polar_weight = np.clip((np.abs(self.ny) / np.maximum(self.r, 1e-4)) ** 1.1, 0.0, 1.0)
        # Top arch (far disk bent over top) is brighter than secondary bottom image
        top_asym = np.where(self.ny < 0, 1.0, 0.58)
        self.lensed_arch = arch_env * polar_weight * top_asym

        # Secondary faint inner Einstein sub-ring
        self.inner_ring = np.exp(-((self.r - self.r_shadow * 1.05) / 0.010) ** 2) * 0.75

        # Relativistic Doppler beaming: approaching side (-spin_dir * nx) is boosted
        cos_theta = (-self.spin_dir * self.nx) / np.maximum(self.r, 0.12)
        beta = np.clip(0.45 * np.sqrt(self.r_shadow / np.maximum(self.r, self.r_shadow)), 0.0, 0.55)
        gamma = 1.0 / np.sqrt(1.0 - beta * beta)
        self.doppler = np.clip((1.0 / (gamma * (1.0 - beta * cos_theta))) ** 2.1, 0.32, 2.15)

        # Random spectral class (Gargantua Gold, Quasar Blue-White, or Crimson Magnetar)
        pal_id = int(rs.randint(0, 3))
        if pal_id == 0:  # Classic Gargantua Gold/Amber
            self.c_cool = np.array([0.85, 0.22, 0.06], np.float32)
            self.c_mid = np.array([1.00, 0.65, 0.22], np.float32)
            self.c_hot = np.array([1.00, 0.96, 0.86], np.float32)
        elif pal_id == 1:  # Relativistic Blue Quasar
            self.c_cool = np.array([0.28, 0.20, 0.90], np.float32)
            self.c_mid = np.array([0.25, 0.78, 1.00], np.float32)
            self.c_hot = np.array([0.92, 0.98, 1.00], np.float32)
        else:  # Crimson/Violet Accretion
            self.c_cool = np.array([0.65, 0.08, 0.42], np.float32)
            self.c_mid = np.array([1.00, 0.35, 0.25], np.float32)
            self.c_hot = np.array([1.00, 0.92, 0.78], np.float32)

        # Stars + subtle lensed background nebula
        self.star_mask = rs.rand(rows, cols) > 0.982
        self.star_phase = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)
        self.dust = _value_noise(rows, cols, max(rows // 3, 4), seed=self.seed ^ 0x5A)

        # Precompute Keplerian angular velocity omega(r) ~ r^(-1.5) (inner rings whip around fast!)
        self.omega_disk = self.spin_dir * 0.55 / (np.maximum(self.disk_r, self.r_shadow) ** 1.35)
        self.omega_lens = self.spin_dir * 0.85 / (np.maximum(self.r, self.r_shadow) ** 1.2)

    def render(self, t, dt):
        r_eh = self.r_shadow

        # Primary thin accretion disk (ISCO at ~1.18 * r_shadow out to disk_outer)
        r_isco = r_eh * 1.15
        in_disk = self.disk_r > r_isco * 0.95
        rad_prof = np.exp(-((self.disk_r - r_isco * 1.65) / (self.disk_outer * 0.48)) ** 2) * in_disk
        # Sharp inner edge cutoff + soft outer fade
        rad_prof *= np.clip((self.disk_r - r_isco * 0.92) / 0.05, 0.0, 1.0)
        # Hide the back half of the disk *behind* the shadow, keep the front bridge crossing over the equator!
        front_bridge = (self.ny >= -0.02) | (self.r > r_eh * 1.05)

        phi_d = self.disk_ang - t * self.omega_disk
        rings_d = (
            0.56
            + 0.24 * np.sin(phi_d * 2.0 + self.disk_r * 22.0)
            + 0.20 * np.cos(phi_d * 5.0 - self.disk_r * 38.0)
        )
        disk_val = rad_prof * rings_d * front_bridge

        # Lensed far-side halo arch
        phi_l = self.ang - t * self.omega_lens
        lens_tex = 0.62 + 0.38 * np.sin(phi_l * 4.0 + self.r * 26.0)
        arch_val = self.lensed_arch * lens_tex * 0.85

        # Combined intensity modulated by relativistic Doppler beaming
        intensity = (disk_val + arch_val) * self.doppler + self.photon_ring * (0.75 + 0.35 * self.doppler) + self.inner_ring
        intensity = np.clip(intensity, 0.0, 1.45)

        # Blackbody-like color ramp: cool outer/receding -> mid plasma -> white-hot inner/approaching
        t_mid = np.clip(intensity / 0.65, 0.0, 1.0)[..., None]
        t_hot = np.clip((intensity - 0.60) / 0.70, 0.0, 1.0)[..., None]
        rgb = self.c_cool * t_mid + (self.c_mid - self.c_cool) * (t_mid ** 1.4) + (self.c_hot - self.c_mid) * t_hot
        rgb *= np.clip(intensity * 1.25, 0.0, 1.0)[..., None]

        # Background starfield & subtle deep-space dust (clipped cleanly by black hole shadow)
        tw = (0.45 + 0.55 * np.sin(t * 2.2 + self.star_phase)) * self.star_mask
        outside = np.clip((self.r - r_eh * 1.02) / 0.03, 0.0, 1.0)
        bg = (self.dust[..., None] * 0.13) * np.array([0.35, 0.48, 0.95], np.float32)
        bg += tw[..., None] * np.array([0.88, 0.94, 1.0], np.float32)
        rgb = np.maximum(rgb, bg * outside[..., None])

        # Event horizon shadow mask (allows front equatorial disk bridge to cross cleanly in front of shadow!)
        shadow_occlude = np.clip((self.r - r_eh * 0.98) / 0.025, 0.0, 1.0)
        front_disk_mask = np.clip(disk_val * (self.ny > 0.0) * 2.5, 0.0, 1.0)
        final_vis = np.maximum(shadow_occlude, front_disk_mask)
        rgb *= final_vis[..., None]
        return np.clip(rgb, 0.0, 1.0)


class SynthwaveScene:
    """80s Retro Outrun with randomized mountain silhouettes, sun position, and neon palette."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)

        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        self.nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        self.horizon = float(rs.uniform(0.02, 0.16))
        self.sun_x = float(rs.uniform(-0.35, 0.35))
        self.sun_rad = float(rs.uniform(0.36, 0.48))
        self.scroll_spd = float(rs.uniform(1.8, 3.4))

        palettes = [
            ([0.10, 0.04, 0.24], [0.44, 0.08, 0.46], [0.12, 0.92, 1.00], [0.95, 0.18, 0.80]),
            ([0.08, 0.06, 0.22], [0.48, 0.14, 0.28], [1.00, 0.65, 0.20], [1.00, 0.22, 0.55]),
            ([0.04, 0.10, 0.24], [0.14, 0.22, 0.52], [0.20, 1.00, 0.82], [0.70, 0.30, 1.00]),
        ]
        p = palettes[int(rs.randint(0, len(palettes)))]
        sky_top, sky_bot = np.array(p[0], np.float32), np.array(p[1], np.float32)
        self.c_grid = np.array(p[2], np.float32)
        self.c_neon = np.array(p[3], np.float32)

        sky_t = np.clip((self.ny + 1.0) / (1.0 + self.horizon), 0.0, 1.0)
        self.sky = sky_top * (1.0 - sky_t)[..., None] + sky_bot * (sky_t ** 1.4)[..., None]

        self.stars = (rs.rand(rows, cols) > 0.976) & (self.ny < self.horizon - 0.08)
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

        # Random multi-octave mountain skyline with valley aligned near sun_x
        x1 = np.linspace(-1.5, 1.5, cols, dtype=np.float32) * aspect
        ph1, ph2, ph3 = rs.uniform(0, 6.28, 3)
        f1, f2 = rs.uniform(2.2, 3.6), rs.uniform(5.0, 8.5)
        ridge = (
            0.22 * np.abs(np.sin(x1 * f1 + ph1))
            + 0.11 * np.abs(np.sin(x1 * f2 + ph2))
            + 0.05 * np.sin(x1 * 13.0 + ph3)
        )
        valley = 1.0 - 0.65 * np.exp(-(((x1 - self.sun_x) / 0.65) ** 2))
        mtn_top = self.horizon - ridge * valley
        self.in_mtn = (self.ny >= mtn_top[None, :]) & (self.ny <= self.horizon)
        self.mtn_edge = np.abs(self.ny - mtn_top[None, :]) < 0.028

        gy = np.maximum(self.ny - self.horizon, 0.015)
        self.ground_mask = self.ny > self.horizon
        self.world_z = 0.55 / gy
        self.world_x = self.nx / gy

    def render(self, t, dt):
        frame = self.sky.copy()
        tw = (0.45 + 0.55 * np.sin(t * 2.5 + self.star_ph)) * self.stars
        frame += tw[..., None] * np.array([0.9, 0.95, 1.0], np.float32)

        sun_cy = self.horizon - self.sun_rad * 0.52
        sun_r = np.sqrt((self.nx - self.sun_x) ** 2 + (self.ny - sun_cy) ** 2)
        in_sun = (sun_r < self.sun_rad) & (self.ny <= self.horizon)
        sun_t = np.clip((self.ny - (sun_cy - self.sun_rad)) / (2.0 * self.sun_rad), 0.0, 1.0)
        cut_freq = np.sin((self.ny - sun_cy) * 62.0 - t * 1.1)
        cut_thresh = np.where(self.ny > sun_cy - 0.02, -0.15 + 0.85 * sun_t, -2.0)
        sun_mask = in_sun & (cut_freq > cut_thresh)
        sun_col = (
            np.array([1.00, 0.94, 0.34], np.float32) * (1.0 - sun_t)[..., None]
            + self.c_neon * sun_t[..., None]
        )
        aura = np.exp(-((sun_r / (self.sun_rad * 1.35)) ** 2)) * (self.ny <= self.horizon) * 0.35
        frame += aura[..., None] * self.c_neon
        frame = np.where(sun_mask[..., None], sun_col, frame)

        frame = np.where(self.in_mtn[..., None], np.array([0.08, 0.04, 0.16], np.float32), frame)
        frame = np.where(self.mtn_edge[..., None], self.c_neon, frame)

        z_scroll = self.world_z + t * self.scroll_spd
        gx = np.abs(np.sin(self.world_x * np.pi * 1.15))
        gz = np.abs(np.sin(z_scroll * np.pi * 0.9))
        grid = np.clip(np.maximum(np.exp(-((gx / 0.10) ** 2)), np.exp(-((gz / 0.12) ** 2))), 0.0, 1.0)
        dist_fade = np.exp(-self.world_z * 0.06)
        hor_glow = np.exp(-((self.ny - self.horizon) / 0.06) ** 2)

        ground_col = (
            np.array([0.04, 0.02, 0.12], np.float32)
            + (grid * dist_fade)[..., None] * self.c_grid
            + (np.exp(-((gx / 0.10) ** 2)) * 0.45 * dist_fade)[..., None] * self.c_neon
            + hor_glow[..., None] * self.c_neon * 0.65
        )
        return np.clip(np.where(self.ground_mask[..., None], ground_col, frame), 0.0, 1.0)


class GalaxyScene:
    """Physically modeled spiral galaxy: Hubble pitch angle, flat dark-matter rotation curve & orbiting stars."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)

        # Astrophysical parameters varied per seed
        self.n_arms = int(rs.choice([2, 2, 3, 4, 5]))
        pitch_deg = float(rs.uniform(14.0, 28.0))
        self.wind_k = 1.0 / np.tan(np.radians(pitch_deg))  # Logarithmic spiral winding factor
        self.bar_strength = float(rs.choice([0.0, 0.0, 0.45, 0.7]))  # Barred (SB) vs unbarred (S) spiral
        self.spin_dir = float(rs.choice([-1.0, 1.0]))
        tilt_y = float(rs.uniform(1.05, 1.85))  # Inclination foreshortening
        roll = float(rs.uniform(-0.55, 0.55))

        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        nx0 = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        ny0 = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        cr, sr = np.cos(roll), np.sin(roll)
        nx = nx0 * cr - ny0 * sr
        ny = (nx0 * sr + ny0 * cr) * tilt_y

        self.r = np.sqrt(nx * nx + ny * ny)
        self.ang = np.arctan2(ny, nx)
        self.nx, self.ny = nx, ny

        # Flat galaxy rotation curve (Rubin / dark-matter halo): v(r) = v0 * tanh(r / r_core) -> omega(r) = v(r)/r
        r_core = float(rs.uniform(0.18, 0.30))
        v_flat = float(rs.uniform(0.16, 0.28))
        self.omega_grid = self.spin_dir * (v_flat * np.tanh(self.r / r_core)) / np.maximum(self.r, 0.06)

        self.noise1 = _value_noise(rows, cols, max(rows // 3, 4), seed=self.seed ^ 0x11)
        self.noise2 = _value_noise(rows, cols, max(rows // 6, 3), seed=self.seed ^ 0x22)
        self.r_scale = float(rs.uniform(0.55, 0.85))

        # True Keplerian/flat-curve orbiting star clusters (polar coordinates propagated each frame!)
        n_orbit = max(240, (cols * rows) // 25)
        self.st_r = rs.exponential(0.45, n_orbit).astype(np.float32)
        self.st_r = np.clip(self.st_r, 0.05, 1.65)
        # Cluster stars preferentially along spiral arms initially
        arm_pick = rs.randint(0, self.n_arms, n_orbit)
        arm_ang = (2.0 * np.pi * arm_pick / self.n_arms) - self.wind_k * np.log(self.st_r + 0.08)
        self.st_theta0 = (arm_ang + rs.normal(0.0, 0.28, n_orbit)).astype(np.float32)
        self.st_omega = self.spin_dir * (v_flat * np.tanh(self.st_r / r_core)) / np.maximum(self.st_r, 0.06)
        self.st_bright = rs.uniform(0.45, 1.0, n_orbit).astype(np.float32)
        self.cr, self.sr, self.tilt_y, self.aspect = cr, sr, tilt_y, aspect

        # Spectral color variants (Milky Way Blue-Gold, Starburst Cyan-Pink, Warm Amber-Violet)
        pal = int(rs.randint(0, 3))
        if pal == 0:
            self.c_core = np.array([1.00, 0.88, 0.65], np.float32)
            self.c_arm = np.array([0.42, 0.76, 1.00], np.float32)
            self.c_dust = np.array([0.85, 0.35, 0.75], np.float32)
        elif pal == 1:
            self.c_core = np.array([1.00, 0.94, 0.82], np.float32)
            self.c_arm = np.array([0.22, 0.95, 0.92], np.float32)
            self.c_dust = np.array([0.98, 0.25, 0.68], np.float32)
        else:
            self.c_core = np.array([1.00, 0.78, 0.42], np.float32)
            self.c_arm = np.array([0.65, 0.58, 1.00], np.float32)
            self.c_dust = np.array([0.95, 0.32, 0.38], np.float32)

        # Distant background stars
        self.bg_stars = rs.rand(rows, cols) > 0.984
        self.bg_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

    def render(self, t, dt):
        # Pattern speed of density waves (rotates smoothly as a whole while stars orbit faster inside)
        pattern_rot = self.spin_dir * t * 0.14
        theta = self.ang - pattern_rot

        # Logarithmic spiral arm density wave
        spiral_phase = self.n_arms * (theta + self.wind_k * np.log(self.r + 0.08))
        arms = (0.5 + 0.5 * np.cos(spiral_phase)) ** 2.3
        disk_env = np.exp(-self.r / self.r_scale)

        # Optional central stellar bar (barred spiral galaxies)
        bar = 0.0
        if self.bar_strength > 0.0:
            bx = self.nx * np.cos(-pattern_rot) - self.ny * np.sin(-pattern_rot)
            by = self.nx * np.sin(-pattern_rot) + self.ny * np.cos(-pattern_rot)
            bar = self.bar_strength * np.exp(-((bx / 0.34) ** 2 + (by / 0.09) ** 2))

        core = np.exp(-(self.r / 0.22) ** 2) + bar
        arm_dens = arms * disk_env * (0.55 + 0.65 * self.noise1)
        dust_lane = (0.5 + 0.5 * np.sin(spiral_phase - 0.8)) * disk_env * self.noise2 * 0.45

        rgb = (
            core[..., None] * self.c_core
            + arm_dens[..., None] * self.c_arm
            + dust_lane[..., None] * self.c_dust
        )

        # Project physically orbiting star clusters onto screen grid
        ang_now = self.st_theta0 + self.st_omega * t
        gx = self.st_r * np.cos(ang_now)
        gy = self.st_r * np.sin(ang_now) / self.tilt_y
        sx = gx * self.cr + gy * self.sr
        sy = -gx * self.sr + gy * self.cr
        px = ((sx / self.aspect + 1.0) * 0.5) * (self.cols - 1)
        py = ((sy + 1.0) * 0.5) * (self.rows - 1)
        ok = (px >= 0) & (px < self.cols) & (py >= 0) & (py < self.rows)
        if ok.any():
            ix, iy = px[ok].astype(np.int32), py[ok].astype(np.int32)
            col_st = self.st_bright[ok, None] * (0.65 * self.c_arm + 0.35 * np.array([1.0, 1.0, 1.0], np.float32))
            rgb[iy, ix] = np.maximum(rgb[iy, ix], col_st)

        # Background stars
        tw = (0.4 + 0.6 * np.sin(t * 2.4 + self.bg_ph)) * self.bg_stars
        rgb += tw[..., None] * np.array([0.85, 0.92, 1.0], np.float32)
        return np.clip(rgb, 0.0, 1.0)


class OceanScene:
    """Randomized moonlit neon ocean swells, aurora sky, and foaming wave crests."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        self.nx = (x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        self.horizon = float(rs.uniform(-0.26, -0.08))
        self.moon_x = float(rs.uniform(-0.45, 0.45))
        self.cloud = _value_noise(rows, cols, max(rows // 3, 4), seed=self.seed ^ 0x3C)
        self.stars = (rs.rand(rows, cols) > 0.98) & (self.ny < self.horizon)
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)
        self.wave_spd = float(rs.uniform(0.8, 1.5))
        aurora_palettes = [
            [0.12, 0.92, 0.65],
            [0.45, 0.55, 1.00],
            [0.95, 0.35, 0.72],
        ]
        self.aurora_col = np.array(
            aurora_palettes[int(rs.randint(0, len(aurora_palettes)))],
            np.float32,
        )

    def render(self, t, dt):
        sky_t = np.clip((self.ny + 1.0) / (1.0 + self.horizon), 0.0, 1.0)
        aurora = np.exp(-((self.ny + 0.55 + 0.14 * np.sin(self.nx * 2.6 + t * 0.5)) / 0.16) ** 2)
        aurora *= 0.5 + 0.5 * np.sin(self.nx * 5.0 - t * 0.9)
        sky = (
            np.array([0.05, 0.08, 0.18], np.float32) * (1.0 - sky_t)[..., None]
            + np.array([0.10, 0.18, 0.36], np.float32) * sky_t[..., None]
            + aurora[..., None] * self.aurora_col * 0.68
            + (self.cloud * 0.12)[..., None] * np.array([0.3, 0.45, 0.8], np.float32)
        )
        tw = (0.45 + 0.55 * np.sin(t * 2.2 + self.star_ph)) * self.stars
        sky += tw[..., None] * np.array([0.9, 0.95, 1.0], np.float32)

        aspect = (self.cols / max(1, self.rows)) * 0.5
        mr = np.sqrt(((self.nx - self.moon_x) * aspect) ** 2 + (self.ny - (self.horizon - 0.24)) ** 2)
        moon = np.clip((0.13 - mr) / 0.02, 0.0, 1.0)
        moon_halo = np.exp(-((mr / 0.28) ** 2)) * 0.45
        sky += moon_halo[..., None] * np.array([0.55, 0.78, 1.0], np.float32)
        sky = np.where(moon[..., None] > 0.5, np.array([1.0, 0.97, 0.88], np.float32), sky)

        depth = np.maximum(self.ny - self.horizon, 0.012)
        z = 0.6 / depth
        wx = self.nx * (0.8 + z * 0.35)
        tt = t * self.wave_spd
        w1 = np.sin(wx * 5.0 + z * 2.5 - tt * 2.4)
        w2 = np.sin(wx * 9.5 - z * 1.8 - tt * 1.7)
        w3 = np.cos(wx * 3.2 + z * 4.2 - tt * 3.1)
        wave = w1 * 0.45 + w2 * 0.30 + w3 * 0.25

        crest = np.clip((wave - 0.35) / 0.55, 0.0, 1.0) ** 1.4
        trough = np.clip(0.5 + 0.5 * wave, 0.0, 1.0)
        moon_path = np.exp(-(((self.nx - self.moon_x + wave * 0.05) / (0.08 + depth * 0.18)) ** 2))
        shimmer = moon_path * np.clip(0.45 + 0.75 * wave, 0.0, 1.0)

        water = (
            np.array([0.04, 0.14, 0.30], np.float32)
            + trough[..., None] * np.array([0.05, 0.38, 0.58], np.float32)
            + crest[..., None] * np.array([0.55, 0.95, 1.00], np.float32) * 0.85
            + shimmer[..., None] * np.array([0.95, 0.94, 0.80], np.float32) * 0.75
        )
        return np.clip(np.where((self.ny > self.horizon)[..., None], water, sky), 0.0, 1.0)


class TunnelScene:
    """Hyperspace 3D cyber tunnel with randomized polygon symmetry and neon palette."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        self.nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        self.ang = np.arctan2(self.ny, self.nx)
        r_euclid = np.sqrt(self.nx * self.nx + self.ny * self.ny)

        sides = int(rs.choice([0, 4, 6, 8]))  # 0=circle, 4=square, 6=hex, 8=oct
        if sides > 0:
            sector = np.pi / sides
            a_mod = ((self.ang + sector) % (2.0 * sector)) - sector
            r_poly = r_euclid * np.cos(a_mod)
            r_eff = 0.55 * r_poly + 0.45 * r_euclid
        else:
            r_eff = r_euclid
        self.r = np.maximum(r_eff, 0.04)
        self.inv_r = 0.75 / self.r
        self.spokes_n = float(rs.choice([6.0, 8.0, 12.0]))
        self.speed = float(rs.uniform(2.2, 3.6))
        self.twist = float(rs.uniform(0.10, 0.28)) * float(rs.choice([-1.0, 1.0]))

    def render(self, t, dt):
        u = self.inv_r + t * self.speed
        v = self.ang / np.pi + self.twist * np.sin(self.inv_r * 1.4 - t * 1.5)
        rings = 0.5 + 0.5 * np.cos(u * 4.5)
        spokes = 0.5 + 0.5 * np.sin(v * np.pi * self.spokes_n)
        grid = np.maximum(rings ** 4, spokes ** 5)
        plasma = 0.5 + 0.5 * np.sin(u * 1.8 + np.cos(v * np.pi * 4.0 + t))
        depth_fog = np.clip(self.r * 1.35, 0.0, 1.0)
        cr = (grid * 0.95 + plasma * 0.35) * depth_fog
        cg = (grid * 0.45 + (1.0 - plasma) * 0.55) * depth_fog
        cb = (grid * 1.00 + 0.45) * depth_fog
        core = np.exp(-((self.r / 0.16) ** 2))
        rgb = np.stack([cr, cg, cb], axis=-1) + core[..., None] * np.array([0.4, 0.9, 1.0], np.float32)
        return np.clip(rgb, 0.0, 1.0)


class CityScene:
    """Procedurally generated skyline: different building counts/architectures, moon phase, neon, traffic & water."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.rs = rs
        Y, X = np.mgrid[0:rows, 0:cols]
        self.Y = Y.astype(np.float32)
        self.X = X.astype(np.float32)

        self.water_y = int(rows * rs.uniform(0.76, 0.84))
        sky_h = max(1, self.water_y)

        # Randomized sky theme (Twilight Indigo, Crimson Synth, Northern Teal)
        sky_themes = [
            ([0.08, 0.10, 0.25], [0.24, 0.11, 0.36], [0.38, 0.14, 0.26]),
            ([0.06, 0.12, 0.22], [0.14, 0.28, 0.38], [0.18, 0.45, 0.52]),
            ([0.12, 0.06, 0.20], [0.34, 0.10, 0.28], [0.55, 0.18, 0.24]),
        ]
        st = sky_themes[int(rs.randint(0, len(sky_themes)))]
        t = np.clip(self.Y / sky_h, 0.0, 1.0)
        sky = (
            np.array(st[0], np.float32) * (1.0 - t)[..., None]
            + np.array(st[1], np.float32) * t[..., None]
        )
        cloud = _value_noise(rows, cols, max(rows // 3, 4), seed=self.seed ^ 0x77)
        cloud *= np.clip(1.0 - self.Y / (sky_h * 0.85), 0.0, 1.0)
        sky += cloud[..., None] * np.array([0.16, 0.14, 0.30], np.float32)
        horizon_glow = np.exp(-(((sky_h - self.Y) / max(2.0, sky_h * 0.22)) ** 2))
        sky += horizon_glow[..., None] * np.array(st[2], np.float32)

        # Randomized moon position & crescent/full phase
        mx = cols * float(rs.uniform(0.14, 0.86))
        my = sky_h * float(rs.uniform(0.16, 0.34))
        moon_rad = max(3.5, rows * float(rs.uniform(0.065, 0.095)))
        mr = np.sqrt(((self.X - mx) * 0.5) ** 2 + (self.Y - my) ** 2)
        moon_halo = np.exp(-((mr / (moon_rad * 2.5)) ** 2)) * 0.38
        sky += moon_halo[..., None] * np.array([0.65, 0.80, 1.0], np.float32)
        moon_disc = mr < moon_rad
        if rs.rand() < 0.55:  # Crescent phase!
            off_x = float(rs.choice([-1.0, 1.0])) * moon_rad * float(rs.uniform(0.65, 1.1))
            cut_r = np.sqrt(((self.X - (mx + off_x)) * 0.5) ** 2 + (self.Y - (my - 0.6)) ** 2)
            moon_disc = moon_disc & (cut_r > moon_rad * 0.92)
        sky = np.where(moon_disc[..., None], np.array([1.0, 0.97, 0.88], np.float32), sky)

        # Back skyline (random building density & heights)
        back_h = np.zeros(cols, np.int32)
        min_bw_b = max(4, int(cols // rs.randint(28, 48)))
        max_bw_b = max(min_bw_b + 3, int(cols // rs.randint(12, 20)))
        x = 0
        while x < cols:
            bw = int(rs.randint(min_bw_b, max_bw_b))
            h = 0 if rs.rand() < 0.10 else int(rs.randint(int(sky_h * 0.24), int(sky_h * 0.72)))
            back_h[x:x + bw] = h
            x += bw
        d_sky = (sky_h - 1) - self.Y
        back_mask = (d_sky >= 0) & (d_sky < back_h[X.astype(np.int32)])
        sky = np.where(back_mask[..., None], np.array([0.14, 0.12, 0.28], np.float32), sky)

        # Foreground skyline: variable building count, widths, stepped roofs, spires & neon signs
        heights = np.zeros(cols, np.int32)
        b_tint = np.zeros((cols, 3), np.float32)
        neon_top = np.zeros((cols, 3), np.float32)
        spires = np.zeros(cols, np.int32)
        neon_cols = np.array([[0.15, 0.95, 1.0], [1.0, 0.22, 0.78], [1.0, 0.75, 0.22], [0.45, 1.0, 0.55]], np.float32)

        min_bw = max(5, int(cols // rs.randint(22, 42)))
        max_bw = max(min_bw + 4, int(cols // rs.randint(10, 18)))
        x = 0
        while x < cols:
            bw = int(rs.randint(min_bw, max_bw))
            h = 0 if rs.rand() < 0.10 else int(rs.randint(int(sky_h * 0.18), int(sky_h * 0.62)))
            heights[x:x + bw] = h
            tint = 0.09 + 0.07 * rs.rand()
            b_tint[x:x + bw] = [tint * 0.9, tint * 0.95, tint * 1.45]
            if h > int(sky_h * 0.35) and bw >= 8 and rs.rand() < 0.45:
                # Rooftop spire / antenna right at center of building
                sx = min(cols - 1, x + bw // 2)
                spires[sx] = h + int(rs.randint(3, max(4, int(sky_h * 0.12))))
            if h > 0 and rs.rand() < 0.58:
                neon_top[x:x + bw] = neon_cols[int(rs.randint(0, len(neon_cols)))]
            x += bw

        bmask = (d_sky >= 0) & (d_sky < heights[X.astype(np.int32)])
        spire_mask = (d_sky >= heights[X.astype(np.int32)]) & (d_sky < spires[X.astype(np.int32)])
        buildings = b_tint[X.astype(np.int32)]

        roof = (d_sky >= 0) & (np.abs(d_sky - heights[X.astype(np.int32)]) < 1.2)
        buildings = np.where(roof[..., None], np.maximum(buildings, neon_top[X.astype(np.int32)]), buildings)

        # Randomized window pattern density
        win_prob = float(rs.uniform(0.32, 0.55))
        win_grid = ((X.astype(np.int32) % int(rs.choice([3, 4, 5]))) <= 1) & ((Y.astype(np.int32) % int(rs.choice([2, 3]))) == 1) & bmask
        warm = win_grid & (rs.rand(rows, cols) < win_prob)
        cyan_w = win_grid & (~warm) & (rs.rand(rows, cols) < 0.18)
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

        # Combine buildings + spires
        self.base_upper = np.where(bmask[..., None], buildings, sky)
        self.base_upper = np.where(spire_mask[..., None], np.array([0.45, 0.50, 0.65], np.float32), self.base_upper)
        # Blinking aviation beacon tips on spire tops
        beacon_y = (sky_h - 1) - (spires - 1)
        bx = np.nonzero(spires > 0)[0]
        self.beacon_x = bx
        self.beacon_y = np.clip(beacon_y[bx], 0, sky_h - 1)

        promenade = (self.Y >= sky_h - 2) & (self.Y <= sky_h)
        self.base_upper = np.where(promenade[..., None], np.array([0.36, 0.25, 0.50], np.float32), self.base_upper)

        n_stars = int(rs.randint(max(30, cols // 5), max(60, cols // 2)))
        self.stars_y = rs.randint(0, max(1, int(sky_h * 0.65)), size=n_stars)
        self.stars_x = rs.randint(0, cols, size=n_stars)
        self.stars_phase = rs.uniform(0, 6.28, size=n_stars)

        n_cars = int(rs.randint(max(6, cols // 35), max(14, cols // 14)))
        self.car_x = rs.uniform(0, cols, n_cars).astype(np.float32)
        self.car_spd = rs.choice([-1.0, 1.0], n_cars).astype(np.float32) * rs.uniform(12.0, 28.0, n_cars).astype(np.float32)

        self.fw_palette = np.array([
            [1.0, 0.32, 0.45], [1.0, 0.85, 0.28], [0.28, 1.0, 0.72],
            [0.32, 0.78, 1.0], [0.95, 0.42, 1.0],
        ], np.float32)
        self.bursts = []
        self.next_burst = 0.0

    def _spawn_burst(self, t):
        cx = float(self.rs.uniform(self.cols * 0.14, self.cols * 0.86))
        cy = float(self.rs.uniform(self.water_y * 0.14, self.water_y * 0.46))
        n = int(self.rs.randint(60, 95))
        ang = self.rs.uniform(0, 2 * np.pi, n).astype(np.float32)
        spd = self.rs.uniform(9.0, 32.0, n).astype(np.float32)
        col = self.fw_palette[int(self.rs.randint(0, len(self.fw_palette)))]
        self.bursts.append((t, cx, cy, ang, spd, col))

    def render(self, t, dt):
        frame = self.base_upper.copy()
        sky_h = self.water_y

        tw = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(t * 2.5 + self.stars_phase))
        frame[self.stars_y, self.stars_x] = np.maximum(frame[self.stars_y, self.stars_x], tw[:, None])

        if len(self.beacon_x) and (np.sin(t * 3.5) > 0.2):
            frame[self.beacon_y, self.beacon_x] = np.array([1.0, 0.2, 0.2], np.float32)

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

        if t >= self.next_burst:
            self._spawn_burst(t)
            self.next_burst = t + float(self.rs.uniform(0.55, 1.35))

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
    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        self.x = (x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0
        self.y = ((y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0) * (rows * 2.0 / max(1, cols))
        self.f1, self.f2, self.f3 = rs.uniform(2.5, 5.2, 3).astype(np.float32)
        self.ph = rs.uniform(0, 6.28, 3).astype(np.float32)

    def render(self, t, dt):
        v1 = np.sin(self.x * self.f1 + t * 0.9 + self.ph[0])
        v2 = np.sin(self.y * self.f2 - t * 0.7 + self.ph[1])
        v3 = np.sin((self.x + self.y) * self.f3 + t * 0.6)
        cx = self.x + 0.4 * np.sin(t * 0.4)
        cy = self.y + 0.4 * np.cos(t * 0.5)
        v4 = np.sin(np.sqrt(cx * cx + cy * cy) * 6.0 - t * 1.4)
        v = (v1 + v2 + v3 + v4) * 0.25
        r = 0.5 + 0.5 * np.sin(np.pi * v + self.ph[0] + t * 0.2)
        g = 0.5 + 0.5 * np.sin(np.pi * v + self.ph[1] - t * 0.15)
        b = 0.5 + 0.5 * np.sin(np.pi * v + self.ph[2] + t * 0.25)
        return np.clip(np.stack([r, g, b], axis=-1).astype(np.float32) * 0.88, 0.0, 1.0)


class FireScene:
    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.heat = np.zeros((rows, cols), np.float32)
        self.rs = rs
        self.wind = int(rs.choice([-1, 0, 0, 1]))

    def render(self, t, dt):
        self.heat[-1, :] = 0.70 + 0.30 * self.rs.rand(self.cols)
        self.heat[-2, :] = np.maximum(self.heat[-2, :], 0.50 * self.rs.rand(self.cols))
        up = np.roll(self.heat, -1, axis=0)
        if self.wind != 0 and (int(t * 24) % 3 == 0):
            up = np.roll(up, self.wind, axis=1)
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
    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        n_drops = int(rs.randint(max(50, int(cols * 0.5)), max(90, int(cols * 1.0))))
        self.dx = rs.uniform(0, cols, n_drops).astype(np.float32)
        self.dy = rs.uniform(0, rows, n_drops).astype(np.float32)
        self.spd = rs.uniform(22.0, 48.0, n_drops).astype(np.float32)
        self.slant = float(rs.uniform(-0.28, 0.28))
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
        self.dx = (self.dx + self.spd * self.slant * step) % self.cols
        reset = self.dy >= self.rows
        self.dy[reset] -= self.rows
        for k in range(6):
            yy = (self.dy.astype(np.int32) - k) % self.rows
            xx = (self.dx.astype(np.int32) - int(k * self.slant)) % self.cols
            fade = (6 - k) / 6.0
            frame[yy, xx] = np.maximum(frame[yy, xx], self.palette[self.col_idx] * fade)
        return np.clip(frame, 0.0, 1.0)


class StarfieldScene:
    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        n = max(180, (cols * rows) // 35)
        self.sx = rs.uniform(-1.0, 1.0, n).astype(np.float32)
        self.sy = rs.uniform(-1.0, 1.0, n).astype(np.float32)
        self.sz = rs.uniform(0.05, 1.0, n).astype(np.float32)
        self.tint = rs.uniform(0.7, 1.0, (n, 3)).astype(np.float32)
        self.tint[:, 2] = np.clip(self.tint[:, 2] + 0.18, 0, 1)
        self.nebula = _value_noise(rows, cols, max(rows // 3, 4), seed=self.seed ^ 0x44) * 0.24
        self.warp_spd = float(rs.uniform(0.35, 0.70))

    def render(self, t, dt):
        step = max(0.001, min(dt, 0.1))
        self.sz -= self.warp_spd * step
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


class SakuraScene:
    """Cyber-Zen Japanese Garden: swaying fractal Sakura tree, Torii gate, glowing lantern, misty mountains & pond reflection."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.rs = rs

        Y, X = np.mgrid[0:rows, 0:cols]
        self.Y = Y.astype(np.float32)
        self.X = X.astype(np.float32)

        # Pond starts around 77%..82% of screen height
        self.water_y = int(rows * float(rs.uniform(0.77, 0.82)))
        land_h = max(1, self.water_y)

        # Mood: 0=Moonlit Rose Night, 1=Sakura Violet Twilight, 2=Crimson Dusk Blossom (all true luminous Sakura pinks!)
        mood = int(rs.randint(0, 3))
        if mood == 0:
            sky_top, sky_bot = [0.008, 0.012, 0.030], [0.028, 0.020, 0.052]
            self.bark_col = np.array([0.42, 0.24, 0.26], np.float32)
            self.blossom_pal = np.array([
                [0.78, 0.20, 0.50], [0.98, 0.46, 0.72], [1.00, 0.76, 0.89], [1.00, 0.94, 0.98],
            ], np.float32)
            hill_col = [0.08, 0.10, 0.14]
            torii_col = [0.88, 0.18, 0.20]
        elif mood == 1:
            sky_top, sky_bot = [0.010, 0.014, 0.032], [0.034, 0.024, 0.062]
            self.bark_col = np.array([0.40, 0.22, 0.28], np.float32)
            self.blossom_pal = np.array([
                [0.82, 0.22, 0.58], [1.00, 0.48, 0.78], [1.00, 0.78, 0.92], [1.00, 0.95, 0.98],
            ], np.float32)
            hill_col = [0.08, 0.09, 0.15]
            torii_col = [0.84, 0.20, 0.34]
        else:
            sky_top, sky_bot = [0.016, 0.010, 0.030], [0.050, 0.022, 0.044]
            self.bark_col = np.array([0.44, 0.24, 0.20], np.float32)
            self.blossom_pal = np.array([
                [0.84, 0.24, 0.46], [1.00, 0.50, 0.70], [1.00, 0.80, 0.88], [1.00, 0.95, 0.95],
            ], np.float32)
            hill_col = [0.09, 0.09, 0.12]
            torii_col = [0.90, 0.22, 0.18]

        t_sky = np.clip(self.Y / land_h, 0.0, 1.0)
        sky = (
            np.array(sky_top, np.float32) * (1.0 - t_sky)[..., None]
            + np.array(sky_bot, np.float32) * t_sky[..., None]
        )

        # Distant misty mountain range silhouette behind tree & torii
        mx_arr = np.linspace(0.0, 6.0, cols, dtype=np.float32)
        m_ph1, m_ph2 = float(rs.uniform(0, 6.28)), float(rs.uniform(0, 6.28))
        mtn_h = land_h * (0.12 + 0.11 * np.abs(np.sin(mx_arr * 0.85 + m_ph1)) + 0.05 * np.sin(mx_arr * 2.1 + m_ph2))
        mtn_y = land_h - mtn_h
        in_mtn = (self.Y >= mtn_y[None, :]) & (self.Y < land_h)
        sky = np.where(in_mtn[..., None], np.array([0.045, 0.045, 0.085], np.float32), sky)

        # Tree on one side, Moon + Torii + Stone Lantern balanced on the other!
        tree_side = float(rs.choice([-1.0, 1.0]))
        moon_x = cols * (0.5 - tree_side * float(rs.uniform(0.18, 0.28)))
        moon_y = land_h * float(rs.uniform(0.20, 0.34))
        moon_rad = max(3.8, rows * float(rs.uniform(0.075, 0.100)))
        self.moon_x = moon_x
        mr = np.sqrt(((self.X - moon_x) * 0.5) ** 2 + (self.Y - moon_y) ** 2)
        # Tight atmospheric halo (<= 1.45 * r_moon) so sky keeps crisp negative space
        sky += np.exp(-((mr / (moon_rad * 1.45)) ** 2))[..., None] * np.array([0.45, 0.55, 0.88], np.float32) * 0.32
        sky = np.where((mr < moon_rad)[..., None], np.array([1.0, 0.96, 0.92], np.float32), sky)

        # Solid sloping hillside + soft petal-strewn ridge edge (no isolated black-space shoreline confetti!)
        bank_base = land_h - rows * 0.02
        slope = 0.5 - 0.5 * np.tanh((self.X[0] - cols * 0.52) / max(8.0, cols * 0.14) * (-tree_side))
        bank_y = bank_base - slope * (rows * float(rs.uniform(0.06, 0.10)))
        in_bank = (self.Y >= bank_y[None, :]) & (self.Y < land_h)
        bank_rim = in_bank & (self.Y < bank_y[None, :] + 1.2)
        grass = np.array(hill_col, np.float32) + _value_noise(rows, cols, 4, seed=self.seed ^ 0x41)[..., None] * 0.04
        grass = np.where(bank_rim[..., None], np.array([0.22, 0.26, 0.34], np.float32), grass)
        near_tree = np.exp(-(((self.X - cols * (0.5 + tree_side * 0.22)) / (cols * 0.15)) ** 2))
        petal_carpet = in_bank & (self.Y < bank_y[None, :] + 1.5) & (near_tree > 0.38)
        grass = np.where(petal_carpet[..., None], self.blossom_pal[1] * 0.62 + grass * 0.38, grass)
        shore_line = (np.abs(self.Y - (land_h - 0.5)) <= 0.6)
        upper = np.where(in_bank[..., None], grass, sky)
        upper = np.where(shore_line[..., None], np.array([0.16, 0.22, 0.34], np.float32), upper)

        # Traditional Japanese Torii Gate with curved upturned kasagi eaves
        tx = cols * (0.5 - tree_side * float(rs.uniform(0.18, 0.26)))
        tw_half = max(6.5, cols * 0.045)
        th = max(9.0, land_h * 0.26)
        ty_bot = float(land_h)
        ty_top = ty_bot - th
        pillar_l = (np.abs(self.X - (tx - tw_half)) <= 1.2) & (self.Y >= ty_top + 1.8) & (self.Y <= ty_bot)
        pillar_r = (np.abs(self.X - (tx + tw_half)) <= 1.2) & (self.Y >= ty_top + 1.8) & (self.Y <= ty_bot)
        roof_curve = ty_top + 1.6 - 2.6 * ((self.X - tx) / (tw_half * 1.55)) ** 2
        kasagi = (np.abs(self.X - tx) <= tw_half * 1.55) & (np.abs(self.Y - roof_curve) <= 0.85)
        nuki = (np.abs(self.X - tx) <= tw_half * 1.22) & (np.abs(self.Y - (ty_top + th * 0.30)) <= 0.7)
        torii_mask = (pillar_l | pillar_r | kasagi | nuki) & (self.Y < land_h)
        upper = np.where(torii_mask[..., None], np.array(torii_col, np.float32), upper)

        # Crisp traditional stone lantern (Toro): wide pedestal + glowing chamber + wide pagoda cap
        lx = cols * (0.5 + tree_side * float(rs.uniform(0.05, 0.09)))
        ly_base = float(bank_y[int(np.clip(lx, 0, cols - 1))])
        ly_top = ly_base - 8.5
        l_pedestal = (np.abs(self.X - lx) <= 1.8) & (self.Y >= ly_top + 5.2) & (self.Y <= land_h)
        l_box = (np.abs(self.X - lx) <= 2.3) & (self.Y >= ly_top + 2.5) & (self.Y <= ly_top + 5.2)
        cap_w = np.clip((self.Y - ly_top) * 2.2, 0.0, 5.2)
        l_roof = (self.Y >= ly_top) & (self.Y <= ly_top + 2.5) & (np.abs(self.X - lx) <= cap_w)
        upper = np.where((l_pedestal | l_box | l_roof)[..., None], np.array([0.22, 0.22, 0.28], np.float32), upper)
        self.lantern_x, self.lantern_y = lx, ly_top + 3.8
        self.lantern_dist = np.sqrt(((self.X - self.lantern_x) * 0.5) ** 2 + (self.Y - self.lantern_y) ** 2)

        self.bg_upper = upper
        self.stars = (rs.rand(rows, cols) > 0.978) & (self.Y < land_h * 0.68) & (~in_mtn) & (~in_bank)
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

        # Recursive fractal Sakura tree skeleton with wider graceful canopy
        trunk_x = cols * (0.5 + tree_side * float(rs.uniform(0.16, 0.25)))
        trunk_y = float(bank_y[int(np.clip(trunk_x, 0, cols - 1))])
        self.nodes = []
        lean = -tree_side * float(rs.uniform(0.12, 0.28))
        trunk_len = land_h * float(rs.uniform(0.28, 0.35))

        def grow(p_idx, angle, length, depth, max_depth=6):
            idx = len(self.nodes)
            self.nodes.append((p_idx, angle, length, depth, float(rs.uniform(0, 6.28))))
            if depth >= max_depth or length < 1.9:
                return
            n_sub = 3 if (depth in (1, 2) and rs.rand() < 0.60) else 2
            spread = float(rs.uniform(0.40, 0.62))
            for k in range(n_sub):
                if n_sub == 2:
                    da = (-spread if k == 0 else spread) + float(rs.uniform(-0.14, 0.14))
                else:
                    da = (-spread * 1.1 if k == 0 else (0.0 if k == 1 else spread * 1.1)) + float(rs.uniform(-0.10, 0.10))
                child_len = length * float(rs.uniform(0.66, 0.77))
                grow(idx, angle + da, child_len, depth + 1, max_depth)

        grow(-1, np.pi * 0.5 + lean, trunk_len, 0, max_depth=6)
        self.trunk_x = trunk_x
        self.trunk_y = trunk_y

        # Multi-depth blossom canopy clouds (layered shadow -> rose -> bright highlight)
        self.tip_indices = [i for i, n in enumerate(self.nodes) if n[3] >= 3]
        self.tip_col_idx = rs.randint(0, len(self.blossom_pal), len(self.tip_indices))
        offsets = []
        for oy in range(-2, 3):
            for ox in range(-5, 6):
                d = ((ox * 0.45) ** 2 + oy ** 2) ** 0.5
                if d <= 2.35:
                    offsets.append((ox, oy, max(0.58, 1.0 - d / 2.8)))
        self.blossom_offsets = offsets

        # Drifting sakura petals
        n_petals = max(85, cols // 3)
        self.pet_x = rs.uniform(0, cols, n_petals).astype(np.float32)
        self.pet_y = rs.uniform(0, land_h, n_petals).astype(np.float32)
        self.pet_vy = rs.uniform(4.0, 9.5, n_petals).astype(np.float32)
        self.pet_ph = rs.uniform(0, 6.28, n_petals).astype(np.float32)
        self.pet_col = self.blossom_pal[rs.randint(1, len(self.blossom_pal), n_petals)]
        self.wind_dir = -tree_side * float(rs.uniform(4.0, 8.0))

        # Golden fireflies near pond & bank
        n_ff = max(20, cols // 15)
        self.ff_x = rs.uniform(cols * 0.1, cols * 0.9, n_ff).astype(np.float32)
        self.ff_y = rs.uniform(land_h * 0.60, land_h * 0.98, n_ff).astype(np.float32)
        self.ff_ph = rs.uniform(0, 6.28, n_ff).astype(np.float32)

    def render(self, t, dt):
        frame = self.bg_upper.copy()
        land_h = self.water_y

        tw = (0.45 + 0.55 * np.sin(t * 2.2 + self.star_ph)) * self.stars
        frame += tw[..., None] * np.array([0.88, 0.92, 1.0], np.float32)

        # Warm flickering stone lantern window (compact amber glow, not a fuzzy smudge)
        l_flick = 0.88 + 0.12 * np.sin(t * 6.5)
        l_glow = np.exp(-((self.lantern_dist / 1.8) ** 2)) * l_flick * (self.Y < land_h)
        l_core = (self.lantern_dist < 0.9) & (self.Y < land_h)
        frame += l_glow[..., None] * np.array([1.0, 0.68, 0.20], np.float32) * 0.45
        frame = np.where(l_core[..., None], np.array([1.0, 0.94, 0.68], np.float32), frame)

        # Live swaying fractal branches
        pts = []
        gust = 0.042 * np.sin(t * 1.1) + 0.024 * np.sin(t * 2.3)
        for p_idx, ang, length, depth, ph in self.nodes:
            x0, y0 = (self.trunk_x, self.trunk_y) if p_idx < 0 else (pts[p_idx][2], pts[p_idx][3])
            sway = (gust + 0.026 * np.sin(t * 1.85 + ph)) * (depth / 6.0)
            a = ang + sway
            x1 = x0 + np.cos(a) * length * 2.0
            y1 = y0 - np.sin(a) * length
            pts.append((x0, y0, x1, y1, depth))

        arr = np.array(pts, dtype=np.float32)
        s = np.linspace(0.0, 1.0, 28, dtype=np.float32)[None, :]
        xs = np.round(arr[:, 0:1] + (arr[:, 2:3] - arr[:, 0:1]) * s).astype(np.int32)
        ys = np.round(arr[:, 1:2] + (arr[:, 3:4] - arr[:, 1:2]) * s).astype(np.int32)
        depths = arr[:, 4]

        # Continuous tapering trunk & branches (28 samples/segment eliminates dashed gaps)
        for d_max, rad_x, col_mul in [(1, (-2, -1, 0, 1, 2), 1.0), (2, (-1, 0, 1), 0.95)]:
            m = (depths == d_max) if d_max == 2 else (depths <= 1)
            if m.any():
                for dx in rad_x:
                    tx = xs[m] + dx
                    ty = ys[m]
                    ok = (tx >= 0) & (tx < self.cols) & (ty >= 0) & (ty < land_h)
                    frame[ty[ok], tx[ok]] = self.bark_col * col_mul
        thin = depths >= 3
        if thin.any():
            tx, ty = xs[thin], ys[thin]
            ok = (tx >= 0) & (tx < self.cols) & (ty >= 0) & (ty < land_h)
            frame[ty[ok], tx[ok]] = self.bark_col * 0.92

        # Swaying layered Sakura blossom clouds + moonlit highlights on moon-facing edge
        if self.tip_indices:
            tip_x = arr[self.tip_indices, 2].astype(np.int32)
            tip_y = arr[self.tip_indices, 3].astype(np.int32)
            bcols = self.blossom_pal[self.tip_col_idx].copy()
            # Brighten blossoms on moon-facing canopy edge into luminous blush-rose!
            moon_side = np.exp(-(((tip_x - self.moon_x) / (self.cols * 0.55)) ** 2))[:, None]
            bcols = np.clip(bcols + moon_side * np.array([0.24, 0.22, 0.26], np.float32), 0.0, 1.0)
            for ox, oy, w_fade in self.blossom_offsets:
                bx = tip_x + ox
                by = tip_y + oy
                ok = (bx >= 0) & (bx < self.cols) & (by >= 0) & (by < land_h)
                if ok.any():
                    frame[by[ok], bx[ok]] = np.maximum(frame[by[ok], bx[ok]], bcols[ok] * w_fade)

        # Drifting petals
        step = max(0.001, min(dt, 0.1))
        self.pet_x = (self.pet_x + (self.wind_dir + 2.8 * np.sin(t * 1.8 + self.pet_ph)) * step) % self.cols
        self.pet_y = self.pet_y + self.pet_vy * step
        respawn = self.pet_y >= land_h - 1
        if respawn.any() and self.tip_indices:
            pick_t = self.rs.randint(0, len(self.tip_indices), int(respawn.sum()))
            self.pet_x[respawn] = (arr[self.tip_indices, 2][pick_t] + self.rs.uniform(-4, 4, len(pick_t))) % self.cols
            self.pet_y[respawn] = np.clip(arr[self.tip_indices, 3][pick_t], 0, land_h - 2)
        px = np.clip(self.pet_x.astype(np.int32), 0, self.cols - 1)
        py = np.clip(self.pet_y.astype(np.int32), 0, land_h - 1)
        frame[py, px] = np.maximum(frame[py, px], self.pet_col)

        # Fireflies
        fx = np.clip((self.ff_x + 2.0 * np.sin(t * 0.9 + self.ff_ph)).astype(np.int32), 0, self.cols - 1)
        fy = np.clip((self.ff_y + 1.2 * np.cos(t * 1.3 + self.ff_ph)).astype(np.int32), 0, land_h - 1)
        glow = np.clip(0.35 + 0.65 * np.sin(t * 3.0 + self.ff_ph), 0.0, 1.0)[:, None]
        frame[fy, fx] = np.maximum(frame[fy, fx], glow * np.array([0.88, 1.0, 0.35], np.float32))

        # Pond reflection in bottom ~20% + crisp moon shimmer column directly under moon_x
        wh = self.rows - land_h
        if wh > 0:
            src_y = np.clip(land_h - 1 - np.arange(wh) * 2, 0, land_h - 1)
            refl = frame[src_y].copy()
            wy = np.arange(wh, dtype=np.float32)[:, None]
            wx = np.arange(self.cols, dtype=np.float32)[None, :]
            shift = np.round(np.sin(wy * 0.95 - t * 3.8 + wx * 0.10) * 1.4).astype(np.int32)
            col_idx = (np.arange(self.cols)[None, :] + shift) % self.cols
            refl = refl[np.arange(wh)[:, None], col_idx]
            ripple = 0.58 + 0.28 * np.sin(wy * 1.4 - t * 4.2)
            moon_shimmer = np.exp(-(((wx - self.moon_x) / 9.0) ** 2)) * (0.45 + 0.55 * np.sin(wy * 1.8 - t * 4.8))
            frame[land_h:] = np.clip(
                refl * ripple[..., None] * 0.72
                + moon_shimmer[..., None] * np.array([0.75, 0.82, 1.0], np.float32) * 0.35
                + np.array([0.015, 0.025, 0.06], np.float32),
                0.0, 1.0,
            )

        return np.clip(frame, 0.0, 1.0)


class LightningScene:
    """Rolling thunderstorm clouds, fractal branching lightning bolts, cloud flashes & storm rain."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.rs = rs
        self.cloud_tex = _value_noise(rows, cols * 2, max(rows // 3, 4), seed=self.seed ^ 0x55)
        self.bolts = []  # list of (t_spawn, [(x0,y0,x1,y1,thick), ...], flash_x)
        self.next_strike = 0.2

        n_rain = max(80, int(cols * 0.85))
        self.rx = rs.uniform(0, cols, n_rain).astype(np.float32)
        self.ry = rs.uniform(0, rows, n_rain).astype(np.float32)
        self.r_spd = rs.uniform(35.0, 62.0, n_rain).astype(np.float32)
        self.slant = float(rs.uniform(0.18, 0.38)) * float(rs.choice([-1.0, 1.0]))
        self.bolt_tint = np.array(
            [[0.65, 0.85, 1.0], [0.85, 0.68, 1.0], [0.55, 0.95, 1.0]][int(rs.randint(0, 3))],
            np.float32,
        )

    def _make_bolt(self, sx, sy, ex, ey, depth=0):
        segs = [(sx, sy, ex, ey)]
        disp = abs(ey - sy) * 0.28
        for _ in range(4):
            nxt = []
            for x0, y0, x1, y1 in segs:
                mx = (x0 + x1) * 0.5 + float(self.rs.uniform(-disp, disp))
                my = (y0 + y1) * 0.5
                nxt.append((x0, y0, mx, my))
                nxt.append((mx, my, x1, y1))
            segs = nxt
            disp *= 0.52

        out = [(x0, y0, x1, y1, depth == 0) for (x0, y0, x1, y1) in segs]
        if depth == 0:
            for (x0, y0, x1, y1) in segs[::3]:
                if self.rs.rand() < 0.55:
                    bx = x0 + float(self.rs.uniform(-self.cols * 0.14, self.cols * 0.14))
                    by = min(self.rows - 1, y0 + float(self.rs.uniform(self.rows * 0.15, self.rows * 0.38)))
                    out.extend(self._make_bolt(x0, y0, bx, by, depth=1))
        return out

    def render(self, t, dt):
        shift = int(t * 6.0) % self.cols
        c_slice = self.cloud_tex[:, shift:shift + self.cols]
        y_fade = np.clip(1.0 - (np.arange(self.rows, dtype=np.float32)[:, None] / max(1, self.rows * 0.62)), 0.0, 1.0)
        frame = np.zeros((self.rows, self.cols, 3), np.float32)
        frame[..., 0] = 0.06 + c_slice * 0.16 * y_fade
        frame[..., 1] = 0.07 + c_slice * 0.18 * y_fade
        frame[..., 2] = 0.14 + c_slice * 0.30 * y_fade

        # Storm rain
        step = max(0.001, min(dt, 0.1))
        self.ry = (self.ry + self.r_spd * step) % self.rows
        self.rx = (self.rx + self.r_spd * self.slant * step) % self.cols
        for k in range(4):
            yy = (self.ry.astype(np.int32) - k) % self.rows
            xx = (self.rx.astype(np.int32) - int(k * self.slant)) % self.cols
            frame[yy, xx] = np.maximum(frame[yy, xx], np.array([0.24, 0.34, 0.52], np.float32) * ((4 - k) / 4.0))

        if t >= self.next_strike:
            sx = float(self.rs.uniform(self.cols * 0.12, self.cols * 0.88))
            ex = sx + float(self.rs.uniform(-self.cols * 0.12, self.cols * 0.12))
            segs = self._make_bolt(sx, float(self.rows * 0.08), ex, float(self.rows * 0.94))
            self.bolts.append((t, segs, sx))
            self.next_strike = t + float(self.rs.uniform(0.7, 2.2))

        alive = []
        s = np.linspace(0.0, 1.0, 8, dtype=np.float32)[None, :]
        x_grid = np.arange(self.cols, dtype=np.float32)[None, :]
        for t0, segs, fx in self.bolts:
            age = t - t0
            if age > 0.55:
                continue
            alive.append((t0, segs, fx))
            # Flickering double-flash envelope
            flicker = (1.0 - age / 0.55) * (0.75 + 0.25 * np.sin(age * 55.0))
            # Cloud illumination glow near strike x
            cloud_flash = np.exp(-(((x_grid - fx) / (self.cols * 0.22)) ** 2)) * y_fade * c_slice * flicker * 0.85
            frame += cloud_flash[..., None] * self.bolt_tint

            arr = np.array([(a, b, c, d) for (a, b, c, d, _) in segs], dtype=np.float32)
            xs = np.round(arr[:, 0:1] + (arr[:, 2:3] - arr[:, 0:1]) * s).astype(np.int32)
            ys = np.round(arr[:, 1:2] + (arr[:, 3:4] - arr[:, 1:2]) * s).astype(np.int32)
            ok = (xs >= 0) & (xs < self.cols) & (ys >= 0) & (ys < self.rows)
            bolt_col = np.clip((self.bolt_tint * 0.5 + 0.5) * flicker * 1.4, 0.0, 1.0)
            frame[ys[ok], xs[ok]] = np.maximum(frame[ys[ok], xs[ok]], bolt_col)
        self.bolts = alive
        return np.clip(frame, 0.0, 1.0)


class AttractorScene:
    """3D chaotic strange attractors (Lorenz / Thomas / Halvorsen) with rotating camera & glowing trails."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.kind = ["lorenz", "thomas", "halvorsen"][int(rs.randint(0, 3))]
        self.n_pts = 3200
        self.n_streams = 24
        self.trail = np.zeros((rows, cols, 3), np.float32)
        self.aspect = (cols / max(1, rows)) * 0.5

        if self.kind == "lorenz":
            pts = np.zeros((self.n_pts, 3), np.float32)
            x, y, z = 0.1 + rs.uniform(-0.05, 0.05), 0.0, 0.0
            dt_s = 0.006
            for i in range(self.n_pts):
                dx = 10.0 * (y - x)
                dy = x * (28.0 - z) - y
                dz = x * y - (8.0 / 3.0) * z
                x, y, z = x + dx * dt_s, y + dy * dt_s, z + dz * dt_s
                pts[i] = (x * 0.038, (z - 25.0) * 0.036, y * 0.038)
        elif self.kind == "thomas":
            pts = np.zeros((self.n_pts, 3), np.float32)
            b = float(rs.uniform(0.18, 0.21))
            x, y, z = 0.2 + rs.uniform(-0.1, 0.1), -0.3, 0.4
            dt_s = 0.055
            for i in range(self.n_pts):
                dx = np.sin(y) - b * x
                dy = np.sin(z) - b * y
                dz = np.sin(x) - b * z
                x, y, z = x + dx * dt_s, y + dy * dt_s, z + dz * dt_s
                pts[i] = (x * 0.26, y * 0.26, z * 0.26)
        else:  # halvorsen
            pts = np.zeros((self.n_pts, 3), np.float32)
            a = 1.4
            x, y, z = -1.48 + rs.uniform(-0.1, 0.1), -1.51, 2.04
            dt_s = 0.005
            for i in range(self.n_pts):
                dx = -a * x - 4.0 * y - 4.0 * z - y * y
                dy = -a * y - 4.0 * z - 4.0 * x - z * z
                dz = -a * z - 4.0 * x - 4.0 * y - x * x
                x, y, z = np.clip(x + dx * dt_s, -15, 15), np.clip(y + dy * dt_s, -15, 15), np.clip(z + dz * dt_s, -15, 15)
                pts[i] = (x * 0.075, y * 0.075, z * 0.075)

        self.pts = pts
        self.hue_shift = float(rs.uniform(0.0, 6.28))
        self.rot_spd = float(rs.uniform(0.22, 0.40)) * float(rs.choice([-1.0, 1.0]))
        self.head = 0

    def render(self, t, dt):
        # Smooth camera orbit around the 3D attractor
        yaw = t * self.rot_spd
        pitch = 0.28 * np.sin(t * 0.35)
        cy, sy = np.cos(yaw), np.sin(yaw)
        cp, sp = np.cos(pitch), np.sin(pitch)

        x, y, z = self.pts[:, 0], self.pts[:, 1], self.pts[:, 2]
        xr = x * cy - z * sy
        zr = x * sy + z * cy
        yr = y * cp - zr * sp
        zz = y * sp + zr * cp + 2.4

        px = ((xr / zz) * 1.45 / self.aspect + 0.5) * (self.cols - 1)
        py = ((yr / zz) * 1.45 + 0.5) * (self.rows - 1)
        ok = (px >= 0) & (px < self.cols) & (py >= 0) & (py < self.rows) & (zz > 0.3)

        frame = np.zeros((self.rows, self.cols, 3), np.float32)
        if ok.any():
            ix, iy = px[ok].astype(np.int32), py[ok].astype(np.int32)
            idx_norm = np.linspace(0.0, 1.0, self.n_pts, dtype=np.float32)[ok]
            # Flowing luminous pulse moving along the trajectory!
            pulse = 0.38 + 0.62 * (0.5 + 0.5 * np.sin(idx_norm * 24.0 - t * 4.5))
            r = 0.5 + 0.5 * np.sin(idx_norm * 6.28 + self.hue_shift)
            g = 0.5 + 0.5 * np.sin(idx_norm * 6.28 + self.hue_shift + 2.1)
            b = 0.5 + 0.5 * np.sin(idx_norm * 6.28 + self.hue_shift + 4.2)
            cols_pt = np.stack([r, g, b], axis=-1) * pulse[:, None]
            frame[iy, ix] = np.maximum(frame[iy, ix], cols_pt)

        # Subtle background glow so dark empty zones still carry faint structure
        return np.clip(frame, 0.0, 1.0)


class LifeScene:
    """Live Gray-Scott Reaction-Diffusion (coral/mitosis/ripples) with random chemical presets."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)

        # Classic Gray-Scott (F, k) regimes: Coral, Mitosis, Maze/Fingerprints, Ripples
        presets = [
            (0.0545, 0.0620),  # Coral growth
            (0.0367, 0.0649),  # Mitosis / dividing cells
            (0.0290, 0.0570),  # Maze / Turing stripes
            (0.0180, 0.0510),  # Pulsing waves
        ]
        self.F, self.k = presets[int(rs.randint(0, len(presets)))]
        self.U = np.ones((rows, cols), np.float32)
        self.V = np.zeros((rows, cols), np.float32)

        # Seed random chemical reaction nuclei
        n_seeds = int(rs.randint(10, 22))
        for _ in range(n_seeds):
            cx = int(rs.randint(4, max(5, cols - 4)))
            cy = int(rs.randint(4, max(5, rows - 4)))
            rx = max(2, cols // 50)
            ry = max(2, rows // 25)
            self.U[cy - ry:cy + ry, cx - rx:cx + rx] = 0.50
            self.V[cy - ry:cy + ry, cx - rx:cx + rx] = 0.25 + rs.uniform(0.0, 0.05)

        # Pre-warm 60 PDE steps so interesting structures appear immediately!
        for _ in range(60):
            self._step()

        pals = [
            ([0.04, 0.08, 0.22], [0.12, 0.88, 0.92], [1.00, 0.35, 0.78]),
            ([0.06, 0.04, 0.16], [0.45, 1.00, 0.42], [1.00, 0.92, 0.35]),
            ([0.10, 0.04, 0.12], [1.00, 0.45, 0.18], [1.00, 0.95, 0.85]),
        ]
        p = pals[int(rs.randint(0, len(pals)))]
        self.c0, self.c1, self.c2 = np.array(p[0], np.float32), np.array(p[1], np.float32), np.array(p[2], np.float32)

    def _step(self):
        U, V = self.U, self.V
        lapU = (
            np.roll(U, 1, 0) + np.roll(U, -1, 0) + np.roll(U, 1, 1) + np.roll(U, -1, 1)
            - 4.0 * U
        )
        lapV = (
            np.roll(V, 1, 0) + np.roll(V, -1, 0) + np.roll(V, 1, 1) + np.roll(V, -1, 1)
            - 4.0 * V
        )
        uvv = U * V * V
        self.U = np.clip(U + (0.16 * lapU - uvv + self.F * (1.0 - U)), 0.0, 1.0)
        self.V = np.clip(V + (0.08 * lapV + uvv - (self.F + self.k) * V), 0.0, 1.0)

    def render(self, t, dt):
        for _ in range(6):
            self._step()
        v = np.clip(self.V * 2.4, 0.0, 1.0)[..., None]
        rgb = self.c0 * (1.0 - v) + self.c1 * v + np.clip((v - 0.55) * 2.0, 0.0, 1.0) * (self.c2 - self.c1)
        return np.clip(rgb, 0.0, 1.0)


class DNAScene:
    """3D rotating bioluminescent DNA double helix with nucleotide base-pair rungs."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.tilt = float(rs.uniform(-0.35, 0.35))
        self.twist_freq = float(rs.uniform(2.6, 4.2))
        self.spin_spd = float(rs.uniform(1.4, 2.4)) * float(rs.choice([-1.0, 1.0]))

        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        nx0 = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        ny0 = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0
        ct, st = np.cos(self.tilt), np.sin(self.tilt)
        self.u = nx0 * ct - ny0 * st
        self.v = nx0 * st + ny0 * ct

        pals = [
            ([0.10, 0.92, 1.00], [1.00, 0.25, 0.80], [0.35, 1.00, 0.62]),
            ([0.35, 0.72, 1.00], [1.00, 0.75, 0.22], [0.85, 0.45, 1.00]),
        ]
        p = pals[int(rs.randint(0, len(pals)))]
        self.c_a, self.c_b, self.c_rung = np.array(p[0], np.float32), np.array(p[1], np.float32), np.array(p[2], np.float32)
        self.dust = _value_noise(rows, cols, max(rows // 4, 3), seed=self.seed ^ 0x6B) * 0.14

    def render(self, t, dt):
        phase = self.v * self.twist_freq + t * self.spin_spd
        amp = 0.42
        x1 = amp * np.sin(phase)
        z1 = np.cos(phase)  # -1..1 depth
        x2 = -x1
        z2 = -z1

        # Backbone strand glow with depth cue (front strand brighter)
        d1 = np.exp(-(((self.u - x1) / 0.045) ** 2)) * (0.55 + 0.45 * z1)
        d2 = np.exp(-(((self.u - x2) / 0.045) ** 2)) * (0.55 + 0.45 * z2)

        # Horizontal base-pair rungs connecting the two strands
        rung_wave = np.exp(-((np.sin(phase * 2.0) / 0.22) ** 2))
        between = (self.u >= np.minimum(x1, x2)) & (self.u <= np.maximum(x1, x2))
        rung = rung_wave * between * (0.45 + 0.35 * np.abs(np.sin(phase)))

        rgb = (
            d1[..., None] * self.c_a
            + d2[..., None] * self.c_b
            + rung[..., None] * self.c_rung
            + self.dust[..., None] * np.array([0.35, 0.45, 0.85], np.float32)
        )
        return np.clip(rgb, 0.0, 1.0)


class JellyfishScene:
    """Bioluminescent abyssal jellyfish pulsing and trailing glowing tentacles."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        self.aspect = (cols / max(1, rows)) * 0.5
        self.nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * self.aspect
        self.ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0

        # Deep abyssal water gradient
        t_y = (y.astype(np.float32) / max(1, rows - 1))[..., None]
        self.bg = (
            np.array([0.02, 0.06, 0.14], np.float32) * (1.0 - t_y)
            + np.array([0.01, 0.02, 0.06], np.float32) * t_y
        )

        # Drifting plankton dust
        n_pl = max(80, cols // 3)
        self.pl_x = rs.uniform(0, cols, n_pl).astype(np.float32)
        self.pl_y = rs.uniform(0, rows, n_pl).astype(np.float32)
        self.pl_ph = rs.uniform(0, 6.28, n_pl).astype(np.float32)

        # 3–4 bioluminescent jellyfish at varying depths/scales
        pals = [
            ([0.15, 0.92, 1.00], [0.92, 0.25, 0.88]),
            ([0.38, 1.00, 0.78], [0.42, 0.55, 1.00]),
            ([1.00, 0.42, 0.78], [1.00, 0.82, 0.35]),
        ]
        n_j = int(rs.randint(3, 5))
        self.jellies = []
        for i in range(n_j):
            p = pals[int(rs.randint(0, len(pals)))]
            self.jellies.append({
                "x0": float(rs.uniform(-self.aspect * 0.65, self.aspect * 0.65)),
                "y0": float(rs.uniform(-0.45, 0.45)),
                "scale": float(rs.uniform(0.14, 0.26)),
                "phase": float(rs.uniform(0, 6.28)),
                "spd": float(rs.uniform(1.4, 2.2)),
                "tilt": float(rs.uniform(-0.28, 0.28)),
                "c_bell": np.array(p[0], np.float32),
                "c_tent": np.array(p[1], np.float32),
            })

    def render(self, t, dt):
        frame = self.bg.copy()

        # Plankton twinkle
        px = np.clip((self.pl_x + 2.5 * np.sin(t * 0.4 + self.pl_ph)).astype(np.int32), 0, self.cols - 1)
        py = np.clip(((self.pl_y - t * 1.2) % self.rows).astype(np.int32), 0, self.rows - 1)
        pl_g = (0.3 + 0.5 * np.sin(t * 2.0 + self.pl_ph))[:, None]
        frame[py, px] = np.maximum(frame[py, px], pl_g * np.array([0.25, 0.75, 0.95], np.float32))

        for j in self.jellies:
            pulse = np.sin(t * j["spd"] + j["phase"])
            # Swimming trajectory (surges upward on contraction!)
            jx = j["x0"] + 0.14 * np.sin(t * 0.35 + j["phase"])
            jy = ((j["y0"] - t * 0.08 * j["spd"] + 0.04 * pulse + 1.2) % 2.4) - 1.2
            sc = j["scale"] * (1.0 + 0.16 * pulse)
            ct, st = np.cos(j["tilt"]), np.sin(j["tilt"])
            dx = (self.nx - jx) * ct - (self.ny - jy) * st
            dy = (self.nx - jx) * st + (self.ny - jy) * ct

            # Bell umbrella dome (upper half of ellipse with glowing rim & radial ribs)
            ell_r = np.sqrt((dx / sc) ** 2 + (dy / (sc * 0.72)) ** 2)
            in_dome = (dy <= 0.04 * sc) & (ell_r <= 1.15)
            rim = np.exp(-(((ell_r - 0.92) / 0.14) ** 2)) * in_dome
            ribs = (0.55 + 0.45 * np.cos(np.arctan2(dy, dx) * 8.0)) * np.exp(-((ell_r - 0.55) / 0.42) ** 2) * in_dome
            bell_int = np.clip(rim * 0.95 + ribs * 0.65, 0.0, 1.0)
            frame += bell_int[..., None] * j["c_bell"]

            # Trailing sinuous tentacles
            n_tents = 6
            s_t = np.linspace(0.0, 1.0, 22, dtype=np.float32)
            for k in range(n_tents):
                off = ((k / max(1, n_tents - 1)) - 0.5) * sc * 1.45
                wave = 0.05 * sc * 3.0 * np.sin(s_t * 7.5 - t * j["spd"] * 1.4 + k * 0.9 + j["phase"])
                tx_l = off + wave * (0.4 + s_t)
                ty_l = s_t * sc * 2.5
                # Rotate back into screen space
                wx = jx + tx_l * ct + ty_l * st
                wy = jy - tx_l * st + ty_l * ct
                gx = ((wx / self.aspect + 1.0) * 0.5) * (self.cols - 1)
                gy = ((wy + 1.0) * 0.5) * (self.rows - 1)
                ok = (gx >= 0) & (gx < self.cols) & (gy >= 0) & (gy < self.rows)
                if ok.any():
                    fade = (1.0 - s_t[ok]) ** 0.85
                    ix, iy = gx[ok].astype(np.int32), gy[ok].astype(np.int32)
                    frame[iy, ix] = np.maximum(frame[iy, ix], fade[:, None] * j["c_tent"])

        return np.clip(frame, 0.0, 1.0)


class KoiScene:
    """Tranquil Japanese Koi pond: undulating swimming Koi fish, lily pads, blossoms & raindrop ripples."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.rs = rs
        y, x = np.mgrid[0:rows, 0:cols]
        self.Y, self.X = y.astype(np.float32), x.astype(np.float32)

        # Deep teal/jade water + underwater caustic noise
        self.caustic_noise = _value_noise(rows, cols, max(rows // 4, 3), seed=self.seed ^ 0x33)
        self.water_base = np.zeros((rows, cols, 3), np.float32)
        self.water_base[..., 0] = 0.03
        self.water_base[..., 1] = 0.11 + self.caustic_noise * 0.08
        self.water_base[..., 2] = 0.16 + self.caustic_noise * 0.11

        # Floating lotus lily pads (static gentle bobbing)
        n_pads = int(rs.randint(5, 9))
        self.pads = []
        for _ in range(n_pads):
            self.pads.append((
                float(rs.uniform(cols * 0.1, cols * 0.9)),
                float(rs.uniform(rows * 0.12, rows * 0.88)),
                float(rs.uniform(3.2, 5.8)),
                bool(rs.rand() < 0.45),
                float(rs.uniform(0, 6.28)),
            ))

        # Swimming Koi fish (5–8 fish with undulating spines)
        koi_pals = [
            ([1.00, 0.96, 0.92], [1.00, 0.28, 0.12]),  # Kohaku (white & red)
            ([1.00, 0.78, 0.18], [1.00, 0.45, 0.08]),  # Yamabuki Ogon (gold)
            ([1.00, 0.35, 0.15], [0.95, 0.95, 0.98]),  # Hi Utsuri / reverse
        ]
        n_koi = int(rs.randint(5, 8))
        self.fish = []
        for _ in range(n_koi):
            kp = koi_pals[int(rs.randint(0, len(koi_pals)))]
            ang = float(rs.uniform(0, 2 * np.pi))
            self.fish.append({
                "x": float(rs.uniform(0, cols)),
                "y": float(rs.uniform(0, rows)),
                "ang": ang,
                "spd": float(rs.uniform(8.0, 15.0)),
                "turn": float(rs.uniform(-0.35, 0.35)),
                "size": float(rs.uniform(0.9, 1.35)),
                "phase": float(rs.uniform(0, 6.28)),
                "c1": np.array(kp[0], np.float32),
                "c2": np.array(kp[1], np.float32),
            })

        self.ripples = []
        self.next_rip = 0.2

    def render(self, t, dt):
        frame = self.water_base.copy()
        caustic = 0.5 + 0.5 * np.sin(self.caustic_noise * 12.0 + t * 1.4)
        frame[..., 1] += caustic * 0.06
        frame[..., 2] += caustic * 0.08

        # Expanding concentric water ripples
        if t >= self.next_rip:
            self.ripples.append((
                t,
                float(self.rs.uniform(self.cols * 0.1, self.cols * 0.9)),
                float(self.rs.uniform(self.rows * 0.1, self.rows * 0.9)),
            ))
            self.next_rip = t + float(self.rs.uniform(0.6, 1.5))

        alive = []
        for t0, rx, ry in self.ripples:
            age = t - t0
            if age > 2.4:
                continue
            alive.append((t0, rx, ry))
            dist = np.sqrt(((self.X - rx) * 0.5) ** 2 + (self.Y - ry) ** 2)
            ring_r = age * 14.0
            ring = np.exp(-(((dist - ring_r) / 1.1) ** 2)) * max(0.0, 1.0 - age / 2.4)
            frame += ring[..., None] * np.array([0.35, 0.72, 0.88], np.float32) * 0.65
        self.ripples = alive

        # Swimming Koi fish (drawn before lily pads so fish can swim underneath!)
        step = max(0.001, min(dt, 0.1))
        for f in self.fish:
            f["ang"] += (f["turn"] + 0.45 * np.sin(t * 0.6 + f["phase"])) * step
            f["x"] = (f["x"] + np.cos(f["ang"]) * f["spd"] * 2.0 * step) % self.cols
            f["y"] = (f["y"] + np.sin(f["ang"]) * f["spd"] * step) % self.rows

            # Draw 12 undulating spine segments (head widest -> tail narrow)
            ca, sa = np.cos(f["ang"]), np.sin(f["ang"])
            nx_perp, ny_perp = -sa, ca
            for seg in range(12):
                s_norm = seg / 11.0
                wiggle = np.sin(t * 6.5 - seg * 0.55 + f["phase"]) * (0.4 + s_norm * 1.4)
                back = seg * 1.05 * f["size"]
                sx = f["x"] - ca * back * 2.0 + nx_perp * wiggle * 2.0
                sy = f["y"] - sa * back + ny_perp * wiggle
                rad = (1.8 if seg in (1, 2, 3) else (1.2 if seg < 8 else 0.7)) * f["size"]
                col = f["c2"] if (seg in (2, 3, 6, 7)) else f["c1"]
                for oy in range(-1, 2):
                    for ox in range(-2, 3):
                        if (ox * 0.5) ** 2 + oy ** 2 <= rad ** 2:
                            ix = int(round(sx + ox)) % self.cols
                            iy = int(round(sy + oy)) % self.rows
                            frame[iy, ix] = col

        # Lily pads + lotus flowers on water surface
        for lx, ly, rad, has_flower, notch_ang in self.pads:
            dx = (self.X - lx) * 0.5
            dy = self.Y - ly
            dist = np.sqrt(dx * dx + dy * dy)
            ang = np.arctan2(dy, dx)
            notch = np.abs(((ang - notch_ang + np.pi) % (2 * np.pi)) - np.pi) > 0.35
            pad_mask = (dist <= rad) & notch
            pad_col = np.where(
                (dist > rad - 0.8)[..., None],
                np.array([0.22, 0.62, 0.34], np.float32),
                np.array([0.12, 0.44, 0.24], np.float32),
            )
            frame = np.where(pad_mask[..., None], pad_col, frame)
            if has_flower:
                fl = dist <= rad * 0.38
                frame = np.where(fl[..., None], np.array([1.0, 0.62, 0.82], np.float32), frame)

        return np.clip(frame, 0.0, 1.0)


class FractalScene:
    """Real-time morphing Julia Set fractal orbiting the Mandelbrot cardioid in neon palettes."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        zx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect * 1.15
        zy = ((y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0) * 1.15
        self.z0 = (zx + 1j * zy).astype(np.complex64)
        self.phase0 = float(rs.uniform(0, 6.28))
        self.hue0 = float(rs.uniform(0, 6.28))
        self.radius = float(rs.uniform(0.768, 0.788))
        self.orbit_spd = float(rs.uniform(0.22, 0.36)) * float(rs.choice([-1.0, 1.0]))

    def render(self, t, dt):
        ang = self.phase0 + t * self.orbit_spd
        c = np.complex64(self.radius * np.cos(ang) + 1j * self.radius * np.sin(ang))
        z = self.z0.copy()
        smooth = np.zeros(z.shape, np.float32)
        active = np.ones(z.shape, dtype=bool)
        for _ in range(24):
            z[active] = z[active] * z[active] + c
            mag2 = z.real * z.real + z.imag * z.imag
            escaped = active & (mag2 > 64.0)
            if escaped.any():
                # Continuous smooth iteration count for crisp fractal filigree
                nu = np.log2(np.log2(np.maximum(mag2[escaped], 2.0)))
                smooth[escaped] += np.clip(1.0 - nu, 0.0, 1.0)
                active &= ~escaped
            smooth[active] += 1.0

        norm = np.clip(smooth / 24.0, 0.0, 1.0)
        # Sharp glowing filaments along the boundary; interior & far exterior stay dark
        edge = (np.clip(np.sin(norm * np.pi), 0.0, 1.0) ** 1.3) * (norm > 0.06)
        hue = norm * 9.5 + self.hue0 + t * 0.3
        r = (0.5 + 0.5 * np.sin(hue)) * edge
        g = (0.5 + 0.5 * np.sin(hue + 2.1)) * edge
        b = (0.5 + 0.5 * np.sin(hue + 4.2)) * edge
        return np.clip(np.stack([r, g, b], axis=-1), 0.0, 1.0)


class AuroraScene:
    """Nimitz-inspired 3D perspective ray-plane Aurora Borealis curtains, crisp mountain ridge & lake."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        self.Y, self.X = y.astype(np.float32), x.astype(np.float32)
        aspect = (cols / max(1, rows)) * 0.5
        self.nx = ((self.X / max(1, cols - 1)) * 2.0 - 1.0) * aspect

        self.lake_y = int(rows * float(rs.uniform(0.70, 0.74)))
        sky_h = max(1, self.lake_y)

        # Clean obsidian negative-space Arctic sky (stars strictly excluded from mountains)
        self.sky_bg = np.zeros((rows, cols, 3), np.float32)

        # Clean slate Arctic mountains (above blank threshold, solid silhouette + snow ridge!)
        mx = np.linspace(0, 8.0, cols, dtype=np.float32)
        ph1, ph2 = float(rs.uniform(0, 6.28)), float(rs.uniform(0, 6.28))
        m_h = sky_h * (0.10 + 0.15 * np.abs(np.sin(mx * 0.72 + ph1)) + 0.05 * np.abs(np.sin(mx * 2.3 + ph2)))
        m_top = sky_h - m_h
        in_mtn = (self.Y >= m_top[None, :]) & (self.Y < sky_h)
        snow_rim = in_mtn & (self.Y < m_top[None, :] + 1.3)

        pine_h = rs.randint(2, max(5, int(sky_h * 0.09)), cols) * (rs.rand(cols) < 0.78)
        pine_top = sky_h - pine_h
        in_pine = (self.Y >= pine_top[None, :]) & (self.Y < sky_h)

        self.terrain_mask = in_mtn | in_pine
        self.terrain_col = np.where(
            in_pine[..., None],
            np.array([0.07, 0.12, 0.16], np.float32),
            np.where(snow_rim[..., None], np.array([0.24, 0.56, 0.60], np.float32), np.array([0.09, 0.15, 0.24], np.float32)),
        )
        self.stars = (rs.rand(rows, cols) > 0.976) & (self.Y < sky_h * 0.85) & (~self.terrain_mask)
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

        # Smooth S-curve diagonal-sweeping Aurora curtains + vivid magenta-violet upper crown!
        self.curtain_specs = [
            (0.36, 0.12, 2.2, 0.40, 0.98),
            (0.50, 0.14, 3.0, -0.32, 0.78),
        ]
        self.nx_norm = (self.X / max(1, cols - 1)) * 2.0 - 1.0
        self.ny_norm = self.Y / max(1, sky_h)
        self.noise_s = _value_noise(rows, cols, max(rows // 4, 3), seed=self.seed ^ 0x91)
        self.ph = float(rs.uniform(0, 6.28))
        pal_id = int(rs.randint(0, 3))
        if pal_id == 0:
            self.c_edge = np.array([0.48, 1.00, 0.74], np.float32)
            self.c_body = np.array([0.12, 0.94, 0.58], np.float32)
            self.c_tip = np.array([0.78, 0.24, 0.96], np.float32)
        elif pal_id == 1:
            self.c_edge = np.array([0.45, 1.00, 0.88], np.float32)
            self.c_body = np.array([0.12, 0.86, 0.82], np.float32)
            self.c_tip = np.array([0.98, 0.24, 0.68], np.float32)
        else:
            self.c_edge = np.array([0.55, 1.00, 0.62], np.float32)
            self.c_body = np.array([0.16, 0.95, 0.46], np.float32)
            self.c_tip = np.array([0.66, 0.34, 1.00], np.float32)

    def render(self, t, dt):
        sky_h = self.lake_y
        frame = self.sky_bg.copy()
        tw = (0.45 + 0.55 * np.sin(t * 2.4 + self.star_ph)) * self.stars
        frame += tw[..., None] * np.array([0.85, 0.92, 1.0], np.float32)

        for idx, (cy0, amp, freq, spd, wgt) in enumerate(self.curtain_specs):
            wave_y = cy0 - 0.08 * self.nx_norm + amp * np.sin(self.nx_norm * freq + t * spd + self.ph + idx * 1.6)
            dy = wave_y - self.ny_norm
            up_curtain = np.where(dy >= 0.0, np.exp(-dy * 4.4), np.exp(dy * 14.0))
            bright_rim = np.exp(-((dy / 0.065) ** 2))
            rays = 0.60 + 0.40 * np.sin(self.nx_norm * 9.0 + self.noise_s * 5.5 - t * 1.2 + idx)
            # Strong violet-magenta crown transition in upper half of aurora!
            h_mix = np.clip((dy - 0.03) * 4.0, 0.0, 1.0)[..., None]
            col = self.c_body * (1.0 - h_mix) + self.c_tip * h_mix
            ribbon_rgb = (up_curtain * rays * wgt * 0.78)[..., None] * col + (bright_rim * wgt * 0.44)[..., None] * self.c_edge
            frame += np.where((self.Y < sky_h)[..., None], ribbon_rgb, 0.0)

        frame = np.where(self.terrain_mask[..., None], self.terrain_col, frame)

        # Lake reflection starts right at shoreline reflecting glowing aurora & dark peaks without dead black gap
        wh = self.rows - sky_h
        if wh > 0:
            src_y = np.clip(int(sky_h * 0.80) - np.arange(wh) * 2, 0, sky_h - 1)
            refl = frame[src_y].copy()
            wy = np.arange(wh, dtype=np.float32)[:, None]
            wx = np.arange(self.cols, dtype=np.float32)[None, :]
            shift = np.round(np.sin(wy * 0.9 - t * 3.2 + wx * 0.08) * 1.3).astype(np.int32)
            col_idx = (np.arange(self.cols)[None, :] + shift) % self.cols
            refl = refl[np.arange(wh)[:, None], col_idx]
            ripple = 0.56 + 0.24 * np.sin(wy * 1.3 - t * 3.8)
            frame[sky_h:] = np.clip(refl * ripple[..., None] * 0.80 + np.array([0.04, 0.07, 0.13], np.float32), 0.0, 1.0)

        return np.clip(frame, 0.0, 1.0)


class SaturnScene:
    """3D lit Saturn with latitude atmospheric bands, tilted Cassini rings, planet shadow & deep space."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        nx0 = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        ny0 = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0

        roll = float(rs.uniform(-0.42, 0.42))
        cr, sr = np.cos(roll), np.sin(roll)
        nx = nx0 * cr - ny0 * sr
        ny = nx0 * sr + ny0 * cr

        self.r_p = float(rs.uniform(0.40, 0.48))
        r2 = nx * nx + ny * ny
        self.in_planet = r2 <= (self.r_p ** 2)
        nz = np.sqrt(np.maximum(0.0, self.r_p ** 2 - r2))

        # Directional sunlight from upper-left/front with subtle dark-limb floor so full sphere stays visible
        lx, ly, lz = -0.62, -0.35, 0.70
        ndotl = np.clip((nx * lx + ny * ly + nz * lz) / max(self.r_p, 1e-4), 0.0, 1.0)
        limb = np.clip(nz / max(self.r_p, 1e-4), 0.0, 1.0) ** 0.30
        self.planet_shade = (0.18 + 0.86 * ndotl) * limb
        self.lat = ny / max(self.r_p, 1e-4)
        self.lon = np.arctan2(nx, np.maximum(nz, 1e-4))

        # Tilted ring plane coordinates
        sin_t = float(rs.uniform(0.24, 0.38))
        ry = ny / sin_t
        self.ring_r = np.sqrt(nx * nx + ry * ry)
        self.ring_ang = np.arctan2(ry, nx)
        self.ring_front = ry >= 0.0  # front half crosses in front of planet!

        r_in, r_out = self.r_p * 1.32, self.r_p * 2.38
        cassini = 1.0 - 0.88 * np.exp(-(((self.ring_r - self.r_p * 1.92) / (self.r_p * 0.055)) ** 2))
        encke = 1.0 - 0.55 * np.exp(-(((self.ring_r - self.r_p * 2.24) / (self.r_p * 0.025)) ** 2))
        ring_env = (
            np.clip((self.ring_r - r_in) / 0.03, 0.0, 1.0)
            * np.clip((r_out - self.ring_r) / 0.04, 0.0, 1.0)
        )
        self.ring_mask = (self.ring_r > r_in * 0.97) & (self.ring_r < r_out * 1.02)
        self.ring_base = ring_env * cassini * encke

        # Planet shadow cast onto back-right portion of rings
        shadow_d = np.sqrt((nx - self.r_p * 0.42) ** 2 + (ny + self.r_p * 0.14) ** 2)
        in_shadow = (~self.ring_front) & (nx > 0.0) & (shadow_d < self.r_p * 0.96)
        self.ring_shadow = np.where(in_shadow, 0.18, 1.0).astype(np.float32)

        # Color palettes: Golden Saturn, Ice Giant Cyan, Alien Violet-Gold
        pal = int(rs.randint(0, 3))
        if pal == 0:
            self.c_p1 = np.array([0.92, 0.76, 0.48], np.float32)
            self.c_p2 = np.array([0.74, 0.50, 0.30], np.float32)
            self.c_ring = np.array([0.95, 0.86, 0.68], np.float32)
        elif pal == 1:
            self.c_p1 = np.array([0.45, 0.86, 1.00], np.float32)
            self.c_p2 = np.array([0.24, 0.50, 0.88], np.float32)
            self.c_ring = np.array([0.75, 0.94, 1.00], np.float32)
        else:
            self.c_p1 = np.array([0.88, 0.52, 0.82], np.float32)
            self.c_p2 = np.array([0.48, 0.28, 0.68], np.float32)
            self.c_ring = np.array([1.00, 0.78, 0.55], np.float32)

        self.stars = rs.rand(rows, cols) > 0.980
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

    def render(self, t, dt):
        frame = np.zeros((self.rows, self.cols, 3), np.float32)
        tw = (0.45 + 0.55 * np.sin(t * 2.2 + self.star_ph)) * self.stars
        frame += tw[..., None] * np.array([0.88, 0.94, 1.0], np.float32)

        # Subtle atmospheric bands rotating across planet
        band_w = 0.5 + 0.5 * np.sin(self.lat * 15.0 + 0.35 * np.sin(self.lon * 2.0 - t * 0.4))
        p_col = (self.c_p1 * band_w[..., None] + self.c_p2 * (1.0 - band_w)[..., None]) * self.planet_shade[..., None]

        # Fine ring concentric shimmer + orbital particles
        r_tex = (0.68 + 0.32 * np.sin(self.ring_r * 85.0)) * (0.88 + 0.12 * np.sin(self.ring_ang * 6.0 - t * 1.4))
        r_col = self.c_ring * (self.ring_base * r_tex * self.ring_shadow)[..., None]

        # Depth compose: back rings -> planet -> front rings
        back_r = self.ring_mask & (~self.ring_front)
        frame = np.where(back_r[..., None], np.maximum(frame, r_col), frame)
        frame = np.where(self.in_planet[..., None], p_col, frame)
        front_r = self.ring_mask & self.ring_front
        frame = np.where(front_r[..., None], r_col, frame)
        return np.clip(frame, 0.0, 1.0)


def _raster_polygons(cols, rows, aspect, polys, side=1.0, rim_px=3):
    """Rasterize normalized (x, y) polygons at 2x resolution, returning (fill_mask, rim_mask)."""
    w2, h2 = cols * 2, rows * 2
    im = Image.new("L", (w2, h2), 0)
    dr = ImageDraw.Draw(im)
    for pts in polys:
        px = [(((x * side / aspect) + 1.0) * 0.5 * (w2 - 1), (y + 1.0) * 0.5 * (h2 - 1)) for x, y in pts]
        dr.polygon(px, fill=255)
    rim_im = im.filter(ImageFilter.MaxFilter(rim_px))
    fill_arr = np.asarray(im.resize((cols, rows), Image.BOX), dtype=np.float32) / 255.0
    rim_arr = np.asarray(rim_im.resize((cols, rows), Image.BOX), dtype=np.float32) / 255.0
    return fill_arr, np.clip(rim_arr - fill_arr, 0.0, 1.0)


class WolfScene:
    """Anatomically crisp howling wolf on crag against a giant moon, pine forest & snow."""

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0

        side = float(rs.choice([-1.0, 1.0]))
        wx = nx * side

        # Moon framed behind wolf head, ears & snout (moon bottom <= 0.27 so ZERO moon ever leaks under belly!)
        mx, my = float(rs.uniform(0.00, 0.06)), -0.23
        mr = np.sqrt((wx - mx) ** 2 + (ny - my) ** 2)
        m_rad = float(rs.uniform(0.46, 0.50))
        pal = (self.seed + int(rs.randint(0, 3))) % 3
        if pal == 0:  # Luminous Ice-Cyan Silver Moon
            m_col, core_col, halo_col, rim_c = [0.82, 0.95, 1.00], [0.96, 1.00, 1.00], [0.22, 0.54, 0.98], [0.86, 0.97, 1.00]
            sil_rgb = [0.09, 0.14, 0.24]
        elif pal == 1:  # Luminous Harvest Ivory-Amber Moon
            m_col, core_col, halo_col, rim_c = [1.00, 0.86, 0.56], [1.00, 0.97, 0.80], [0.82, 0.48, 0.16], [1.00, 0.90, 0.62]
            sil_rgb = [0.12, 0.11, 0.16]
        else:  # Luminous Ember-Gold Crimson Blood Moon (warm radiant core!)
            m_col, core_col, halo_col, rim_c = [1.00, 0.48, 0.30], [1.00, 0.84, 0.56], [0.82, 0.18, 0.22], [1.00, 0.68, 0.48]
            sil_rgb = [0.11, 0.10, 0.15]

        crater = _value_noise(rows, cols, max(rows // 4, 3), seed=self.seed ^ 0x19)
        limb_dark = 1.0 - 0.16 * np.clip(mr / max(m_rad, 1e-4), 0.0, 1.0) ** 2
        moon_edge = np.clip((m_rad - mr) * rows * 0.55 + 0.5, 0.0, 1.0)
        core_mix = np.exp(-((mr / (m_rad * 0.62)) ** 2))[..., None] * 0.55
        moon_base = np.array(m_col, np.float32) * (1.0 - core_mix) + np.array(core_col, np.float32) * core_mix
        moon_tex = moon_base * ((0.80 + 0.20 * crater) * limb_dark)[..., None]
        halo = np.exp(-((mr / (m_rad * 1.40)) ** 2))[..., None] * np.array(halo_col, np.float32) * 0.48
        sky = halo * (1.0 - moon_edge)[..., None] + moon_tex * moon_edge[..., None]

        # Heroic sculpted howling wolf (smooth neck arch into broad back, grounded stance on crag)
        wolf_main = [
            # Smooth arched back & proud neck nape -> back of skull (no pinched neck!)
            (-0.38, 0.26), (-0.26, 0.13), (-0.16, 0.01), (-0.11, -0.10), (-0.06, -0.18),
            # Tall broad wolf ears with unmistakable V-notch between them
            (-0.07, -0.36), (0.01, -0.22), (0.07, -0.37), (0.14, -0.20),
            # Strong sloping brow -> bold 48-deg upward howling snout -> nose tip
            (0.22, -0.26), (0.39, -0.44), (0.42, -0.37),
            # Upper mouth back to hinge (carves crisp glowing moon wedge inside open jaw!)
            (0.26, -0.22), (0.21, -0.16),
            # Bold distinct lower jaw -> chin
            (0.35, -0.23), (0.33, -0.16), (0.20, -0.07),
            # Thick winter neck ruff & proud chest fur -> solid braced foreleg & seated thigh
            (0.24, 0.02), (0.18, 0.09), (0.25, 0.17), (0.17, 0.24), (0.20, 0.31),
            (0.16, 0.45), (0.22, 0.46), (0.06, 0.46), (0.02, 0.36),
            (-0.09, 0.37), (-0.12, 0.46), (-0.39, 0.46), (-0.40, 0.35),
        ]
        tail_poly = [(-0.34, 0.30), (-0.48, 0.39), (-0.57, 0.53), (-0.61, 0.64), (-0.50, 0.60), (-0.40, 0.45), (-0.32, 0.35)]
        cliff_poly = [
            (-aspect * 1.05, 1.05), (-aspect * 1.05, 0.64), (-0.76, 0.56), (-0.49, 0.48),
            (-0.39, 0.45), (0.24, 0.45), (0.35, 0.55), (0.46, 0.72),
            (0.60, 0.90), (0.74, 1.05),
        ]
        polys = [wolf_main, tail_poly, cliff_poly]

        for i, px_c in enumerate(np.linspace(-aspect * 0.90, -0.56, 5)):
            base_y = 0.61 - 0.03 * i
            h_t = float(rs.uniform(0.28, 0.44))
            w_t = h_t * 0.28
            polys.append([
                (px_c, base_y - h_t),
                (px_c + w_t * 0.45, base_y - h_t * 0.62), (px_c + w_t * 0.20, base_y - h_t * 0.62),
                (px_c + w_t * 0.75, base_y - h_t * 0.30), (px_c + w_t * 0.35, base_y - h_t * 0.30),
                (px_c + w_t, base_y), (px_c - w_t, base_y),
                (px_c - w_t * 0.35, base_y - h_t * 0.30), (px_c - w_t * 0.75, base_y - h_t * 0.30),
                (px_c - w_t * 0.20, base_y - h_t * 0.62), (px_c - w_t * 0.45, base_y - h_t * 0.62),
            ])

        sil_fill, sil_rim = _raster_polygons(cols, rows, aspect, polys, side=side, rim_px=3)
        fur_tex = _value_noise(rows, cols, 3, seed=self.seed ^ 0x62)
        interior_col = (np.array(sil_rgb, np.float32) * (0.76 + 0.34 * fur_tex)[..., None]) * sil_fill[..., None]
        moon_prox = np.exp(-((mr / (m_rad * 1.45)) ** 2))
        # Moonlit contour strictly on upper wolf silhouette (zero rim inside underbelly/cliff seam!)
        upper_rim = np.clip(0.85 - (ny - my) * 0.85, 0.15, 1.0) * np.clip((0.36 - ny) * 8.0, 0.0, 1.0)
        rim_glow = (sil_rim * upper_rim * (0.30 + 0.70 * moon_prox))[..., None] * np.array(rim_c, np.float32) * 0.88

        self.sil_occ = sil_fill > 0.20
        self.bg = sky * (1.0 - sil_fill)[..., None] + interior_col + rim_glow
        self.stars = (rs.rand(rows, cols) > 0.980) & (~self.sil_occ) & (mr > m_rad * 1.16) & (ny < 0.45)
        self.star_ph = rs.uniform(0, 6.28, (rows, cols)).astype(np.float32)

        n_sn = max(65, cols // 4)
        self.sn_x = rs.uniform(0, cols, n_sn).astype(np.float32)
        self.sn_y = rs.uniform(0, rows, n_sn).astype(np.float32)
        self.sn_vx = side * rs.uniform(4.0, 9.0, n_sn).astype(np.float32)
        self.sn_vy = rs.uniform(3.0, 7.0, n_sn).astype(np.float32)

    def render(self, t, dt):
        frame = self.bg.copy()
        tw = (0.45 + 0.55 * np.sin(t * 2.2 + self.star_ph)) * self.stars
        frame += tw[..., None] * np.array([0.88, 0.94, 1.0], np.float32)

        step = max(0.001, min(dt, 0.1))
        self.sn_x = (self.sn_x + self.sn_vx * step) % self.cols
        self.sn_y = (self.sn_y + self.sn_vy * step) % self.rows
        ix = np.clip(self.sn_x.astype(np.int32), 0, self.cols - 1)
        iy = np.clip(self.sn_y.astype(np.int32), 0, self.rows - 1)
        # Never render snow spots over dark foreground cliff/trees (would look like stray stars!)
        air = ~self.sil_occ[iy, ix]
        if air.any():
            frame[iy[air], ix[air]] = np.maximum(frame[iy[air], ix[air]], np.array([0.92, 0.96, 1.0], np.float32))
        return np.clip(frame, 0.0, 1.0)


class SamuraiScene:
    """Two reference-inspired Samurai compositions:
    Mode 0: Crimson Sumi-e Sun + S-Curved Gnarled Sakura Tree + Flared Checkered Armored Samurai + Red Sash.
    Mode 1: Oni Horned Samurai (Metallic Steel-Blue Armor) + Thin Dual Glowing Katanas + Layered Sakura Canopy.
    """

    def __init__(self, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        rs, self.seed = _make_rng(seed)
        self.rs = rs
        y, x = np.mgrid[0:rows, 0:cols]
        aspect = (cols / max(1, rows)) * 0.5
        self.aspect = aspect
        nx = ((x.astype(np.float32) / max(1, cols - 1)) * 2.0 - 1.0) * aspect
        ny = (y.astype(np.float32) / max(1, rows - 1)) * 2.0 - 1.0

        self.mode = int(rs.randint(0, 2))
        if self.mode == 0:
            self._init_sumie_samurai(cols, rows, aspect, nx, ny, rs)
        else:
            self._init_oni_samurai(cols, rows, aspect, nx, ny, rs)

    def _init_sumie_samurai(self, cols, rows, aspect, nx, ny, rs):
        # Mode 0 (Reference Image 1): Sumi-e Crimson Sun + Gnarled Sakura + A-line Flared Checkered Samurai
        side = float(rs.choice([-1.0, 1.0]))
        sx = nx * side
        self.sx, self.ny, self.side = sx, ny, side

        # Soft atmospheric twilight mist halo behind Samurai & tree (high-contrast backdrop below sun!)
        bg_r = np.sqrt((sx * 0.68) ** 2 + (ny - 0.10) ** 2)
        mist_tex = _value_noise(rows, cols, max(rows // 3, 4), seed=self.seed ^ 0x43)
        bg = (np.exp(-((bg_r / 0.85) ** 2)) * (0.20 + 0.10 * mist_tex))[..., None] * np.array([0.52, 0.56, 0.72], np.float32)

        # Luminous mottled crimson-vermilion sun centered higher (cy=-0.36) so Samurai armor stands cleanly below it!
        sun_cx, sun_cy = -0.14, -0.36
        sun_r = np.sqrt((sx - sun_cx) ** 2 + (ny - sun_cy) ** 2)
        sun_rad = float(rs.uniform(0.42, 0.48))
        tex = _value_noise(rows, cols, max(rows // 4, 3), seed=self.seed ^ 0x31)
        sun_col = np.array([1.00, 0.20, 0.22], np.float32) * (0.78 + 0.24 * tex)[..., None]
        halo = np.exp(-((sun_r / (sun_rad * 1.32)) ** 2))[..., None] * np.array([0.78, 0.10, 0.16], np.float32) * 0.38
        bg = bg + halo
        bg = np.where((sun_r < sun_rad)[..., None], sun_col, bg)

        # Clean organically tapered hillside descending left and rising smoothly right toward tree roots
        hill_poly = [
            (-aspect * 1.05, 1.05), (-aspect * 1.05, 0.96), (-0.95, 0.91), (-0.52, 0.84), (-0.14, 0.77),
            (0.26, 0.70), (0.62, 0.60), (0.95, 0.50), (aspect * 1.05, 0.48), (aspect * 1.05, 1.05),
        ]
        hill_fill, hill_rim = _raster_polygons(cols, rows, aspect, [hill_poly], side=side, rim_px=3)
        hill_tex = _value_noise(rows, cols, max(rows // 4, 3), seed=self.seed ^ 0x71)
        hill_col = (np.array([0.16, 0.18, 0.24], np.float32) * (0.72 + 0.42 * hill_tex)[..., None]) * hill_fill[..., None]
        hill_col += hill_rim[..., None] * np.array([0.56, 0.62, 0.76], np.float32) * 0.85
        bg = bg * (1.0 - hill_fill)[..., None] + hill_col

        # S-curved gnarled Sakura trunk + fine overhanging twigs carving cleanly across the crimson sun
        w2, h2 = cols * 2, rows * 2
        tree_im = Image.new("L", (w2, h2), 0)
        tdr = ImageDraw.Draw(tree_im)

        def to_px(x_val, y_val):
            return (((x_val * side / aspect) + 1.0) * 0.5 * (w2 - 1), (y_val + 1.0) * 0.5 * (h2 - 1))

        def draw_bezier(p0, p1, p2, w_start, w_end, steps=28):
            pts_b = []
            for k in range(steps + 1):
                u = k / steps
                bx = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + u ** 2 * p2[0]
                by = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + u ** 2 * p2[1]
                pts_b.append((bx, by, w_start + (w_end - w_start) * u))
            for k in range(steps):
                (x0, y0), r0 = to_px(*pts_b[k][:2]), pts_b[k][2]
                (x1, y1), _ = to_px(*pts_b[k + 1][:2]), pts_b[k + 1][2]
                tdr.line([x0, y0, x1, y1], fill=255, width=max(1, int(round(r0))))

        draw_bezier((0.76, 0.58), (0.94, 0.20), (0.50, -0.19), w_start=15, w_end=6)
        draw_bezier((0.71, 0.58), (0.82, 0.22), (0.50, -0.19), w_start=10, w_end=5)
        draw_bezier((0.52, -0.18), (0.16, -0.38), (-0.48, -0.30), w_start=7, w_end=2)
        draw_bezier((0.24, -0.28), (-0.06, -0.48), (-0.40, -0.56), w_start=5, w_end=2)
        draw_bezier((0.54, -0.17), (0.76, -0.34), (1.02, -0.24), w_start=6, w_end=2)
        draw_bezier((0.04, -0.30), (-0.18, -0.18), (-0.42, -0.14), w_start=4, w_end=2)

        tree_mask = np.asarray(tree_im.resize((cols, rows), Image.BOX), dtype=np.float32) / 255.0
        tree_rim = np.asarray(tree_im.filter(ImageFilter.MaxFilter(3)).resize((cols, rows), Image.BOX), dtype=np.float32) / 255.0
        tree_rim = np.clip(tree_rim - tree_mask, 0.0, 1.0)
        bg = bg * (1.0 - tree_mask)[..., None] + np.array([0.14, 0.14, 0.19], np.float32) * tree_mask[..., None] + tree_rim[..., None] * np.array([0.52, 0.56, 0.68], np.float32)

        # Airy separate snowy-white blossom clusters along branches (organic vertical scatter, NO horizontal white bar!)
        branch_anchors = [
            (-0.44, -0.30), (-0.28, -0.36), (-0.14, -0.34), (0.04, -0.37),
            (0.24, -0.26), (0.42, -0.16), (0.64, -0.30), (0.88, -0.21),
            (-0.35, -0.52), (-0.18, -0.46), (-0.04, -0.44), (-0.30, -0.16), (-0.12, -0.20),
        ]
        bl_im = Image.new("L", (w2, h2), 0)
        bdr = ImageDraw.Draw(bl_im)
        for cx_b, cy_b in branch_anchors:
            for _ in range(3):
                px_c = cx_b + float(rs.normal(0.0, 0.042))
                py_c = cy_b + float(rs.normal(0.0, 0.036))
                for _sub in range(3):
                    ux, uy = to_px(px_c + float(rs.uniform(-0.020, 0.020)), py_c + float(rs.uniform(-0.015, 0.015)))
                    ry_px = max(1.4, rows * float(rs.uniform(0.024, 0.040)))
                    rx_px = ry_px * 1.85
                    bdr.ellipse([ux - rx_px, uy - ry_px, ux + rx_px, uy + ry_px], fill=255)
        self.blossom_mask = np.clip(np.asarray(bl_im.resize((cols, rows), Image.BOX), dtype=np.float32) / 255.0, 0.0, 1.0)
        self.blossom_mask = (self.blossom_mask > 0.25).astype(np.float32)

        # Bold wide Sumi-e Samurai profile: luminous Kabuto helmet + left profile face + crimson crest + 22.0 checkered armor!
        samurai_polys = [
            [(-0.22, 0.04), (-0.15, -0.02), (-0.03, 0.00), (0.06, 0.11), (0.10, 0.17),
             (-0.05, 0.16), (-0.13, 0.21), (-0.21, 0.20), (-0.22, 0.12), (-0.29, 0.09), (-0.23, 0.08)],
            [(-0.22, 0.04), (-0.34, -0.08), (-0.25, 0.06)],
            [(-0.24, 0.19), (-0.02, 0.19), (0.02, 0.35), (0.10, 0.56), (-0.07, 0.58),
             (-0.28, 0.57), (-0.22, 0.37)],
            [(-0.21, 0.29), (-0.36, 0.36), (-0.32, 0.41), (-0.16, 0.34)],
            [(-0.22, 0.56), (-0.14, 0.56), (-0.15, 0.78), (-0.24, 0.78)],
            [(-0.08, 0.56), (-0.01, 0.56), (0.00, 0.75), (-0.07, 0.75)],
            [(-0.40, 0.38), (0.24, 0.49), (0.23, 0.52), (-0.41, 0.41)],
        ]
        s_fill, s_rim = _raster_polygons(cols, rows, aspect, samurai_polys, side=side, rim_px=3)
        checker = (((np.floor(sx * 22.0).astype(np.int32) + np.floor(ny * 22.0).astype(np.int32)) & 1) == 0)
        in_helmet = ny < 0.19
        armor_zone = (ny >= 0.19) & (ny <= 0.57)
        # Helmet & flared shikoro ridges read brightly (no headless void!), torso checkered!
        helmet_shade = np.where((np.sin((ny - sx * 0.2) * 55.0) > 0.0), 0.78, 0.36)
        armor_shade = np.where(armor_zone & checker, 0.96, np.where(in_helmet, helmet_shade, 0.20))[..., None]
        armor_col = (np.array([0.94, 0.96, 1.00], np.float32) * armor_shade) * s_fill[..., None]
        crest_red = (sx < -0.22) & (ny >= -0.09) & (ny <= 0.07)
        armor_col = np.where(crest_red[..., None] & (s_fill[..., None] > 0.3), np.array([1.00, 0.18, 0.24], np.float32), armor_col)
        armor_col += s_rim[..., None] * np.array([1.00, 0.92, 0.96], np.float32) * 1.05

        self.bg_base = bg
        self.hill_mask = hill_fill > 0.15
        self.samurai_fill = s_fill
        self.samurai_col = armor_col

        # Keep drifting crimson & blush petals strictly in open air above hillside!
        n_pet = max(48, cols // 4)
        self.px = rs.uniform(0, cols, n_pet).astype(np.float32)
        self.py = rs.uniform(0, rows * 0.72, n_pet).astype(np.float32)
        self.pvx = -side * rs.uniform(5.0, 11.0, n_pet).astype(np.float32)
        self.pvy = rs.uniform(2.5, 6.0, n_pet).astype(np.float32)
        self.pph = rs.uniform(0, 6.28, n_pet).astype(np.float32)
        self.pcol = np.array([[1.0, 0.14, 0.26], [1.0, 0.68, 0.80], [1.0, 0.92, 0.95]], np.float32)[rs.randint(0, 3, n_pet)]

    def _init_oni_samurai(self, cols, rows, aspect, nx, ny, rs):
        # Mode 1 (Reference Image 2): Metallic Steel-Blue Oni Samurai + Two Bold Curved Horns + Flared Sode + Thin Katanas
        self.nx, self.ny = nx, ny
        mist = _value_noise(rows, cols, max(rows // 3, 4), seed=self.seed ^ 0x51)
        fin_noise = _value_noise(rows, cols, 3, seed=self.seed ^ 0x59)
        # Clean obsidian lower corners (zero noisy mist blocks at y>0.3)
        sky = np.array([0.015, 0.022, 0.055], np.float32) + (mist * np.clip(0.3 - np.abs(ny), 0.0, 0.25))[..., None] * np.array([0.08, 0.12, 0.24], np.float32)

        # Sakura blossoms HIGH above helmet & WIDE outside shoulders so curved Oni horns cut crisp against dark space!
        bough_polys = [
            [(-0.98, -0.44), (-0.52, -0.34), (-0.18, -0.20), (-0.22, -0.14), (-0.58, -0.27), (-1.02, -0.37)],
            [(0.98, -0.44), (0.52, -0.34), (0.18, -0.20), (0.22, -0.14), (0.58, -0.27), (1.02, -0.37)],
            [(-0.72, -0.82), (-0.36, -0.56), (-0.12, -0.44), (-0.16, -0.39), (-0.42, -0.50), (-0.78, -0.76)],
            [(0.72, -0.82), (0.36, -0.56), (0.12, -0.44), (0.16, -0.39), (0.42, -0.50), (0.78, -0.76)],
        ]
        b_fill, _ = _raster_polygons(cols, rows, aspect, bough_polys, side=1.0, rim_px=3)

        canopy = np.zeros((rows, cols, 3), np.float32)
        puffs = [
            (-0.68, -0.58, 0.26), (0.68, -0.58, 0.26), (0.0, -0.88, 0.24),
            (-0.74, -0.22, 0.22), (0.74, -0.22, 0.22),
            (-0.46, -0.76, 0.20), (0.46, -0.76, 0.20),
            (-0.88, 0.02, 0.16), (0.88, 0.02, 0.16),
        ]
        for cx_p, cy_p, rad_p in puffs:
            d = np.sqrt((nx - cx_p) ** 2 + (ny - cy_p) ** 2)
            blob = np.exp(-((d / rad_p) ** 2)) * (0.38 + 0.62 * fin_noise) * (0.55 + 0.45 * mist)
            canopy += blob[..., None] * np.array([0.96, 0.16, 0.50], np.float32) * 0.92
        rim_halo = np.exp(-((np.sqrt((nx * 1.1) ** 2 + (ny + 0.06) ** 2) / 0.26) ** 2)) * np.clip((ny + 0.40) * 4.0, 0.0, 1.0)
        canopy += rim_halo[..., None] * np.array([1.0, 0.52, 0.78], np.float32) * 0.36
        bg_canopy = np.clip(sky + canopy, 0.0, 1.0)
        bg_canopy = bg_canopy * (1.0 - b_fill * 0.72)[..., None] + np.array([0.08, 0.06, 0.11], np.float32) * (b_fill * 0.72)[..., None]
        self.bg_base = np.clip(bg_canopy, 0.0, 1.0)

        # Wide separated inward-curving Oni horns (open deep U-gap nx=-0.18..+0.18!) + distinct neck indent + wide sode
        helmet_polys = [
            [(0.0, -0.52), (0.14, -0.47), (0.17, -0.35), (0.28, -0.26), (0.14, -0.23),
             (-0.14, -0.23), (-0.28, -0.26), (-0.17, -0.35), (-0.14, -0.47)],
            [(-0.13, -0.46), (-0.34, -0.66), (-0.23, -0.85), (-0.23, -0.67), (-0.08, -0.47)],
            [(0.13, -0.46), (0.34, -0.66), (0.23, -0.85), (0.23, -0.67), (0.08, -0.47)],
        ]
        sode_polys = [
            [(-0.13, -0.19), (-0.50, -0.13), (-0.59, 0.10), (-0.32, 0.15), (-0.14, 0.01)],
            [(0.13, -0.19), (0.50, -0.13), (0.59, 0.10), (0.32, 0.15), (0.14, 0.01)],
        ]
        torso_polys = [
            [(-0.13, -0.22), (0.13, -0.22), (0.16, -0.10), (0.20, 0.22), (0.28, 0.94), (-0.28, 0.94), (-0.20, 0.22), (-0.16, -0.10)],
            [(-0.24, 0.11), (0.24, 0.11), (0.20, 0.28), (-0.20, 0.28)],
        ]
        katana_polys = [
            [(-0.05, 0.24), (-0.68, 0.60), (-0.66, 0.62), (-0.03, 0.26)],
            [(0.05, 0.24), (0.68, 0.60), (0.66, 0.62), (0.03, 0.26)],
        ]

        h_fill, h_rim = _raster_polygons(cols, rows, aspect, helmet_polys, side=1.0, rim_px=3)
        s_fill, s_rim = _raster_polygons(cols, rows, aspect, sode_polys, side=1.0, rim_px=3)
        t_fill, t_rim = _raster_polygons(cols, rows, aspect, torso_polys, side=1.0, rim_px=3)
        k_fill, k_rim = _raster_polygons(cols, rows, aspect, katana_polys, side=1.0, rim_px=3)

        steel_light = np.clip(1.0 - np.abs(nx) * 1.2, 0.42, 1.0)[..., None]

        # 1. Torso chest armor + bright steel collar gorget (no black gaps!) + crimson sakura waist reflection + pleated hakama
        in_hakama = ny > 0.28
        in_gorget = (ny >= -0.24) & (ny <= -0.14)
        pleats = (0.34 + 0.66 * np.abs(np.sin(nx * 46.0)))[..., None]
        chest_ribs = (0.46 + 0.54 * np.abs(np.sin((ny - np.abs(nx) * 0.25) * 40.0)))[..., None]
        waist_crimson = np.exp(-(((ny - 0.14) / 0.11) ** 2)) * np.exp(-((nx / 0.18) ** 2))
        chest_col = np.array([0.28, 0.44, 0.68], np.float32) * chest_ribs * steel_light
        chest_col = np.where(in_gorget[..., None], np.array([0.52, 0.72, 0.96], np.float32) * steel_light, chest_col)
        hakama_col = np.array([0.16, 0.24, 0.40], np.float32) * pleats
        torso_rgb = np.where(in_hakama[..., None], hakama_col, chest_col) * t_fill[..., None]
        torso_rgb += waist_crimson[..., None] * np.array([1.0, 0.18, 0.52], np.float32) * t_fill[..., None]
        torso_rgb += t_rim[..., None] * np.array([0.65, 0.78, 0.98], np.float32) * 0.75

        # 2. Curved layered sode pauldrons painted IN FRONT of torso edges!
        ribs = (0.42 + 0.58 * np.abs(np.sin((ny + np.abs(nx) * 0.30) * 58.0)))[..., None]
        sode_rgb = np.array([0.34, 0.52, 0.80], np.float32) * ribs * s_fill[..., None] + s_rim[..., None] * np.array([0.82, 0.92, 1.0], np.float32)

        # 3. Oni Kabuto Helmet painted on top + dark shadow visor + glowing V-slit & central ridge!
        helmet_rgb = np.array([0.28, 0.44, 0.70], np.float32) * steel_light * h_fill[..., None] + h_rim[..., None] * np.array([0.82, 0.94, 1.0], np.float32) * 1.15
        face_cav = (np.abs(nx) < 0.08) & (ny > -0.37) & (ny < -0.25)
        helmet_rgb = np.where(face_cav[..., None], np.array([0.05, 0.07, 0.12], np.float32), helmet_rgb)
        visor = ((np.abs(ny + 0.31 - np.abs(nx) * 0.28) < 0.017) & (np.abs(nx) < 0.07)) | ((np.abs(nx) < 0.012) & (ny > -0.57) & (ny < -0.34))
        helmet_rgb = np.where(visor[..., None], np.array([0.92, 0.96, 1.0], np.float32), helmet_rgb)

        # Composite armor cleanly in Painter's Order: torso -> sode -> helmet -> thin glowing katanas
        armor_rgb = torso_rgb
        armor_rgb = armor_rgb * (1.0 - s_fill)[..., None] + sode_rgb
        armor_rgb = armor_rgb * (1.0 - h_fill)[..., None] + helmet_rgb
        katana_rgb = k_fill[..., None] * np.array([1.0, 0.90, 0.96], np.float32) + k_rim[..., None] * np.array([1.0, 0.16, 0.52], np.float32)
        armor_rgb = armor_rgb * (1.0 - k_fill)[..., None] + katana_rgb

        self.armor_fill = np.clip(np.maximum.reduce([t_fill, s_fill, h_fill, k_fill]), 0.0, 1.0)
        self.armor_rgb = np.clip(armor_rgb, 0.0, 1.0)

        n_pet = max(75, cols // 3)
        self.px = rs.uniform(0, cols, n_pet).astype(np.float32)
        self.py = rs.uniform(0, rows, n_pet).astype(np.float32)
        self.pvy = rs.uniform(4.0, 9.5, n_pet).astype(np.float32)
        self.pph = rs.uniform(0, 6.28, n_pet).astype(np.float32)
        self.pcol = np.array([[1.0, 0.15, 0.48], [1.0, 0.55, 0.78], [1.0, 0.88, 0.94]], np.float32)[rs.randint(0, 3, n_pet)]

    def render(self, t, dt):
        step = max(0.001, min(dt, 0.1))
        if self.mode == 0:
            frame = self.bg_base.copy()

            # Bold crisp snowy-white multi-lobe sakura flower clusters cutting dramatically across red sun & dark limbs!
            m_b = self.blossom_mask > 0.25
            frame = np.where(m_b[..., None], np.array([1.00, 0.96, 0.98], np.float32), frame)

            # Vivid crimson obi waist ribbons fluttering left from cinched waist
            in_sash = (self.sx >= -0.54) & (self.sx <= -0.22)
            db = np.maximum(0.0, -0.22 - self.sx)
            r1 = in_sash & (np.abs(self.ny - (0.38 + 0.20 * db + 0.025 * np.sin(db * 15.0 - t * 5.0))) < 0.016)
            r2 = in_sash & (np.abs(self.ny - (0.43 + 0.26 * db + 0.025 * np.sin(db * 13.0 - t * 4.5 + 1.0))) < 0.014)
            frame = np.where((r1 | r2)[..., None], np.array([1.00, 0.16, 0.24], np.float32), frame)

            # Composite A-line checkered Samurai silhouette + crimson/blush rim highlights
            frame = frame * (1.0 - self.samurai_fill)[..., None] + self.samurai_col
            self.px = (self.px + (self.pvx + 2.5 * np.sin(t * 1.8 + self.pph)) * step) % self.cols
            self.py = (self.py + self.pvy * step) % (self.rows * 0.72)

            ix = np.clip(self.px.astype(np.int32), 0, self.cols - 1)
            iy = np.clip(self.py.astype(np.int32), 0, self.rows - 1)
            air = ~self.hill_mask[iy, ix]
            if air.any():
                frame[iy[air], ix[air]] = np.maximum(frame[iy[air], ix[air]], self.pcol[air])
            return np.clip(frame, 0.0, 1.0)
        else:
            pulse = 0.90 + 0.10 * np.sin(t * 2.5)
            frame = self.bg_base * pulse
            frame = frame * (1.0 - self.armor_fill)[..., None] + self.armor_rgb
            self.px = (self.px + 3.0 * np.sin(t * 1.5 + self.pph) * step) % self.cols
            self.py = (self.py + self.pvy * step) % self.rows

            ix = np.clip(self.px.astype(np.int32), 0, self.cols - 1)
            iy = np.clip(self.py.astype(np.int32), 0, self.rows - 1)
            frame[iy, ix] = np.maximum(frame[iy, ix], self.pcol)
            return np.clip(frame, 0.0, 1.0)


BUILTIN_SCENES = {
    "sakura": SakuraScene,
    "aurora": AuroraScene,
    "saturn": SaturnScene,
    "wolf": WolfScene,
    "samurai": SamuraiScene,
    "koi": KoiScene,
    "jellyfish": JellyfishScene,
    "fractal": FractalScene,
    "blackhole": BlackHoleScene,
    "synthwave": SynthwaveScene,
    "galaxy": GalaxyScene,
    "ocean": OceanScene,
    "lightning": LightningScene,
    "attractor": AttractorScene,
    "life": LifeScene,
    "dna": DNAScene,
    "tunnel": TunnelScene,
    "city": CityScene,
    "matrix": MatrixScene,
    "plasma": PlasmaScene,
    "fire": FireScene,
    "rain": RainScene,
    "starfield": StarfieldScene,
}


class _CustomWrapper:
    def __init__(self, mod, cols, rows, seed=None):
        self.cols, self.rows = cols, rows
        self.seed = seed
        if hasattr(mod, "Scene"):
            try:
                self.obj = mod.Scene(cols, rows, seed=seed)
            except TypeError:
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


def create_scene(spec, cols, rows, seed=None):
    """Create a built-in scene by name, 'random', or load a custom `.py` scene file."""
    key = spec.strip().lower()
    if key == "random":
        rs, _ = _make_rng(seed)
        names = list(BUILTIN_SCENES.keys())
        picked = names[int(rs.randint(0, len(names)))]
        sc = BUILTIN_SCENES[picked](cols, rows, seed=seed)
        sc.picked_name = picked
        return sc
    if key in BUILTIN_SCENES:
        return BUILTIN_SCENES[key](cols, rows, seed=seed)
    if os.path.exists(spec):
        sp = importlib.util.spec_from_file_location("user_ascii_scene", spec)
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
        return _CustomWrapper(mod, cols, rows, seed=seed)
    raise SystemExit(
        f"Bilinmeyen sahne '{spec}'. Hazir sahneler: {', '.join(BUILTIN_SCENES.keys())}, random "
        "veya gecerli bir .py sahne dosyasi verin."
    )
