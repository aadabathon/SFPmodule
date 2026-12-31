#!/usr/bin/env python3
"""
jlc_package.py -- build and sanity-check a JLCPCB fab zip from KiCad or Altium outputs.

No CAD tool needed: reads the Gerber (RS-274X) and Excellon files directly. Stdlib only.

  python tools/jlc_package.py                        # check + build from the mk3 KiCad fab folder
  python tools/jlc_package.py "<fab output dir>" [--out DIR] [--check-only] [--force]
  python tools/jlc_package.py upload.zip             # audit an existing zip (never rewrites it)

Input folder: a KiCad fab folder, or an Altium "Project Outputs for <project>" folder with Gerber/ and NC Drill/
subfolders (or one folder holding everything). The zip it writes is flat and holds only the
fab layers + Excellon drill. Reports, BOM, drill drawings and extra mechanical layers are
left out. The zip name carries the output run's timestamp, not the packaging time.

Checks (any FAIL blocks the build unless --force; exit code 1 on any FAIL):
  - required layers present: top/bottom copper + mask, outline, (--layers - 2) inner layers
  - at least one Excellon drill file with hits; hit count matches Altium's .DRR report
  - every Gerber has a format spec, units and an M02 terminator (not truncated)
  - all fab files come from one output run (mtime spread <= --max-skew minutes)
  - board outline is closed; outline segments shorter than --min-seg are flagged
  - every drill hit lies inside the outline (catches drill/Gerber origin or unit mismatch)
  - edge-referenced holes sit at their datasheet distance from the board edge
    (default: Wurth 60312202111562 SMA legs, 1.39 mm holes, mk3 target 4.57 +/- 0.05 mm)
"""
import argparse
import math
import os
import re
import sys
import time
import zipfile
from dataclasses import dataclass

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_INPUT = os.path.join(REPO, 'PCB_workdir', 'mk3_KiCad', 'fab')

# (label, hole diameter mm, hole-centre-to-board-edge distance mm, tolerance mm)
# Wurth asks for 4.67 +/- 0.05. mk3 targets 0.10 mm less: JLC's regular CNC routing tolerance
# is +/-0.2 mm, and an edge routed long stops the connector seating (mk2 was +0.24 and had to
# be filed), while an edge routed short only leaves a small gap at the launch.
# See designs/mk3_changes.md. For Wurth's own figure: --no-default-edge-holes --edge-hole "SMA=1.39,4.67,0.05"
DEFAULT_EDGE_HOLES = [('SMA S1-S4 legs (Wurth 60312202111562, mk3 target)', 1.39, 4.57, 0.05)]
DIA_MATCH = 0.005  # mm; keeps the 1.39 mm SMA holes apart from the 1.40 mm header holes

GERBER_EXT = re.compile(r'^(GTL|GBL|GTS|GBS|GTO|GBO|GTP|GBP|GKO|GM\d*|G\d+|GP\d+)$')
INNER_EXT = re.compile(r'^(G\d+|GP\d+)$')
OUTLINE_PREF = ('GM', 'GKO', 'GM1')
DRILL_EXT = {'TXT', 'DRL', 'XLN', 'NC', 'EXC'}
LAYER_ORDER = ['GTO', 'GTP', 'GTS', 'GTL', 'G1', 'GP1', 'G2', 'GP2', 'G3', 'G4',
               'GBL', 'GBS', 'GBP', 'GBO', 'GM', 'GKO', 'GM1']


# --------------------------------------------------------------------------- inputs

@dataclass
class Item:
    path: str       # path as found (relative to the input folder, or the zip entry name)
    data: bytes
    mtime: float    # epoch seconds

    @property
    def base(self):
        return re.split(r'[\\/]', self.path)[-1]

    @property
    def ext(self):
        return self.base.rsplit('.', 1)[-1].upper() if '.' in self.base else ''

    def is_drill(self):
        return self.ext in DRILL_EXT and self.data.lstrip()[:3] == b'M48'


def collect_dir(root):
    subdirs = [d for d in (os.path.join(root, 'Gerber'), os.path.join(root, 'NC Drill'))
               if os.path.isdir(d)]
    items = []
    for d in subdirs or [root]:
        for fn in sorted(os.listdir(d)):
            p = os.path.join(d, fn)
            if os.path.isfile(p):
                with open(p, 'rb') as f:
                    items.append(Item(os.path.relpath(p, root), f.read(), os.path.getmtime(p)))
    return items


def collect_zip(path):
    items = []
    with zipfile.ZipFile(path) as z:
        for zi in z.infolist():
            if not zi.is_dir():
                items.append(Item(zi.filename, z.read(zi), time.mktime(zi.date_time + (0, 0, -1))))
    return items


# --------------------------------------------------------------------------- parsers

class Gerber:
    CMD = re.compile(r'^(?:G0*(\d+))?(?:X([+-]?\d+))?(?:Y([+-]?\d+))?'
                     r'(?:I([+-]?\d+))?(?:J([+-]?\d+))?(?:D0*(\d+))?$')

    def __init__(self, item):
        self.item = item
        self.text = t = item.data.decode('latin-1')
        fs = re.search(r'%FS([LT])([AI])X(\d)(\d)Y(\d)(\d)\*%', t)
        mo = re.search(r'%MO(MM|IN)\*%', t)
        self.has_fs, self.has_mo = bool(fs), bool(mo)
        self.terminated = re.search(r'M02\*\s*$', t) is not None
        self.zeros = fs.group(1) if fs else 'L'
        self.nint, self.ndec = (int(fs.group(3)), int(fs.group(4))) if fs else (4, 4)
        self.scale = 25.4 if (mo and mo.group(1) == 'IN') else 1.0
        m = re.search(r'TF\.SameCoordinates,([^*]*)\*', t)
        self.same_coords = m.group(1) if m else None

    def num(self, s):
        if s is None:
            return None
        neg = s.startswith('-')
        s = s.lstrip('+-')
        if self.zeros == 'T':                      # trailing zeros omitted -> pad right
            s = s.ljust(self.nint + self.ndec, '0')
        v = int(s) / 10 ** self.ndec * self.scale
        return -v if neg else v

    def draws(self):
        """D01 draws in mm: ('L', p0, p1) or ('A', p0, p1, centre, clockwise)."""
        body = re.sub(r'%[^%]*%', '', self.text).replace('\r', '').replace('\n', '')
        x = y = 0.0
        interp, last_d, out = 1, 2, []
        for cmd in body.split('*'):
            cmd = cmd.strip()
            if not cmd or cmd.startswith('G04'):
                continue
            m = self.CMD.match(cmd)
            if not m:
                continue
            g, xs, ys, i_s, js, d = m.groups()
            if g in ('1', '2', '3'):
                interp = int(g)
            if d is not None and int(d) >= 10:      # aperture select
                continue
            if d is None:
                if xs is None and ys is None:
                    continue
                d = last_d                         # deprecated modal D-code
            d = last_d = int(d)
            nx = self.num(xs) if xs is not None else x
            ny = self.num(ys) if ys is not None else y
            if d == 1:
                if interp == 1:
                    if (nx, ny) != (x, y):
                        out.append(('L', (x, y), (nx, ny)))
                else:
                    c = (x + (self.num(i_s) or 0.0), y + (self.num(js) or 0.0))
                    out.append(('A', (x, y), (nx, ny), c, interp == 2))
            x, y = nx, ny
        return out


class Drill:
    def __init__(self, item):
        self.item = item
        self.units = self.zeros = self.fmt = None
        self.tools, self.hits, self.unparsed = {}, [], 0
        cur, x, y, header = None, 0.0, 0.0, True
        for raw in item.data.decode('latin-1').splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith(';'):
                m = re.match(r';\s*FILE_FORMAT\s*=\s*(\d+):(\d+)', line)
                if m:
                    self.fmt = (int(m.group(1)), int(m.group(2)))
                continue
            if header:
                if line in ('%', 'M95'):
                    header = False
                    continue
                m = re.match(r'^(METRIC|INCH)\b(?:,(LZ|TZ))?', line)
                if m:
                    self.units, self.zeros = m.group(1), m.group(2) or self.zeros
                    continue
                m = re.match(r'^T(\d+)(?:[FSBHZ][\d.]+)*C([\d.]+)', line)
                if m:
                    self.tools[int(m.group(1))] = float(m.group(2)) * self._scale()
                continue
            if line in ('M30', 'M00'):
                break
            m = re.match(r'^T(\d+)(?:C([\d.]+))?$', line)
            if m:
                cur = int(m.group(1))
                if m.group(2):
                    self.tools[cur] = float(m.group(2)) * self._scale()
                continue
            m = re.match(r'^(?:X([+-]?[\d.]+))?(?:Y([+-]?[\d.]+))?$', line)
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    x = self.num(m.group(1))
                if m.group(2):
                    y = self.num(m.group(2))
                self.hits.append((cur, x, y))
                continue
            if re.search(r'G85|^G0[0-3]|^M1[5-7]', line):
                self.unparsed += 1                 # slots / routed paths: not checked

    def _scale(self):
        return 25.4 if self.units == 'INCH' else 1.0

    def num(self, s):
        neg = s.startswith('-')
        s = s.lstrip('+-')
        if '.' in s:
            v = float(s)
        else:
            nint, ndec = self.fmt or ((2, 4) if self.units == 'INCH' else (3, 3))
            if self.zeros == 'LZ':                 # leading zeros kept -> trailing omitted
                s = s.ljust(nint + ndec, '0')
            v = int(s) / 10 ** ndec
        v *= self._scale()
        return -v if neg else v


# --------------------------------------------------------------------------- geometry

def arc_pts(p0, p1, c, cw):
    r = math.hypot(p0[0] - c[0], p0[1] - c[1])
    a0 = math.atan2(p0[1] - c[1], p0[0] - c[0])
    a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
    sweep = ((a0 - a1) if cw else (a1 - a0)) % (2 * math.pi)
    if sweep < 1e-9:
        sweep = 2 * math.pi                        # start == end: full circle
    if cw:
        sweep = -sweep
    n = max(2, int(abs(sweep) * 16))
    return [(c[0] + r * math.cos(a0 + sweep * k / n), c[1] + r * math.sin(a0 + sweep * k / n))
            for k in range(n + 1)]


def edge_segments(draws):
    segs = []
    for d in draws:
        if d[0] == 'L':
            segs.append((d[1], d[2]))
        else:
            pts = arc_pts(d[1], d[2], d[3], d[4])
            segs += list(zip(pts, pts[1:]))
    return segs


def pt_seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def launch_edge_dist(h, same, edges):
    """Distance from hole h to the board edge its connector launches from.

    The partner leg (nearest other hole of the same size) sets the connector's cross axis;
    the launch edge runs parallel to it. Without that, corner connectors get measured to the
    side edge instead. Falls back to the nearest edge for an unpaired hole.
    """
    others = [o for o in same if o is not h]
    if others:
        p = min(others, key=lambda o: math.dist(o[1:], h[1:]))
        ax, ay = p[1] - h[1], p[2] - h[2]
        la = math.hypot(ax, ay)
        par = []
        for a, b in edges:
            ex, ey = b[0] - a[0], b[1] - a[1]
            le = math.hypot(ex, ey)
            if la and le and abs(ax * ey - ay * ex) / (la * le) < 0.05:   # within ~3 deg
                par.append((a, b))
        if par:
            return min(pt_seg_dist(h[1:], *e) for e in par)
    return min(pt_seg_dist(h[1:], *e) for e in edges)


def open_ends(draws):
    """Endpoints used an odd number of times (1 um grid). Empty list = closed outline."""
    deg = {}
    for d in draws:
        if d[0] == 'A' and d[1] == d[2]:
            continue                               # full circle closes itself
        for p in (d[1], d[2]):
            k = (round(p[0], 3), round(p[1], 3))
            deg[k] = deg.get(k, 0) + 1
    return [k for k, n in deg.items() if n % 2]


# --------------------------------------------------------------------------- report

class Report:
    def __init__(self):
        self.fails = self.warns = 0

    def ok(self, msg):
        print(f'[PASS] {msg}')

    def warn(self, msg):
        self.warns += 1
        print(f'[WARN] {msg}')

    def fail(self, msg):
        self.fails += 1
        print(f'[FAIL] {msg}')

    @staticmethod
    def note(msg):
        print(f'       {msg}')


def fmt_t(ts):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))


def fmt_pt(p):
    return f'({p[0]:.4f}, {p[1]:.4f})'


def parse_edge_hole(s):
    try:
        label, rest = s.rsplit('=', 1)
        dia, dist, tol = (float(v) for v in rest.split(','))
        return label, dia, dist, tol
    except ValueError:
        raise argparse.ArgumentTypeError(f'--edge-hole wants LABEL=DIA,DIST,TOL, got {s!r}')


# --------------------------------------------------------------------------- main

def main(argv=None):
    sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', nargs='?', default=DEFAULT_INPUT,
                    help='KiCad or Altium fab output folder, or an existing .zip to audit (default: mk3 fab)')
    ap.add_argument('--out', help='folder for the zip (default: the input folder)')
    ap.add_argument('--check-only', action='store_true', help='run the checks, write nothing')
    ap.add_argument('--force', action='store_true', help='write the zip even if checks FAIL')
    ap.add_argument('--layers', type=int, default=4, help='copper layer count (default 4)')
    ap.add_argument('--max-skew', type=float, default=10.0,
                    help='max minutes between oldest and newest fab file (default 10)')
    ap.add_argument('--min-seg', type=float, default=0.2,
                    help='flag outline line segments shorter than this, mm (default 0.2)')
    ap.add_argument('--edge-hole', action='append', default=[], type=parse_edge_hole,
                    metavar='LABEL=DIA,DIST,TOL',
                    help='extra hole-to-edge check, mm (repeatable)')
    ap.add_argument('--no-default-edge-holes', action='store_true',
                    help='skip the built-in SMA hole-to-edge check')
    a = ap.parse_args(argv)

    src = a.input
    is_zip = os.path.isfile(src) and src.lower().endswith('.zip')
    if is_zip:
        items = collect_zip(src)
    elif os.path.isdir(src):
        items = collect_dir(src)
    else:
        print(f'Not a folder or .zip: {src}')
        return 2
    print(f'Input: {src}{"  (auditing existing zip)" if is_zip else ""}\n')
    r = Report()

    # ---- classify
    gerbers, drills, drr, other = {}, [], None, []
    for it in items:
        if GERBER_EXT.match(it.ext):
            if it.ext in gerbers:
                r.fail(f'two .{it.ext} layers: {gerbers[it.ext].path} and {it.path}')
            gerbers[it.ext] = it
        elif it.is_drill():
            drills.append(it)
        else:
            if it.ext == 'DRR':
                drr = it
            other.append(it)
    outline_ext = next((e for e in OUTLINE_PREF if e in gerbers), None)
    mech_extra = sorted(e for e in gerbers if re.match(r'^(GM\d*|GKO)$', e) and e != outline_ext)
    fab_exts = sorted((e for e in gerbers if e not in mech_extra),
                      key=lambda e: LAYER_ORDER.index(e) if e in LAYER_ORDER else 99)
    G = {e: Gerber(gerbers[e]) for e in fab_exts}

    # ---- 1. layer set
    print('-- Layers')
    need = {'GTL': 'top copper', 'GBL': 'bottom copper', 'GTS': 'top mask', 'GBS': 'bottom mask'}
    missing = [f'{v} (.{k})' for k, v in need.items() if k not in gerbers]
    if outline_ext is None:
        missing.append('board outline (.GM/.GKO/.GM1)')
    if missing:
        r.fail('missing ' + ', '.join(missing))
    inner = [e for e in fab_exts if INNER_EXT.match(e)]
    if len(inner) != a.layers - 2:
        r.fail(f'{a.layers}-layer board needs {a.layers - 2} inner layers, found {len(inner)} '
               f'({", ".join(inner) or "none"})')
    if not missing and len(inner) == a.layers - 2:
        r.ok(f'{len(fab_exts)} Gerber layers: {", ".join(fab_exts)} (outline = .{outline_ext})')
    if 'GTO' not in gerbers:
        r.warn('no top silkscreen (.GTO)')
    if 'GTP' not in gerbers:
        r.warn('no top paste (.GTP) -- JLC assembly needs it for the stencil')
    if mech_extra:
        r.note(f'left out of the zip so JLC cannot mistake them for the outline: '
               f'{", ".join("." + e for e in mech_extra)}')

    # ---- 2. drill
    print('\n-- Drill')
    D = [Drill(it) for it in drills]
    holes = []                                     # (dia, x, y)
    if not D:
        r.fail('no Excellon drill file (M48 header) found -- this is exactly what JLC '
               'reports as "drill file missing"')
    for d in D:
        undefined = sorted({h[0] for h in d.hits if h[0] not in d.tools}, key=str)
        if not d.hits:
            r.fail(f'{d.item.base}: no drill hits')
        elif undefined:
            r.fail(f'{d.item.base}: hits use undefined tools {undefined}')
        else:
            fmt = f'{d.fmt[0]}:{d.fmt[1]}' if d.fmt else 'default'
            r.ok(f'{d.item.base}: {d.units or "?"} {d.zeros or "?"} {fmt}, '
                 f'{len(d.tools)} tools, {len(d.hits)} hits')
        if d.units is None:
            r.warn(f'{d.item.base}: no METRIC/INCH line in header, assumed metric')
        if d.zeros is None:
            r.warn(f'{d.item.base}: no LZ/TZ zero mode in header, assumed leading-zero suppression')
        if d.unparsed:
            r.warn(f'{d.item.base}: {d.unparsed} slot/rout lines present, not checked')
        holes += [(d.tools.get(t, 0.0), x, y) for t, x, y in d.hits]
    if D and drr is not None:
        m = re.search(r'^\s*Totals\s+(\d+)', drr.data.decode('latin-1'), re.M)
        if m and int(m.group(1)) == len(holes):
            r.ok(f'hit count matches {drr.base} ({len(holes)})')
        elif m:
            r.fail(f'{drr.base} reports {m.group(1)} holes, drill file(s) have {len(holes)} '
                   f'-- drill file is from a different run')

    # ---- 3. Gerber integrity
    print('\n-- Gerber integrity')
    nohdr = [g.item.base for g in G.values() if not (g.has_fs and g.has_mo)]
    trunc = [g.item.base for g in G.values() if not g.terminated]
    if nohdr:
        r.fail(f'missing %FS/%MO header: {", ".join(nohdr)}')
    if trunc:
        r.fail(f'no M02 terminator (truncated?): {", ".join(trunc)}')
    guids = {g.same_coords for g in G.values() if g.same_coords}
    if len(guids) > 1:
        r.warn(f'layers carry {len(guids)} different TF.SameCoordinates IDs -- mixed boards/runs?')
    if G and not nohdr and not trunc:
        r.ok(f'all {len(G)} Gerbers have format/units headers and end in M02')

    # ---- 4. one output run
    print('\n-- Freshness')
    fab_items = [g.item for g in G.values()] + drills
    if fab_items:
        ts = sorted((it.mtime, it.base) for it in fab_items)
        spread = ts[-1][0] - ts[0][0]
        if spread > a.max_skew * 60:
            r.fail(f'fab files span {spread / 60:.0f} min: oldest {ts[0][1]} ({fmt_t(ts[0][0])}), '
                   f'newest {ts[-1][1]} ({fmt_t(ts[-1][0])}) -- regenerate all in one OutJob run')
        else:
            r.ok(f'{len(fab_items)} fab files from one run at {fmt_t(ts[-1][0])} '
                 f'(spread {spread:.0f} s)')

    # ---- 5. outline
    print('\n-- Outline')
    edges = []
    if outline_ext:
        draws = G[outline_ext].draws()
        edges = edge_segments(draws)
        if not draws:
            r.fail(f'.{outline_ext} has no drawn segments')
        else:
            ends = open_ends(draws)
            xs = [p[0] for s in edges for p in s]
            ys = [p[1] for s in edges for p in s]
            bbox = (min(xs), min(ys), max(xs), max(ys))
            if ends:
                r.fail(f'outline not closed: {len(ends)} open endpoint(s) at '
                       + ', '.join(fmt_pt(p) for p in ends[:6]))
            else:
                r.ok(f'outline closed, {len(draws)} segments, '
                     f'{bbox[2] - bbox[0]:.3f} x {bbox[3] - bbox[1]:.3f} mm')
            short = [s for s in draws if s[0] == 'L' and math.dist(s[1], s[2]) < a.min_seg]
            if short:
                r.warn(f'{len(short)} outline segment(s) shorter than {a.min_seg} mm '
                       f'(corner spike or sliver?):')
                for s in short:
                    r.note(f'{math.dist(s[1], s[2]):.4f} mm  {fmt_pt(s[1])} -> {fmt_pt(s[2])}')

            # ---- 6. drill vs outline
            if holes:
                eps = 0.01
                outside = [h for h in holes if not (bbox[0] - eps <= h[1] <= bbox[2] + eps
                                                    and bbox[1] - eps <= h[2] <= bbox[3] + eps)]
                if outside:
                    r.fail(f'{len(outside)}/{len(holes)} drill hits outside the outline -- drill and '
                           f'Gerber origin or units disagree (e.g. {fmt_pt(outside[0][1:])})')
                else:
                    r.ok(f'all {len(holes)} drill hits inside the outline')
                cut = [h for h in holes
                       if min(pt_seg_dist(h[1:], *e) for e in edges) < h[0] / 2]
                if cut:
                    r.warn(f'{len(cut)} hole(s) break the board edge, e.g. '
                           f'{cut[0][0]} mm at {fmt_pt(cut[0][1:])}')

    # ---- 7. edge-referenced holes
    specs = ([] if a.no_default_edge_holes else DEFAULT_EDGE_HOLES) + a.edge_hole
    if specs and edges and holes:
        print('\n-- Hole-to-edge')
        for label, dia, dist, tol in specs:
            hs = [h for h in holes if abs(h[0] - dia) <= DIA_MATCH]
            if not hs:
                r.warn(f'{label}: no {dia} mm holes found -- footprint or drill size changed?')
                continue
            ds = sorted(launch_edge_dist(h, hs, edges) for h in hs)
            span = f'{ds[0]:.3f}' if ds[-1] - ds[0] < 0.0005 else f'{ds[0]:.3f}-{ds[-1]:.3f}'
            if all(abs(v - dist) <= tol + 1e-6 for v in ds):
                r.ok(f'{label}: {len(hs)} holes at {span} mm from edge (spec {dist} +/- {tol})')
            else:
                worst = max(ds, key=lambda v: abs(v - dist))
                r.fail(f'{label}: {len(hs)} holes at {span} mm from edge, spec {dist} +/- {tol} '
                       f'(worst {worst - dist:+.3f} mm)')

    # ---- 8. zip hygiene (audit mode)
    if is_zip:
        print('\n-- Zip structure')
        nested = sorted({os.path.dirname(it.path.replace('\\', '/')) for it in fab_items} - {''})
        if nested:
            r.warn(f'fab files sit in subfolders ({", ".join(nested)}) -- a flat zip removes doubt')
        if other:
            r.warn(f'zip also carries {len(other)} non-fab file(s): '
                   + ', '.join(it.base for it in other[:8]) + (' ...' if len(other) > 8 else ''))
        if not nested and not other:
            r.ok('flat zip, fab files only')

    # ---- build
    print(f'\n{r.fails} FAIL, {r.warns} WARN')
    if is_zip or a.check_only:
        return 1 if r.fails else 0
    if r.fails and not a.force:
        print('Zip not written: fix the FAILs, or pass --force to package anyway.')
        return 1
    bases = [it.base for it in fab_items]
    dupes = sorted({b for b in bases if bases.count(b) > 1})
    if dupes:
        print(f'Zip not written: duplicate file names {dupes}')
        return 1
    stem = os.path.splitext(gerbers['GTL'].base)[0] if 'GTL' in gerbers else 'board'
    board = re.sub(r'[^A-Za-z0-9_-]+', '_', stem)
    stamp = time.strftime('%Y%m%d-%H%M', time.localtime(max(it.mtime for it in fab_items)))
    out_dir = a.out or src
    os.makedirs(out_dir, exist_ok=True)
    zpath = os.path.normpath(os.path.join(out_dir, f'{board}-JLC-{stamp}.zip'))
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        for it in fab_items:
            zi = zipfile.ZipInfo(it.base, time.localtime(it.mtime)[:6])
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, it.data)
    with zipfile.ZipFile(zpath) as z:            # read back what was actually written
        names = z.namelist()
        has_drill = any(z.read(n).lstrip()[:3] == b'M48' for n in names)
    print(f'\nWrote {zpath}  ({len(names)} files)')
    for n in names:
        print(f'  {n}')
    if not has_drill:
        r.fail('written zip has no drill file')
    return 1 if r.fails else 0


if __name__ == '__main__':
    sys.exit(main())
