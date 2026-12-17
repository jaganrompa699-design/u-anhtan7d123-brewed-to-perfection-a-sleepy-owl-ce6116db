#!/usr/bin/env python3
"""Brewed to Perfection: a sleepy owl barista pours its first
crooked-heart latte.

Pure standard library. Soft vector-like primitives rendered at 2x and
box-downscaled, PNG encoded by hand. Deterministic fixed-seed beans.
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor for anti-aliased edges


def hx(code):
    code = code.lstrip("#")
    return tuple(int(code[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """Tiny software rasterizer: filled shapes, thick strokes, alpha."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def _blend_row(self, y, x0, x1, color, alpha):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        base = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            inv = 255 - alpha
            r, g, b = color
            px = self.px
            for i in range(base, base + n * 3, 3):
                px[i] = (r * alpha + px[i] * inv) // 255
                px[i + 1] = (g * alpha + px[i + 1] * inv) // 255
                px[i + 2] = (b * alpha + px[i + 2] * inv) // 255

    def vgradient(self, top, bottom, y0=0, y1=None):
        y1 = self.h if y1 is None else y1
        span = max(1, y1 - y0)
        for y in range(y0, y1):
            c = mix(top, bottom, (y - y0) / span)
            self._blend_row(y, 0, self.w - 1, c, 255)

    def rect(self, x, y, w, h, color, alpha=255):
        x, y, w, h = (round(v * SS) for v in (x, y, w, h))
        for yy in range(y, y + h):
            self._blend_row(yy, x, x + w - 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        cx, cy, rx, ry = (v * SS for v in (cx, cy, rx, ry))
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y + 0.5 - cy) / ry
            if abs(t) >= 1:
                continue
            half = rx * math.sqrt(1 - t * t)
            self._blend_row(y, round(cx - half), round(cx + half), color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def rounded_rect(self, x, y, w, h, r, color, alpha=255):
        self.rect(x + r, y, w - 2 * r, h, color, alpha)
        self.rect(x, y + r, w, h - 2 * r, color, alpha)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color, alpha)

    def polygon(self, points, color, alpha=255):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            yc = y + 0.5
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yc < y2) or (y2 <= yc < y1):
                    nodes.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._blend_row(y, round(nodes[i]), round(nodes[i + 1]), color, alpha)

    def capsule(self, x1, y1, x2, y2, width, color, alpha=255):
        r = width / 2
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) / 3))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

    def polyline(self, points, width, color, alpha=255, close=False):
        pts = list(points) + ([points[0]] if close else [])
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                         width, color, alpha)

    def bezier(self, p0, p1, p2, p3, width, color, alpha=255):
        prev = p0
        for i in range(1, 41):
            t = i / 40
            mt = 1 - t
            x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
            y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
            self.capsule(prev[0], prev[1], x, y, width, color, alpha)
            prev = (x, y)

    def blob(self, cx, cy, rx, ry, wobble, color, alpha=255, rot=0.0):
        pts = []
        n = len(wobble)
        for i in range(72):
            a = i / 72 * 2 * math.pi
            f = i / 72 * n
            i0, frac = int(f) % n, f - int(f)
            w = wobble[i0] * (1 - frac) + wobble[(i0 + 1) % n] * frac
            x, y = math.cos(a) * rx * w, math.sin(a) * ry * w
            pts.append((cx + x * math.cos(rot) - y * math.sin(rot),
                        cy + x * math.sin(rot) + y * math.cos(rot)))
        self.polygon(pts, color, alpha)

    def ring(self, cx, cy, r, width, color, alpha=255, a0=0.0, a1=2 * math.pi,
             ry=None):
        ry = r if ry is None else ry
        steps = max(8, int(abs(a1 - a0) * r / 4))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + math.cos(a) * r, cy + math.sin(a) * ry)
            if prev is not None:
                self.capsule(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def dashed_ring(self, cx, cy, r, width, color, alpha=255, dashes=64):
        for i in range(dashes):
            a0 = i / dashes * 2 * math.pi
            a1 = a0 + 0.55 / dashes * 2 * math.pi
            self.ring(cx, cy, r, width, color, alpha, a0, a1)

    def star(self, cx, cy, r, color, alpha=255, points=4, rot=0.0, inner=0.32):
        pts = []
        for i in range(points * 2):
            a = rot + i / (points * 2) * 2 * math.pi - math.pi / 2
            rad = r if i % 2 == 0 else r * inner
            pts.append((cx + math.cos(a) * rad, cy + math.sin(a) * rad))
        self.polygon(pts, color, alpha)

    def heart(self, cx, cy, size, color, alpha=255, rot=0.0, squash=1.0,
              lopsided=0.0):
        """Heart from two cubic beziers; lopsided raises/shrinks the right lobe."""
        pts = []
        for (p0, p1, p2, p3) in (
                ((0, 0.32), (-0.62, -0.05), (-0.5, -0.62), (0, -0.28)),
                ((0, -0.28), (0.5, -0.62 - lopsided), (0.62, -0.05 + lopsided * 0.4),
                 (0, 0.32))):
            for i in range(25):
                t = i / 24
                mt = 1 - t
                x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
                y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
                pts.append((x, y * squash))
        out = []
        for x, y in pts:
            out.append((cx + (x * math.cos(rot) - y * math.sin(rot)) * size,
                        cy + (x * math.sin(rot) + y * math.cos(rot)) * size))
        self.polygon(out, color, alpha)

    def downscale(self):
        out = bytearray(W * H * 3)
        src, sw = self.px, self.w
        for y in range(H):
            r0 = (2 * y) * sw * 3
            r1 = r0 + sw * 3
            dst = y * W * 3
            for x in range(W):
                i0 = r0 + 6 * x
                i1 = r1 + 6 * x
                o = dst + 3 * x
                out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3] + 2) >> 2
                out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4] + 2) >> 2
                out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5] + 2) >> 2
        return bytes(out)


class Rng:
    def __init__(self, seed):
        self.s = seed

    def next(self):
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return self.s / 0x7FFFFFFF


# Stroke letters on a 4x6 grid. Each letter is a list of strokes.
LETTERS = {
    "A": [[(0, 6), (2, 0), (4, 6)], [(1, 4), (3, 4)]],
    "B": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2), (3, 3), (0, 3)],
          [(3, 3), (4, 4), (4, 5), (3, 6), (0, 6)]],
    "C": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5)]],
    "D": [[(0, 6), (0, 0), (2.6, 0), (4, 1.6), (4, 4.4), (2.6, 6), (0, 6)]],
    "E": [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    "F": [[(0, 6), (0, 0), (4, 0)], [(0, 3), (3, 3)]],
    "G": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5),
           (4, 3.4), (2.4, 3.4)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(2, 0), (2, 6)], [(0.6, 0), (3.4, 0)], [(0.6, 6), (3.4, 6)]],
    "J": [[(4, 0), (4, 5), (3, 6), (1, 6), (0, 5)]],
    "K": [[(0, 0), (0, 6)], [(4, 0), (0.4, 3.2)], [(1.4, 2.4), (4, 6)]],
    "L": [[(0, 0), (0, 6), (4, 6)]],
    "M": [[(0, 6), (0, 0), (2, 3), (4, 0), (4, 6)]],
    "N": [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    "O": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1),
           (1, 0)]],
    "P": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2.4), (3, 3.4), (0, 3.4)]],
    "Q": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1),
           (1, 0)], [(2.6, 4.4), (4.2, 6.2)]],
    "R": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2.4), (3, 3.4), (0, 3.4)],
          [(2.2, 3.4), (4, 6)]],
    "S": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 2), (1, 3), (3, 3), (4, 4),
           (4, 5), (3, 6), (1, 6), (0, 5)]],
    "T": [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    "U": [[(0, 0), (0, 5), (1, 6), (3, 6), (4, 5), (4, 0)]],
    "V": [[(0, 0), (2, 6), (4, 0)]],
    "W": [[(0, 0), (0.9, 6), (2, 2.6), (3.1, 6), (4, 0)]],
    "X": [[(0, 0), (4, 6)], [(4, 0), (0, 6)]],
    "Y": [[(0, 0), (2, 3), (4, 0)], [(2, 3), (2, 6)]],
    "Z": [[(0, 0), (4, 0), (0, 6), (4, 6)]],
    "0": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1),
           (1, 0)]],
    "1": [[(1, 1.2), (2.4, 0), (2.4, 6)], [(0.8, 6), (3.8, 6)]],
    "2": [[(0, 1.2), (1, 0), (3, 0), (4, 1.2), (4, 2.4), (0, 6), (4, 6)]],
    "3": [[(0, 1), (1, 0), (3, 0), (4, 1.4), (3, 3), (1.6, 3)],
          [(3, 3), (4, 4.6), (3, 6), (1, 6), (0, 5)]],
    "4": [[(2.8, 6), (2.8, 0), (0, 4), (4, 4)]],
    "5": [[(4, 0), (0.4, 0), (0, 2.6), (2.8, 2.4), (4, 3.6), (4, 5),
           (3, 6), (1, 6), (0, 5)]],
    "6": [[(3.6, 0.8), (1.6, 0.4), (0.2, 2.6), (0, 5), (1, 6), (3, 6),
           (4, 5), (4, 3.8), (3, 3), (0.6, 3.4)]],
    "7": [[(0, 0), (4, 0), (1.6, 6)]],
    "8": [[(1.2, 0), (2.8, 0), (3.8, 1.2), (3, 3), (1, 3), (0.2, 1.2),
           (1.2, 0)], [(1, 3), (3, 3), (4, 4.6), (3, 6), (1, 6), (0, 4.6),
           (1, 3)]],
    "9": [[(0.4, 5.2), (2.4, 5.6), (3.8, 3.4), (4, 1), (3, 0), (1, 0),
           (0, 1), (0, 2.2), (1, 3), (3.4, 2.6)]],
    "!": [[(2, 0), (2, 4)]],
    ".": [],
    ":": [],
    "-": [[(0.6, 3), (3.4, 3)]],
    "'": [[(2, 0), (1.8, 1.4)]],
    " ": [],
}


def text_width(text, size):
    return len(text) * size * 1.35 - size * 0.35


def draw_text(cv, text, x, y, size, color, width=5, alpha=255):
    """size is cap height in px; (x, y) is the top-left of the first letter."""
    cx = x
    for ch in text:
        for stroke in LETTERS.get(ch, []):
            for i in range(len(stroke) - 1):
                cv.capsule(cx + stroke[i][0] * size / 6,
                           y + stroke[i][1] * size / 6,
                           cx + stroke[i + 1][0] * size / 6,
                           y + stroke[i + 1][1] * size / 6, width, color, alpha)
        if ch == "!":
            cv.circle(cx + size / 3, y + size * 0.95, width * 0.7, color, alpha)
        if ch == ".":
            cv.circle(cx + size / 3, y + size * 0.95, width * 0.7, color, alpha)
        if ch == ":":
            cv.circle(cx + size / 3, y + size * 0.32, width * 0.7, color, alpha)
            cv.circle(cx + size / 3, y + size * 0.82, width * 0.7, color, alpha)
        cx += size * 1.35 * (2 / 3) + size * 0.35
    return cx


def draw_text_centered(cv, text, cx, y, size, color, width=5, alpha=255):
    # advance per letter in draw_text is size*1.25; letter width is size*2/3
    total = len(text) * size * 1.25 - size * (1.25 - 2 / 3)
    draw_text(cv, text, cx - total / 2, y, size, color, width, alpha)


def draw_arc_text(cv, text, cx, cy, radius, size, color, width=6,
                  center_angle=-math.pi / 2, flip=False, alpha=255):
    """Letters along a circular arc, upright relative to the radius.
    flip=True for bottom arcs so letters read left-to-right, tops inward."""
    advance = size * 1.28
    total = advance * len(text)
    for idx, ch in enumerate(text):
        offset = (idx + 0.5) * advance - total / 2
        if flip:
            a = center_angle - offset / radius
            rot = a - math.pi / 2
        else:
            a = center_angle + offset / radius
            rot = a + math.pi / 2
        px = cx + math.cos(a) * radius
        py = cy + math.sin(a) * radius
        # letter local coords: u right, v down, origin at letter centre
        def place(gx, gy):
            u = (gx - 2) * size / 6
            v = (gy - 3) * size / 6
            return (px + u * math.cos(rot) - v * math.sin(rot),
                    py + u * math.sin(rot) + v * math.cos(rot))
        for stroke in LETTERS.get(ch, []):
            for i in range(len(stroke) - 1):
                p1 = place(*stroke[i])
                p2 = place(*stroke[i + 1])
                cv.capsule(p1[0], p1[1], p2[0], p2[1], width, color, alpha)
        if ch in "!.:":
            p = place(2, 5.7)
            cv.circle(p[0], p[1], width * 0.7, color, alpha)


def speckles(cv, rng, cx, cy, rx, ry, count, color, alpha=220, rmax=5):
    for _ in range(count):
        a = rng.next() * 2 * math.pi
        d = math.sqrt(rng.next())
        cv.circle(cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d,
                  1.5 + rng.next() * rmax, color, alpha)


def encode_png(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(
            ">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def save(png):
    try:
        os.makedirs("/output", exist_ok=True)
        with open("/output/entry.png", "wb") as fh:
            fh.write(png)
        print("wrote /output/entry.png", len(png), "bytes")
    except OSError:
        path = os.path.join(os.getcwd(), "entry.png")
        with open(path, "wb") as fh:
            fh.write(png)
        print("wrote", path, len(png), "bytes")


def draw():
    cv = Canvas(W * SS, H * SS)
    rng = Rng(20261217)

    # --- cozy dawn cafe ------------------------------------------------------
    cv.vgradient(hx("#f9dcb4"), hx("#f0bd84"))
    cv.ellipse(470, 470, 440, 460, hx("#ffe9c4"), 110)
    # arched window, right, with the sun just up
    cv.rounded_rect(716, 56, 252, 430, 126, hx("#a9713f"))
    cv.rounded_rect(734, 74, 216, 394, 108, hx("#ffd9a0"))
    cv.circle(842, 330, 62, hx("#ffb340"))
    cv.circle(842, 330, 92, hx("#ffc96b"), 110)
    cv.polygon([(734, 468), (950, 468), (950, 400), (880, 356), (806, 398),
                (734, 372)], hx("#d98a5c"), 220)
    cv.rect(836, 74, 12, 394, hx("#a9713f"))
    cv.rect(734, 286, 216, 12, hx("#a9713f"))
    # menu board, left
    cv.rounded_rect(44, 84, 252, 300, 16, hx("#8a532c"))
    cv.rounded_rect(58, 98, 224, 272, 12, hx("#33544a"))
    draw_text_centered(cv, "MENU", 170, 116, 40, hx("#ffd98a"), 7)
    cv.capsule(92, 172, 248, 172, 5, hx("#fdf3dd"), 200)
    draw_text_centered(cv, "FIRST", 170, 192, 36, hx("#fdf3dd"), 6)
    draw_text_centered(cv, "LATTE", 170, 234, 36, hx("#fdf3dd"), 6)
    cv.heart(170, 322, 74, hx("#f5a08c"), rot=0.28, lopsided=0.22)
    # shelf of cups under the menu
    cv.rounded_rect(52, 452, 236, 15, 6, hx("#a9713f"))
    for i, col in enumerate(("#d95f43", "#3fa7a0", "#f2c14e")):
        cx0 = 84 + i * 74
        cv.rounded_rect(cx0, 404, 52, 48, 10, hx(col))
        cv.ring(cx0 + 58, 428, 15, 8, hx(col), 255, -math.pi / 2, math.pi / 2)
    # pendant lamps
    for lx in (420, 640):
        cv.capsule(lx, 0, lx, 74, 7, hx("#7a4a2b"))
        cv.ellipse(lx, 138, 96, 96, hx("#ffd98a"), 85)
        cv.polygon([(lx - 54, 128), (lx + 54, 128), (lx + 28, 72), (lx - 28, 72)],
                   hx("#c95f3d"))
        cv.circle(lx, 134, 19, hx("#fff3c4"))

    # --- counter ---------------------------------------------------------------
    cv.rect(0, 806, 1024, 218, hx("#9c6236"))
    cv.rect(0, 806, 1024, 26, hx("#c98a52"))
    cv.rect(0, 832, 1024, 6, hx("#7c4c28"))
    for gy in (892, 948, 996):
        cv.rect(0, gy, 1024, 4, hx("#7c4c28"), 120)
    # scattered coffee beans on the counter
    for _ in range(18):
        bx = 60 + rng.next() * 900
        by = 852 + rng.next() * 130
        if 540 < bx < 900 and by < 920:
            continue
        cv.ellipse(bx, by, 13, 9, hx("#6e4525"), 220)
        cv.capsule(bx - 8, by, bx + 8, by, 3, hx("#4a2e18"), 220)

    # --- the mug: big, foreground right, crooked heart on top ----------------
    cv.ellipse(712, 872, 196, 30, hx("#6e4525"), 130)       # shadow
    cv.ellipse(712, 856, 188, 34, hx("#fdf3dd"))            # saucer
    cv.ellipse(712, 848, 150, 26, hx("#f7e7c8"))
    cv.ring(872, 742, 58, 30, hx("#d95f43"), 255, -math.pi / 2, math.pi / 2)
    cv.polygon([(562, 652), (862, 652), (838, 842), (586, 842)], hx("#d95f43"))
    cv.ellipse(712, 842, 126, 24, hx("#d95f43"))
    cv.polygon([(562, 652), (640, 652), (628, 842), (586, 842)], hx("#e87a5c"))
    cv.ellipse(712, 652, 150, 56, hx("#b84a32"))            # rim
    cv.ellipse(712, 648, 138, 49, hx("#6e4525"))            # coffee
    cv.ellipse(712, 644, 124, 42, hx("#7c5230"))
    # THE crooked heart: one lobe proud, one slumped, tilted hard
    cv.heart(700, 652, 172, hx("#e8c491"), rot=0.16, squash=0.62, lopsided=0.3)
    cv.heart(698, 650, 160, hx("#fff6e6"), rot=0.16, squash=0.62, lopsided=0.3)
    cv.heart(692, 648, 124, hx("#fffaf0"), rot=0.16, squash=0.62, lopsided=0.3)
    cv.circle(792, 628, 13, hx("#fff6e6"))                   # stray foam blob
    cv.circle(808, 640, 8, hx("#fff6e6"))
    # steam curls
    for sx in (648, 712, 772):
        cv.bezier((sx, 606), (sx - 26, 566), (sx + 26, 536), (sx - 8, 492),
                  11, hx("#ffffff"), 175)

    # --- owl shadow + feet on the counter --------------------------------------
    cv.ellipse(356, 838, 196, 28, hx("#6e4525"), 130)
    for fx in (300, 412):
        for toe in (-24, 0, 24):
            cv.capsule(fx, 812, fx + toe, 840, 15, hx("#f2a13d"))

    # --- owl body: round, ruffled, belly first --------------------------------
    body = [1, .97, .95, .98, 1.02, 1.04, 1, .96]
    cv.blob(356, 572, 196, 248, body, hx("#8a5a34"))
    cv.blob(330, 548, 168, 220, body, hx("#a06a3e"), 200)
    # ruffled feather scallops on the sides
    for i in range(6):
        yy = 470 + i * 56
        cv.blob(182, yy, 34, 30, body, hx("#7c4c28"), rot=0.4)
        cv.blob(530, yy + 18, 34, 30, body, hx("#7c4c28"), rot=-0.4)
    # cream belly with soft feather arcs
    cv.blob(356, 640, 128, 168, body, hx("#f7e7c8"))
    for row in range(4):
        for col in range(3):
            ax = 292 + col * 64 + (row % 2) * 30
            ay = 566 + row * 58
            cv.ring(ax, ay, 26, 6, hx("#e3c491"), 200, 0.15 * math.pi,
                    0.85 * math.pi, ry=18)
    # ear tufts, one flopped over with sleepiness
    cv.polygon([(238, 372), (196, 262), (300, 322)], hx("#8a5a34"))
    cv.polygon([(252, 360), (226, 292), (292, 330)], hx("#a06a3e"))
    cv.polygon([(474, 372), (548, 300), (420, 316)], hx("#8a5a34"))
    cv.polygon([(462, 358), (518, 314), (428, 328)], hx("#a06a3e"))
    # stray ruffled feathers on top
    for fx, fy, rot in ((320, 318, -0.5), (362, 306, -0.1), (404, 314, 0.35)):
        cv.blob(fx, fy, 15, 34, body, hx("#a06a3e"), rot=rot)

    # face disc
    cv.blob(356, 452, 148, 128, body, hx("#f7e7c8"))
    cv.blob(356, 446, 132, 114, body, hx("#fdf3dd"))
    # left eye half-shut under a heavy lid; right eye wide, watching the pour
    cv.ellipse(296, 452, 40, 44, hx("#ffffff"))
    cv.ellipse(300, 462, 19, 22, hx("#26324a"))
    cv.circle(307, 452, 7, hx("#ffffff"))
    cv.blob(296, 428, 46, 30, body, hx("#c98a5c"))          # the heavy lid
    cv.bezier((256, 448), (282, 462), (314, 462), (338, 446), 9, hx("#8a5a34"))
    for lx in (272, 296, 320):                              # sleepy lashes
        cv.capsule(lx, 456, lx - 4, 472, 6, hx("#8a5a34"))
    cv.ellipse(420, 450, 42, 47, hx("#ffffff"))
    cv.ellipse(434, 458, 20, 24, hx("#26324a"))             # pupil on the mug
    cv.circle(442, 446, 8, hx("#ffffff"))
    cv.bezier((382, 404), (408, 390), (440, 390), (460, 404), 10, hx("#8a5a34"))
    cv.bezier((252, 398), (280, 388), (312, 390), (334, 402), 10, hx("#8a5a34"))
    # tiny beak, slightly open with concentration; tongue tip out
    cv.polygon([(338, 496), (376, 496), (357, 528)], hx("#f2a13d"))
    cv.ellipse(357, 524, 13, 9, hx("#f28b82"))
    cv.ellipse(248, 508, 30, 18, hx("#f5a08c"), 185)        # cheeks
    cv.ellipse(466, 508, 30, 18, hx("#f5a08c"), 185)

    # --- apron over the belly ---------------------------------------------------
    cv.polygon([(282, 566), (430, 566), (462, 796), (250, 796)], hx("#3fa7a0"), 245)
    cv.ellipse(356, 796, 106, 18, hx("#3fa7a0"))
    cv.capsule(300, 572, 330, 522, 17, hx("#3fa7a0"))
    cv.capsule(412, 572, 384, 522, 17, hx("#3fa7a0"))
    cv.capsule(282, 596, 430, 596, 9, hx("#2e6f6a"))
    cv.rounded_rect(312, 700, 88, 66, 13, hx("#35918a"))
    cv.rect(312, 700, 88, 11, hx("#2e6f6a"))
    cv.heart(356, 736, 46, hx("#fdf3dd"), rot=0.2, lopsided=0.18)
    # milk splashes on the apron
    speckles(cv, rng, 356, 676, 84, 104, 22, hx("#ffffff"), 210, 4.5)

    # left wing akimbo, right wing reaching out with the jug
    cv.blob(196, 640, 52, 118, body, hx("#7c4c28"), rot=0.35)
    cv.blob(204, 628, 38, 96, body, hx("#8a5a34"), rot=0.35)
    cv.capsule(492, 596, 586, 528, 62, hx("#8a5a34"))
    cv.capsule(492, 596, 586, 528, 44, hx("#a06a3e"))

    # --- milk jug, tilted, pouring ----------------------------------------------
    cv.blob(616, 500, 66, 58, body, hx("#b9c6d4"), rot=-0.5)
    cv.blob(604, 488, 52, 44, body, hx("#d7e2ec"), rot=-0.5)
    cv.polygon([(656, 452), (700, 486), (648, 512)], hx("#b9c6d4"))  # spout
    cv.ring(560, 470, 30, 14, hx("#8fa3b8"), 255, math.pi * 0.6, math.pi * 1.55)
    cv.ellipse(648, 478, 26, 14, hx("#ffffff"))              # milk at the lip
    # wing tips gripping the jug
    for fx, fy in ((578, 536), (604, 548), (630, 548)):
        cv.capsule(fx, fy - 22, fx + 6, fy + 8, 17, hx("#7c4c28"))
    # the pour: a wobbling white ribbon into the heart
    cv.bezier((688, 492), (706, 552), (690, 600), (700, 648), 17, hx("#ffffff"))
    cv.bezier((688, 492), (700, 552), (686, 600), (696, 646), 8, hx("#fdf3dd"))
    cv.circle(700, 652, 15, hx("#ffffff"))
    for dx, dy, r in ((-34, -16, 7), (30, -24, 6), (44, 2, 5), (-48, 4, 5)):
        cv.circle(700 + dx, 648 + dy, r, hx("#ffffff"), 230)

    # sleepy Zzz drifting up from the half-shut eye
    draw_text(cv, "Z", 486, 252, 46, hx("#8a5a34"), 9, alpha=225)
    draw_text(cv, "Z", 540, 196, 36, hx("#8a5a34"), 8, alpha=185)
    draw_text(cv, "Z", 584, 152, 27, hx("#8a5a34"), 7, alpha=145)
    # sparkles of quiet pride around the heart
    for sx, sy, sr in ((540, 560, 22), (884, 560, 20), (812, 452, 16),
                       (920, 660, 15)):
        cv.star(sx, sy, sr, hx("#f2c14e"), 235)

    return cv.downscale()


def main():
    save(encode_png(draw()))


if __name__ == "__main__":
    main()
