#!/usr/bin/env python3
"""ascii_wallpaper.py - Video to live colored ASCII mosaic desktop wallpaper.

Features:
  - Drag & drop a video (--pick or run without arguments)
  - True 1:2 monospace glyph proportions & v0.192 colored mosaic style
  - Aspect-ratio-preserving fit modes (cover / contain / stretch)
  - Windows 11 24H2/25H2+ (Raised Desktop Progman->WorkerW) & Windows 10 support
  - Zero-copy 32-bpp DIBSection + BitBlt + WM_PAINT rendering (accurate BGR colors)
  - Seamless looping via ffmpeg -stream_loop -1

Usage:
  python ascii_wallpaper.py --pick
  python ascii_wallpaper.py path/to/video.mp4
  python ascii_wallpaper.py path/to/video.mp4 --window
  python ascii_wallpaper.py path/to/video.mp4 --seconds 5

Requires: pywin32, numpy, pillow, ffmpeg & ffprobe (in PATH).
"""

import argparse
import ctypes
import os
import subprocess
import sys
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

VERSION = "1.0"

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
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(wintypes.DWORD),
]
user32.SendMessageTimeoutW.restype = wintypes.LPARAM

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


def enable_dpi_awareness():
    """Ensure GetSystemMetrics returns true physical pixels on scaled displays."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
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
    """Locate the desktop wallpaper host window for Windows 10 and Windows 11 24H2+.

    Returns (host_hwnd, shelldll_hwnd, mode_label) or (None, None, None).
    """
    progman = user32.FindWindowW("Progman", None)
    if not progman:
        return None, None, None

    res = wintypes.DWORD()
    # 0x052C spawns the wallpaper WorkerW on both Win10 and Win11 24H2+
    user32.SendMessageTimeoutW(progman, 0x052C, 0x0D, 0x01, SMTO_NORMAL, 1000, ctypes.byref(res))

    # 1) Windows 11 24H2/25H2+ ("Raised Desktop"): WorkerW is a visible child of Progman
    sdv = user32.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
    if sdv:
        child = 0
        while True:
            child = user32.FindWindowExW(progman, child, "WorkerW", None)
            if not child:
                break
            if win32gui.IsWindowVisible(child):
                l, t, r, b = win32gui.GetWindowRect(child)
                if (r - l) > 200 and (b - t) > 200:
                    return child, sdv, "win11-child-workerw"
        # Fallback on Win11 if Progman owns SHELLDLL_DefView directly
        return progman, sdv, "win11-progman"

    # 2) Windows 10 / pre-24H2: top-level WorkerW sibling behind the WorkerW holding SHELLDLL_DefView
    user32.SendMessageTimeoutW(progman, 0x052C, 0, 0, SMTO_NORMAL, 1000, ctypes.byref(res))
    top_windows = []
    win32gui.EnumWindows(lambda h, _: top_windows.append(h) or True, None)

    for idx, h in enumerate(top_windows):
        try:
            if win32gui.GetClassName(h) != "WorkerW":
                continue
        except win32gui.error:
            continue
        sub_sdv = user32.FindWindowExW(h, None, "SHELLDLL_DefView", None)
        if sub_sdv:
            # Look for the next WorkerW in z-order (just behind the icon layer)
            for nxt in top_windows[idx + 1:]:
                try:
                    if win32gui.GetClassName(nxt) == "WorkerW" and win32gui.IsWindowVisible(nxt):
                        l, t, r, b = win32gui.GetWindowRect(nxt)
                        if (r - l) > 200 and (b - t) > 200:
                            return nxt, sub_sdv, "win10-workerw"
                except win32gui.error:
                    continue

    # Last-resort scan for any visible full-size WorkerW without SHELLDLL_DefView
    for h in top_windows:
        try:
            if win32gui.GetClassName(h) == "WorkerW" and win32gui.IsWindowVisible(h):
                if not user32.FindWindowExW(h, None, "SHELLDLL_DefView", None):
                    l, t, r, b = win32gui.GetWindowRect(h)
                    if (r - l) > 200 and (b - t) > 200:
                        return h, None, "workerw-fallback"
        except win32gui.error:
            continue

    return progman, None, "progman-fallback"


# ---------------------------------------------------------------- ASCII Glyphs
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
    """Render every printable ASCII glyph once and match cells by ink + edges."""

    def __init__(self, cw=4, ch=8, font_size=7):
        self.cw, self.ch = cw, ch
        font = load_font(font_size, bold=True)
        self.chars = [chr(c) for c in range(32, 127)]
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
            if self.mean[i] - last > 0.02 or not ramp:
                ramp.append(i)
                last = self.mean[i]
        self.ramp = np.array(ramp)
        self.ramp_ink = self.mean[ramp]

        edge_chars = "|/\\_-'.,:;\"()[]<>!ilfjr"
        self.edge = np.array([self.chars.index(c) for c in edge_chars if c in self.chars])

        # Precompute 4-channel uint8 BGRA ink atlas + sorted searchsorted bounds
        ink_u8 = np.round(np.clip(atl + 0.07, 0, 1) * 255.0).astype(np.uint8)
        self.ink4 = np.empty((len(self.chars), ch, cw, 4), np.uint8)
        self.ink4[..., :3] = ink_u8[..., None]
        self.ink4[..., 3] = 255

        cut = max(1, int(len(self.ramp) * 0.90))
        self.ramp_k = self.ramp[:cut]
        self.ink_k = self.ramp_ink[:cut]
        self.mids = (self.ink_k[:-1] + self.ink_k[1:]) * 0.5

    def pick(self, cell_lum):
        v = np.clip((cell_lum - 0.08) * 2.4, 0, 1)
        idx = np.searchsorted(self.mids, v * self.ink_k[-1], side="left")
        g = self.ramp_k[idx]

        gy = np.abs(np.diff(cell_lum, axis=0, prepend=cell_lum[:1]))
        gx = np.abs(np.diff(cell_lum, axis=1, prepend=cell_lum[:, :1]))
        ed = (gx + gy) > 0.09
        if ed.any() and len(self.edge):
            e = self.edge[(gx[ed] >= gy[ed]).astype(int) % len(self.edge)]
            g = g.copy()
            g[ed] = e
        return g


def compose_into_bgra(glyphs, g, col_bgr, dst_bgra, y_off=0, x_off=0):
    """Vectorized ASCII mosaic render directly into a (H, W, 4) BGRA DIB buffer."""
    rows, cols = g.shape
    h_out, w_out = rows * glyphs.ch, cols * glyphs.cw
    target = dst_bgra[y_off:y_off + h_out, x_off:x_off + w_out]

    if cv2 is not None:
        col_bgra = cv2.cvtColor(col_bgr, cv2.COLOR_BGR2BGRA)
        col_full = cv2.resize(col_bgra, (w_out, h_out), interpolation=cv2.INTER_NEAREST)
        ink_full = glyphs.ink4[g].transpose(0, 2, 1, 3, 4).reshape(h_out, w_out, 4)
        cv2.multiply(col_full, ink_full, dst=target, scale=1.0 / 255.0)
        return

    ink = glyphs.atl[g]
    c = (col_bgr.astype(np.float32) / 255.0)[:, :, None, None, :]
    blocks = c * np.clip(ink[..., None] + 0.07, 0, 1)
    out = blocks.transpose(0, 2, 1, 3, 4).reshape(h_out, w_out, 3)
    target[:, :, :3] = (np.clip(out, 0, 1) * 255.0).astype(np.uint8)


# ---------------------------------------------------------------- Video Stream
class VideoStream:
    """Continuous looping raw RGB frame decoder via ffmpeg."""

    def __init__(self, path, dw, dh, fit="cover"):
        self.path = path
        self.dw = dw
        self.dh = dh
        self.fit = fit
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
        self.proc = subprocess.Popen(
            [
                "ffmpeg", "-v", "error",
                "-stream_loop", "-1",
                "-i", self.path,
                "-vf", self._vf_filter(),
                "-f", "image2pipe",
                "-vcodec", "rawvideo",
                "-pix_fmt", "rgb24",
                "-",
            ],
            stdout=subprocess.PIPE,
        )

    def read(self):
        buf = self.proc.stdout.read(self.fsz)
        if not buf or len(buf) < self.fsz:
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
            "-show_entries", "stream=width,height,r_frame_rate",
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
    return vw, vh, fps


# ---------------------------------------------------------------- GDI Canvas
class DIBSurface:
    """32-bpp top-down GDI DIBSection with a numpy BGRA view for flicker-free BitBlt."""

    def __init__(self, width, height):
        self.width = width
        self.height = height
        screen_dc = user32.GetDC(0)
        self.mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        user32.ReleaseDC(0, screen_dc)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down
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

    def blit_to(self, hdc):
        gdi32.BitBlt(hdc, 0, 0, self.width, self.height, self.mem_dc, 0, 0, SRCCOPY)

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


# ---------------------------------------------------------------- Main
def main():
    ap = argparse.ArgumentParser(
        description="Videoyu canli renkli ASCII mozaik masaustu duvar kagidina cevirir."
    )
    ap.add_argument("input", nargs="?", default=None, help="Video dosyasi yolu")
    ap.add_argument("--pick", action="store_true", help="Surukle-birak ile video sec")
    ap.add_argument("--fps", type=float, default=None, help="Hedef FPS (varsayilan: video FPS)")
    ap.add_argument("--scale", type=float, default=1.0, help="Hucre olcegi (1.0=4x8, 1.5=6x12, 2.0=8x16)")
    ap.add_argument(
        "--fit", choices=["cover", "contain", "stretch"], default="cover",
        help="Ekrana sigdirma modu (varsayilan: cover)"
    )
    ap.add_argument("--window", "--no-wallpaper", dest="window", action="store_true",
                    help="Duvar kagidi yerine normal pencerede goster")
    ap.add_argument("--seconds", type=float, default=None, help="Belirtilen sure sonra cik (test icin)")
    ap.add_argument("--version", action="version", version=f"ascii_wallpaper {VERSION}")
    a = ap.parse_args()

    if a.pick or not a.input:
        print(f"  ascii_wallpaper.py v{VERSION}")
        print("  Videoyu bu pencereye SURUKLE, sonra Enter'a bas.\n")
        a.input = input("  > ").strip().strip('"').strip("'")
        if not a.input:
            raise SystemExit("Video yolu verilmedi.")
    if not os.path.exists(a.input):
        raise SystemExit("Dosya bulunamadi: " + a.input)

    enable_dpi_awareness()
    sw = user32.GetSystemMetrics(0)
    sh = user32.GetSystemMetrics(1)

    cw = max(3, round(4 * a.scale))
    ch = max(6, round(8 * a.scale))
    font_size = max(5, ch - 1)
    glyphs = Glyphs(cw=cw, ch=ch, font_size=font_size)

    vw, vh, src_fps = probe_video(a.input)
    fps = a.fps or src_fps

    # In --window preview mode, fit window nicely to 80% of screen if requested, or full screen
    win_w, win_h = (int(sw * 0.8), int(sh * 0.8)) if a.window else (sw, sh)
    cols = max(20, win_w // cw)
    rows = max(10, win_h // ch)
    canvas_w, canvas_h = cols * cw, rows * ch
    x_off = (win_w - canvas_w) // 2
    y_off = (win_h - canvas_h) // 2

    # Decode at 2x column density with true pixel aspect ratio so Image.BOX averages cleanly
    dw = max(cols, cols * 2)
    dh = max(rows, round(dw * canvas_h / max(1, canvas_w)))

    surface = DIBSurface(win_w, win_h)
    running = True

    def wnd_proc(hwnd, msg, wparam, lparam):
        nonlocal running
        if msg == win32con.WM_ERASEBKGND:
            return 1
        if msg == win32con.WM_PAINT:
            ps = win32gui.BeginPaint(hwnd)
            try:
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
    cls_name = f"AsciiWallpaper_{os.getpid()}"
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
    if not a.window:
        host_hwnd, sdv_hwnd, host_mode = find_wallpaper_host()
        if host_hwnd:
            mode = host_mode

    if host_hwnd:
        hwnd = win32gui.CreateWindowEx(
            win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_TRANSPARENT | WS_EX_NOACTIVATE,
            cls_name,
            "AsciiWallpaper",
            win32con.WS_CHILD | win32con.WS_VISIBLE | win32con.WS_CLIPSIBLINGS,
            0, 0, win_w, win_h,
            host_hwnd, None, hinst, None,
        )
        # If placed directly in Progman, place immediately behind SHELLDLL_DefView
        z_after = sdv_hwnd if (sdv_hwnd and host_mode.startswith("win11-progman")) else win32con.HWND_TOP
        win32gui.SetWindowPos(
            hwnd, z_after, 0, 0, win_w, win_h,
            win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
        )
        print(f"  Duvar kagidi aktif ({mode}, {cols}x{rows} hucre @ {fps:.1f} fps)")
        print("  Durdurmak icin terminalde Ctrl+C veya Ctrl+Shift+Q basin.")
    else:
        style = win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE
        wx = max(0, (sw - win_w) // 2)
        wy = max(0, (sh - win_h) // 2)
        hwnd = win32gui.CreateWindowEx(
            0, cls_name, f"ASCII Mosaic - {os.path.basename(a.input)}",
            style, wx, wy, win_w, win_h,
            None, None, hinst, None,
        )
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        print(f"  Pencere modu ({cols}x{rows} hucre @ {fps:.1f} fps) — cikmak icin ESC")

    win32gui.UpdateWindow(hwnd)

    reader = VideoStream(a.input, dw, dh, fit=a.fit)
    t0 = time.perf_counter()
    n = 0
    frame_interval = 1.0 / fps
    next_t = t0

    try:
        while running:
            if win32gui.PumpWaitingMessages() != 0:
                running = False
                break

            frame = reader.read()
            if frame is None:
                break

            small = frame.resize((cols, rows), Image.BOX)
            arr = np.asarray(small, dtype=np.float32) / 255.0
            lum = arr.max(axis=-1)
            g = glyphs.pick(lum)

            col = arr.copy()
            mx = col.max(-1, keepdims=True)
            mn = col.min(-1, keepdims=True)
            col = np.clip(col + (mx - mn) * 0.5, 0, 1)
            col = np.clip(col ** 0.70, 0, 1)
            col = np.clip(col * (0.85 + 0.50 * lum.max(keepdims=True)), 0, 1)
            # Convert RGB -> BGR at grid resolution before tiling into 32-bpp BGRA DIB
            col_bgr = (col[..., ::-1] * 255.0).astype(np.uint8)

            compose_into_bgra(glyphs, g, col_bgr, surface.bgra, y_off=y_off, x_off=x_off)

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

            if a.seconds and (time.perf_counter() - t0) >= a.seconds:
                running = False
    except KeyboardInterrupt:
        pass
    finally:
        elapsed = time.perf_counter() - t0
        print(f"  {n} kare islendi, {elapsed:.1f} sn")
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


if __name__ == "__main__":
    main()
