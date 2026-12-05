#!/usr/bin/env python3
"""Cutest Cat Photo Contest entry: renders one warm kitten portrait to PNG.

Pure standard library. Deterministic: fixed seed, no clock, no network.
The picture is painted on a 2048x2048 canvas and box-downsampled to
1024x1024 so every edge lands smooth. Output: /output/entry.png.
"""

import math
import os
import random
import struct
import zlib

SS = 2
W = 1024 * SS
H = 1024 * SS
RNG = random.Random(20261206)

buf = bytearray(W * H * 3)


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else int(v)


def set_px(x, y, r, g, b):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        buf[i] = r
        buf[i + 1] = g
        buf[i + 2] = b


def blend_px(x, y, r, g, b, a):
    if a <= 0.0 or x < 0 or y < 0 or x >= W or y >= H:
        return
    if a >= 1.0:
        set_px(x, y, r, g, b)
        return
    i = (y * W + x) * 3
    ia = 1.0 - a
    buf[i] = clamp(buf[i] * ia + r * a)
    buf[i + 1] = clamp(buf[i + 1] * ia + g * a)
    buf[i + 2] = clamp(buf[i + 2] * ia + b * a)


def S(v):
    return v * SS


def fill_ellipse(cx, cy, rx, ry, color, alpha=1.0, clip=None):
    cx, cy, rx, ry = S(cx), S(cy), S(rx), S(ry)
    r, g, b = color
    y0 = max(0, int(cy - ry))
    y1 = min(H - 1, int(cy + ry))
    fast = alpha >= 1.0 and clip is None
    rowbytes = bytes((r, g, b))
    for y in range(y0, y1 + 1):
        t = (y - cy) / ry
        if t < -1.0 or t > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        x0 = max(0, int(cx - dx))
        x1 = min(W - 1, int(cx + dx))
        if fast:
            i0 = (y * W + x0) * 3
            buf[i0:(y * W + x1 + 1) * 3] = rowbytes * (x1 - x0 + 1)
            continue
        for x in range(x0, x1 + 1):
            if clip is not None and not clip(x / SS, y / SS):
                continue
            blend_px(x, y, r, g, b, alpha)


def fill_rot_ellipse(cx, cy, rx, ry, ang, color, alpha=1.0, clip=None):
    ca = math.cos(ang)
    sa = math.sin(ang)
    rad = max(rx, ry)
    r, g, b = color
    x0 = max(0, int(S(cx - rad)))
    x1 = min(W - 1, int(S(cx + rad)))
    y0 = max(0, int(S(cy - rad)))
    y1 = min(H - 1, int(S(cy + rad)))
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            px = x / SS - cx
            py = y / SS - cy
            u = (px * ca + py * sa) / rx
            v = (-px * sa + py * ca) / ry
            if u * u + v * v <= 1.0:
                if clip is not None and not clip(x / SS, y / SS):
                    continue
                blend_px(x, y, r, g, b, alpha)


def soft_disc(cx, cy, rad, color, alpha, power=2.0, clip=None):
    r, g, b = color
    x0 = max(0, int(S(cx - rad)))
    x1 = min(W - 1, int(S(cx + rad)))
    y0 = max(0, int(S(cy - rad)))
    y1 = min(H - 1, int(S(cy + rad)))
    inv = 1.0 / rad
    for y in range(y0, y1 + 1):
        fy = y / SS - cy
        span = rad * rad - fy * fy
        if span <= 0:
            continue
        dxm = math.sqrt(span)
        xa = max(x0, int(S(cx - dxm)))
        xb = min(x1, int(S(cx + dxm)))
        base = y * W * 3
        for x in range(xa, xb + 1):
            if clip is not None and not clip(x / SS, y / SS):
                continue
            d = math.hypot(x / SS - cx, fy) * inv
            if d >= 1.0:
                continue
            a = alpha * (1.0 - d) ** power
            if a <= 0.004:
                continue
            i = base + x * 3
            ia = 1.0 - a
            buf[i] = clamp(buf[i] * ia + r * a)
            buf[i + 1] = clamp(buf[i + 1] * ia + g * a)
            buf[i + 2] = clamp(buf[i + 2] * ia + b * a)


def fill_poly(points, color, alpha=1.0, clip=None):
    r, g, b = color
    ys = [p[1] for p in points]
    y0 = max(0, int(S(min(ys))))
    y1 = min(H - 1, int(S(max(ys))))
    n = len(points)
    for y in range(y0, y1 + 1):
        fy = y / SS
        nodes = []
        for i in range(n):
            x1, y1p = points[i]
            x2, y2p = points[(i + 1) % n]
            if (y1p <= fy < y2p) or (y2p <= fy < y1p):
                nodes.append(x1 + (fy - y1p) * (x2 - x1) / (y2p - y1p))
        nodes.sort()
        for k in range(0, len(nodes) - 1, 2):
            x0 = max(0, int(S(nodes[k])))
            x1 = min(W - 1, int(S(nodes[k + 1])))
            for x in range(x0, x1 + 1):
                if clip is not None and not clip(x / SS, fy):
                    continue
                blend_px(x, y, r, g, b, alpha)


def stamp(cx, cy, rad, color, alpha=1.0, clip=None):
    fill_ellipse(cx, cy, rad, rad, color, alpha, clip)


def thick_line(x1, y1, x2, y2, w0, w1, color, alpha=1.0, clip=None):
    dist = math.hypot(x2 - x1, y2 - y1)
    spacing = max(0.8, min(w0, w1) * 0.35)
    steps = max(2, int(dist / spacing))
    for i in range(steps + 1):
        t = i / steps
        stamp(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
              (w0 + (w1 - w0) * t) / 2.0, color, alpha, clip)


def bezier(p0, p1, p2, w0, w1, color, alpha=1.0, clip=None):
    approx = (math.hypot(p1[0] - p0[0], p1[1] - p0[1])
              + math.hypot(p2[0] - p1[0], p2[1] - p1[1]))
    steps = max(6, int(approx / 7))
    prev = p0
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
        thick_line(prev[0], prev[1], x, y,
                   w0 + (w1 - w0) * (t - 1.0 / steps),
                   w0 + (w1 - w0) * t, color, alpha, clip)
        prev = (x, y)


def in_ellipse(cx, cy, rx, ry):
    def f(x, y):
        u = (x - cx) / rx
        v = (y - cy) / ry
        return u * u + v * v <= 1.0
    return f


def gradient_bg():
    top = (255, 243, 224)
    mid = (255, 217, 184)
    bot = (247, 195, 154)
    for y in range(H):
        t = y / H
        if t < 0.55:
            k = t / 0.55
            r = top[0] + (mid[0] - top[0]) * k
            g = top[1] + (mid[1] - top[1]) * k
            b = top[2] + (mid[2] - top[2]) * k
        else:
            k = (t - 0.55) / 0.45
            r = mid[0] + (bot[0] - mid[0]) * k
            g = mid[1] + (bot[1] - mid[1]) * k
            b = mid[2] + (bot[2] - mid[2]) * k
        row = bytes((clamp(r), clamp(g), clamp(b))) * W
        buf[y * W * 3:(y + 1) * W * 3] = row
    soft_disc(430, 380, 620, (255, 250, 235), 0.35, 1.6)
    for _ in range(26):
        cx = RNG.uniform(30, 994)
        cy = RNG.uniform(20, 700)
        rad = RNG.uniform(14, 90)
        soft_disc(cx, cy, rad, (255, 252, 240), RNG.uniform(0.05, 0.13), 2.2)
    for cx, cy in ((90, 120), (940, 90), (880, 300), (120, 420)):
        soft_disc(cx, cy, 150, (250, 190, 150), 0.10, 2.0)


def sparkle(cx, cy, s, alpha):
    for i in range(int(S(s))):
        t = i / S(s)
        a = alpha * (1.0 - t)
        blend_px(int(S(cx)) + i, int(S(cy)), 255, 255, 250, a)
        blend_px(int(S(cx)) - i, int(S(cy)), 255, 255, 250, a)
        blend_px(int(S(cx)), int(S(cy)) + i, 255, 255, 250, a)
        blend_px(int(S(cx)), int(S(cy)) - i, 255, 255, 250, a)


def blanket():
    base = (243, 214, 196)
    dark = (226, 188, 166)
    lite = (252, 232, 214)
    fill_poly([(0, 1024), (0, 792), (1024, 772), (1024, 1024)], base)
    soft_disc(512, 800, 520, (255, 240, 220), 0.25, 1.8)
    for row in range(5):
        y = 818 + row * 46
        off = 32 if row % 2 else 0
        for x in range(-50 + off, 1070, 64):
            bezier((x, y), (x + 16, y + 24), (x + 32, y), 7, 7, dark, 0.34)
            bezier((x + 2, y - 3), (x + 16, y + 19), (x + 30, y - 3), 3, 3, lite, 0.4)
    thick_line(0, 792, 1024, 772, 10, 10, (255, 246, 230), 0.7)
    thick_line(0, 800, 1024, 780, 6, 6, dark, 0.35)


HEAD = (512, 468)
HEAD_RX = 332
HEAD_RY = 298
CREAM = (247, 227, 195)
CREAM_D = (232, 203, 164)
GINGER = (232, 155, 78)
GINGER_D = (205, 122, 52)
WHITE = (255, 250, 240)


def head_clip(x, y):
    u = (x - HEAD[0]) / HEAD_RX
    v = (y - HEAD[1]) / HEAD_RY
    return u * u + v * v <= 1.0


def ear(cx, cy, ang, flip):
    pts = []
    for i in range(21):
        t = i / 20
        x = cx + flip * (-95 + 190 * t)
        y = cy + 130 - 235 * math.sin(math.pi * t) ** 0.8
        pts.append((x, y))
    fill_poly(pts, GINGER)
    pts2 = []
    for i in range(21):
        t = i / 20
        x = cx + flip * (-58 + 116 * t)
        y = cy + 105 - 160 * math.sin(math.pi * t) ** 0.85
        pts2.append((x, y))
    fill_poly(pts2, (250, 183, 170))
    soft_disc(cx, cy + 40, 70, (255, 205, 195), 0.5, 2.0)


def fur_strokes(cx, cy, rx, ry, count, color, alpha, clip=None, outward=True):
    for _ in range(count):
        a = RNG.uniform(0, 2 * math.pi)
        rr = RNG.uniform(0.88, 1.0)
        x = cx + math.cos(a) * rx * rr
        y = cy + math.sin(a) * ry * rr
        ln = RNG.uniform(8, 20)
        dx = math.cos(a) * ln * (1.0 if outward else -1.0)
        dy = math.sin(a) * ln * (1.0 if outward else -1.0) + ln * 0.35
        thick_line(x, y, x + dx, y + dy, 2.6, 0.7, color, alpha, clip)


def cheek_fluff():
    for sgn in (-1, 1):
        for _ in range(80):
            t = RNG.random()
            a = math.pi * (0.55 + 0.5 * t) if sgn < 0 else math.pi * (-0.05 + 0.5 * t)
            x = 512 + math.cos(a) * HEAD_RX * RNG.uniform(0.92, 1.0)
            y = 468 + math.sin(a) * HEAD_RY * RNG.uniform(0.92, 1.0)
            ln = RNG.uniform(9, 20)
            thick_line(x, y, x + sgn * ln * 0.35, y + ln,
                       2.4, 0.7, (238, 214, 178), 0.35)
    for _ in range(140):
        x = RNG.uniform(250, 774)
        y = RNG.uniform(430, 700)
        if not head_clip(x, y):
            continue
        ln = RNG.uniform(8, 16)
        thick_line(x, y, x + RNG.uniform(-2, 2), y + ln,
                   1.8, 0.6, (238, 214, 178), 0.16, head_clip)


def cap_fur():
    for _ in range(90):
        x = RNG.uniform(310, 714)
        y = RNG.uniform(215, 320)
        if not head_clip(x, y):
            continue
        ln = RNG.uniform(8, 17)
        thick_line(x, y, x + RNG.uniform(-2, 2), y + ln,
                   2.0, 0.6, (216, 140, 70), 0.22, head_clip)


def cap_poly():
    pts = []
    for i in range(41):
        a = math.pi * (0.96 - 0.92 * i / 40)
        pts.append((512 + math.cos(a) * HEAD_RX * 0.995,
                    468 - math.sin(a) * HEAD_RY * 0.995))
    for i in range(40, -1, -1):
        t = i / 40
        x = 512 + (t - 0.5) * 2 * HEAD_RX * 0.94
        y = 404 - 46 * math.sin(math.pi * t) + 9 * math.sin(t * 21.0)
        pts.append((x, y))
    return pts


def stripes():
    for sx, ln in ((452, 74), (512, 88), (572, 74)):
        bezier((sx, 196), (sx + 4, 196 + ln * 0.5), (sx, 196 + ln),
               13, 5, GINGER_D, 0.5, head_clip)
    for sx, sy, ex, ey in ((262, 512, 318, 540), (762, 504, 706, 532),
                           (272, 568, 322, 588), (752, 560, 702, 580)):
        bezier((sx, sy), ((sx + ex) / 2, sy + 16), (ex, ey),
               7, 2.5, GINGER_D, 0.18, head_clip)


def eye(cx, cy, gaze_x, gaze_y):
    fill_ellipse(cx, cy, 68, 84, (70, 44, 30))
    x0 = int(S(cx - 64))
    x1 = int(S(cx + 64))
    y0 = int(S(cy - 80))
    y1 = int(S(cy + 80))
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            u = (x / SS - cx) / 64.0
            v = (y / SS - cy) / 80.0
            d2 = u * u + v * v
            if d2 > 1.0:
                continue
            d = math.sqrt(d2)
            if d < 0.45:
                k = d / 0.45
                r = 255 - 15 * k
                g = 215 - 47 * k
                b = 106 - 56 * k
            else:
                k = (d - 0.45) / 0.55
                r = 240 - 84 * k
                g = 168 - 84 * k
                b = 50 - 28 * k
            set_px(x, y, clamp(r), clamp(g), clamp(b))
    soft_disc(cx, cy + 46, 52, (255, 190, 90), 0.35, 1.8,
              in_ellipse(cx, cy, 64, 80))
    fill_ellipse(cx + gaze_x, cy + gaze_y, 30, 46, (24, 16, 12))
    soft_disc(cx + gaze_x - 15, cy + gaze_y - 24, 27, (255, 255, 255), 0.95, 1.4)
    fill_ellipse(cx + gaze_x - 15, cy + gaze_y - 24, 13, 13, (255, 255, 255))
    fill_ellipse(cx + gaze_x + 13, cy + gaze_y + 18, 6, 6, (255, 252, 240))
    bezier((cx - 60, cy - 16), (cx, cy - 88), (cx + 60, cy - 16),
           8, 8, (90, 55, 35), 0.9)
    bezier((cx - 56, cy + 36), (cx, cy + 80), (cx + 56, cy + 36),
           3.5, 3.5, (160, 110, 80), 0.45)
    outer = -1 if cx < 512 else 1
    thick_line(cx + outer * 56, cy - 38, cx + outer * 70, cy - 52,
               4.5, 1.2, (90, 55, 35), 0.8)


def nose_mouth():
    fill_poly([(484, 578), (540, 578), (512, 612)], (240, 130, 145))
    fill_ellipse(512, 584, 29, 13, (244, 141, 155))
    fill_ellipse(502, 580, 8, 4, (255, 205, 212))
    thick_line(512, 610, 512, 624, 4, 4, (190, 110, 115), 0.9)
    bezier((512, 624), (492, 640), (472, 628), 5, 4, (170, 95, 105), 0.95)
    bezier((512, 624), (532, 640), (552, 628), 5, 4, (170, 95, 105), 0.95)
    fill_ellipse(512, 646, 17, 12, (248, 150, 160))
    thick_line(512, 638, 512, 654, 3, 3, (225, 115, 130), 0.8)


def whiskers():
    for sgn in (-1, 1):
        for dy, ln, lift in ((0, 132, -20), (16, 148, 2), (32, 128, 22)):
            x0 = 512 + sgn * 52
            y0 = 600 + dy
            bezier((x0, y0), (x0 + sgn * ln * 0.5, y0 + lift * 0.4),
                   (x0 + sgn * ln, y0 + lift),
                   3.2, 0.7, (252, 250, 242), 0.75)


def paw_reach():
    soft_disc(735, 770, 175, (210, 160, 130), 0.30, 2.0)
    fill_rot_ellipse(745, 880, 105, 190, 0.22, CREAM)
    fill_ellipse(735, 748, 122, 108, CREAM)
    fill_ellipse(735, 730, 108, 88, (252, 238, 214))
    soft_disc(735, 800, 110, (232, 203, 164), 0.35, 2.0)
    for dx, dy, rx, ry in ((-72, -52, 22, 29), (-25, -68, 23, 30),
                           (25, -68, 23, 30), (72, -52, 22, 29)):
        fill_rot_ellipse(735 + dx, 748 + dy, rx, ry, dx * 0.004, (243, 158, 168))
        fill_rot_ellipse(735 + dx - 4, 748 + dy - 7, rx * 0.38, ry * 0.32,
                         dx * 0.004, (255, 205, 212))
    fill_ellipse(735, 784, 48, 38, (240, 150, 160))
    fill_ellipse(721, 771, 16, 9, (255, 205, 212))
    fur_strokes(735, 748, 122, 108, 46, CREAM_D, 0.4)


def paw_rest():
    fill_ellipse(298, 836, 118, 30, (216, 176, 148), 0.55)
    fill_rot_ellipse(298, 806, 102, 56, -0.08, CREAM)
    fill_rot_ellipse(298, 796, 92, 46, -0.08, (252, 238, 214))
    for dx in (-52, -18, 18, 52):
        fill_ellipse(298 + dx, 842, 20, 14, (252, 238, 214))
    for dx in (-35, 0, 35):
        bezier((298 + dx, 844), (298 + dx + 3, 826), (298 + dx, 810),
               4.5, 3, CREAM_D, 0.85)


def butterfly(cx, cy):
    fill_rot_ellipse(cx - 30, cy - 16, 34, 22, -0.6, (168, 156, 232))
    fill_rot_ellipse(cx + 30, cy - 16, 34, 22, 0.6, (168, 156, 232))
    fill_rot_ellipse(cx - 24, cy + 12, 24, 16, 0.5, (196, 186, 245))
    fill_rot_ellipse(cx + 24, cy + 12, 24, 16, -0.5, (196, 186, 245))
    fill_ellipse(cx - 36, cy - 20, 6, 6, (255, 255, 255))
    fill_ellipse(cx + 36, cy - 20, 6, 6, (255, 255, 255))
    fill_rot_ellipse(cx, cy, 7, 24, 0.0, (70, 58, 96))
    bezier((cx - 3, cy - 22), (cx - 16, cy - 38), (cx - 24, cy - 40),
           2.4, 1.2, (70, 58, 96), 0.9)
    bezier((cx + 3, cy - 22), (cx + 16, cy - 38), (cx + 24, cy - 40),
           2.4, 1.2, (70, 58, 96), 0.9)


def kitten():
    ear(302, 238, 0, -1)
    ear(722, 224, 0, 1)
    fill_ellipse(512, 760, 250, 150, CREAM)
    fill_ellipse(512, 468, HEAD_RX, HEAD_RY, CREAM)
    fill_ellipse(298, 556, 118, 148, CREAM)
    fill_ellipse(726, 548, 118, 148, CREAM)
    soft_disc(400, 350, 330, (255, 244, 218), 0.45, 1.7, head_clip)
    soft_disc(640, 620, 300, (226, 190, 150), 0.30, 2.0, head_clip)
    fill_poly(cap_poly(), GINGER, 0.92)
    soft_disc(512, 262, 240, GINGER, 0.5, 1.8, head_clip)
    soft_disc(420, 300, 200, (255, 205, 140), 0.30, 1.8, head_clip)
    cap_fur()
    fill_ellipse(512, 610, 190, 120, WHITE, 0.9)
    fill_ellipse(330, 540, 110, 130, (252, 238, 214), 0.8)
    fill_ellipse(694, 532, 110, 130, (252, 238, 214), 0.8)
    stripes()
    cheek_fluff()
    soft_disc(328, 592, 58, (248, 160, 160), 0.38, 2.0)
    soft_disc(696, 584, 58, (248, 160, 160), 0.38, 2.0)
    eye(398, 472, 8, -8)
    eye(626, 464, 8, -8)
    for tx, tl in ((498, 22), (512, 30), (526, 22)):
        thick_line(tx, 182, tx + (tx - 512) * 0.4, 182 - tl,
                   4.5, 1.0, GINGER, 0.9)
    nose_mouth()
    whiskers()
    soft_disc(746, 178, 60, (210, 170, 140), 0.25, 2.0)
    butterfly(742, 150)


def yarn_ball(cx, cy, rad):
    fill_ellipse(cx, cy + rad * 0.82, rad * 1.05, rad * 0.24,
                 (216, 176, 148), 0.5)
    fill_ellipse(cx, cy, rad, rad * 0.94, (244, 168, 178))
    soft_disc(cx - rad * 0.3, cy - rad * 0.35, rad * 0.8,
              (255, 210, 216), 0.6, 1.8)
    clip = in_ellipse(cx, cy, rad, rad * 0.94)
    for k, bend in ((-1.3, -12), (-0.1, 9), (1.2, -6)):
        bezier((cx - rad, cy + k * rad * 0.3),
               (cx + bend, cy + k * rad * 0.3 - rad * 0.34),
               (cx + rad, cy + k * rad * 0.3 + bend * 0.4),
               4.5, 4.5, (224, 128, 144), 0.65, clip)
    for k, bend in ((-0.7, 10), (0.9, -8)):
        bezier((cx + k * rad * 0.32, cy - rad),
               (cx + k * rad * 0.32 + rad * 0.3, cy + bend),
               (cx + k * rad * 0.32 - bend * 0.3, cy + rad),
               4.5, 4.5, (232, 146, 160), 0.38, clip)
    bezier((cx + rad * 0.7, cy + rad * 0.5), (cx + 130, cy + 62),
           (cx + 205, cy + 8), 5, 4, (224, 128, 144), 0.9)
    bezier((cx + 205, cy + 8), (cx + 245, cy - 22), (cx + 232, cy - 44),
           4, 3, (224, 128, 144), 0.85)


def render():
    gradient_bg()
    kitten()
    blanket()
    soft_disc(512, 790, 260, (205, 155, 125), 0.22, 2.0)
    yarn_ball(148, 916, 56)
    paw_rest()
    paw_reach()
    sparkle(150, 200, 16, 0.5)
    sparkle(905, 470, 13, 0.45)
    sparkle(860, 140, 11, 0.4)
    out = bytearray(1024 * 1024 * 3)
    for y in range(1024):
        for x in range(1024):
            r = g = b = 0
            for dy in (0, 1):
                base = ((y * SS + dy) * W + x * SS) * 3
                r += buf[base] + buf[base + 3]
                g += buf[base + 1] + buf[base + 4]
                b += buf[base + 2] + buf[base + 5]
            i = (y * 1024 + x) * 3
            out[i] = r // 4
            out[i + 1] = g // 4
            out[i + 2] = b // 4
    return bytes(out)


def png_bytes(rgb, w=1024, h=1024):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", comp) + chunk(b"IEND", b""))


def main():
    data = png_bytes(render())
    out = os.environ.get("ENTRY_OUT", "/output/entry.png")
    try:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as f:
            f.write(data)
    except OSError:
        with open("entry.png", "wb") as f:
            f.write(data)


if __name__ == "__main__":
    main()
