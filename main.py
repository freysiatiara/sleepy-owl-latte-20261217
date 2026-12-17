#!/usr/bin/env python3
"""A sleepy owl barista pours his first crooked-heart latte.

One original 1024x1024 picture drawn with only the Python standard
library: shapes are scanline-filled on a 2x supersampled canvas, then
box-downscaled for anti-aliasing and written as a PNG to
/output/entry.png. Deterministic: same bytes every run.
"""
import math
import os
import struct
import sys
import zlib

SS = 2
W = 1024 * SS


def C(hexs):
    return bytes((int(hexs[0:2], 16), int(hexs[2:4], 16), int(hexs[4:6], 16)))


INK = C("4a2c1a")        # warm dark outline
CREAM = C("fff3d9")
PAPER = C("f9edd2")


class Canvas:
    def __init__(self):
        self.rows = [bytearray(W * 3) for _ in range(W)]

    def span(self, y, x0, x1, col):
        if y < 0 or y >= W:
            return
        x0 = max(0, int(x0))
        x1 = min(W - 1, int(x1))
        if x1 < x0:
            return
        self.rows[y][x0 * 3:(x1 + 1) * 3] = col * (x1 - x0 + 1)

    def span_a(self, y, x0, x1, col, alpha):
        if y < 0 or y >= W:
            return
        x0 = max(0, int(x0))
        x1 = min(W - 1, int(x1))
        row = self.rows[y]
        ia = 1.0 - alpha
        for x in range(x0, x1 + 1):
            i = x * 3
            row[i] = int(row[i] * ia + col[0] * alpha)
            row[i + 1] = int(row[i + 1] * ia + col[1] * alpha)
            row[i + 2] = int(row[i + 2] * ia + col[2] * alpha)

    def vgrad(self, y0, y1, top, bot, x0=0, x1=1024):
        for y in range(int(y0 * SS), int(y1 * SS)):
            t = (y / SS - y0) / max(1.0, y1 - y0)
            col = bytes(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self.span(y, x0 * SS, x1 * SS - 1, col)

    def rect(self, x, y, w, h, col):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x * SS, (x + w) * SS - 1, col)

    def ellipse(self, cx, cy, rx, ry, col, rot=0.0, alpha=None):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        cr, sr = math.cos(rot), math.sin(rot)
        ext = math.sqrt((rx * cr) ** 2 + (ry * sr) ** 2)
        exty = math.sqrt((rx * sr) ** 2 + (ry * cr) ** 2)
        for y in range(int(cy - exty), int(cy + exty) + 1):
            dy = y - cy
            a = (cr / rx) ** 2 + (sr / ry) ** 2
            b = 2 * dy * sr * cr * (1 / rx ** 2 - 1 / ry ** 2)
            c = (dy * sr / rx) ** 2 + (dy * cr / ry) ** 2 - 1
            disc = b * b - 4 * a * c
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            x0 = cx + (-b - sq) / (2 * a)
            x1 = cx + (-b + sq) / (2 * a)
            if alpha is None:
                self.span(y, x0, x1, col)
            else:
                self.span_a(y, x0, x1, col, alpha)

    def circle(self, cx, cy, r, col, alpha=None):
        self.ellipse(cx, cy, r, r, col, 0.0, alpha)

    def poly(self, pts, col, alpha=None):
        p = [(x * SS, y * SS) for x, y in pts]
        ys = [q[1] for q in p]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            n = len(p)
            for i in range(n):
                x0, y0 = p[i]
                x1, y1 = p[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                if alpha is None:
                    self.span(y, xs[i], xs[i + 1], col)
                else:
                    self.span_a(y, xs[i], xs[i + 1], col, alpha)

    def stroke(self, pts, width, col, closed=False, alpha=None):
        seq = list(pts) + ([pts[0]] if closed else [])
        r = width / 2.0
        for i in range(len(seq) - 1):
            x0, y0 = seq[i]
            x1, y1 = seq[i + 1]
            steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / 2.0))
            for s in range(steps + 1):
                t = s / steps
                self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, col, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, col, rot=0.0, alpha=None):
        pts = []
        steps = max(8, int(abs(a1 - a0) * 40))
        cr, sr = math.cos(rot), math.sin(rot)
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        self.stroke(pts, width, col, alpha=alpha)


def bez(p0, p1, p2, p3, n=28):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] +
                    3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] +
                    3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return pts


def heart_pts(cx, cy, size, rot=0.0, squash=1.0):
    """Lopsided heart: the left lobe is fat, the right lobe is a runt."""
    pts = []
    cr, sr = math.cos(rot), math.sin(rot)
    for i in range(90):
        t = 2 * math.pi * i / 90
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t) -
             2 * math.cos(3 * t) - math.cos(4 * t))
        if x < 0:
            x *= 1.38
            y += 1.6
        else:
            x *= 0.60
            y -= 2.4
        x *= size / 16.0
        y = -y * size / 16.0 * squash
        pts.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    return pts


def draw_room(cv):
    # Warm morning wall, lighter at the top.
    cv.vgrad(0, 830, C("fbe8c4"), C("f3cf9d"))
    # Faint wall stripes, storybook wallpaper.
    for x in range(24, 1024, 86):
        cv.rect(x, 0, 26, 830, C("f7dcb0"))
    # Arched dawn window, upper left behind the owl.
    wx, wy, ww, wh = 58, 66, 300, 430
    arch = [(wx, wy + wh), (wx, wy + 130)]
    arch += [(wx + ww / 2 + (ww / 2) * math.cos(a),
              wy + 130 + 130 * math.sin(a))
             for a in [math.pi + i * math.pi / 24 for i in range(25)]]
    arch += [(wx + ww, wy + wh)]
    cv.poly([(x + 10, y + 8) for x, y in arch], C("d9a868"), alpha=0.45)
    cv.poly(arch, C("8a5a3b"))
    inner = [(x + (14 if x == wx else -14 if x == wx + ww else 0),
              y - (14 if y == wy + wh else 0)) for x, y in arch]
    cv.poly(inner, C("ffd9a0"))
    # Dawn sky bands, kept inside the frame's straight sides.
    cv.rect(wx + 16, wy + 150, ww - 32, 110, C("ffc98f"))
    cv.rect(wx + 16, wy + 260, ww - 32, 90, C("ffb27d"))
    cv.circle(wx + 96, wy + 238, 44, C("fff0bc"))
    cv.circle(wx + 96, wy + 238, 33, C("ffe08a"))
    # Rolling hills as bounded shapes + a tiny distant roofline.
    hill = [(wx + 16, wy + 416), (wx + 16, wy + 368)]
    hill += bez((wx + 16, wy + 368), (wx + 110, wy + 322),
                (wx + 190, wy + 392), (wx + ww - 16, wy + 352), 20)
    hill += [(wx + ww - 16, wy + 416)]
    cv.poly(hill, C("b7c48d"))
    hill2 = [(wx + 16, wy + 416), (wx + 16, wy + 392)]
    hill2 += bez((wx + 16, wy + 392), (wx + 140, wy + 356),
                 (wx + 220, wy + 404), (wx + ww - 16, wy + 384), 20)
    hill2 += [(wx + ww - 16, wy + 416)]
    cv.poly(hill2, C("9db377"))
    cv.poly([(wx + 196, wy + 352), (wx + 232, wy + 326), (wx + 268, wy + 352)],
            C("a9603c"))
    cv.rect(wx + 206, wy + 352, 52, 38, C("f6e3bd"))
    # Window mullions.
    cv.rect(wx + ww / 2 - 7, wy + 26, 14, wh - 40, C("8a5a3b"))
    cv.rect(wx + 14, wy + 262, ww - 28, 14, C("8a5a3b"))
    cv.rect(wx - 12, wy + wh, ww + 24, 22, C("a9713f"))
    cv.rect(wx - 12, wy + wh, ww + 24, 7, C("c98d52"))
    # Small plant on the sill.
    cv.poly([(wx + 232, wy + wh - 6), (wx + 282, wy + wh - 6),
             (wx + 274, wy + wh - 52), (wx + 240, wy + wh - 52)], C("c96f4a"))
    for dx, dy, r in [(-16, -78, 24), (14, -92, 28), (38, -70, 20)]:
        cv.ellipse(wx + 257 + dx, wy + wh + dy, r, r * 0.72, C("7fa06a"),
                   rot=dx / 60.0)
    # Hanging lamp, top right, with a soft glow.
    cv.ellipse(856, 196, 190, 150, C("ffdf9e"), alpha=0.35)
    cv.ellipse(856, 196, 120, 96, C("ffe9b8"), alpha=0.35)
    cv.rect(850, 0, 10, 118, C("6f452c"))
    cv.poly([(782, 196), (930, 196), (884, 112), (828, 112)], C("c96f4a"))
    cv.poly([(782, 196), (930, 196), (918, 214), (794, 214)], C("a9552f"))
    cv.circle(856, 204, 24, C("fff3c4"))
    cv.circle(856, 204, 15, C("ffe9a3"))
    # Wall shelf with two spare cups and a bean jar, kept quiet.
    cv.rect(612, 168, 196, 16, C("a9713f"))
    cv.rect(612, 168, 196, 5, C("c98d52"))
    for cx, col in [(652, "7fa08a"), (712, "d98a68")]:
        cv.poly([(cx - 26, 168), (cx + 26, 168), (cx + 20, 126),
                 (cx - 20, 126)], C(col))
        cv.arc(cx + 30, 146, 14, 16, -1.2, 1.2, 8, C(col))
    cv.rect(752, 104, 44, 64, C("e8d9b8"))
    cv.rect(748, 94, 52, 14, C("8a5a3b"))
    for bx, by in [(764, 128), (782, 140), (766, 152), (784, 120)]:
        cv.ellipse(bx, by, 7, 5, C("6f452c"), rot=0.6)
    # Bunting across the top, small and cheerful.
    rope = bez((330, 26), (520, 92), (700, 84), (1010, 18), 40)
    cv.stroke(rope, 5, C("a9713f"))
    cols = ["d98a68", "7fa08a", "e9b44c", "c96f4a", "8fb3a8"]
    for i in range(9):
        t = 0.06 + i * 0.11
        idx = min(39, int(t * 40))
        x, y = rope[idx]
        cv.poly([(x - 24, y + 2), (x + 24, y + 2), (x, y + 52)],
                C(cols[i % len(cols)]))


def draw_counter(cv):
    # Counter top with a lit front edge, then the wooden front.
    cv.poly([(0, 806), (1024, 806), (1024, 852), (0, 852)], C("c98d52"))
    cv.poly([(0, 806), (1024, 806), (1024, 822), (0, 822)], C("e0aa6b"))
    cv.vgrad(852, 1024, C("a9713f"), C("8a5a34"))
    for x in range(64, 1024, 128):
        cv.rect(x, 856, 6, 168, C("7d4f2a"))
    cv.rect(0, 846, 1024, 8, C("7d4f2a"))
    # Soft shadows where owl and mug sit.
    cv.ellipse(352, 828, 238, 34, C("7d4f2a"), alpha=0.35)
    cv.ellipse(706, 846, 262, 38, C("7d4f2a"), alpha=0.38)
    # A folded cloth and scattered coffee beans on the counter.
    cv.poly([(52, 812), (196, 812), (216, 842), (36, 842)], C("8fb3a8"))
    cv.poly([(52, 812), (196, 812), (204, 826), (44, 826)], C("a8c8bc"))
    for bx, by, r in [(250, 842, 0.5), (286, 856, 1.1), (932, 838, 0.3),
                      (966, 856, 0.9), (900, 862, 1.4)]:
        cv.ellipse(bx, by, 13, 9, C("5d3a22"), rot=r)
        cv.stroke([(bx - 9 * math.cos(r), by - 9 * math.sin(r)),
                   (bx + 9 * math.cos(r), by + 9 * math.sin(r))],
                  3, C("3f2716"))


def draw_owl(cv):
    brown, dark, light = C("96613c"), C("6f452c"), C("b57f4e")
    # Ruffled ear tufts: uneven spikes, one flopped over.
    cv.poly([(196, 300), (168, 176), (238, 238), (252, 150), (300, 246),
             (330, 196), (336, 292)], INK)
    cv.poly([(204, 292), (184, 196), (240, 248), (258, 172), (300, 254),
             (326, 216), (328, 288)], brown)
    cv.poly([(470, 252), (520, 158), (540, 252), (596, 196), (566, 300),
             (500, 312)], INK)
    cv.poly([(478, 254), (518, 182), (532, 256), (578, 220), (556, 292),
             (502, 300)], brown)
    # One stray feather sticking out sideways, still ruffled from sleep.
    cv.ellipse(138, 430, 58, 20, dark, rot=-0.55)
    cv.ellipse(142, 426, 48, 14, light, rot=-0.55)
    cv.stroke([(104, 452), (176, 404)], 5, INK)
    # Round body, tilted a touch toward the mug he is watching.
    cv.ellipse(362, 512, 234, 294, INK, rot=0.05)
    cv.ellipse(362, 512, 224, 284, brown, rot=0.05)
    cv.ellipse(300, 420, 150, 210, light, rot=0.25, alpha=0.45)
    # Scalloped feather rows down both sides.
    for row in range(5):
        y = 470 + row * 62
        cv.arc(196, y, 44, 30, 0.15 * math.pi, 0.95 * math.pi, 7, dark,
               alpha=0.55)
        cv.arc(528, y + 8, 42, 28, 0.05 * math.pi, 0.85 * math.pi, 7, dark,
               alpha=0.55)
    # Cream facial disc, heart-shaped with a dip between the eyes.
    cv.ellipse(362, 398, 172, 148, INK, rot=0.04)
    cv.ellipse(362, 398, 163, 139, PAPER, rot=0.04)
    cv.ellipse(288, 372, 92, 96, CREAM)
    cv.ellipse(438, 378, 92, 96, CREAM)
    cv.poly([(330, 286), (362, 332), (394, 286), (394, 262), (330, 262)],
            brown)
    # Cheek blush.
    cv.ellipse(232, 486, 40, 24, C("f2a488"), alpha=0.65)
    cv.ellipse(496, 492, 40, 24, C("f2a488"), alpha=0.65)
    # Left eye (viewer's left): heavy lid, half-shut, pupil peeking out.
    cv.ellipse(284, 402, 56, 62, INK)
    cv.ellipse(284, 402, 50, 56, C("fffaf0"))
    cv.ellipse(296, 424, 30, 32, C("d98a2b"))
    cv.ellipse(300, 428, 17, 19, C("2e1a0e"))
    cv.circle(306, 418, 6, C("ffffff"))
    # Heavy lid: the eye's top half plus a sagging lower edge.
    lid = [(284 + 52 * math.cos(a), 402 + 58 * math.sin(a))
           for a in [math.pi + i * math.pi / 20 for i in range(21)]]
    lid += bez((336, 402), (316, 436), (252, 436), (232, 402), 16)[1:]
    cv.poly(lid, C("a9713f"))
    cv.stroke(bez((336, 402), (316, 436), (252, 436), (232, 402), 16),
              8, INK)
    for dx in (-34, -10, 16):
        cv.stroke([(284 + dx, 428), (280 + dx, 446)], 7, INK)
    cv.arc(284, 392, 34, 30, 1.15 * math.pi, 1.85 * math.pi, 5,
           C("8a5a34"), alpha=0.7)
    # Right eye: wide open, staring down at the heart he is pouring.
    cv.ellipse(442, 408, 58, 64, INK)
    cv.ellipse(442, 408, 52, 58, C("fffaf0"))
    cv.ellipse(456, 428, 33, 35, C("d98a2b"))
    cv.ellipse(460, 432, 19, 21, C("2e1a0e"))
    cv.circle(468, 420, 7, C("ffffff"))
    cv.circle(450, 444, 4, C("ffffff"))
    cv.arc(442, 408, 56, 62, 1.08 * math.pi, 1.92 * math.pi, 9, INK)
    for dx in (30, 48):
        cv.stroke([(442 + dx, 362), (452 + dx, 346)], 7, INK)
    # Brows: one drooping with sleep, one up in earnest concentration.
    cv.arc(284, 330, 52, 26, 1.15 * math.pi, 1.85 * math.pi, 10, dark)
    cv.arc(442, 322, 54, 28, 1.12 * math.pi, 1.88 * math.pi, 10, dark)
    # Tiny tongue tip of concentration at the beak's corner.
    cv.ellipse(398, 508, 17, 11, C("e88a7a"), rot=0.5)
    # Beak.
    cv.poly([(330, 478), (394, 478), (362, 524)], INK)
    cv.poly([(337, 480), (387, 480), (362, 516)], C("e8933a"))
    cv.poly([(348, 514), (376, 514), (362, 532)], C("c96f2a"))
    # Foam moustache from an earlier taste, plus one drip.
    for fx, fy, fr in [(318, 492, 17), (336, 504, 14), (404, 492, 17),
                       (388, 506, 13), (362, 540, 9)]:
        cv.circle(fx, fy, fr, C("fffaf0"))
    cv.ellipse(362, 528, 8, 15, C("fffaf0"))
    # Cream belly showing at the apron's sides.
    cv.ellipse(362, 688, 158, 150, C("f6e7c8"))
    for row in range(3):
        for colx in range(4):
            cv.arc(282 + colx * 54, 640 + row * 48, 24, 15,
                   0.1 * math.pi, 0.9 * math.pi, 5, C("dcbd8d"))
    # Cafe apron: sage bib, cream trim, neck strap, pocket, milk splat.
    # Neck straps run from the bib's top corners up beside his cheeks.
    for sx, mx, ex in [(306, 262, 246), (420, 464, 480)]:
        strap = bez((sx, 562), (mx, 534), (ex, 516), (ex, 478), 16)
        cv.stroke(strap, 17, INK)
        cv.stroke(strap, 11, C("7fa08a"))
    apron = [(282, 556), (444, 556), (492, 796), (470, 822), (254, 822),
             (232, 796)]
    cv.poly(apron, INK)
    cv.poly([(290, 564), (436, 564), (482, 790), (462, 812), (262, 812),
             (242, 790)], C("7fa08a"))
    cv.poly([(290, 564), (436, 564), (444, 610), (282, 610)], C("8fb39a"))
    cv.stroke([(262, 800), (462, 800)], 8, CREAM)
    # Waist bow peeking at his left side.
    cv.ellipse(222, 664, 34, 20, C("5f826c"), rot=-0.5)
    cv.ellipse(228, 700, 30, 18, C("5f826c"), rot=0.6)
    cv.circle(244, 682, 13, C("4d6d59"))
    # Pocket with a neat little stitched heart (the one he meant to pour).
    cv.poly([(312, 690), (414, 690), (406, 772), (320, 772)], C("6d917b"))
    cv.stroke([(312, 690), (414, 690), (406, 772), (320, 772)], 6, CREAM,
              closed=True)
    cv.poly(heart_pts(363, 728, 30, rot=0.0, squash=0.95), C("e8a0a0"))
    # Milk splat on the apron from the wobbly pour.
    for fx, fy, fr in [(452, 640, 13), (468, 658, 8), (440, 664, 7),
                       (276, 736, 9)]:
        cv.circle(fx, fy, fr, C("fffaf0"), alpha=0.92)
    # Left wing resting on the counter, feather tips fanned.
    cv.ellipse(188, 640, 62, 148, INK, rot=0.32)
    cv.ellipse(188, 640, 54, 140, dark, rot=0.32)
    for i in range(4):
        cv.arc(168 + i * 16, 560 + i * 52, 34, 52, 0.2 * math.pi,
               0.95 * math.pi, 6, C("54341f"), alpha=0.7)
    # Feet peeking out under the apron onto the counter.
    for fx in (286, 428):
        for toe in (-26, 0, 26):
            cv.ellipse(fx + toe, 826, 17, 12, C("e8933a"), rot=toe / 90.0)
    # The right wing is drawn with the pitcher, over the mug's rim.


def draw_pitcher_and_stream(cv):
    steel, steel_d, steel_l = C("cfd6d4"), C("9aa5a2"), C("eef2f0")
    # Right wing stretched over the mug to the pitcher, trembling.
    wing = bez((500, 552), (584, 470), (664, 420), (724, 398), 26)
    cv.stroke(wing, 86, INK)
    cv.stroke(wing, 74, C("6f452c"))
    wing2 = bez((506, 568), (588, 488), (664, 438), (720, 414), 26)
    cv.stroke(wing2, 38, C("96613c"))
    for i in range(3):
        cv.arc(566 + i * 48, 486 - i * 32, 30, 20, 0.1 * math.pi,
               0.9 * math.pi, 6, C("54341f"), alpha=0.65)
    for mx, my in [(624, 404), (664, 378), (588, 438)]:
        cv.arc(mx, my, 26, 18, 1.15 * math.pi, 1.8 * math.pi, 6, INK,
               alpha=0.55)
    # Wobbly milk stream from the spout tip down into the latte.
    stream = []
    for i in range(41):
        t = i / 40
        x = 566 + 72 * t + 12 * math.sin(t * 9.0) * (1 - t * 0.4)
        y = 462 + 136 * t
        stream.append((x, y))
    cv.stroke(stream, 17, C("e8d9b8"))
    cv.stroke(stream, 11, C("fffaf0"))
    for dx, dy in [(-24, 64), (34, 98), (-14, 122)]:
        cv.circle(586 + dx, 462 + dy, 7, C("fffaf0"))
    # Steel milk pitcher, tilted hard toward the mug.
    body = [(586, 372), (700, 318), (756, 420), (724, 512), (628, 524),
            (578, 452)]
    cv.poly([(x + 4, y + 5) for x, y in body], INK)
    cv.poly(body, steel)
    cv.poly([(586, 372), (648, 344), (640, 520), (628, 524), (578, 452)],
            steel_l)
    cv.poly([(700, 318), (756, 420), (724, 512), (688, 518), (692, 360)],
            steel_d)
    # Spout lip and the milk surface inside.
    cv.poly([(578, 452), (586, 372), (548, 404), (560, 462)], steel_d)
    cv.ellipse(646, 352, 66, 30, INK, rot=-0.42)
    cv.ellipse(646, 352, 59, 24, C("fffaf0"), rot=-0.42)
    cv.ellipse(626, 362, 30, 11, C("f3e3c2"), rot=-0.42)
    # Handle, gripped by the wing tip drawn earlier.
    cv.arc(752, 416, 44, 62, -1.25, 1.35, 26, INK)
    cv.arc(752, 416, 44, 62, -1.25, 1.35, 17, steel_d)
    # Feather fingers curled over the handle.
    for i, (fx, fy) in enumerate([(738, 372), (762, 398), (770, 428)]):
        cv.ellipse(fx, fy, 27, 16, INK, rot=0.7 - i * 0.35)
        cv.ellipse(fx, fy, 22, 12, C("96613c"), rot=0.7 - i * 0.35)
    # A bead of sweat flying off with the effort.
    cv.poly([(548, 300), (566, 336), (530, 336)], C("9fd4e8"))
    cv.circle(548, 334, 17, C("9fd4e8"))
    cv.circle(542, 328, 6, C("e6f6fc"))


def draw_mug(cv):
    coral, coral_d, coral_l = C("d96a4e"), C("b44f34"), C("eda07e")
    cx, rim_y, rx, ry = 706, 602, 242, 76
    # Handle behind the body, right side.
    cv.arc(cx + rx + 6, 716, 66, 92, -1.35, 1.35, 54, INK)
    cv.arc(cx + rx + 6, 716, 66, 92, -1.35, 1.35, 42, coral_d)
    cv.arc(cx + rx + 6, 716, 66, 92, -1.1, 1.1, 20, coral)
    # Mug body: tapered, rounded bottom, foreground-huge.
    left = bez((cx - rx, rim_y), (cx - rx + 6, 760), (cx - rx + 60, 872),
               (cx - 120, 892), 24)
    right = bez((cx + 120, 892), (cx + rx - 60, 872), (cx + rx - 6, 760),
                (cx + rx, rim_y), 24)
    body = left + right
    cv.poly([(x + 5, y + 6) for x, y in body], INK)
    cv.poly(body, coral)
    # Glazed highlight band and a cream stripe near the base.
    hl = bez((cx - rx + 44, rim_y + 40), (cx - rx + 52, 740),
             (cx - rx + 96, 838), (cx - 96, 862), 24)
    cv.stroke(hl, 34, coral_l, alpha=0.75)
    cv.arc(cx, 838, rx - 66, 44, 0.12 * math.pi, 0.88 * math.pi, 16, CREAM)
    # A milk drip running down the front.
    drip = bez((cx - 168, rim_y + 26), (cx - 176, 690), (cx - 160, 742),
               (cx - 166, 786), 20)
    cv.stroke(drip, 15, C("fffaf0"))
    cv.circle(cx - 166, 792, 11, C("fffaf0"))
    # Rim and latte surface, tilted up so the art faces the viewer.
    cv.ellipse(cx, rim_y, rx, ry, INK)
    cv.ellipse(cx, rim_y, rx - 9, ry - 8, coral_l)
    cv.ellipse(cx, rim_y, rx - 30, ry - 20, C("8a5a34"))
    cv.ellipse(cx, rim_y, rx - 38, ry - 25, C("a9713f"))
    # Crema swirls in the coffee.
    for sx, sy, sr in [(-140, -18, 44), (150, 16, 52), (-60, 30, 38),
                       (96, -30, 34)]:
        cv.arc(cx + sx, rim_y + sy, sr, sr * 0.34, 0.1 * math.pi,
               1.15 * math.pi, 9, C("c98d52"), alpha=0.8)
    # THE crooked heart: one fat lobe, one runt, leaning like it is
    # about to slide off the latte. Layered foam, darkest outline last
    # so the gag reads at a glance.
    cv.poly(heart_pts(cx + 48, rim_y - 8, 110, rot=-0.20, squash=0.56),
            C("8a5a34"))
    cv.poly(heart_pts(cx + 44, rim_y - 12, 104, rot=-0.20, squash=0.56),
            C("fff6e0"))
    cv.poly(heart_pts(cx + 34, rim_y - 12, 76, rot=-0.20, squash=0.56),
            C("f7e3ba"))
    cv.poly(heart_pts(cx + 26, rim_y - 12, 48, rot=-0.20, squash=0.56),
            C("fffaf0"))
    # Foam splashes where the wobbly stream lands.
    for fx, fy, fr in [(cx - 84, rim_y - 6, 13), (cx - 108, rim_y + 12, 9),
                       (cx - 58, rim_y + 16, 8), (cx - 92, rim_y - 26, 7)]:
        cv.circle(fx, fy, fr, C("fffaf0"))
    # Sparkles of misplaced pride around the heart.
    for sx, sy, sr in [(cx - 196, rim_y - 74, 17), (cx + 208, rim_y - 58, 14),
                       (cx + 168, rim_y + 66, 12)]:
        cv.poly([(sx, sy - sr), (sx + sr * 0.28, sy - sr * 0.28),
                 (sx + sr, sy), (sx + sr * 0.28, sy + sr * 0.28),
                 (sx, sy + sr), (sx - sr * 0.28, sy + sr * 0.28),
                 (sx - sr, sy), (sx - sr * 0.28, sy - sr * 0.28)],
                C("e9b44c"))


def draw_steam_and_zzz(cv):
    # Two steam curls rising off the latte.
    for sx, phase in [(560, 0.0), (848, 1.6)]:
        pts = []
        for i in range(31):
            t = i / 30
            pts.append((sx + 26 * math.sin(t * 5.2 + phase) * t,
                        548 - 128 * t))
        cv.stroke(pts, 13, C("ffffff"), alpha=0.55)
        cv.stroke(pts, 7, C("ffffff"), alpha=0.75)
    # Sleepy Z's drifting from the half-shut side of his head.
    for zx, zy, zs in [(522, 306, 26), (562, 248, 34), (606, 182, 44)]:
        cv.stroke([(zx - zs / 2, zy - zs / 2), (zx + zs / 2, zy - zs / 2),
                   (zx - zs / 2, zy + zs / 2), (zx + zs / 2, zy + zs / 2)],
                  11, C("7a5a8c"), alpha=0.85)


def grain(cv):
    # Deterministic paper grain, seeded LCG, very light.
    seed = 20261217
    for _ in range(1300):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        y = seed % 1024
        col = C("ffffff") if seed % 2 else C("8a5a34")
        cv.circle(x, y, 1.3, col, alpha=0.06)


def render():
    cv = Canvas()
    draw_room(cv)
    draw_counter(cv)
    draw_owl(cv)
    draw_mug(cv)
    draw_pitcher_and_stream(cv)
    draw_steam_and_zzz(cv)
    grain(cv)
    return cv


def downscale_png(cv):
    raw = bytearray()
    for y in range(1024):
        raw.append(0)
        r0, r1 = cv.rows[2 * y], cv.rows[2 * y + 1]
        for x in range(1024):
            i = 6 * x
            raw.append((r0[i] + r0[i + 3] + r1[i] + r1[i + 3] + 2) >> 2)
            raw.append((r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4] + 2) >> 2)
            raw.append((r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5] + 2) >> 2)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else (
        "/output/entry.png" if os.path.isdir("/output") else "entry.png")
    parent = os.path.dirname(os.path.abspath(out))
    os.makedirs(parent, exist_ok=True)
    with open(out, "wb") as fh:
        fh.write(downscale_png(render()))


if __name__ == "__main__":
    main()
