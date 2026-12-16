#!/usr/bin/env python3
"""ascii_wallpaper.py v2.0 - Live ASCII mosaic wallpaper & scene studio for Windows.

Supports:
  - Video files (drag & drop with --pick or path argument)
  - Built-in procedural ASCII scenes (--scene matrix|city|plasma|fire|rain|starfield)
  - Custom user Python scenes (--scene my_scene.py)
  - Color themes (--theme) & charsets (--charset)
  - Windows 11 24H2/25H2+ (Progman WS_EX_LAYERED + UpdateLayeredWindow) & Windows 10
  - Built-in Studio GUI (--gui or run without arguments)
  - Export to .mp4 / .gif (--export out.mp4)

Requires: pywin32, numpy, pillow, ffmpeg & ffprobe (in PATH); optional: opencv-python.
"""

import argparse
import ctypes
import os
import subprocess
import sys
import tempfile
import shutil
import time
from ctypes import wintypes

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import win32api
import win32con
import win32gui

try:
    import cv2
except ImportError:
    cv2 = None

from scenes import BUILTIN_SCENES, create_scene

VERSION = "2.0"

# ---------------------------------------------------------------- Win32 / GDI
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
shcore = getattr(ctypes.windll, "shcore", None)

user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
user32.SetParent.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [
    wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR
]
user32.FindWindowExW.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(wintypes.DWORD),
]
user32.SendMessageTimeoutW.restype = wintypes.LPARAM
user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND, wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p,
    wintypes.HDC, ctypes.c_void_p, wintypes.COLORREF, ctypes.c_void_p, wintypes.DWORD,
]
user32.UpdateLayeredWindow.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.BitBlt.argtypes = [
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
]
gdi32.BitBlt.restype = wintypes.BOOL
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP

DIB_RGB_COLORS = 0
BI_RGB = 0
SRCCOPY = 0x00CC0020
SMTO_NORMAL = 0x0000
WS_EX_NOACTIVATE = 0x08000000
ULW_ALPHA = 0x00000002
GW_HWNDNEXT = 2


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_byte),
        ("BlendFlags", ctypes.c_byte),
        ("SourceConstantAlpha", ctypes.c_byte),
        ("AlphaFormat", ctypes.c_byte),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


def enable_dpi_awareness():
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        if shcore is not None:
            shcore.SetProcessDpiAwareness(2)
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def find_wallpaper_host():
    """Locate desktop wallpaper host for Windows 11 24H2+ (Progman) & Windows 10 (WorkerW).

    Returns (parent_hwnd, insert_after_hwnd, mode_label) or (None, None, None).
    """
    progman = user32.FindWindowW("Progman", None)
    if not progman:
        return None, None, None

    res = wintypes.DWORD()
    user32.SendMessageTimeoutW(progman, 0x052C, 0x0D, 0x01, SMTO_NORMAL, 1000, ctypes.byref(res))

    # Windows 11 24H2/25H2+ Raised Desktop:
    # Progman has WS_EX_NOREDIRECTIONBITMAP, SHELLDLL_DefView (WS_EX_LAYERED), and child WorkerW.
    # Our layered window must sit directly inside Progman right below SHELLDLL_DefView.
    sdv = user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
    if sdv:
        return progman, sdv, "win11-progman-layered"

    # Windows 10 / pre-24H2: top-level WorkerW sibling behind the WorkerW holding SHELLDLL_DefView
    user32.SendMessageTimeoutW(progman, 0x052C, 0, 0, SMTO_NORMAL, 1000, ctypes.byref(res))
    top_windows = []
    win32gui.EnumWindows(lambda h, _: top_windows.append(h) or True, None)

    for idx, h in enumerate(top_windows):
        try:
            if win32gui.GetClassName(h) != "WorkerW":
                continue
        except win32gui.error:
            continue
        if user32.FindWindowExW(h, None, "SHELLDLL_DefView", None):
            for nxt in top_windows[idx + 1:]:
                try:
                    if win32gui.GetClassName(nxt) == "WorkerW" and win32gui.IsWindowVisible(nxt):
                        l, t, r, b = win32gui.GetWindowRect(nxt)
                        if (r - l) > 200 and (b - t) > 200:
                            return nxt, None, "win10-workerw-layered"
                except win32gui.error:
                    continue

    return progman, None, "progman-fallback"


# ---------------------------------------------------------------- Themes & Glyphs
THEMES = ("original", "matrix", "cyberpunk", "amber", "ice", "fire", "mono")
CHARSETS = {
    "full": [chr(c) for c in range(32, 127)],
    "matrix": list(" 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ.:;*+-=<>/\\|[]()"),
    "blocks": list(" .:-=+*#%@"),
    "minimal": list(" .':;!|/\\+*"),
}


def apply_color_pipeline(arr, lum, theme="original"):
    """Enhance saturation and lift shadows without washing pure hues into white."""
    if theme == "original":
        col = arr.copy()
        gray = col.mean(axis=-1, keepdims=True)
        col = np.clip(gray + (col - gray) * 1.30, 0.0, 1.0)
        # Hue-preserving luminance lift (avoids turning vivid red/green into white)
        safe_lum = np.maximum(lum, 1e-4)
        lift = (np.clip(lum, 0.0, 1.0) ** 0.72) / safe_lum
        col = np.clip(col * lift[..., None] * 1.06, 0.0, 1.0)
        return (col[..., ::-1] * 255.0).astype(np.uint8)

    v = np.clip(lum ** 0.72, 0.0, 1.0)[..., None]
    if theme == "matrix":
        rgb = v * np.array([0.12, 1.00, 0.32], np.float32)
        hi = np.clip((v - 0.75) * 3.0, 0.0, 1.0)
        rgb = np.clip(rgb + hi * 0.7, 0.0, 1.0)
    elif theme == "cyberpunk":
        c0 = np.array([0.95, 0.12, 0.78], np.float32)
        c1 = np.array([0.08, 0.95, 1.00], np.float32)
        rgb = v * (c0 * (1.0 - v) + c1 * v) * 1.25
    elif theme == "amber":
        rgb = v * np.array([1.00, 0.68, 0.12], np.float32)
    elif theme == "ice":
        rgb = v * np.array([0.35, 0.80, 1.00], np.float32)
    elif theme == "fire":
        c0 = np.array([0.95, 0.15, 0.04], np.float32)
        c1 = np.array([1.00, 0.88, 0.28], np.float32)
        rgb = v * (c0 * (1.0 - v) + c1 * v) * 1.3
    else:  # mono
        rgb = v * np.array([0.95, 0.96, 1.00], np.float32)

    rgb = np.clip(rgb, 0.0, 1.0)
    return (rgb[..., ::-1] * 255.0).astype(np.uint8)


def load_font(size, bold=True):
    candidates = [
        "C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/lucon.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "DejaVuSansMono-Bold.ttf",
    ]
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    raise SystemExit("Uygun monospace font bulunamadi.")


class Glyphs:
    """Render ASCII glyphs once and match cells by ink density + edges."""

    def __init__(self, cw=4, ch=8, font_size=7, charset="full"):
        self.cw, self.ch = cw, ch
        font = load_font(font_size, bold=True)
        self.chars = CHARSETS.get(charset, CHARSETS["full"])
        atl = np.zeros((len(self.chars), ch, cw), np.float32)
        for k, c in enumerate(self.chars):
            im = Image.new("L", (cw, ch), 0)
            ImageDraw.Draw(im).text((0, -1), c, font=font, fill=255)
            atl[k] = np.asarray(im) / 255.0
        self.atl = atl
        self.mean = atl.reshape(len(self.chars), -1).mean(1)
        order = sorted(range(len(self.chars)), key=lambda i: self.mean[i])

        ramp, last = [], -1.0
        for i in order:
            c = self.chars[i]
            # Exclude horizontal bar glyphs from flat area ramp (prevents Venetian-blind stripes; kept in edge)
            if c in "-=_~" and ramp:
                continue
            if self.mean[i] - last > 0.02 or not ramp:
                ramp.append(i)
                last = self.mean[i]
        self.ramp = np.array(ramp)
        self.ramp_ink = self.mean[ramp]

        edge_chars = "|/\\_-'.,:;\"()[]<>!ilfjr"
        self.edge = np.array([self.chars.index(c) for c in edge_chars if c in self.chars])
        self.star_glyphs = np.array([self.chars.index(c) for c in "*+.'" if c in self.chars])
        self.space_idx = self.chars.index(" ") if " " in self.chars else 0

        ink_u8 = np.round(np.clip(atl + 0.07, 0, 1) * 255.0).astype(np.uint8)
        # Keep space glyph strictly zero-ink so dark negative space is pure clean black
        ink_u8[self.space_idx] = 0
        self.ink4 = np.empty((len(self.chars), ch, cw, 4), np.uint8)
        self.ink4[..., :3] = ink_u8[..., None]
        self.ink4[..., 3] = 255

        cut = max(1, int(len(self.ramp) * 0.90))
        self.ramp_k = self.ramp[:cut]
        self.ink_k = self.ramp_ink[:cut]
        self.mids = (self.ink_k[:-1] + self.ink_k[1:]) * 0.5

    def pick(self, cell_lum):
        v = np.clip((cell_lum - 0.038) * 2.1, 0, 1)
        idx = np.searchsorted(self.mids, v * self.ink_k[-1], side="left")
        g = self.ramp_k[idx]

        # Force true dark negative-space cells to clean blank space (preserve subtle ~0.07..0.14 silhouettes)
        dark = cell_lum < 0.038
        if dark.any():
            g = g.copy()
            g[dark] = self.space_idx

        # Detect isolated 1-cell stars/sparks (bright cell surrounded by dark neighbors) -> '*' / '+' / '.'
        nb_max = np.maximum.reduce([
            np.roll(cell_lum, 1, 0), np.roll(cell_lum, -1, 0),
            np.roll(cell_lum, 1, 1), np.roll(cell_lum, -1, 1),
        ])
        stars = (cell_lum > 0.25) & (nb_max < 0.14)
        if stars.any() and len(self.star_glyphs):
            if dark.sum() == 0:
                g = g.copy()
            sy, sx = np.nonzero(stars)
            g[sy, sx] = self.star_glyphs[(sy * 7 + sx * 13) % len(self.star_glyphs)]

        gy = np.abs(np.diff(cell_lum, axis=0, prepend=cell_lum[:1]))
        gx = np.abs(np.diff(cell_lum, axis=1, prepend=cell_lum[:, :1]))
        ed = ((gx + gy) > 0.09) & (~dark) & (~stars)
        if ed.any() and len(self.edge):
            e = self.edge[(gx[ed] >= gy[ed]).astype(int) % len(self.edge)]
            if (not dark.any()) and (not stars.any()):
                g = g.copy()
            g[ed] = e
        return g


def compose_into_bgra(glyphs, g, col_bgr, dst_bgra, y_off=0, x_off=0):
    """Vectorized ASCII mosaic render directly into a (H, W, 4) premultiplied BGRA buffer."""
    rows, cols = g.shape
    h_out, w_out = rows * glyphs.ch, cols * glyphs.cw
    target = dst_bgra[y_off:y_off + h_out, x_off:x_off + w_out]

    if cv2 is not None:
        col_bgra = cv2.cvtColor(col_bgr, cv2.COLOR_BGR2BGRA)
        col_full = cv2.resize(col_bgra, (w_out, h_out), interpolation=cv2.INTER_NEAREST)
        ink_full = glyphs.ink4[g].transpose(0, 2, 1, 3, 4).reshape(h_out, w_out, 4)
        cv2.multiply(col_full, ink_full, dst=target, scale=1.0 / 255.0)
        target[:, :, 3] = 255
        return

    ink = glyphs.atl[g]
    c = (col_bgr.astype(np.float32) / 255.0)[:, :, None, None, :]
    blocks = c * np.clip(ink[..., None] + 0.07, 0, 1)
    out = blocks.transpose(0, 2, 1, 3, 4).reshape(h_out, w_out, 3)
    target[:, :, :3] = (np.clip(out, 0, 1) * 255.0).astype(np.uint8)
    target[:, :, 3] = 255


# ---------------------------------------------------------------- Video Stream
class VideoStream:
    """Continuous looping raw RGB frame decoder via ffmpeg."""

    def __init__(self, path, dw, dh, fit="cover", loop=True):
        self.path = path
        self.dw = dw
        self.dh = dh
        self.fit = fit
        self.loop = loop
        self.fsz = dw * dh * 3
        self.proc = None
        self._open()

    def _vf_filter(self):
        if self.fit == "contain":
            return (
                f"scale={self.dw}:{self.dh}:force_original_aspect_ratio=decrease,"
                f"pad={self.dw}:{self.dh}:(ow-iw)/2:(oh-ih)/2:black,setsar=1"
            )
        if self.fit == "stretch":
            return f"scale={self.dw}:{self.dh},setsar=1"
        return (
            f"scale={self.dw}:{self.dh}:force_original_aspect_ratio=increase,"
            f"crop={self.dw}:{self.dh},setsar=1"
        )

    def _open(self):
        cmd = ["ffmpeg", "-v", "error"]
        if self.loop:
            cmd += ["-stream_loop", "-1"]
        cmd += [
            "-i", self.path,
            "-vf", self._vf_filter(),
            "-f", "image2pipe",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-",
        ]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

    def read(self):
        buf = self.proc.stdout.read(self.fsz)
        if not buf or len(buf) < self.fsz:
            if not self.loop:
                return None
            self.close()
            self._open()
            buf = self.proc.stdout.read(self.fsz)
            if not buf or len(buf) < self.fsz:
                return None
        return Image.frombytes("RGB", (self.dw, self.dh), buf)

    def close(self):
        if self.proc:
            try:
                self.proc.kill()
                self.proc.wait(timeout=1)
            except Exception:
                pass
            self.proc = None


def probe_video(path):
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,duration",
            "-of", "csv=p=0", path,
        ],
        capture_output=True,
        text=True,
    )
    parts = [p.strip() for p in probe.stdout.strip().split(",") if p.strip()]
    if len(parts) < 2:
        raise SystemExit("Video bilgileri okunamadi (ffprobe basarisiz).")
    vw, vh = int(parts[0]), int(parts[1])
    fps = 24.0
    if len(parts) >= 3 and parts[2]:
        num, den = parts[2].split("/") if "/" in parts[2] else (parts[2], "1")
        fps = max(1.0, min(60.0, int(num) / max(int(den), 1)))
    duration = None
    if len(parts) >= 4 and parts[3]:
        try:
            duration = float(parts[3])
        except ValueError:
            pass
    return vw, vh, fps, duration


# ---------------------------------------------------------------- GDI Surface
class DIBSurface:
    """32-bpp top-down GDI DIBSection with a numpy BGRA view."""

    def __init__(self, width, height):
        self.width = width
        self.height = height
        screen_dc = user32.GetDC(0)
        self.mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        user32.ReleaseDC(0, screen_dc)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB

        bits = ctypes.c_void_p()
        self.hbmp = gdi32.CreateDIBSection(
            self.mem_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0
        )
        if not self.hbmp or not bits.value:
            raise RuntimeError("CreateDIBSection basarisiz")

        self.old_bmp = gdi32.SelectObject(self.mem_dc, self.hbmp)
        buf_ptr = ctypes.cast(bits.value, ctypes.POINTER(ctypes.c_uint8))
        self.bgra = np.ctypeslib.as_array(buf_ptr, shape=(height, width, 4))
        self.bgra[:] = 0
        self.bgra[:, :, 3] = 255

        self._pt_dst = POINT(0, 0)
        self._pt_src = POINT(0, 0)
        self._sz = SIZE(width, height)
        self._blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, alpha=255, AC_SRC_ALPHA

    def blit_to(self, hdc):
        gdi32.BitBlt(hdc, 0, 0, self.width, self.height, self.mem_dc, 0, 0, SRCCOPY)

    def update_layered(self, hwnd):
        screen_dc = user32.GetDC(0)
        try:
            return bool(
                user32.UpdateLayeredWindow(
                    hwnd,
                    screen_dc,
                    ctypes.byref(self._pt_dst),
                    ctypes.byref(self._sz),
                    self.mem_dc,
                    ctypes.byref(self._pt_src),
                    0,
                    ctypes.byref(self._blend),
                    ULW_ALPHA,
                )
            )
        finally:
            user32.ReleaseDC(0, screen_dc)

    def close(self):
        if getattr(self, "mem_dc", None):
            if getattr(self, "old_bmp", None):
                gdi32.SelectObject(self.mem_dc, self.old_bmp)
                self.old_bmp = None
            if getattr(self, "hbmp", None):
                gdi32.DeleteObject(self.hbmp)
                self.hbmp = None
            gdi32.DeleteDC(self.mem_dc)
            self.mem_dc = None


# ---------------------------------------------------------------- Export
def run_export(args):
    cw = max(3, round(4 * args.scale))
    ch = max(6, round(8 * args.scale))
    glyphs = Glyphs(cw=cw, ch=ch, font_size=max(5, ch - 1), charset=args.charset)

    if args.scene:
        fps = args.fps or 24.0
        w, h = 1280, 720
        cols, rows = w // cw, h // ch
        canvas_w, canvas_h = cols * cw, rows * ch
        scene = create_scene(args.scene, cols, rows, seed=args.seed)
        max_frames = max(1, int((args.seconds or 8.0) * fps))
        reader = None
    else:
        vw, vh, src_fps, _ = probe_video(args.input)
        fps = args.fps or src_fps
        cols = max(40, int(1280 // cw))
        rows = max(20, int(cols * (vh / vw) * (cw / ch)))
        canvas_w, canvas_h = cols * cw, rows * ch
        dw, dh = cols * 2, max(rows, round(cols * 2 * canvas_h / max(1, canvas_w)))
        reader = VideoStream(args.input, dw, dh, fit=args.fit, loop=False)
        scene = None
        max_frames = int(args.seconds * fps) if args.seconds else None

    surface = DIBSurface(canvas_w, canvas_h)
    tmp = tempfile.mkdtemp(prefix="nw_exp_")
    n = 0
    dt = 1.0 / fps
    print(f"  Disa aktariliyor: {canvas_w}x{canvas_h} @ {fps:.1f} fps -> {args.export}")

    try:
        while max_frames is None or n < max_frames:
            if scene is not None:
                arr = scene.render(n * dt, dt)
            else:
                frame = reader.read()
                if frame is None:
                    break
                small = frame.resize((cols, rows), Image.BOX)
                arr = np.asarray(small, dtype=np.float32) / 255.0

            lum = (
                0.28 * arr.max(axis=-1)
                + 0.72 * (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2])
            )
            g = glyphs.pick(lum)
            col_bgr = apply_color_pipeline(arr, lum, theme=args.theme)
            compose_into_bgra(glyphs, g, col_bgr, surface.bgra)
            rgb = surface.bgra[:, :, 2::-1]
            Image.fromarray(rgb).save(os.path.join(tmp, f"f_{n:05d}.png"))
            n += 1
            if n % 40 == 0:
                print(f"  {n} kare islendi...", flush=True)
    finally:
        if reader:
            reader.close()
        surface.close()

    if n == 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SystemExit("Hic kare uretilemedi.")

    out_path = args.export
    if out_path.lower().endswith(".gif"):
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-framerate", str(fps),
            "-i", os.path.join(tmp, "f_%05d.png"),
            "-vf", "split[s0][s1];[s0]palettegen=max_colors=64:stats_mode=diff[p];[s1][p]paletteuse=dither=none",
            out_path,
        ], check=True)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-framerate", str(fps),
            "-i", os.path.join(tmp, "f_%05d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", out_path,
        ], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"  Tamamlandi ({n} kare): {out_path}")


# ---------------------------------------------------------------- Live Runner
def run_live(args):
    enable_dpi_awareness()
    sw = user32.GetSystemMetrics(0)
    sh = user32.GetSystemMetrics(1)

    cw = max(3, round(4 * args.scale))
    ch = max(6, round(8 * args.scale))
    glyphs = Glyphs(cw=cw, ch=ch, font_size=max(5, ch - 1), charset=args.charset)

    win_w, win_h = (int(sw * 0.8), int(sh * 0.8)) if args.window else (sw, sh)
    cols = max(20, win_w // cw)
    rows = max(10, win_h // ch)
    canvas_w, canvas_h = cols * cw, rows * ch
    x_off = (win_w - canvas_w) // 2
    y_off = (win_h - canvas_h) // 2

    scene = None
    reader = None
    tour_names = None
    tour_idx = 0
    per_scene_sec = float(args.seconds) if args.seconds else 15.0
    if args.scene:
        fps = args.fps or 24.0
        if args.scene.strip().lower() == "all":
            tour_names = list(BUILTIN_SCENES.keys())
            first_name = tour_names[0]
            scene = create_scene(first_name, cols, rows, seed=args.seed)
            seed_info = f", seed={scene.seed}" if getattr(scene, "seed", None) is not None else ""
            title_src = f"[1/{len(tour_names)}] {first_name}{seed_info}"
        else:
            scene = create_scene(args.scene, cols, rows, seed=args.seed)
            real_name = getattr(scene, "picked_name", args.scene)
            seed_info = f", seed={scene.seed}" if getattr(scene, "seed", None) is not None else ""
            title_src = f"{real_name}{seed_info}"
    else:
        _, _, src_fps, _ = probe_video(args.input)
        fps = args.fps or src_fps
        dw = max(cols, cols * 2)
        dh = max(rows, round(dw * canvas_h / max(1, canvas_w)))
        reader = VideoStream(args.input, dw, dh, fit=args.fit, loop=True)
        title_src = os.path.basename(args.input)

    surface = DIBSurface(win_w, win_h)
    running = True

    def wnd_proc(hwnd, msg, wparam, lparam):
        nonlocal running
        if msg == win32con.WM_ERASEBKGND:
            return 1
        if msg == win32con.WM_PAINT:
            ps = win32gui.BeginPaint(hwnd)
            try:
                if args.window:
                    surface.blit_to(ps[0])
            finally:
                win32gui.EndPaint(hwnd, ps[1])
            return 0
        if msg in (win32con.WM_CLOSE, win32con.WM_DESTROY):
            running = False
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    hinst = win32api.GetModuleHandle(None)
    cls_name = f"NoktasalWallpaper_{os.getpid()}"
    wc = win32gui.WNDCLASS()
    wc.hInstance = hinst
    wc.lpszClassName = cls_name
    wc.lpfnWndProc = wnd_proc
    wc.style = win32con.CS_VREDRAW | win32con.CS_HREDRAW
    wc.hbrBackground = win32gui.GetStockObject(win32con.BLACK_BRUSH)
    win32gui.RegisterClass(wc)

    host_hwnd = None
    sdv_hwnd = None
    mode = "window"
    if not args.window:
        host_hwnd, sdv_hwnd, host_mode = find_wallpaper_host()
        if host_hwnd:
            mode = host_mode

    if host_hwnd:
        hwnd = win32gui.CreateWindowEx(
            win32con.WS_EX_LAYERED | win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_TRANSPARENT | WS_EX_NOACTIVATE,
            cls_name,
            "NoktasalWallpaper",
            win32con.WS_POPUP,
            0, 0, win_w, win_h,
            None, None, hinst, None,
        )
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
        win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, (style & ~win32con.WS_POPUP) | win32con.WS_CHILD)
        user32.SetParent(hwnd, host_hwnd)
        z_after = sdv_hwnd if sdv_hwnd else win32con.HWND_TOP
        win32gui.SetWindowPos(
            hwnd, z_after, 0, 0, win_w, win_h,
            win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
        )
        print(f"  Duvar kagidi aktif ({mode}, {cols}x{rows} hucre @ {fps:.1f} fps, tema={args.theme}, kaynak={title_src})")
        print("  Durdurmak icin terminalde Ctrl+C veya Ctrl+Shift+Q basin.")
    else:
        hwnd = win32gui.CreateWindowEx(
            0, cls_name, f"Noktasal Wallpaper - {title_src}",
            win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
            max(0, (sw - win_w) // 2), max(0, (sh - win_h) // 2), win_w, win_h,
            None, None, hinst, None,
        )
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        print(f"  Pencere modu ({cols}x{rows} hucre @ {fps:.1f} fps) — cikmak icin ESC")

    win32gui.UpdateWindow(hwnd)

    t0 = time.perf_counter()
    scene_t0 = t0
    prev_t = t0
    n = 0
    frame_interval = 1.0 / fps
    next_t = t0
    if tour_names:
        print(f"  [1/{len(tour_names)}] {tour_names[0]} ({per_scene_sec:.1f} sn, tema={args.theme}, scale={args.scale})")

    try:
        while running:
            if win32gui.PumpWaitingMessages() != 0:
                running = False
                break

            now = time.perf_counter()
            dt = now - prev_t
            prev_t = now

            if tour_names and (now - scene_t0) >= per_scene_sec:
                tour_idx += 1
                if tour_idx >= len(tour_names):
                    running = False
                    break
                cur_name = tour_names[tour_idx]
                scene = create_scene(cur_name, cols, rows, seed=args.seed)
                scene_t0 = now
                print(f"  [{tour_idx + 1}/{len(tour_names)}] {cur_name} ({per_scene_sec:.1f} sn, tema={args.theme}, scale={args.scale})")
                if not host_hwnd:
                    try:
                        win32gui.SetWindowText(hwnd, f"Noktasal Wallpaper - [{tour_idx + 1}/{len(tour_names)}] {cur_name}")
                    except Exception:
                        pass

            if scene is not None:
                arr = scene.render(now - scene_t0, dt)
            else:
                frame = reader.read()
                if frame is None:
                    break
                small = frame.resize((cols, rows), Image.BOX)
                arr = np.asarray(small, dtype=np.float32) / 255.0

            lum = (
                0.28 * arr.max(axis=-1)
                + 0.72 * (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2])
            )
            g = glyphs.pick(lum)
            col_bgr = apply_color_pipeline(arr, lum, theme=args.theme)
            compose_into_bgra(glyphs, g, col_bgr, surface.bgra, y_off=y_off, x_off=x_off)

            if host_hwnd:
                # Periodically ensure window remains slotted directly below SHELLDLL_DefView
                if sdv_hwnd and (n % 30 == 0):
                    if user32.GetWindow(sdv_hwnd, GW_HWNDNEXT) != hwnd:
                        win32gui.SetWindowPos(
                            hwnd, sdv_hwnd, 0, 0, win_w, win_h,
                            win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
                        )
                surface.update_layered(hwnd)
            else:
                hdc = user32.GetDC(hwnd)
                if hdc:
                    try:
                        surface.blit_to(hdc)
                    finally:
                        user32.ReleaseDC(hwnd, hdc)

            if host_hwnd:
                ctrl = win32api.GetAsyncKeyState(win32con.VK_CONTROL) & 0x8000
                shift = win32api.GetAsyncKeyState(win32con.VK_SHIFT) & 0x8000
                q_key = win32api.GetAsyncKeyState(ord("Q")) & 0x8000
                if ctrl and shift and q_key:
                    running = False
            else:
                if win32api.GetAsyncKeyState(win32con.VK_ESCAPE) & 0x8000:
                    running = False

            n += 1
            next_t += frame_interval
            slack = next_t - time.perf_counter()
            if slack > 0:
                time.sleep(slack)
            else:
                next_t = time.perf_counter()

            if (not tour_names) and args.seconds and (time.perf_counter() - t0) >= args.seconds:
                running = False
    except KeyboardInterrupt:
        pass
    finally:
        elapsed = time.perf_counter() - t0
        print(f"  {n} kare islendi, {elapsed:.1f} sn")
        if reader:
            reader.close()
        try:
            win32gui.DestroyWindow(hwnd)
        except Exception:
            pass
        if host_hwnd:
            try:
                win32gui.RedrawWindow(
                    host_hwnd, None, None,
                    win32con.RDW_INVALIDATE | win32con.RDW_ERASE | win32con.RDW_ALLCHILDREN,
                )
            except Exception:
                pass
        surface.close()


# ---------------------------------------------------------------- Studio GUI
def run_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(f"Noktasal Wallpaper Studio v{VERSION}")
    root.geometry("540x520")
    root.configure(bg="#11151c")
    root.resizable(False, False)

    style = ttk.Style()
    style.theme_use("clam")
    style.configure("TFrame", background="#11151c")
    style.configure("TLabel", background="#11151c", foreground="#e6edf3", font=("Segoe UI", 10))
    style.configure("Header.TLabel", background="#11151c", foreground="#58a6ff", font=("Segoe UI", 14, "bold"))
    style.configure("TRadiobutton", background="#11151c", foreground="#e6edf3", font=("Segoe UI", 10))

    proc_ref = {"proc": None}

    def stop_proc():
        p = proc_ref["proc"]
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=2)
            except Exception:
                p.kill()
        proc_ref["proc"] = None
        status_var.set("Durum: Hazir")

    def build_cmd(preview=False, export_path=None):
        cmd = [sys.executable, os.path.abspath(__file__)]
        if mode_var.get() == "video":
            vp = video_var.get().strip().strip('"')
            if not vp or not os.path.exists(vp):
                messagebox.showerror("Hata", "Gecerli bir video dosyasi secin.")
                return None
            cmd.append(vp)
            cmd += ["--fit", fit_var.get()]
        elif mode_var.get() == "scene":
            cmd += ["--scene", scene_var.get()]
        else:
            cp = custom_var.get().strip().strip('"')
            if not cp or not os.path.exists(cp):
                messagebox.showerror("Hata", "Gecerli bir Python (.py) sahne dosyasi secin.")
                return None
            cmd += ["--scene", cp]

        cmd += [
            "--theme", theme_var.get(),
            "--charset", charset_var.get(),
            "--scale", scale_var.get(),
            "--fps", fps_var.get(),
        ]
        if export_path:
            cmd += ["--export", export_path]
        elif preview:
            cmd.append("--window")
        return cmd

    def launch(preview=False):
        stop_proc()
        cmd = build_cmd(preview=preview)
        if not cmd:
            return
        proc_ref["proc"] = subprocess.Popen(cmd)
        status_var.set("Durum: " + ("Pencere onizlemesi calisiyor" if preview else "Canli duvar kagidi aktif!"))

    def do_export():
        out = filedialog.asksaveasfilename(
            defaultextension=".mp4",
            filetypes=[("MP4 Video", "*.mp4"), ("Animated GIF", "*.gif")],
            title="Cikti Dosyasini Kaydet",
        )
        if not out:
            return
        cmd = build_cmd(export_path=out)
        if not cmd:
            return
        status_var.set("Durum: Disa aktariliyor (bekleyin)...")
        root.update()
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            status_var.set("Durum: Disa aktarildi!")
            messagebox.showinfo("Tamamlandi", f"Kaydedildi:\n{out}")
        else:
            status_var.set("Durum: Hata")
            messagebox.showerror("Hata", res.stderr or res.stdout)

    frm = ttk.Frame(root, padding=18)
    frm.pack(fill="both", expand=True)

    ttk.Label(frm, text="Noktasal Wallpaper Studio", style="Header.TLabel").pack(anchor="w", pady=(0, 12))

    mode_var = tk.StringVar(value="video" if os.path.exists("deneme.mp4") else "scene")
    default_vid = os.path.abspath("deneme.mp4") if os.path.exists("deneme.mp4") else ""
    default_custom = os.path.abspath("custom_scene_ornek.py") if os.path.exists("custom_scene_ornek.py") else ""

    video_var = tk.StringVar(value=default_vid)
    scene_var = tk.StringVar(value="sakura")
    custom_var = tk.StringVar(value=default_custom)
    theme_var = tk.StringVar(value="original")
    charset_var = tk.StringVar(value="full")
    scale_var = tk.StringVar(value="1.0")
    fps_var = tk.StringVar(value="24")
    fit_var = tk.StringVar(value="cover")
    status_var = tk.StringVar(value="Durum: Hazir")

    # Source selection
    ttk.Radiobutton(frm, text="Video Dosyasi", variable=mode_var, value="video").pack(anchor="w")
    row_v = ttk.Frame(frm)
    row_v.pack(fill="x", pady=(2, 8))
    tk.Entry(row_v, textvariable=video_var, bg="#1c222d", fg="#e6edf3", insertbackground="#e6edf3", relief="flat").pack(side="left", fill="x", expand=True, ipady=4)
    tk.Button(row_v, text="Sec...", bg="#2d3748", fg="#ffffff", relief="flat", command=lambda: video_var.set(filedialog.askopenfilename(filetypes=[("Video", "*.mp4;*.mkv;*.avi;*.mov;*.webm")]) or video_var.get())).pack(side="left", padx=(6, 0))

    ttk.Radiobutton(frm, text="Hazir Canli Sahne", variable=mode_var, value="scene").pack(anchor="w")
    ttk.Combobox(frm, textvariable=scene_var, values=["all", "random"] + list(BUILTIN_SCENES.keys()), state="readonly").pack(fill="x", pady=(2, 8))

    ttk.Radiobutton(frm, text="Kendi Python Sahnen (.py)", variable=mode_var, value="custom").pack(anchor="w")
    row_c = ttk.Frame(frm)
    row_c.pack(fill="x", pady=(2, 12))
    tk.Entry(row_c, textvariable=custom_var, bg="#1c222d", fg="#e6edf3", insertbackground="#e6edf3", relief="flat").pack(side="left", fill="x", expand=True, ipady=4)
    tk.Button(row_c, text="Sec...", bg="#2d3748", fg="#ffffff", relief="flat", command=lambda: custom_var.set(filedialog.askopenfilename(filetypes=[("Python", "*.py")]) or custom_var.get())).pack(side="left", padx=(6, 0))

    # Options grid
    grid = ttk.Frame(frm)
    grid.pack(fill="x", pady=(0, 14))
    opts = [
        ("Renk Temasi:", theme_var, list(THEMES)),
        ("Karakter Seti:", charset_var, list(CHARSETS.keys())),
        ("Hucre Olcegi:", scale_var, ["0.75", "1.0", "1.25", "1.5", "2.0"]),
        ("Hedef FPS:", fps_var, ["15", "24", "30"]),
        ("Sigdirma:", fit_var, ["cover", "contain", "stretch"]),
    ]
    for i, (lbl, var, vals) in enumerate(opts):
        ttk.Label(grid, text=lbl).grid(row=i, column=0, sticky="w", pady=3)
        ttk.Combobox(grid, textvariable=var, values=vals, state="readonly", width=18).grid(row=i, column=1, sticky="e", pady=3, padx=(12, 0))
    grid.columnconfigure(1, weight=1)

    # Action buttons
    btns = ttk.Frame(frm)
    btns.pack(fill="x", pady=(4, 8))
    tk.Button(btns, text="Duvar Kagidi Yap", bg="#238636", fg="#ffffff", font=("Segoe UI", 10, "bold"), relief="flat", padx=12, pady=7, command=lambda: launch(False)).pack(side="left", expand=True, fill="x", padx=(0, 4))
    tk.Button(btns, text="Pencerede Izle", bg="#1f6feb", fg="#ffffff", font=("Segoe UI", 10, "bold"), relief="flat", padx=12, pady=7, command=lambda: launch(True)).pack(side="left", expand=True, fill="x", padx=4)
    tk.Button(btns, text="Durdur", bg="#da3633", fg="#ffffff", font=("Segoe UI", 10, "bold"), relief="flat", padx=12, pady=7, command=stop_proc).pack(side="left", expand=True, fill="x", padx=(4, 0))

    tk.Button(frm, text="MP4 / GIF Olarak Kaydet", bg="#30363d", fg="#e6edf3", relief="flat", pady=6, command=do_export).pack(fill="x", pady=(2, 10))
    ttk.Label(frm, textvariable=status_var).pack(anchor="w")

    def on_close():
        stop_proc()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


# ---------------------------------------------------------------- CLI Entry
def main():
    ap = argparse.ArgumentParser(
        description="Noktasal Wallpaper v2.0 — Canli ASCII duvar kagidi & sahne studyosu."
    )
    ap.add_argument("input", nargs="?", default=None, help="Video dosyasi yolu")
    ap.add_argument("--pick", action="store_true", help="Surukle-birak ile video sec")
    ap.add_argument("--scene", default=None, help=f"Hazir sahne ({', '.join(BUILTIN_SCENES.keys())}) veya .py dosyasi")
    ap.add_argument("--theme", choices=THEMES, default="original", help="Renk temasi")
    ap.add_argument("--charset", choices=list(CHARSETS.keys()), default="full", help="Karakter seti")
    ap.add_argument("--fps", type=float, default=None, help="Hedef FPS")
    ap.add_argument("--scale", type=float, default=1.0, help="Hucre olcegi (1.0=4x8, 1.5=6x12)")
    ap.add_argument("--fit", choices=["cover", "contain", "stretch"], default="cover", help="Ekrana sigdirma")
    ap.add_argument("--window", "--no-wallpaper", dest="window", action="store_true", help="Normal pencerede goster")
    ap.add_argument("--export", default=None, help="MP4 veya GIF olarak kaydet (orn. cikti.mp4)")
    ap.add_argument("--seed", type=int, default=None, help="Sahne uretim tohumu (bos=her seferinde rastgele)")
    ap.add_argument("--gui", action="store_true", help="Gorsel kontrol panelini ac")
    ap.add_argument("--seconds", type=float, default=None, help="Belirtilen sure sonra cik")
    ap.add_argument("--version", action="version", version=f"noktasal_wallpaper {VERSION}")
    a = ap.parse_args()

    if a.gui or (not a.pick and not a.input and not a.scene):
        run_gui()
        return

    if a.pick and not a.scene:
        print(f"  noktasal_wallpaper v{VERSION}")
        print("  Videoyu bu pencereye SURUKLE, sonra Enter'a bas.\n")
        a.input = input("  > ").strip().strip('"').strip("'")
        if not a.input:
            raise SystemExit("Video yolu verilmedi.")

    if not a.scene:
        if not a.input or not os.path.exists(a.input):
            raise SystemExit("Dosya bulunamadi: " + str(a.input))

    if a.export:
        run_export(a)
    else:
        run_live(a)


if __name__ == "__main__":
    main()
