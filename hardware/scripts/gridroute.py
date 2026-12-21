"""Two-layer grid autorouter for the controller board.

The board is rasterised (OpenCV) into copper masks per net and layer; for each
net in turn the other nets' copper is grown by clearance + half the track width
to give the cells a track centre may use, and gridroute.c connects the pads
with A*.  Nets that fail are moved to the front and the whole board is routed
again (rip-up and retry), until everything connects.
"""
import ctypes
import os
import subprocess

import cv2
import numpy as np
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
G = 0.1                 # grid, mm
MARGIN = 0.05           # extra clearance for diagonal steps and rasterising
CLEARANCE = 0.15
POWER_CLEARANCE = 0.2
EDGE = 0.4
HOLE_CLEARANCE = 0.3
DEFAULT_W, VIA, VIA_DRILL = 0.2, 0.6, 0.3
POWER_VIA, POWER_VIA_DRILL = 0.8, 0.4

_lib = None


def lib():
    global _lib
    if _lib is None:
        so = os.path.join(HERE, "..", "build", "gridroute.so")
        src = os.path.join(HERE, "gridroute.c")
        if not os.path.exists(so) or os.path.getmtime(so) < os.path.getmtime(src):
            os.makedirs(os.path.dirname(so), exist_ok=True)
            subprocess.run(["cc", "-O3", "-shared", "-fPIC", "-o", so, src, "-lm"], check=True)
        _lib = ctypes.CDLL(so)
        p = ctypes.c_void_p
        _lib.route_net.argtypes = [ctypes.c_int, ctypes.c_int, p, p, p, ctypes.c_int, p, p, p,
                                   p, p, ctypes.c_float,
                                   ctypes.c_float, ctypes.c_float, p, ctypes.c_int]
        _lib.route_net.restype = ctypes.c_int
    return _lib


def disk(r_mm):
    """Structuring element: every cell within r_mm of the centre."""
    r = r_mm / G
    k = int(np.floor(r))
    y, x = np.mgrid[-k:k + 1, -k:k + 1]
    return ((x * x + y * y) <= r * r + 1e-6).astype(np.uint8)


class Raster:
    def __init__(self, board, w_mm, h_mm):
        self.W, self.H = int(np.ceil(w_mm / G)) + 1, int(np.ceil(h_mm / G)) + 1

    def px(self, x_nm, y_nm):
        return x_nm / 1e6 / G, y_nm / 1e6 / G

    def poly(self, mask, polyset, value=1):
        for i in range(polyset.OutlineCount()):
            ol = polyset.Outline(i)
            pts = np.array([self.px(ol.CPoint(j).x, ol.CPoint(j).y) for j in range(ol.PointCount())])
            cv2.fillPoly(mask, [np.round(pts * 16).astype(np.int32)], value, cv2.LINE_8, shift=4)
            for h in range(polyset.HoleCount(i)):
                hl = polyset.CHole(i, h)
                pts = np.array([self.px(hl.CPoint(j).x, hl.CPoint(j).y) for j in range(hl.PointCount())])
                cv2.fillPoly(mask, [np.round(pts * 16).astype(np.int32)], 0, cv2.LINE_8, shift=4)


def pad_poly(pad, layer, grow=0):
    ps = pcbnew.SHAPE_POLY_SET()
    pad.TransformShapeToPolygon(ps, layer, int(grow * 1e6), int(0.005e6))
    return ps


def setup(board, with_tracks=True):
    """Rasterise the board: outline, holes, and copper per net and layer."""
    bbox = board.GetBoardEdgesBoundingBox()
    R = Raster(board, bbox.GetRight() / 1e6, bbox.GetBottom() / 1e6)
    W, H = R.W, R.H
    layers = (pcbnew.F_Cu, pcbnew.B_Cu)

    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline)
    inside = np.zeros((H, W), np.uint8)
    R.poly(inside, outline)

    pads_by_net, holes = {}, np.zeros((H, W), np.uint8)
    npth = np.zeros((H, W), np.uint8)
    copper = {}                                   # net -> [mask F, mask B]
    smd_any = np.zeros((H, W), np.uint8)
    # sorted, so the result does not depend on the order KiCad keeps items in
    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        for p in sorted(fp.Pads(), key=lambda p: (p.GetNumber(), p.GetPosition().x, p.GetPosition().y)):
            net = p.GetNetname() or "~%s.%s" % (fp.GetReference(), p.GetNumber())
            m = copper.setdefault(net, [np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)])
            on = [l for l in (0, 1) if p.IsOnLayer(layers[l])]
            for l in on:
                R.poly(m[l], pad_poly(p, layers[l], G / 2))
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                R.poly(smd_any, pad_poly(p, layers[on[0]]))
            if p.HasHole() and p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                x, y = R.px(p.GetPosition().x, p.GetPosition().y)
                d = max(p.GetDrillSize().x, p.GetDrillSize().y) / 1e6
                cv2.circle(npth, (int(round(x)), int(round(y))), int(np.ceil(d / 2 / G)), 1, -1)
            if p.HasHole():
                x, y = R.px(p.GetPosition().x, p.GetPosition().y)
                d = max(p.GetDrillSize().x, p.GetDrillSize().y) / 1e6
                cv2.circle(holes, (int(round(x)), int(round(y))), int(np.ceil(d / 2 / G)), 1, -1)
            if p.GetNetname() and on:
                pads_by_net.setdefault(p.GetNetname(), []).append((p, on))

    if with_tracks:
        draw_tracks(board, R, copper, holes)
    return R, inside, copper, holes, npth, smd_any, pads_by_net


def draw_tracks(board, R, copper, holes=None, skip=()):
    W, H = R.W, R.H
    for t in board.GetTracks():
        net = t.GetNetname()
        if net in skip:
            continue
        m = copper.setdefault(net, [np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)])
        if isinstance(t, pcbnew.PCB_VIA):
            x, y = R.px(t.GetPosition().x, t.GetPosition().y)
            for l in (0, 1):
                cv2.circle(m[l], (int(round(x)), int(round(y))),
                           int(np.ceil(t.GetWidth() / 2e6 / G + 0.5)), 1, -1)
            x, y = R.px(t.GetPosition().x, t.GetPosition().y)
            if holes is not None:
                cv2.circle(holes, (int(round(x)), int(round(y))),
                           int(np.ceil(t.GetDrillValue() / 2e6 / G)), 1, -1)
        else:
            l = 0 if t.GetLayer() == pcbnew.F_Cu else 1
            a, b = R.px(t.GetStart().x, t.GetStart().y), R.px(t.GetEnd().x, t.GetEnd().y)
            cv2.line(m[l], (int(round(a[0])), int(round(a[1]))), (int(round(b[0])), int(round(b[1]))),
                     1, max(1, int(round(t.GetWidth() / 1e6 / G))) + 1, cv2.LINE_8)
    return copper


def autoroute(board, widths, skip=(), only=None, log=print):
    """widths: net name -> track width (mm); other nets use DEFAULT_W.

    Tracks already on the board stay: those of the nets in skip are fixed,
    the others can be ripped up like the new ones.  only: route just these
    nets (the rest of the board as it is)."""
    R, inside, copper, holes, npth, smd_any, pads_by_net = setup(board, with_tracks=False)
    layers = (pcbnew.F_Cu, pcbnew.B_Cu)
    draw_tracks(board, R, copper, holes, skip=[t.GetNetname() for t in board.GetTracks()
                                              if t.GetNetname() not in skip])
    tracks, routes = {}, {}
    for t in board.GetTracks():                  # existing routes, rippable
        n = t.GetNetname()
        if n in skip:
            continue
        w, vd, vdr, segs, vias = routes.get(n, (0, VIA, VIA_DRILL, [], []))
        if isinstance(t, pcbnew.PCB_VIA):
            vias.append((t.GetPosition().x, t.GetPosition().y))
            vd, vdr = t.GetWidth() / 1e6, t.GetDrillValue() / 1e6
        else:
            segs.append(item_key(t)[1:])
            w = max(w, t.GetWidth() / 1e6)
        routes[n] = (w, vd, vdr, segs, vias)
    for n in routes:
        tracks[n] = draw_tracks(board, R, {}, skip=[x for x in routes if x != n] + list(skip))[n]

    # nets to route: those with two or more pads; long ones last, power first
    def span(n):
        xs = [p.GetPosition().x for p, _ in pads_by_net[n]]
        ys = [p.GetPosition().y for p, _ in pads_by_net[n]]
        return (max(xs) - min(xs)) + (max(ys) - min(ys))
    nets = [n for n in pads_by_net if len(pads_by_net[n]) > 1 and n not in skip
            and (only is None or n in only)]
    nets.sort(key=lambda n: (n not in widths or n == "GND", span(n)))

    # rip-up and reroute: a net that will not fit is routed again through the
    # existing tracks at a cost per crossing; the nets it crosses are taken up
    # and queued again.  Nets ripped up often get more expensive to cross.
    import time
    ripped = {}
    queue = [n for n in nets if n not in routes]
    steps = 0
    while queue:
        steps += 1
        if steps > 60 * len(nets):
            raise SystemExit("autorouter gave up; unrouted: " + " ".join(queue))
        net = queue.pop(0)
        t0 = time.time()
        w0 = widths.get(net, DEFAULT_W)
        res = None
        for soft in (False, True):
            for w in [w0] + [x for x in (0.4, 0.3, DEFAULT_W) if x < w0]:
                res = route_one(R, net, pads_by_net[net], copper, tracks, inside, holes, npth,
                                smd_any, widths, w, net in widths, soft, ripped)
                if res is not None:
                    break
            if res is not None:
                break
        if res is None:
            raise SystemExit("autorouter: %s cannot be connected even through other tracks" % net)
        conflicts = res[-1]
        for n in conflicts:
            del tracks[n], routes[n]
            ripped[n] = ripped.get(n, 0) + 1
            queue.append(n)
        tracks[net] = res[-2]
        routes[net] = res[:-2]
        if os.environ.get("ROUTE_DEBUG"):
            log("    %-12s %5.1fs w=%.2f%s" % (net, time.time() - t0, res[0],
                                             (" ripped " + " ".join(conflicts)) if conflicts else ""))
    log("  routed %d nets in %d steps" % (len(routes), steps))

    for t in list(board.GetTracks()):            # replaced by the routes below
        if t.GetNetname() not in skip:
            board.Delete(t)
    nt = nv = 0
    netinfo = board.GetNetsByName()
    for net, (w, via_d, via_drill, segs, vias) in routes.items():
        for l, a, b in segs:
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pcbnew.VECTOR2I(*a))
            t.SetEnd(pcbnew.VECTOR2I(*b))
            t.SetWidth(int(w * 1e6))
            t.SetLayer(layers[l])
            t.SetNet(netinfo[net])
            board.Add(t)
            nt += 1
        for x, y in vias:
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(pcbnew.VECTOR2I(x, y))
            v.SetWidth(int(via_d * 1e6))
            v.SetDrill(int(via_drill * 1e6))
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
            v.SetNet(netinfo[net])
            board.Add(v)
            nv += 1
    log("  %d track segments, %d vias" % (nt, nv))
    return nt, nv


def route_one(R, net, pads, copper, tracks, inside, holes, npth, smd_any, widths, w, power,
              soft, ripped, override=None):
    W, H = R.W, R.H
    via_d, via_drill = (POWER_VIA, POWER_VIA_DRILL) if power else (VIA, VIA_DRILL)
    c_sig = POWER_CLEARANCE if power else CLEARANCE

    def others(src, cls):
        m = [np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)]
        for n, mm in src.items():
            if n != net and ((n in widths) == cls):
                m[0] |= mm[0]
                m[1] |= mm[1]
        return m
    pad_sig, pad_pwr = others(copper, False), others(copper, True)
    trk_sig, trk_pwr = others(tracks, False), others(tracks, True)

    def grow(sig, pwr, l, r):
        return (cv2.dilate(sig[l], disk(c_sig + r + MARGIN)) |
                cv2.dilate(pwr[l], disk(POWER_CLEARANCE + r + MARGIN)))

    def blocked(l, r):
        return grow(pad_sig, pad_pwr, l, r) | (0 if soft else grow(trk_sig, trk_pwr, l, r))
    room = cv2.erode(inside, disk(EDGE + w / 2 + MARGIN))
    hole_t = cv2.dilate(npth, disk(HOLE_CLEARANCE + w / 2 + MARGIN))
    free_t = np.stack([(blocked(l, w / 2) == 0) & (room > 0) & (hole_t == 0)
                       for l in (0, 1)]).astype(np.uint8)
    if soft:
        # crossing a net costs more each time that net has been ripped up
        pen = np.zeros((2, H, W), np.uint8)
        penv = np.zeros((H, W), np.uint8)
        for o, om in tracks.items():
            c = POWER_CLEARANCE if (power or o in widths) else CLEARANCE
            wt = np.uint8(min(1 + ripped.get(o, 0), 40))
            for l in (0, 1):
                g = cv2.dilate(om[l], disk(c + w / 2 + MARGIN))
                np.maximum(pen[l], g * wt, out=pen[l])
                g = cv2.dilate(om[l], disk(c + via_d / 2 + MARGIN))
                np.maximum(penv, g * wt, out=penv)
    else:
        pen = np.zeros((2, H, W), np.uint8)
        penv = np.zeros((H, W), np.uint8)
    free_v = ((blocked(0, via_d / 2) == 0) & (blocked(1, via_d / 2) == 0)
              & (cv2.erode(inside, disk(EDGE + via_d / 2 + MARGIN)) > 0)
              & (cv2.dilate(holes, disk(HOLE_CLEARANCE + via_drill / 2 + 0.1)) == 0)
              & (cv2.dilate(smd_any, disk(via_d / 2 + 0.05)) == 0)).astype(np.uint8)

    if override is not None:
        group, gx, gy, gr = override
    else:
        group = np.full((2, H, W), -1, np.int16)
        # start from the pad nearest the middle of the net
        cx = np.mean([p.GetPosition().x for p, _ in pads])
        cy = np.mean([p.GetPosition().y for p, _ in pads])
        order = sorted(range(len(pads)), key=lambda i: (pads[i][0].GetPosition().x - cx) ** 2 +
                       (pads[i][0].GetPosition().y - cy) ** 2)
        gx, gy, gr = [], [], []
        layers = (pcbnew.F_Cu, pcbnew.B_Cu)
        for i in order:
            p, on = pads[i]
            cells = [np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)]
            for l in on:
                R.poly(cells[l], pad_poly(p, layers[l], -0.05))
                if not cells[l].any():
                    x, y = R.px(p.GetPosition().x, p.GetPosition().y)
                    cells[l][int(round(y)), int(round(x))] = 1
            # pads that overlap one already listed (stacked USB-C pins) join its group
            hit = [g for l in on for g in np.unique(group[l][cells[l] > 0]) if g >= 0]
            gi = int(hit[0]) if hit else len(gx)
            for l in on:
                group[l][cells[l] > 0] = gi
            if not hit:
                x, y = R.px(p.GetPosition().x, p.GetPosition().y)
                bb = p.GetBoundingBox()
                gx.append(x)
                gy.append(y)
                gr.append(min(bb.GetWidth(), bb.GetHeight()) / 2e6 / G)
        gx, gy, gr = (np.array(a, np.float32) for a in (gx, gy, gr))

    outmax = 4_000_000
    out = np.zeros(outmax, np.int32)
    n = lib().route_net(W, H, free_t.ctypes.data, free_v.ctypes.data, group.ctypes.data, len(gx),
                        gx.ctypes.data, gy.ctypes.data, gr.ctypes.data,
                        pen.ctypes.data, penv.ctypes.data, ctypes.c_float(150.0),
                        ctypes.c_float(40.0 if power else 15.0), ctypes.c_float(0.6),
                        out.ctypes.data, outmax)
    if n < 0:
        return None

    segs, vias, centre = [], [], np.zeros((2, H, W), np.uint8)
    to_nm = lambda x, y: (int(round(x * G * 1e6)), int(round(y * G * 1e6)))
    i = 0
    while i < n:
        k = out[i]
        pts = out[i + 1:i + 1 + 3 * k].reshape(-1, 3)
        i += 1 + 3 * k
        centre[pts[:, 0], pts[:, 2], pts[:, 1]] = 1
        run = [pts[0]]                     # runs on one layer; a layer change is a via
        for a, b in zip(pts, pts[1:]):
            if b[0] != a[0]:
                emit(run, segs, to_nm)
                vias.append((int(b[1]), int(b[2])))
                run = [b]
            else:
                run.append(b)
        emit(run, segs, to_nm)

    mine = np.zeros((2, H, W), np.uint8)
    th = max(1, int(round(w / G))) + 1
    for l, a, b in segs:
        cv2.line(mine[l], (int(round(a[0] / 1e6 / G)), int(round(a[1] / 1e6 / G))),
                 (int(round(b[0] / 1e6 / G)), int(round(b[1] / 1e6 / G))), 1, th, cv2.LINE_8)
    viamask = np.zeros((H, W), np.uint8)
    for x, y in vias:
        cv2.circle(viamask, (x, y), int(np.ceil(via_d / 2 / G + 0.5)), 1, -1)
    mine[0] |= viamask
    mine[1] |= viamask

    conflicts = []
    if soft:
        for o, om in tracks.items():
            c = POWER_CLEARANCE if (power or o in widths) else CLEARANCE
            hit = False
            for l in (0, 1):
                g = cv2.dilate(om[l], disk(c + w / 2 + MARGIN))
                if (g & centre[l]).any():
                    hit = True
                g = cv2.dilate(om[l], disk(c + via_d / 2 + MARGIN))
                if (g & viamask).any():
                    hit = True
            if hit:
                conflicts.append(o)
    vias_nm = [to_nm(x, y) for x, y in vias]
    return w, via_d, via_drill, segs, vias_nm, [mine[0], mine[1]], conflicts


def add_route(board, net, res):
    w, via_d, via_drill, segs, vias = res[:5]
    netinfo = board.GetNetsByName()
    layers = (pcbnew.F_Cu, pcbnew.B_Cu)
    for l, a, b in segs:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(pcbnew.VECTOR2I(*a))
        t.SetEnd(pcbnew.VECTOR2I(*b))
        t.SetWidth(int(w * 1e6))
        t.SetLayer(layers[l])
        t.SetNet(netinfo[net])
        board.Add(t)
    for x, y in vias:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(pcbnew.VECTOR2I(x, y))
        v.SetWidth(int(via_d * 1e6))
        v.SetDrill(int(via_drill * 1e6))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        v.SetNet(netinfo[net])
        board.Add(v)


def fanout(board, widths, net="GND", log=print):
    """Give every surface-mount pad of the net a short track and a via to the
    other layer before anything else is routed, so the pours on both layers
    can reach it however crowded the signals get around it."""
    R, inside, copper, holes, npth, smd_any, pads_by_net = setup(board)
    W, H = R.W, R.H
    layers = (pcbnew.F_Cu, pcbnew.B_Cu)
    n = 0
    for p, on in pads_by_net.get(net, []):
        if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
            continue
        l = on[0]
        group = np.full((2, H, W), -1, np.int16)
        m = np.zeros((H, W), np.uint8)
        R.poly(m, pad_poly(p, layers[l], -0.05))
        group[l][m > 0] = 0
        group[1 - l][:, :] = 1                    # any cell on the other layer
        group[1 - l][m > 0] = 1
        x, y = R.px(p.GetPosition().x, p.GetPosition().y)
        gx = np.array([x, x], np.float32)
        gy = np.array([y, y], np.float32)
        gr = np.array([1e6, 1e6], np.float32)     # targets everywhere: no heuristic
        res = route_one(R, net, [], copper, {}, inside, holes, npth, smd_any, widths,
                        DEFAULT_W if net not in widths else min(widths[net], 0.4), net in widths,
                        False, {}, override=(group, gx, gy, gr))
        if res is None:
            continue
        add_route(board, net, res)
        mark_vias(R, holes, res)
        mine = copper.setdefault(net, [np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)])
        mine[0] |= res[5][0]
        mine[1] |= res[5][1]
        n += 1
    log("  %s: %d pads fanned out to vias" % (net, n))


def pieces(board, net, R):
    """Rasterise all of the net's copper (filled pours, pads, tracks, vias)
    and split it into connected pieces.  Returns (cells[2,H,W], pad count)
    for each piece that holds at least one pad."""
    W, H = R.W, R.H
    layers = (pcbnew.F_Cu, pcbnew.B_Cu)
    cu = np.zeros((2, H, W), np.uint8)
    both = np.zeros((H, W), np.uint8)              # copper joining the layers
    padpts = []
    for z in board.Zones():
        if z.GetNetname() == net:
            for l in (0, 1):
                if z.IsOnLayer(layers[l]):
                    R.poly(cu[l], z.GetFilledPolysList(layers[l]))
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetNetname() != net:
                continue
            on = [l for l in (0, 1) if p.IsOnLayer(layers[l])]
            for l in on:
                R.poly(cu[l], pad_poly(p, layers[l], G / 2))
            if len(on) == 2:
                R.poly(both, pad_poly(p, layers[0]))
            x, y = R.px(p.GetPosition().x, p.GetPosition().y)
            padpts.append((on[0], int(round(y)), int(round(x))))
    for t in board.GetTracks():
        if t.GetNetname() != net:
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            x, y = R.px(t.GetPosition().x, t.GetPosition().y)
            r = int(np.ceil(t.GetWidth() / 2e6 / G))
            for m in (cu[0], cu[1], both):
                cv2.circle(m, (int(round(x)), int(round(y))), r, 1, -1)
        else:
            l = 0 if t.GetLayer() == pcbnew.F_Cu else 1
            a, b = R.px(t.GetStart().x, t.GetStart().y), R.px(t.GetEnd().x, t.GetEnd().y)
            cv2.line(cu[l], (int(round(a[0])), int(round(a[1]))), (int(round(b[0])), int(round(b[1]))),
                     1, max(1, int(round(t.GetWidth() / 1e6 / G))), cv2.LINE_8)
    lab = [cv2.connectedComponents(cu[l], connectivity=8)[1] for l in (0, 1)]
    off = lab[0].max() + 1
    parent = list(range(off + lab[1].max() + 1))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ys, xs = np.nonzero(both & cu[0] & cu[1])
    for y, x in zip(ys, xs):
        a, b = find(int(lab[0][y, x])), find(int(lab[1][y, x]) + off)
        parent[a] = b
    root = np.stack([lab[0], lab[1] + off])
    # map every label to its root
    roots = np.array([find(i) for i in range(len(parent))])
    root = roots[root]
    root[0][cu[0] == 0] = -1
    root[1][cu[1] == 0] = -1
    counts = {}
    for l, y, x in padpts:
        r = int(root[l][y, x])
        if r >= 0:
            counts[r] = counts.get(r, 0) + 1
    return [((root == r).astype(np.uint8), n) for r, n in counts.items()]


def stitch(board, widths, net="GND", fill=None, log=print, rounds=12):
    """After the pours are filled, join every piece of the net that the pours
    left on its own to the largest piece with a short track (and via)."""
    for rnd in range(rounds):
        fill()
        R, inside, copper, holes, npth, smd_any, pads_by_net = setup(board)
        W, H = R.W, R.H
        ps = sorted(pieces(board, net, R), key=lambda t: -t[1])
        if len(ps) <= 1:
            log("  %s: one connected piece" % net)
            return
        # the fill is the net's own copper: not an obstacle
        done = boxed = 0
        crossed = set()
        main = ps[0][0]
        for cells, _ in ps[1:]:
            group = np.full((2, H, W), -1, np.int16)
            group[cv2.erode(cells.reshape(2 * H, W), disk(0.1)).reshape(2, H, W) > 0] = 0
            group[(cells > 0) & (group < 0)] = 0
            group[main > 0] = 1
            gx = np.zeros(2, np.float32)
            gy = np.zeros(2, np.float32)
            gr = np.full(2, 1e6, np.float32)          # no heuristic: plain Dijkstra
            res = None
            for w in (widths.get(net, DEFAULT_W), DEFAULT_W):
                res = route_one(R, net, [], copper, {}, inside, holes, npth, smd_any, widths,
                                w, net in widths, False, {}, override=(group, gx, gy, gr))
                if res is not None:
                    break
            if res is None:
                # boxed in: cross the fewest signal tracks, take those nets up,
                # and route them again around the new GND track
                pads_only = setup(board, with_tracks=False)[2]
                tr = draw_tracks(board, R, {}, skip=(net,))
                res = route_one(R, net, [], pads_only, tr, inside, holes, npth, smd_any, widths,
                                DEFAULT_W, net in widths, True, {}, override=(group, gx, gy, gr))
                if res is None:
                    continue
                add_route(board, net, res)
                mark_vias(R, holes, res)
                crossed.update(res[-1])
                boxed += 1
                done += 1
                continue
            add_route(board, net, res)
            mark_vias(R, holes, res)
            main = main | (cells > 0)
            done += 1
        log("  %s: %d separate pieces, %d joined" % (net, len(ps) - 1, done))
        if boxed:
            # take up the signal nets the new GND tracks cross and route them
            # again (the other signals may be moved for them)
            log("  %s: %d pieces were boxed in; re-routing %s" % (net, boxed, " ".join(sorted(crossed))))
            for t in list(board.GetTracks()):
                if t.GetNetname() in crossed:
                    board.Delete(t)
            autoroute(board, widths, skip=(net,), only=crossed, log=log)
        if not done:
            raise SystemExit("could not join the %s pieces" % net)
    fill()


def mark_vias(R, holes, res):
    """Later joins in the same round keep their vias clear of these drills."""
    for x, y in res[4]:
        px, py = R.px(x, y)
        cv2.circle(holes, (int(round(px)), int(round(py))), int(np.ceil(res[2] / 2 / G)), 1, -1)


def track_keys(res):
    w, via_d, via_drill, segs, vias = res[:5]
    keys = {("t", l, a, b) for l, a, b in segs}
    return keys | {("v", x, y) for x, y in vias}


def item_key(t):
    if isinstance(t, pcbnew.PCB_VIA):
        return ("v", t.GetPosition().x, t.GetPosition().y)
    l = 0 if t.GetLayer() == pcbnew.F_Cu else 1
    return ("t", l, (t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y))


def emit(run, segs, to_nm):
    """Merge a run of grid points into straight segments."""
    if len(run) < 2:
        return
    l = int(run[0][0])
    start = run[0]
    d = (run[1][1] - run[0][1], run[1][2] - run[0][2])
    for a, b in zip(run[1:], run[2:]):
        nd = (b[1] - a[1], b[2] - a[2])
        if nd != d:
            segs.append((l, to_nm(start[1], start[2]), to_nm(a[1], a[2])))
            start, d = a, nd
    segs.append((l, to_nm(start[1], start[2]), to_nm(run[-1][1], run[-1][2])))
