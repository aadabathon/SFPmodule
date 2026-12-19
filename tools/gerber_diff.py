#!/usr/bin/env python3
"""
gerber_diff.py -- compare two Gerber + Excellon fab output sets layer by layer.

Written to check the KiCad port of the mk2 carrier against Altium's Aug 28 outputs, and
reusable for mk3 vs mk2. Needs numpy and Pillow: KiCad's bundled python.exe has both.

  "C:/Program Files/KiCad/9.0/bin/python.exe" tools/gerber_diff.py REF TEST [--res 0.01] [--png DIR]

REF and TEST are output folders (Altium "Project Outputs" with Gerber/ + NC Drill/, or one
flat folder as kicad-cli writes it). Layers pair up by Protel extension (GTL, G1, G2, GBL,
GTS, GBS, GTO, GBO, GTP, GBP); .GM / .GM1 / .GKO is the outline. Coordinates must already
share an origin (export KiCad with the drill/place origin on Altium's).

Per layer:
  - flashes: every REF flash matched to a TEST flash at the same spot (--tol) and size
  - outline: segment endpoints (1 um)
  - raster XOR at --res mm/px: area only in REF / only in TEST, then again with features
    narrower than --sliver removed (rendering noise); remaining differences are grouped into
    clusters and listed with their bounding boxes, in REF Gerber coordinates (mm)
Drill: hits matched per diameter (diameters equal within 0.005 mm, like jlc_package.py).
"""
import argparse
import math
import os
import re
import sys
from collections import Counter, defaultdict

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jlc_package import DIA_MATCH, GERBER_EXT, Drill, collect_dir  # noqa: E402

OUTLINE_EXTS = ('GM', 'GM1', 'GKO')
ORDER = ['OUTLINE', 'GTL', 'G1', 'G2', 'G3', 'G4', 'GBL', 'GTS', 'GBS', 'GTP', 'GBP', 'GTO', 'GBO']


# --------------------------------------------------------------------------- Gerber interpreter

def _rot(pts, deg):
    if not deg:
        return pts
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(x * c - y * s, x * s + y * c) for x, y in pts]


def _rect(w, h, cx=0.0, cy=0.0):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def _eval(expr, var):
    e = re.sub(r'\$(\d+)', lambda m: repr(var.get(int(m.group(1)), 0.0)), expr.strip()).replace('x', '*').replace('X', '*')
    if not re.fullmatch(r'[0-9.eE+\-*/() ]*', e):
        raise ValueError(f'bad macro expression {expr!r}')
    return float(eval(e, {'__builtins__': {}})) if e.strip() else 0.0


class Aperture:
    """Shape as a list of (exposure, 'circle', (cx, cy, r)) / (exposure, 'poly', pts), in mm."""

    def __init__(self, kind, shapes, stroke_r=None, rect=None):
        self.kind, self.shapes, self.stroke_r, self.rect = kind, shapes, stroke_r, rect
        xs, ys = [], []
        for exp, k, d in shapes:
            if not exp:
                continue
            if k == 'circle':
                xs += [d[0] - d[2], d[0] + d[2]]
                ys += [d[1] - d[2], d[1] + d[2]]
            else:
                xs += [p[0] for p in d]
                ys += [p[1] for p in d]
        self.size = (round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)) if xs else (0.0, 0.0)


def make_std_aperture(code, params):
    p = [float(v) for v in params if v != '']
    hole = None
    if code == 'C':
        r = p[0] / 2
        shapes = [(1, 'circle', (0.0, 0.0, r))]
        hole = p[1] if len(p) > 1 else None
        ap = Aperture('C', shapes, stroke_r=r)
    elif code == 'R':
        shapes = [(1, 'poly', _rect(p[0], p[1]))]
        hole = p[2] if len(p) > 2 else None
        ap = Aperture('R', shapes, rect=(p[0], p[1]))
    elif code == 'O':
        w, h = p[0], p[1]
        r = min(w, h) / 2
        if w >= h:
            shapes = [(1, 'poly', _rect(w - h, h)), (1, 'circle', (-(w - h) / 2, 0, r)), (1, 'circle', ((w - h) / 2, 0, r))]
        else:
            shapes = [(1, 'poly', _rect(w, h - w)), (1, 'circle', (0, -(h - w) / 2, r)), (1, 'circle', (0, (h - w) / 2, r))]
        hole = p[2] if len(p) > 2 else None
        ap = Aperture('O', shapes)
    elif code == 'P':
        od, n = p[0], int(p[1])
        rot = p[2] if len(p) > 2 else 0.0
        pts = [(od / 2 * math.cos(math.radians(rot + 360 * k / n)), od / 2 * math.sin(math.radians(rot + 360 * k / n))) for k in range(n)]
        hole = p[3] if len(p) > 3 else None
        ap = Aperture('P', [(1, 'poly', pts)])
    else:
        raise ValueError(code)
    if hole:
        ap.shapes.append((0, 'circle', (0.0, 0.0, hole / 2)))
    return ap


def make_macro_aperture(name, body, params):
    var = {i + 1: float(v) for i, v in enumerate(params) if v != ''}
    shapes = []
    for prim in body:
        prim = prim.strip()
        if not prim or prim.startswith('0'):
            continue
        m = re.match(r'^\$(\d+)\s*=\s*(.+)$', prim)
        if m:
            var[int(m.group(1))] = _eval(m.group(2), var)
            continue
        a = [_eval(t, var) for t in prim.split(',')]
        code, exp = int(a[0]), int(a[1])
        if code == 1:
            cx, cy = (a[3], a[4]) if len(a) > 4 else (0.0, 0.0)
            rot = a[5] if len(a) > 5 else 0.0
            (cx, cy), = _rot([(cx, cy)], rot)
            shapes.append((exp, 'circle', (cx, cy, a[2] / 2)))
        elif code == 4:
            n = int(a[2])
            pts = [(a[3 + 2 * k], a[4 + 2 * k]) for k in range(n + 1)]
            shapes.append((exp, 'poly', _rot(pts, a[3 + 2 * (n + 1)] if len(a) > 3 + 2 * (n + 1) else 0.0)))
        elif code == 5:
            n, cx, cy, d = int(a[2]), a[3], a[4], a[5]
            rot = a[6] if len(a) > 6 else 0.0
            pts = [(cx + d / 2 * math.cos(2 * math.pi * k / n), cy + d / 2 * math.sin(2 * math.pi * k / n)) for k in range(n)]
            shapes.append((exp, 'poly', _rot(pts, rot)))
        elif code in (2, 20):
            w, x1, y1, x2, y2, rot = a[2:8]
            ang = math.atan2(y2 - y1, x2 - x1)
            nx, ny = -math.sin(ang) * w / 2, math.cos(ang) * w / 2
            shapes.append((exp, 'poly', _rot([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], rot)))
        elif code == 21:
            w, h, cx, cy, rot = a[2:7]
            shapes.append((exp, 'poly', _rot(_rect(w, h, cx, cy), rot)))
        else:
            raise ValueError(f'macro {name}: primitive {code} not supported')
    return Aperture('M:' + name, shapes)


def arc_points(p0, p1, c, cw, step):
    r = math.hypot(p0[0] - c[0], p0[1] - c[1])
    a0 = math.atan2(p0[1] - c[1], p0[0] - c[0])
    a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
    sweep = ((a0 - a1) if cw else (a1 - a0)) % (2 * math.pi)
    if sweep < 1e-9:
        sweep = 2 * math.pi
    if cw:
        sweep = -sweep
    n = max(2, int(abs(sweep) * r / step) + 1)
    return [(c[0] + r * math.cos(a0 + sweep * k / n), c[1] + r * math.sin(a0 + sweep * k / n)) for k in range(n + 1)]


class GerberFile:
    """Sequential RS-274X interpreter. self.ops: ('flash', ap, (x, y), dark) / ('stroke', ap, pts, dark)
    / ('region', [contour pts...], dark); self.segs: raw linear/arc draws for outline matching."""

    WORD = re.compile(r'^(?:G0*(\d+))?(?:X([+-]?\d+))?(?:Y([+-]?\d+))?(?:I([+-]?\d+))?(?:J([+-]?\d+))?(?:D0*(\d+))?$')

    def __init__(self, path, data, arc_step=0.005):
        self.path, self.arc_step = path, arc_step
        self.warnings = []
        self.ops, self.segs = [], []
        self.zeros, self.ndec, self.scale = 'L', 4, 1.0
        self.macros, self.aps = {}, {}
        self._run(data.decode('latin-1'))

    def _num(self, s):
        neg = s.startswith('-')
        s = s.lstrip('+-')
        v = int(s) / 10 ** self.ndec * self.scale
        return -v if neg else v

    def _tokens(self, text):
        i, n = 0, len(text)
        while i < n:
            ch = text[i]
            if ch in '\r\n \t':
                i += 1
            elif ch == '%':
                j = text.index('%', i + 1)
                yield 'ext', text[i + 1:j].replace('\r', '').replace('\n', '')
                i = j + 1
            else:
                j = text.index('*', i)
                yield 'word', text[i:j].replace('\r', '').replace('\n', '').strip()
                i = j + 1

    def _ext(self, blk):
        if blk.startswith('FS'):
            m = re.match(r'FS([LT])([AI])X(\d)(\d)Y(\d)(\d)', blk)
            self.zeros, self.ndec = m.group(1), int(m.group(4))
            if self.zeros == 'T' or m.group(2) == 'I':
                self.warnings.append('trailing-zero or incremental format not supported')
        elif blk.startswith('MO'):
            self.scale = 25.4 if blk.startswith('MOIN') else 1.0
        elif blk.startswith('AM'):
            parts = blk[2:].split('*')
            self.macros[parts[0]] = parts[1:]
        elif blk.startswith('AD'):
            m = re.match(r'ADD(\d+)([A-Za-z_.$][\w.$\-]*)(?:,(.*))?\*$', blk)
            code, name, params = int(m.group(1)), m.group(2), (m.group(3) or '').split('X')
            if self.scale != 1.0:
                self.warnings.append(f'D{code}: inch apertures are not rescaled (only mm files supported)')
            if name in ('C', 'R', 'O', 'P'):
                self.aps[code] = make_std_aperture(name, params)
            else:
                self.aps[code] = make_macro_aperture(name, self.macros[name], params)
        elif blk.startswith('LP'):
            self.dark = blk.startswith('LPD')
        elif blk.startswith(('LM', 'LR', 'LS')):
            if blk not in ('LMN*', 'LR0*', 'LS1*'):
                self.warnings.append(f'object transform {blk} ignored')
        elif blk.startswith('SR'):
            if blk.strip('*') not in ('SR', 'SRX1Y1I0J0'):
                self.warnings.append(f'step-repeat {blk} ignored')

    def _run(self, text):
        x = y = 0.0
        interp, last_d, cur = 1, 2, None
        self.dark = True
        region, contour = None, None
        for kind, tok in self._tokens(text):
            if kind == 'ext':
                for blk in [tok] if tok.startswith('AM') else [b + '*' for b in tok.split('*') if b]:
                    self._ext(blk)
                continue
            if not tok or tok.startswith('G04') or tok in ('M02', 'M00', 'M01'):
                continue
            m = self.WORD.match(tok)
            if not m:
                self.warnings.append(f'unparsed word {tok!r}')
                continue
            g, xs, ys, i_s, js, d = m.groups()
            if g is not None:
                g = int(g)
                if g in (1, 2, 3):
                    interp = g
                elif g == 36:
                    region, contour = [], None
                elif g == 37:
                    if contour and len(contour) > 2:
                        region.append(contour)
                    if region:
                        self.ops.append(('region', region, self.dark))
                    region, contour = None, None
                elif g == 74:
                    self.warnings.append('G74 single-quadrant arcs not supported')
            if d is not None and int(d) >= 10:
                cur = self.aps.get(int(d))
                if cur is None:
                    self.warnings.append(f'undefined aperture D{d}')
                continue
            if d is None:
                if xs is None and ys is None:
                    continue
                d = last_d
            d = last_d = int(d)
            nx = self._num(xs) if xs is not None else x
            ny = self._num(ys) if ys is not None else y
            if d == 1:
                if interp == 1:
                    pts = [(x, y), (nx, ny)]
                    self.segs.append(('L', (x, y), (nx, ny)))
                else:
                    c = (x + (self._num(i_s) if i_s else 0.0), y + (self._num(js) if js else 0.0))
                    pts = arc_points((x, y), (nx, ny), c, interp == 2, self.arc_step)
                    self.segs.append(('A', (x, y), (nx, ny), c, interp == 2))
                if region is not None:
                    if contour is None:
                        contour = [(x, y)]
                    contour += pts[1:]
                elif cur is not None:
                    self.ops.append(('stroke', cur, pts, self.dark))
            elif d == 2:
                if region is not None:
                    if contour and len(contour) > 2:
                        region.append(contour)
                    contour = [(nx, ny)]
            elif d == 3:
                if cur is not None:
                    self.ops.append(('flash', cur, (nx, ny), self.dark))
            x, y = nx, ny

    def flashes(self):
        return [(op[2], op[1]) for op in self.ops if op[0] == 'flash' and op[3]]


# --------------------------------------------------------------------------- raster

class Canvas:
    def __init__(self, bounds, res):
        self.x0, self.y0, self.x1, self.y1 = bounds
        self.res = res
        self.w = int(math.ceil((self.x1 - self.x0) / res)) + 1
        self.h = int(math.ceil((self.y1 - self.y0) / res)) + 1

    def px(self, p):
        return ((p[0] - self.x0) / self.res, (self.y1 - p[1]) / self.res)

    def render(self, gf):
        img = Image.new('L', (self.w, self.h), 0)
        dr = ImageDraw.Draw(img)

        def circle(c, r, fill):
            cx, cy = self.px(c)
            rp = r / self.res
            if rp < 0.5:
                dr.point((cx, cy), fill=fill)
            else:
                dr.ellipse([cx - rp, cy - rp, cx + rp, cy + rp], fill=fill)

        def poly(pts, fill):
            if len(pts) >= 3:
                dr.polygon([self.px(p) for p in pts], fill=fill)

        for op in gf.ops:
            fill = 255 if op[-1] else 0
            if op[0] == 'region':
                for ct in op[1]:
                    poly(ct, fill)
            elif op[0] == 'flash':
                ap, (fx, fy) = op[1], op[2]
                for exp, k, d in ap.shapes:
                    f = fill if exp else (255 - fill)
                    if k == 'circle':
                        circle((fx + d[0], fy + d[1]), d[2], f)
                    else:
                        poly([(fx + px_, fy + py_) for px_, py_ in d], f)
            else:  # stroke
                ap, pts = op[1], op[2]
                if ap.stroke_r is not None:
                    r = ap.stroke_r
                    if r <= 0:
                        continue
                    for a, b in zip(pts, pts[1:]):
                        ang = math.atan2(b[1] - a[1], b[0] - a[0])
                        nx, ny = -math.sin(ang) * r, math.cos(ang) * r
                        poly([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)], fill)
                    for p in pts:
                        circle(p, r, fill)
                elif ap.rect is not None:
                    w, h = ap.rect
                    for a, b in zip(pts, pts[1:]):
                        poly(convex_hull(_rect(w, h, *a) + _rect(w, h, *b)), fill)
                else:
                    gf.warnings.append(f'stroke with {ap.kind} aperture drawn as its bounding box hull')
                    w, h = ap.size
                    for a, b in zip(pts, pts[1:]):
                        poly(convex_hull(_rect(w, h, *a) + _rect(w, h, *b)), fill)
        return np.asarray(img) > 127


def convex_hull(pts):
    pts = sorted(set(pts))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def _shift_and(m, k):
    for _ in range(k):
        e = m.copy()
        e[1:, :] &= m[:-1, :]
        e[:-1, :] &= m[1:, :]
        e[:, 1:] &= m[:, :-1]
        e[:, :-1] &= m[:, 1:]
        m = e
    return m


def _shift_or(m, k):
    for _ in range(k):
        e = m.copy()
        e[1:, :] |= m[:-1, :]
        e[:-1, :] |= m[1:, :]
        e[:, 1:] |= m[:, :-1]
        e[:, :-1] |= m[:, 1:]
        m = e
    return m


def opening(m, k):
    return _shift_or(_shift_and(m, k), k) if k > 0 else m


def clusters(mask, cv, cell_mm=0.5):
    """Group difference pixels into clusters of touching cells; returns [(area_mm2, bbox_mm)]."""
    c = max(1, int(round(cell_mm / cv.res)))
    H, W = (mask.shape[0] + c - 1) // c, (mask.shape[1] + c - 1) // c
    pad = np.zeros((H * c, W * c), dtype=bool)
    pad[:mask.shape[0], :mask.shape[1]] = mask
    cnt = pad.reshape(H, c, W, c).sum(axis=(1, 3))
    seen = np.zeros_like(cnt, dtype=bool)
    out = []
    for r0, c0 in zip(*np.nonzero(cnt)):
        if seen[r0, c0]:
            continue
        stack, cells, seen[r0, c0] = [(r0, c0)], [], True
        while stack:
            r, q = stack.pop()
            cells.append((r, q))
            for dr in (-1, 0, 1):
                for dq in (-1, 0, 1):
                    rr, qq = r + dr, q + dq
                    if 0 <= rr < H and 0 <= qq < W and cnt[rr, qq] and not seen[rr, qq]:
                        seen[rr, qq] = True
                        stack.append((rr, qq))
        area = sum(int(cnt[r, q]) for r, q in cells) * cv.res ** 2
        rs, qs = [r for r, _ in cells], [q for _, q in cells]
        bbox = (cv.x0 + min(qs) * c * cv.res, cv.y1 - (max(rs) + 1) * c * cv.res,
                cv.x0 + (max(qs) + 1) * c * cv.res, cv.y1 - min(rs) * c * cv.res)
        out.append((area, bbox))
    return sorted(out, reverse=True)


# --------------------------------------------------------------------------- comparisons

def load_set(folder):
    gerbers, drills = {}, []
    for it in collect_dir(folder):
        if it.is_drill():
            drills.append(Drill(it))
        elif GERBER_EXT.match(it.ext):
            key = 'OUTLINE' if it.ext in OUTLINE_EXTS else it.ext
            if key == 'OUTLINE' and key in gerbers:
                continue
            gerbers[key] = it
    return gerbers, drills


def match_points(ref, test, tol):
    """ref/test: lists of (x, y, payload). Greedy nearest match within tol on a grid hash."""
    grid = defaultdict(list)
    for i, (x, y, _) in enumerate(test):
        grid[(round(x / tol), round(y / tol))].append(i)
    used, pairs, unmatched = set(), [], []
    for x, y, pl in ref:
        best = None
        kx, ky = round(x / tol), round(y / tol)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in grid.get((kx + dx, ky + dy), ()):
                    if i in used:
                        continue
                    d = math.hypot(test[i][0] - x, test[i][1] - y)
                    if d <= tol and (best is None or d < best[0]):
                        best = (d, i)
        if best:
            used.add(best[1])
            pairs.append(((x, y, pl), test[best[1]]))
        else:
            unmatched.append((x, y, pl))
    extra = [t for i, t in enumerate(test) if i not in used]
    return pairs, unmatched, extra


def seg_key(s):
    r = lambda p: (round(p[0], 3), round(p[1], 3))  # noqa: E731
    return (s[0],) + tuple(sorted([r(s[1]), r(s[2])]))


def fmt(p):
    return f'({p[0]:.4f}, {p[1]:.4f})'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('ref')
    ap.add_argument('test')
    ap.add_argument('--res', type=float, default=0.01, help='raster pitch, mm (default 0.01)')
    ap.add_argument('--sliver', type=float, default=0.03, help='ignore XOR features narrower than this, mm (default 0.03)')
    ap.add_argument('--tol', type=float, default=0.001, help='flash / drill position tolerance, mm (default 0.001)')
    ap.add_argument('--layers', help='comma list of layer keys to compare (default: all common)')
    ap.add_argument('--png', help='folder for per-layer diff images (red = only REF, blue = only TEST)')
    ap.add_argument('--max-list', type=int, default=12)
    a = ap.parse_args(argv)

    rg, rd = load_set(a.ref)
    tg, td = load_set(a.test)
    keys = [k for k in ORDER if k in rg or k in tg]
    outline_ref = GerberFile(rg['OUTLINE'].path, rg['OUTLINE'].data) if 'OUTLINE' in rg else None
    if a.layers:
        keys = [k for k in keys if k in a.layers.split(',')]
    print(f'REF : {a.ref}\nTEST: {a.test}\n')
    for k in keys:
        if k not in rg or k not in tg:
            print(f'[MISSING] {k}: only in {"REF" if k in rg else "TEST"}')
    keys = [k for k in keys if k in rg and k in tg]

    parsed = {k: (GerberFile(rg[k].path, rg[k].data), GerberFile(tg[k].path, tg[k].data)) for k in keys}
    pts = [p for s in (outline_ref.segs if outline_ref else []) for p in s[1:3]]
    if not pts:
        pts = [op[2] for g, _ in parsed.values() for op in g.ops if op[0] == 'flash']
    m = 1.0
    bounds = (min(p[0] for p in pts) - m, min(p[1] for p in pts) - m, max(p[0] for p in pts) + m, max(p[1] for p in pts) + m)
    cv = Canvas(bounds, a.res)
    k_open = int(math.ceil(a.sliver / a.res / 2))
    summary = []

    for k in keys:
        gr, gt = parsed[k]
        print(f'=== {k}: {os.path.basename(gr.path)}  vs  {os.path.basename(gt.path)}')
        for g, tag in ((gr, 'REF'), (gt, 'TEST')):
            for w in sorted(set(g.warnings)):
                print(f'  [warn {tag}] {w}')
        status = 'MATCH'
        if k == 'OUTLINE':
            sr, st = Counter(seg_key(s) for s in gr.segs), Counter(seg_key(s) for s in gt.segs)
            only_r, only_t = sr - st, st - sr
            print(f'  outline segments: REF {sum(sr.values())}, TEST {sum(st.values())}, unmatched REF {sum(only_r.values())}, TEST {sum(only_t.values())}')
            for s in list(only_r)[:a.max_list]:
                print(f'    only REF : {s}')
            for s in list(only_t)[:a.max_list]:
                print(f'    only TEST: {s}')
            if only_r or only_t:
                status = 'DIFF'
            summary.append((k, status, f'{sum(sr.values())} vs {sum(st.values())} segments'))
            print()
            continue

        fr = [(p[0], p[1], ap_.size) for p, ap_ in gr.flashes()]
        ft = [(p[0], p[1], ap_.size) for p, ap_ in gt.flashes()]
        pairs, un_r, un_t = match_points(fr, ft, a.tol)
        size_diff = [(r, t) for r, t in pairs if max(abs(r[2][0] - t[2][0]), abs(r[2][1] - t[2][1])) > 0.002]
        print(f'  flashes: REF {len(fr)}, TEST {len(ft)}; matched {len(pairs)} (size differs on {len(size_diff)}), only REF {len(un_r)}, only TEST {len(un_t)}')
        sz = Counter(f'{r[2][0]:.3f}x{r[2][1]:.3f} -> {t[2][0]:.3f}x{t[2][1]:.3f}' for r, t in size_diff)
        for s, n in sz.most_common(a.max_list):
            print(f'    size {s}: {n}')
        for x, y, s in un_r[:a.max_list]:
            print(f'    only REF  flash {s[0]:.3f}x{s[1]:.3f} at {fmt((x, y))}')
        for x, y, s in un_t[:a.max_list]:
            print(f'    only TEST flash {s[0]:.3f}x{s[1]:.3f} at {fmt((x, y))}')

        ir, it_ = cv.render(gr), cv.render(gt)
        px2 = a.res ** 2
        a_r, a_t = ir.sum() * px2, it_.sum() * px2
        only_r, only_t = ir & ~it_, it_ & ~ir
        or_, ot_ = opening(only_r, k_open), opening(only_t, k_open)
        print(f'  area: REF {a_r:.3f} mm2, TEST {a_t:.3f} mm2; XOR raw only-REF {only_r.sum() * px2:.4f}, only-TEST {only_t.sum() * px2:.4f}; '
              f'after removing <{a.sliver} mm slivers: only-REF {or_.sum() * px2:.4f}, only-TEST {ot_.sum() * px2:.4f} mm2')
        for tag, msk in (('only REF ', or_), ('only TEST', ot_)):
            cl = clusters(msk, cv)
            for area, bb in cl[:a.max_list]:
                print(f'    {tag} {area:8.4f} mm2 in ({bb[0]:.2f}, {bb[1]:.2f})-({bb[2]:.2f}, {bb[3]:.2f})')
            if len(cl) > a.max_list:
                print(f'    {tag} ... {len(cl) - a.max_list} more clusters')
        if un_r or un_t or size_diff or or_.any() or ot_.any():
            status = 'DIFF'
        summary.append((k, status, f'flashes {len(fr)}/{len(ft)}, XOR>{a.sliver}mm {or_.sum() * px2:.3f}/{ot_.sum() * px2:.3f} mm2'))
        if a.png:
            os.makedirs(a.png, exist_ok=True)
            f = 4
            H, W = ir.shape[0] // f * f, ir.shape[1] // f * f
            ds = lambda m_: m_[:H, :W].reshape(H // f, f, W // f, f).any(axis=(1, 3))  # noqa: E731
            both, r_, t_ = ds(ir & it_), ds(or_), ds(ot_)
            rgb = np.full(both.shape + (3,), 255, np.uint8)
            rgb[both] = (170, 170, 170)
            rgb[_shift_or(r_, 2)] = (220, 0, 0)
            rgb[_shift_or(t_, 2)] = (0, 60, 230)
            Image.fromarray(rgb).save(os.path.join(a.png, f'diff_{k}.png'))
        print()

    # drill
    print('=== DRILL')
    def hits(ds_):
        out = []
        for d in ds_:
            out += [(x, y, round(d.tools.get(t, 0.0), 4)) for t, x, y in d.hits]
        return out
    hr, ht = hits(rd), hits(td)
    pairs, un_r, un_t = match_points(hr, ht, a.tol)
    dia_bad = [(r, t) for r, t in pairs if abs(r[2] - t[2]) > DIA_MATCH]
    cr, ct = Counter(h[2] for h in hr), Counter(h[2] for h in ht)
    print(f'  hits: REF {len(hr)} {dict(sorted(cr.items()))}')
    print(f'        TEST {len(ht)} {dict(sorted(ct.items()))}')
    print(f'  matched {len(pairs)} (diameter differs on {len(dia_bad)}), only REF {len(un_r)}, only TEST {len(un_t)}')
    for r, t in dia_bad[:a.max_list]:
        print(f'    dia {r[2]} -> {t[2]} at {fmt(r)}')
    for x, y, dd in un_r[:a.max_list]:
        print(f'    only REF  {dd} at {fmt((x, y))}')
    for x, y, dd in un_t[:a.max_list]:
        print(f'    only TEST {dd} at {fmt((x, y))}')
    summary.append(('DRILL', 'MATCH' if not (un_r or un_t or dia_bad) else 'DIFF', f'{len(hr)} vs {len(ht)} hits'))

    print('\n=== SUMMARY')
    for k, s, info in summary:
        print(f'  {k:8s} {s:6s} {info}')
    return 0 if all(s == 'MATCH' for _, s, _ in summary) else 1


if __name__ == '__main__':
    sys.exit(main())
