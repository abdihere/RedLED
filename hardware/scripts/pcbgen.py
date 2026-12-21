"""Build, route and check the redled PCBs (KiCad 7).

  python3 pcbgen.py controller        # or: panel, all

The controller is routed by gridroute (a two-layer maze router with rip-up,
in gridroute.c/.py) with GND on both copper pours; the panel by rule.

Output: hardware/<board>/<name>.kicad_pcb (+ .kicad_pro, fp-lib-table) and
hardware/<board>/output/ (DRC report, gerbers, drill, SVG/PNG views).
"""
import json
import math
import os
import re
import subprocess
import sys
import uuid

os.environ.setdefault("KICAD7_FOOTPRINT_DIR", "/usr/share/kicad/footprints")
os.environ.setdefault("KICAD7_SYMBOL_DIR", "/usr/share/kicad/symbols")
import pcbnew  # noqa: E402

import design
import gridroute
import symlib

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
LIB = os.path.join(HW, "lib", "redled.pretty")


def mm(v):
    return pcbnew.FromMM(float(v))


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


# ---------------------------------------------------------------------------
# project footprints that are not in the KiCad library
# ---------------------------------------------------------------------------
def _line(fp, layer, x1, y1, x2, y2, w=0.12):
    s = pcbnew.FP_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
    s.SetLayer(layer)
    s.SetStart0(V(x1, y1))
    s.SetEnd0(V(x2, y2))
    s.SetWidth(mm(w))
    fp.Add(s)


def _rect(fp, layer, x1, y1, x2, y2, w=0.12):
    for a in ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)):
        _line(fp, layer, *a, w=w)


def _pad(fp, num, x, y, size, drill, shape=pcbnew.PAD_SHAPE_CIRCLE, oval_drill=None):
    p = pcbnew.PAD(fp)
    p.SetNumber(str(num))
    p.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
    p.SetLayerSet(p.PTHMask())
    p.SetShape(shape)
    p.SetSize(V(*size) if isinstance(size, tuple) else V(size, size))
    if oval_drill:
        p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
        p.SetDrillSize(V(*oval_drill))
    else:
        p.SetDrillSize(V(drill, drill))
    p.SetPos0(V(x, y))
    p.SetPosition(V(x, y))
    fp.Add(p)


def make_library():
    os.makedirs(LIB, exist_ok=True)

    # KCD1-style mini rocker switch, 2 solder lugs, body 15 x 21 mm
    fp = pcbnew.FOOTPRINT(None)
    fp.SetFPID(pcbnew.LIB_ID("redled", "SW_Rocker_KCD1_2pin"))
    fp.SetDescription("Mini rocker switch KCD1 (21 x 15 mm), 2 lugs, PCB mount")
    fp.SetReference("SW**")
    for n, y in ((1, -3.75), (2, 3.75)):
        _pad(fp, n, 0, y, (2.4, 4.4), None, pcbnew.PAD_SHAPE_OVAL, oval_drill=(1.2, 3.0))
    _rect(fp, pcbnew.F_SilkS, -7.6, -10.6, 7.6, 10.6)
    _rect(fp, pcbnew.F_CrtYd, -7.75, -10.75, 7.75, 10.75, 0.05)
    _rect(fp, pcbnew.F_Fab, -7.5, -10.5, 7.5, 10.5, 0.1)
    fp.Reference().SetPos0(V(0, -12))
    fp.Value().SetPos0(V(0, 12))
    fp.Value().SetLayer(pcbnew.F_Fab)
    pcbnew.FootprintSave(LIB, fp)

    # 3-digit 0.28" common-anode 7-segment display, 12 pins (2 x 6, 2.54 mm,
    # rows 7.62 mm apart), pinout as CA56-12 (pin 6 = 4th digit, absent)
    fp = pcbnew.FOOTPRINT(None)
    fp.SetFPID(pcbnew.LIB_ID("redled", "Display_7Seg_3Digit_0.28in_CA"))
    fp.SetDescription("3-digit 7-segment display 0.28 in, 22.4 x 10 mm, 12 pins, CA56-12 pinout")
    for i in range(6):
        x = -6.35 + i * 2.54
        _pad(fp, i + 1, x, 3.81, 1.6, 0.9, pcbnew.PAD_SHAPE_RECT if i == 0 else pcbnew.PAD_SHAPE_CIRCLE)
        _pad(fp, 12 - i, x, -3.81, 1.6, 0.9)
    _rect(fp, pcbnew.F_SilkS, -11.3, -5.1, 11.3, 5.1)
    _rect(fp, pcbnew.F_CrtYd, -11.45, -5.25, 11.45, 5.25, 0.05)
    _rect(fp, pcbnew.F_Fab, -11.2, -5.0, 11.2, 5.0, 0.1)
    _line(fp, pcbnew.F_SilkS, -7.6, 5.4, -5.1, 5.4)          # pin 1 mark
    fp.Reference().SetPos0(V(0, -6.5))
    fp.Value().SetPos0(V(0, 6.5))
    fp.Value().SetLayer(pcbnew.F_Fab)
    pcbnew.FootprintSave(LIB, fp)

    # M3 metal spacer used as a contact between the boards: plated hole, 5.6 mm pad
    fp = pcbnew.FOOTPRINT(None)
    fp.SetFPID(pcbnew.LIB_ID("redled", "Spacer_M3_Pad5.6"))
    fp.SetDescription("M3 spacer/standoff as an electrical contact between stacked boards")
    _pad(fp, 1, 0, 0, 5.6, 3.2)
    c = pcbnew.FP_SHAPE(fp, pcbnew.SHAPE_T_CIRCLE)
    c.SetLayer(pcbnew.B_CrtYd)                # the spacer body is on the back
    c.SetStart0(V(0, 0))
    c.SetEnd0(V(3.0, 0))
    c.SetWidth(mm(0.05))
    fp.Add(c)
    fp.Reference().SetPos0(V(0, -4))
    fp.Reference().SetVisible(False)
    fp.Value().SetPos0(V(0, 4))
    fp.Value().SetLayer(pcbnew.F_Fab)
    pcbnew.FootprintSave(LIB, fp)


def load_footprint(fpid):
    lib, name = fpid.split(":")
    path = LIB if lib == "redled" else os.path.join(design.FP, lib + ".pretty")
    fp = pcbnew.FootprintLoad(path, name)
    if fp is None:
        raise SystemExit("footprint not found: " + fpid)
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    return fp


# ---------------------------------------------------------------------------
# board construction
# ---------------------------------------------------------------------------
def outline(board, b):
    """Rectangle with 2 mm rounded corners and notches cut in from the right edge."""
    W, H, r = b.width, b.height, 2.0
    segs = []
    # right edge goes down from (W, r) to (W, H - r), broken by slots
    segs.append(("line", (r, 0), (W - r, 0)))
    segs.append(("arc", (W - r, 0), (W - r + r * math.sin(math.pi / 4), r - r * math.cos(math.pi / 4)), (W, r)))
    y = r
    for (sx, sy, sw, sh) in sorted(b.slots, key=lambda s: s[1]):
        segs.append(("line", (W, y), (W, sy)))
        segs.append(("line", (W, sy), (sx, sy)))
        segs.append(("line", (sx, sy), (sx, sy + sh)))
        segs.append(("line", (sx, sy + sh), (W, sy + sh)))
        y = sy + sh
    segs.append(("line", (W, y), (W, H - r)))
    c = r - r * math.cos(math.pi / 4)
    segs.append(("arc", (W, H - r), (W - c, H - c), (W - r, H)))
    segs.append(("line", (W - r, H), (r, H)))
    segs.append(("arc", (r, H), (c, H - c), (0, H - r)))
    segs.append(("line", (0, H - r), (0, r)))
    segs.append(("arc", (0, r), (c, c), (r, 0)))
    for kind, *p in segs:
        s = pcbnew.PCB_SHAPE(board)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        if kind == "line":
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(V(*p[0]))
            s.SetEnd(V(*p[1]))
        else:
            s.SetShape(pcbnew.SHAPE_T_ARC)
            s.SetArcGeometry(V(*p[0]), V(*p[1]), V(*p[2]))
        board.Add(s)


def text(board, t, x, y, size, side, rot=0):
    pt = pcbnew.PCB_TEXT(board)
    pt.SetText(t)
    pt.SetPosition(V(x, y))
    pt.SetLayer(pcbnew.F_SilkS if side == "F" else pcbnew.B_SilkS)
    pt.SetTextSize(V(size, size))
    pt.SetTextThickness(mm(max(0.15, size * 0.15)))
    if side == "B":
        pt.SetMirrored(True)
    if rot:
        pt.SetTextAngleDegrees(rot)
    board.Add(pt)


def build(b, out_dir):
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    nets = {}

    def net(name):
        if name not in nets:
            n = pcbnew.NETINFO_ITEM(board, name)
            board.Add(n)
            nets[name] = n
        return nets[name]

    outline(board, b)
    sch_uuids = {}
    for p in b.parts:
        fp = load_footprint(p.footprint)
        board.Add(fp)
        fp.SetReference(p.ref)
        fp.SetValue(p.value)
        fp.SetOrientationDegrees(p.rot)
        if p.side == "B":
            fp.Flip(fp.GetPosition(), False)
        bb = fp.GetBoundingBox(False, False)
        c = bb.GetCenter()
        fp.Move(pcbnew.VECTOR2I(mm(p.x) - c.x, mm(p.y) - c.y))
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, "redled/%s/%s" % (b.name, p.ref)))
        sch_uuids[p.ref] = u
        fp.SetPath(pcbnew.KIID_PATH("/" + u))
        pinmap = symlib.resolve(p.lib_id, p.pins)
        for pad in fp.Pads():
            n = pad.GetNumber()
            if n in pinmap:
                pad.SetNet(net(pinmap[n]))
        # reference text on the fab layer for small SMD parts keeps the silkscreen readable
        if (b.name, p.ref) in (("redled-panel", "R51"), ("redled-controller", "J4")):
            fp.SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
        fp.Reference().SetTextSize(V(0.8, 0.8))
        fp.Reference().SetTextThickness(mm(0.12))
    for i, (x, y) in enumerate(b.holes):
        fp = load_footprint("MountingHole:MountingHole_3.2mm_M3")
        board.Add(fp)
        fp.SetReference("MH%d" % (i + 1))
        fp.SetPosition(V(x, y))
        fp.Reference().SetVisible(False)
    for t in b.texts:
        text(board, *t)
    for (x1, y1, x2, y2, side) in b.lines:
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(pcbnew.F_SilkS if side == "F" else pcbnew.B_SilkS)
        s.SetStart(V(x1, y1))
        s.SetEnd(V(x2, y2))
        s.SetWidth(mm(0.3))
        board.Add(s)

    tb = board.GetTitleBlock()
    tb.SetTitle(b.title)
    tb.SetRevision("1")

    ds = board.GetDesignSettings()
    ds.m_TrackMinWidth = mm(0.2)
    ds.m_ViasMinSize = mm(0.6)
    ds.m_MinThroughDrill = mm(0.3)
    ds.m_MinClearance = mm(0.2)
    ds.m_CopperEdgeClearance = mm(0.4)
    ds.m_HoleClearance = mm(0.25)
    ds.m_HoleToHoleMin = mm(0.3)
    ds.m_SolderMaskMinWidth = mm(0)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, b.name + ".kicad_pcb")
    write_project(b, out_dir)
    pcbnew.SaveBoard(path, board)
    return path, sch_uuids


def write_project(b, out_dir):
    classes = [{"name": "Default", "clearance": 0.15, "track_width": 0.2, "via_diameter": 0.6,
                "via_drill": 0.3, "diff_pair_gap": 0.25, "diff_pair_width": 0.2,
                "microvia_diameter": 0.3, "microvia_drill": 0.1, "wire_width": 6, "bus_width": 12,
                "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                "schematic_color": "rgba(0, 0, 0, 0.000)"}]
    patterns = []
    for netname, w in sorted(b.power_nets.items()):
        cname = "W%03d" % int(round(w * 100))
        if not any(c["name"] == cname for c in classes):
            c = dict(classes[0])
            c.update(name=cname, track_width=w, clearance=0.2, via_diameter=0.8, via_drill=0.4)
            classes.append(c)
        patterns.append({"netclass": cname, "pattern": netname})
    pro = {
        "board": {"design_settings": {"rules": {"min_clearance": 0.15, "min_resolved_spokes": 1, "min_track_width": 0.2,
                                                "min_via_diameter": 0.6, "min_through_hole_diameter": 0.3,
                                                "min_copper_edge_clearance": 0.4}}},
        "meta": {"filename": b.name + ".kicad_pro", "version": 1},
        "net_settings": {"classes": classes, "meta": {"version": 3}, "net_colors": None,
                         "netclass_assignments": None, "netclass_patterns": patterns},
        "pcbnew": {"last_paths": {}},
        "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": [["00000000-0000-0000-0000-000000000000", ""]],
    }
    with open(os.path.join(out_dir, b.name + ".kicad_pro"), "w") as f:
        json.dump(pro, f, indent=2)
    with open(os.path.join(out_dir, "fp-lib-table"), "w") as f:
        f.write('(fp_lib_table\n  (version 7)\n  (lib (name "redled")(type "KiCad")'
                '(uri "${KIPRJMOD}/../lib/redled.pretty")(options "")(descr "redled project footprints"))\n)\n')


# ---------------------------------------------------------------------------
# panel routing
# ---------------------------------------------------------------------------
def add_track(board, net, layer, pts, width):
    for a, b in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(pcbnew.VECTOR2I(int(a[0]), int(a[1])))
        t.SetEnd(pcbnew.VECTOR2I(int(b[0]), int(b[1])))
        t.SetWidth(mm(width))
        t.SetLayer(layer)
        t.SetNet(net)
        board.Add(t)


def route_panel(path):
    """The LED panel is regular, so it is routed by rule instead of an autorouter.
    +12V reaches the resistors through the back copper pour and LED_K the
    cathodes through the front pour; the tracks below join each resistor to
    its string and the two LEDs of a string, and bring the centre LED out."""
    board = pcbnew.LoadBoard(path)
    pads = {}
    for fp in board.GetFootprints():
        for p in fp.Pads():
            pads.setdefault(p.GetNetname(), []).append((fp.GetReference(), p))
    nets = board.GetNetsByName()
    B, F = pcbnew.B_Cu, pcbnew.F_Cu
    n_strings = sum(1 for k in pads if k.startswith("S") and k.endswith("_A"))
    for n in range(1, n_strings + 1):
        # resistor -> top anode: up from the resistor pad, then across
        (ra, rp), (da, dp) = sorted(pads["S%d_A" % n], key=lambda t: t[0][0] != "R")
        r, d = rp.GetPosition(), dp.GetPosition()
        add_track(board, nets["S%d_A" % n], B, [(r.x, r.y), (r.x, d.y), (d.x, d.y)], 0.4)
        # top cathode -> bottom anode: down the cathode side, then a short dogleg
        (m1, p1), (m2, p2) = sorted(pads["S%d_M" % n], key=lambda t: t[1].GetPosition().y)
        a, c = p1.GetPosition(), p2.GetPosition()
        bend = c.y - mm(3.2)
        add_track(board, nets["S%d_M" % n], B,
                  [(a.x, a.y), (a.x, bend), (c.x, bend + abs(c.x - a.x)), (c.x, c.y)], 0.4)
    # centre LED: anode to its resistor on the back, cathode up the middle on the front
    ca = [p for r, p in pads["CEN_A"]]
    add_track(board, nets["CEN_A"], B, [(ca[0].GetPosition().x, ca[0].GetPosition().y),
                                         (ca[1].GetPosition().x, ca[1].GetPosition().y)], 0.4)
    ck = sorted([p for r, p in pads["CEN_K"]], key=lambda p: p.GetPosition().y)
    top, led = ck[0].GetPosition(), ck[1].GetPosition()
    lane = top.y                              # the spacer row lies between LED rows 2 and 3
    add_track(board, nets["CEN_K"], F, [(led.x, led.y), (led.x, lane), (top.x, lane), (top.x, top.y)], 0.4)
    pcbnew.SaveBoard(path, board)
    return board


def pours(board, b, layers_nets):
    """Copper pours over the whole board, filled."""
    W, H = b.width, b.height
    nets = board.GetNetsByName()
    for layer, netname in layers_nets:
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNetCode(nets[netname].GetNetCode())
        ol = z.Outline()
        ol.NewOutline()
        for x, y in ((0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)):
            ol.Append(mm(x), mm(y))
        z.SetLocalClearance(mm(0.3))
        z.SetMinThickness(mm(0.25))
        z.SetThermalReliefGap(mm(0.4))
        z.SetThermalReliefSpokeWidth(mm(0.5))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def dedupe_vias(board):
    seen = set()
    for t in list(board.GetTracks()):
        if isinstance(t, pcbnew.PCB_VIA):
            k = (t.GetPosition().x, t.GetPosition().y, t.GetNetCode())
            if k in seen:
                board.Delete(t)
            seen.add(k)


def _box(item, grow=0.0):
    bb = item.GetBoundingBox()
    g = mm(grow)
    return (bb.GetLeft() - g, bb.GetTop() - g, bb.GetRight() + g, bb.GetBottom() + g)


def _hit(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def clean_silk(board):
    """Keep reference and board texts off pads, vias, the board edge and other
    silk: each moves to the nearest free spot, or is hidden if there is none.
    Footprint outlines stay as in the library; where they cross a pad the
    gerber export clips them at the solder mask opening."""
    F_SILK, B_SILK = pcbnew.F_SilkS, pcbnew.B_SilkS
    e = board.GetBoardEdgesBoundingBox()
    m = mm(0.3)
    inner = (e.GetLeft() + m, e.GetTop() + m, e.GetRight() - m, e.GetBottom() - m)
    vias = [_box(t, 0.15) for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]

    def copper(mask_layer):
        out = []
        for f in board.GetFootprints():
            for p in f.Pads():
                if p.IsOnLayer(mask_layer):
                    out.append((f.GetReference(), _box(p, 0.15)))
        return out + [(None, v) for v in vias]
    obstacles = {F_SILK: copper(pcbnew.F_Mask), B_SILK: copper(pcbnew.B_Mask)}

    def clear(item, own=None, extra=()):
        bb = _box(item)
        if bb[0] < inner[0] or bb[1] < inner[1] or bb[2] > inner[2] or bb[3] > inner[3]:
            return False
        if any(ref != own and _hit(o, bb) for ref, o in obstacles[item.GetLayer()]):
            return False
        return not any(_hit(o, bb) for o in extra)

    placed = {F_SILK: [], B_SILK: []}            # texts: board texts first, then references
    for f in board.GetFootprints():
        for g in f.GraphicalItems():
            if g.GetLayer() in placed and not isinstance(g, pcbnew.PCB_TEXT):
                placed[g.GetLayer()].append(_box(g))
    for g in board.GetDrawings():
        if isinstance(g, pcbnew.PCB_TEXT) and g.GetLayer() in placed:
            place_text(g, None, clear, placed)
    for f in board.GetFootprints():
        r = f.Reference()
        if r.IsVisible() and r.GetLayer() in placed:
            place_text(r, None, clear, placed)


def place_text(t, own, clear, placed):
    layer = t.GetLayer()
    home = t.GetPosition()
    tries = [(0, 0)] + [(dx * r, dy * r) for r in (1.0, 1.6, 2.2, 2.8, 3.6, 4.5, 5.5)
                        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0),
                                       (-1, -1), (1, -1), (-1, 1), (1, 1))]
    for dx, dy in tries:
        t.SetPosition(pcbnew.VECTOR2I(home.x + int(dx * 1e6), home.y + int(dy * 1e6)))
        if clear(t, own, placed[layer]):
            placed[layer].append(_box(t))
            return
    t.SetPosition(home)
    t.SetVisible(False)


# ---------------------------------------------------------------------------
# checks and outputs
# ---------------------------------------------------------------------------
def drc(path, out):
    board = pcbnew.LoadBoard(path)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    rpt = os.path.join(out, "drc.txt")
    pcbnew.WriteDRCReport(board, rpt, pcbnew.EDA_UNITS_MILLIMETRES, True)
    txt = open(rpt).read().replace(os.path.dirname(path) + os.sep, "")
    with open(rpt, "w") as f:
        f.write(txt)
    counts = {k: int(v) for v, k in re.findall(r"\*\* Found (\d+) (\w[\w ]*?)\s*\*\*", txt)}
    return txt, counts


def outputs(path, out, name, routed=True):
    import shutil
    g = os.path.join(out, "gerbers")
    for old in (g, os.path.join(out, name + "-gerbers.zip")):
        if os.path.isdir(old):
            shutil.rmtree(old)
        elif os.path.exists(old):
            os.remove(old)
    views(path, out, name)
    if not routed:
        print("  not fully routed: no gerbers written")
        return
    os.makedirs(g, exist_ok=True)
    subprocess.run(["kicad-cli", "pcb", "export", "gerbers", "-o", g + "/",
                    "-l", "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts",
                    "--subtract-soldermask", path], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["kicad-cli", "pcb", "export", "drill", "-o", g + "/", "--generate-map",
                    "--map-format", "pdf", path], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["zip", "-qj", os.path.join(out, name + "-gerbers.zip")] +
                   [os.path.join(g, f) for f in sorted(os.listdir(g))], check=True)
    shutil.rmtree(g)


def views(path, out, name):
    for view, layers, mirror in (("front", "F.Cu,F.SilkS,F.Mask,Edge.Cuts", False),
                                 ("back", "B.Cu,B.SilkS,B.Mask,Edge.Cuts", True)):
        svg = os.path.join(out, "%s-%s.svg" % (name, view))
        cmd = ["kicad-cli", "pcb", "export", "svg", "-o", svg, "-l", layers, "--page-size-mode", "2",
               "--exclude-drawing-sheet", path]
        if mirror:
            cmd.insert(4, "--mirror")
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["rsvg-convert", "-w", "1600", "-b", "white", "-o", svg[:-4] + ".png", svg], check=True)
        os.remove(svg)


def run(which):
    b = design.BOARDS[which]()
    out_dir = os.path.join(HW, which)
    print("== %s" % b.name, flush=True)
    path, _ = build(b, out_dir)
    if which == "panel":
        board = route_panel(path)
    else:
        board = pcbnew.LoadBoard(path)
        gridroute.fanout(board, b.power_nets, "GND")
        gridroute.autoroute(board, b.power_nets, skip=("GND",))
    zones = [(pcbnew.F_Cu, "GND"), (pcbnew.B_Cu, "GND")] if which == "controller" else \
            [(pcbnew.F_Cu, "LED_K"), (pcbnew.B_Cu, "+12V")]
    pours(board, b, zones)
    if which == "controller":
        gridroute.stitch(board, b.power_nets, "GND",
                         fill=lambda: pcbnew.ZONE_FILLER(board).Fill(board.Zones()))
    dedupe_vias(board)
    clean_silk(board)
    pcbnew.SaveBoard(path, board)
    write_project(b, out_dir)             # SaveBoard rewrites the project file without the net classes
    out = os.path.join(out_dir, "output")
    os.makedirs(out, exist_ok=True)
    txt, counts = drc(path, out)
    print("  DRC:", counts)
    outputs(path, out, b.name, routed=counts.get("unconnected pads", 1) == 0)
    return counts


if __name__ == "__main__":
    make_library()
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    for w in (["controller", "panel"] if which == "all" else [which]):
        run(w)
