#!/usr/bin/env python3
"""video2ascii.py v0.192 - turn any video into the Lonely-christmas style
colored letter/number mosaic.

  python video2ascii.py input.mp4                     -> ASCII video (mp4)
  python video2ascii.py input.mp4 --cols 160 --rows 50
  python video2ascii.py input.mp4 --terminal          -> play in terminal (24 fps)
  python video2ascii.py input.mp4 --fps 12            -> override output fps
  python video2ascii.py --version

Requires: numpy, pillow, ffmpeg (in PATH).
"""

VERSION = "0.192"

import argparse, os, shutil, subprocess, sys, tempfile, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 4x4 Bayer matrix (centered) — scatters tone so bright cells don't
# collapse into one glyph (the wall-of-@ effect)
_BAYER4 = (np.array([[0, 8, 2, 10],
                     [12, 4, 14, 6],
                     [3, 11, 1, 9],
                     [15, 7, 13, 5]], np.float32) / 16.0) - 0.5

# 24-bit colour escape cache (built once, reused every frame)
_ESC_CACHE = {}


def _esc(c):
    k = (int(c[0]), int(c[1]), int(c[2]))
    s = _ESC_CACHE.get(k)
    if s is None:
        s = _ESC_CACHE[k] = "\x1b[38;2;%d;%d;%dm" % k
    return s

# ---------------------------------------------------------------- glyph atlas
def load_font(size, bold=True):
    candidates = [
        ("C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf"),
        ("C:/Windows/Fonts/lucon.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        ("DejaVuSansMono-Bold.ttf"),
    ]
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    raise SystemExit("no monospace font found")


class Glyphs:
    """Same approach as ascii.py: render every printable char once,
    measure its ink, then pick the glyph whose ink best matches each cell."""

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
        self.chars_arr = np.array(self.chars)   # fast row lookup
        # mean ink per glyph (tone ramp)
        self.mean = atl.reshape(len(self.chars), -1).mean(1)
        order = sorted(range(len(self.chars)), key=lambda i: self.mean[i])
        # tone ramp: empty -> full, deduped by similar ink
        ramp, last = [], -1.0
        for i in order:
            if self.mean[i] - last > 0.02 or not ramp:
                ramp.append(i)
                last = self.mean[i]
        self.ramp = np.array(ramp)
        self.ramp_ink = self.mean[ramp]
        # edge glyphs: thin lines with direction
        # thin, stick-like glyphs for edges (save ink, pack more characters)
        edge_chars = "|/\\_-'.,:;\"()[]<>!ilfjr"
        self.edge = np.array([self.chars.index(c) for c in edge_chars
                              if c in self.chars])

    def pick(self, cell_lum):
        """cell_lum: (h, w) mean luminance 0..1 -> glyph index grid."""
        # drop only the very heaviest glyphs (@, &); original tone curve kept
        cut = max(1, int(len(self.ramp) * 0.90))
        ramp_k = self.ramp[:cut]
        ink_k = self.ramp_ink[:cut]
        v = np.clip((cell_lum - 0.08) * 2.4, 0, 1)
        target = v * ink_k.max()
        idx = np.abs(target[..., None] - ink_k[None, None, :]).argmin(-1)
        g = ramp_k[idx]
        # edges: where local gradient is strong, prefer directional glyphs
        gy = np.abs(np.diff(cell_lum, axis=0, prepend=cell_lum[:1]))
        gx = np.abs(np.diff(cell_lum, axis=1, prepend=cell_lum[:, :1]))
        ed = (gx + gy) > 0.09   # lower threshold -> more thin stick glyphs
        if ed.any() and len(self.edge):
            e = self.edge[(gx[ed] >= gy[ed]).astype(int) % len(self.edge)]
            g = g.copy()
            g[ed] = e
        return g

    def compose(self, glyph_grid, rgb_grid):
        """Render glyph grid + colors -> (rows*cw, cols*ch, 3) uint8 image."""
        rows, cols = glyph_grid.shape
        out = np.zeros((rows * self.ch, cols * self.cw, 3), np.float32)
        # paint background black, then stamp each glyph with its cell color
        for r in range(rows):
            for c in range(cols):
                g = glyph_grid[r, c]
                ink = self.atl[g]                      # (ch, cw) 0..1
                col = rgb_grid[r, c].astype(np.float32) / 255.0  # -> 0..1
                y0, x0 = r * self.ch, c * self.cw
                block = out[y0:y0 + self.ch, x0:x0 + self.cw]
                # glyph ink + a faint cell-color floor so thin glyphs don't
                # leave the mosaic too dark
                out[y0:y0 + self.ch, x0:x0 + self.cw] = (
                    block * (1 - ink[..., None])
                    + col[None, None] * np.clip(ink[..., None] + 0.07, 0, 1))
        return (np.clip(out, 0, 1) * 255).astype(np.uint8)


# ---------------------------------------------------------------- frame convert
def convert_frame(img, glyphs, cols, rows):
    """PIL image -> mosaic PIL image."""
    small = img.convert("RGB").resize((cols, rows), Image.BOX)
    arr = np.asarray(small).astype(np.float32) / 255.0
    lum = arr.max(axis=-1)
    g = glyphs.pick(lum)
    # color: keep the cell's own hue, lift darks, boost saturation
    col = arr.copy()
    mx = col.max(-1, keepdims=True)
    mn = col.min(-1, keepdims=True)
    col = np.clip(col + (mx - mn) * 0.5, 0, 1)                # more saturated
    col = np.clip(col ** 0.70, 0, 1)                          # lift darks
    col = np.clip(col * (0.85 + 0.50 * lum.max(keepdims=True)), 0, 1)
    col = (col * 255).astype(np.uint8)
    return Image.fromarray(glyphs.compose(g, col))


# ---------------------------------------------------------------- terminal mode
def terminal_play(path, cols, rows, fps, once=False):
    import re
    def vt():
        if sys.platform == "win32":
            try:
                import ctypes
                k = ctypes.windll.kernel32
                h = k.GetStdHandle(-11)
                m = ctypes.c_uint32()
                if k.GetConsoleMode(h, ctypes.byref(m)):
                    k.SetConsoleMode(h, m.value | 0x0004)
            except Exception:
                pass
    vt()
    glyphs = Glyphs(cw=4, ch=8, font_size=7)
    cap = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "image2pipe",
         "-vcodec", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE)
    cw, ch = 6, 12
    out = sys.stdout
    out.write("\x1b[?1049h\x1b[?25l\x1b[2J")
    out.flush()
    nxt = time.perf_counter()
    frame_bytes = None
    try:
        # probe size from first frame via ffprobe-like: use -s in ffmpeg? we
        # resize after decode, so need original size: read until we know.
        # Simpler: force size with -vf scale in the ffmpeg command.
        pass
    finally:
        pass
    # restart with explicit scale (decode directly at source size unknown)
    cap.kill()
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
        capture_output=True, text=True)
    try:
        w, h = [int(x) for x in probe.stdout.strip().split(",")[:2]]
    except Exception:
        w, h = 640, 360
    cap = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={w}:{h}",
         "-f", "image2pipe", "-vcodec", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE)
    fsz = w * h * 3
    nxt = time.perf_counter()
    try:
        while True:
            buf = cap.stdout.read(fsz)
            if not buf or len(buf) < fsz:
                break
            img = Image.frombytes("RGB", (w, h), buf)
            small = img.resize((cols, rows), Image.BOX)
            arr = np.asarray(small).astype(np.float32) / 255.0
            lum = arr.max(axis=-1)
            g = glyphs.pick(lum)
            # same color lift as convert_frame
            col = arr.copy()
            mx = col.max(-1, keepdims=True)
            mn = col.min(-1, keepdims=True)
            col = np.clip(col + (mx - mn) * 0.4, 0, 1)
            col = np.clip(col ** 0.75, 0, 1)
            col = np.clip(col * (0.75 + 0.45 * lum.max(keepdims=True)), 0, 1)
            col = (col * 255).astype(np.uint8) // 17 * 17
            # ANSI — find colour changes with numpy, cache escape codes
            ch_row_all = glyphs.chars_arr[g]
            lines = []
            for y in range(rows):
                c = col[y]
                ch = ch_row_all[y]
                diff = np.nonzero(np.any(c[1:] != c[:-1], axis=-1))[0] + 1
                parts = [_esc(c[0])]
                prev = 0
                for i in diff:
                    parts.append("".join(ch[prev:i].tolist()))
                    parts.append(_esc(c[i]))
                    prev = int(i)
                parts.append("".join(ch[prev:].tolist()))
                parts.append("\x1b[0m")
                lines.append("".join(parts))
            out.write("\x1b[H" + "\n".join(lines))
            out.flush()
            if once:
                break
            nxt += 1.0 / fps
            slack = nxt - time.perf_counter()
            if slack > 0:
                time.sleep(slack)
            else:
                nxt = time.perf_counter()
    except KeyboardInterrupt:
        pass
    finally:
        cap.kill()
        out.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        out.flush()


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", nargs="?", default=None,
                    help="video file (or use --pick to drag & drop)")
    ap.add_argument("-o", "--output", default=None)
    ap.add_argument("--cols", type=int, default=400,
                    help="mosaic width in characters (default 400)")
    ap.add_argument("--rows", type=int, default=None,
                    help="default: keep aspect (cols * h/w / 2)")
    ap.add_argument("--fps", type=int, default=None,
                    help="output/playback fps (default: source fps; lower it if playback stutters)")
    ap.add_argument("--terminal", action="store_true",
                    help="play in terminal instead of writing a video")
    ap.add_argument("--pick", action="store_true",
                    help="ask for a video path (drag & drop), then play it")
    ap.add_argument("--once", action="store_true",
                    help="with --terminal: render one frame and exit (debug)")
    ap.add_argument("--version", action="version",
                    version=f"video2ascii {VERSION}")
    a = ap.parse_args()

    if a.pick or (a.terminal and not a.input):
        print("  video2ascii v" + VERSION)
        print("  Videoyu bu pencereye SURUKLE, sonra Enter'a bas.")
        print("  (surukle-birak tam yolu yapistirir)\n")
        path = input("  > ").strip().strip('"').strip("'")
        if not path:
            raise SystemExit("yol verilmedi")
        a.input = path
        a.terminal = True

    if a.input is None:
        raise SystemExit(
            "kullanim:\n"
            "  python video2ascii.py <video> --terminal\n"
            "  python video2ascii.py --pick\n"
            "  python video2ascii.py <video> -o cikti.mp4")

    if not os.path.exists(a.input):
        raise SystemExit("input not found: " + a.input)

    # source info
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate",
         "-of", "csv=p=0", a.input],
        capture_output=True, text=True)
    parts = probe.stdout.strip().split(",")
    w, h = int(parts[0]), int(parts[1])
    src_fps = a.fps
    if src_fps is None:
        num, den = parts[2].split("/") if "/" in parts[2] else (parts[2], "1")
        src_fps = max(1, round(int(num) / max(int(den), 1)))

    rows = a.rows or max(16, int(a.cols * (h / w) / 2.1))

    if a.terminal:
        # fit the mosaic to the real terminal width
        term = shutil.get_terminal_size((240, 60))
        cols_t = max(40, min(a.cols, term.columns))
        rows_t = a.rows or max(16, int(cols_t * (h / w) / 2.1))
        terminal_play(a.input, cols_t, rows_t, a.fps or src_fps, once=a.once)
        return

    out_path = a.output or (os.path.splitext(a.input)[0] + "_ascii.mp4")
    glyphs = Glyphs(cw=4, ch=8, font_size=7)
    print(f"source {w}x{h} @ {src_fps} fps -> mosaic {a.cols}x{rows} "
          f"({glyphs.cw}x{glyphs.ch} px/cell)")

    tmp = tempfile.mkdtemp(prefix="v2a_")
    # decode all frames via ffmpeg pipe
    cap = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", a.input, "-f", "image2pipe",
         "-vcodec", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE)
    fsz = w * h * 3
    n = 0
    try:
        while True:
            buf = cap.stdout.read(fsz)
            if not buf or len(buf) < fsz:
                break
            img = Image.frombytes("RGB", (w, h), buf)
            mosaic = convert_frame(img, glyphs, a.cols, rows)
            mosaic.save(os.path.join(tmp, "m_%05d.png" % n))
            n += 1
            if n % 50 == 0:
                print(f"  {n} frames...", flush=True)
    finally:
        cap.kill()
    print(f"converted {n} frames, encoding video...")

    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(src_fps),
           "-i", os.path.join(tmp, "m_%05d.png")]
    # keep audio if present
    has_audio = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a",
         "-show_entries", "stream=index", "-of", "csv=p=0", a.input],
        capture_output=True, text=True).stdout.strip()
    if has_audio:
        cmd += ["-i", a.input, "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", out_path]
    subprocess.run(cmd, check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print("done:", out_path)


if __name__ == "__main__":
    main()
