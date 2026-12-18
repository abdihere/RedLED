"""Generate the KiCad schematics from design.py and check them.

Every pin gets a net label (no wires), so the drawing stays readable and the
connectivity is exactly that of the PCB. After writing, the schematic's own
netlist (kicad-cli) is compared with the design, net by net.

  python3 schgen.py all
"""
import os
import re
import subprocess
import sys
import uuid

import design
import symlib
from symlib import Q

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
GRID = 2.54
FONT = 1.27


def U(*parts):
    return Q(str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(str(p) for p in parts))))


def snap(v):
    return round(v / GRID) * GRID


def body_box(lib_id):
    """Rough bounding box of the symbol graphics and pins (symbol coordinates)."""
    node = symlib.symbol(lib_id)
    xs, ys = [0.0], [0.0]

    def walk(n):
        for x in n:
            if isinstance(x, list):
                if x and x[0] in ("xy", "start", "end", "center", "mid") and len(x) >= 3:
                    try:
                        xs.append(float(x[1]))
                        ys.append(float(x[2]))
                    except ValueError:
                        pass
                if x and x[0] == "pin":
                    continue
                walk(x)
    for sub in symlib.find(node, "symbol"):
        walk(sub)
    for (_n, _num, x, y, _a, _u) in symlib.pins(lib_id):
        xs.append(x)
        ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def footprint_box(part, nets):
    """Extent of a placed symbol including its labels, in sheet coordinates relative
    to the symbol origin: (left, top, right, bottom)."""
    x0, y0, x1, y1 = body_box(part.lib_id)
    left, right, top, bottom = x0, x1, -y1, -y0
    for (name, num, px, py, ang, unit) in symlib.pins(part.lib_id):
        net = nets.get(num)
        ln = (len(net) * FONT * 0.75 + 2.5) if net else 1.5
        sx, sy = px, -py
        if ang == 0:
            left = min(left, sx - ln)
        elif ang == 180:
            right = max(right, sx + ln)
        elif ang == 90:
            bottom = max(bottom, sy + ln)
        else:
            top = min(top, sy - ln)
    return left - 2, top - 4, right + 2, bottom + 4


def effects(hide=False, justify=None, size=FONT):
    e = ["effects", ["font", ["size", size, size]]]
    if justify:
        e.append(["justify"] + justify)
    if hide:
        e.append("hide")
    return e


def prop(name, value, x, y, hide=False, pid=0, angle=0):
    return ["property", Q(name), Q(value), ["at", x, y, angle], effects(hide)]


def place_parts(b, resolved, width, margin=25.4):
    """Shelf packing, in design order, skipping the title block corner."""
    pos = {}
    x, y, row_h = margin, margin, 0.0
    for p in b.parts:
        l, t, r, bt = footprint_box(p, resolved[p.ref])
        w, h = r - l, bt - t
        if x + w > width - margin and x > margin:
            x, y = margin, y + row_h + 5
            row_h = 0.0
        pos[p.ref] = (snap(x - l), snap(y - t))
        x += w + 5
        row_h = max(row_h, h)
    return pos, y + row_h


def build(b, out_dir):
    resolved = {p.ref: symlib.resolve(p.lib_id, p.pins) for p in b.parts}
    for paper, width, height in (("A3", 420.0, 297.0), ("A2", 594.0, 420.0), ("A1", 841.0, 594.0),
                                 ("A0", 1189.0, 841.0)):
        pos, used = place_parts(b, resolved, width)
        if used < height - 75:          # leave room for the notes and the title block
            break
    root = U(b.name, "root")

    lib_ids = sorted(set(p.lib_id for p in b.parts) | {"power:PWR_FLAG"})
    sch = ["kicad_sch", ["version", 20230121], ["generator", "eeschema"], ["uuid", root],
           ["paper", Q(paper)],
           ["title_block", ["title", Q(b.title)], ["rev", Q("1")],
            ["company", Q("redled - reconstruction of the ZECI flicker LED stimulator")],
            ["comment", 1, Q("Generated from hardware/scripts/design.py - edit that file, not this one")],
            ["comment", 2, Q("Every pin carries a net label; labels with the same name are connected")]],
           ["lib_symbols"] + [symlib.symbol(l) for l in lib_ids]]

    def add_symbol(lib_id, ref, value, footprint, x, y, pin_nums, uid, hide_ref=False):
        node = ["symbol", ["lib_id", Q(lib_id)], ["at", x, y, 0], ["unit", 1],
                ["in_bom", "no" if lib_id.startswith("power:") else "yes"], ["on_board", "yes"],
                ["dnp", "no"], ["uuid", uid]]
        x0, y0, x1, y1 = body_box(lib_id)
        node.append(prop("Reference", ref, x + x1 + 1.27, y - y1 - 1.27, hide=hide_ref))
        node.append(prop("Value", value, x + x1 + 1.27, y - y0 + 1.27))
        node.append(prop("Footprint", footprint, x, y, hide=True))
        node.append(prop("Datasheet", "~", x, y, hide=True))
        for num in pin_nums:
            node.append(["pin", Q(num), ["uuid", U(uid, num)]])
        node.append(["instances", ["project", Q(b.name),
                                   ["path", Q("/" + root), ["reference", Q(ref)], ["unit", 1]]]])
        sch.append(node)

    def label(net, x, y, ang):
        lab_ang = {0: 180, 180: 0, 90: 270, 270: 90}[int(ang) % 360]
        just = ["right"] if lab_ang in (180, 270) else ["left"]
        sch.append(["label", Q(net), ["at", x, y, lab_ang], ["fields_autoplaced"],
                    effects(justify=just + ["bottom"]), ["uuid", U(b.name, "label", net, x, y)]])

    nc = 0
    for p in b.parts:
        x, y = pos[p.ref]
        uid = Q(str(uuid.uuid5(uuid.NAMESPACE_URL, "redled/%s/%s" % (b.name, p.ref))))
        ps = symlib.pins(p.lib_id)
        add_symbol(p.lib_id, p.ref, p.value, p.footprint, x, y, sorted(set(q[1] for q in ps)), uid)
        for (name, num, px, py, ang, unit) in ps:
            sx, sy = round(x + px, 4), round(y - py, 4)
            net = resolved[p.ref].get(num)
            if net:
                label(net, sx, sy, ang)
            else:
                nc += 1
                sch.append(["no_connect", ["at", sx, sy], ["uuid", U(b.name, "nc", p.ref, num)]])

    # power flags: the supply nets come in through passive parts
    flags = [n for n in ("GND", "+12V") if any(n in r.values() for r in resolved.values())]
    fx = width - 120
    for i, net in enumerate(flags):
        x, y = snap(fx + i * 25), snap(height - 70)
        add_symbol("power:PWR_FLAG", "#FLG0%d" % (i + 1), "PWR_FLAG", "", x, y, ["1"],
                   U(b.name, "flag", net), hide_ref=True)
        label(net, x, y, 90)

    notes = NOTES.get(b.name)
    if notes:
        sch.append(["text", Q(notes), ["at", 25.4, snap(height - 60), 0],
                    effects(justify=["left", "bottom"]), ["uuid", U(b.name, "notes")]])
    sch.append(["sheet_instances", ["path", Q("/"), ["page", Q("1")]]])

    path = os.path.join(out_dir, b.name + ".kicad_sch")
    with open(path, "w") as f:
        f.write(symlib.dump(sch) + "\n")
    return path, resolved, nc


NOTES = {
    "redled-controller": (
        "Reconstruction from photos of the original board and from the firmware pin map (firmware/src/board.h).\n"
        "Same pin functions as the original, so firmware 6 runs unchanged. Additions: USB-C with CH340C (USB serial,\n"
        "powered from the board's 5 V), reverse-polarity diode D1. MODE is the encoder's push switch.\n"
        "LED array on = FLICKER (PB2) high AND PWM (PB3) low: R24 feeds the gate, Q5 pulls it low while PB3 is high.\n"
        "Centre LED: Q6 gate is driven by PB5's internal pull-up, as in the original firmware; R27 holds it off in reset.\n"
        "Check the display pinout (CA56-12 style, pin 6 = 4th digit, unused) against the display you fit."),
    "redled-panel": (
        "10 x 10 white 5 mm LEDs in 50 strings of 2 (Vf about 3.1 V each) with 330 ohm: about 17 mA per string,\n"
        "0.9 A for the whole panel at 12 V. Centre LED (3 mm) with 510 ohm, switched separately.\n"
        "+12V reaches the resistors through the back copper pour, LED_K the cathodes through the front pour."),
}


def check(b, sch_path, resolved):
    """Compare the schematic's netlist (from kicad-cli) with the design."""
    net_path = sch_path.replace(".kicad_sch", ".net")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", net_path, sch_path],
                   check=True, stdout=subprocess.DEVNULL)
    root = symlib.parse(open(net_path).read())[0]
    got = {}
    for n in symlib.find(symlib.first(root, "nets"), "net"):
        name = symlib.first(n, "name")[1].lstrip("/")
        nodes = frozenset((symlib.first(x, "ref")[1], symlib.first(x, "pin")[1])
                          for x in symlib.find(n, "node") if not symlib.first(x, "ref")[1].startswith("#"))
        if nodes and not name.startswith("unconnected-"):
            got[name] = nodes
    want = {}
    for ref, pins in resolved.items():
        part = next(p for p in b.parts if p.ref == ref)
        valid = set(q[1] for q in symlib.pins(part.lib_id))
        for num, net in pins.items():
            if num in valid:
                want.setdefault(net, set()).add((ref, num))
    want = {k: frozenset(v) for k, v in want.items()}
    bad = [n for n in set(want) | set(got) if want.get(n) != got.get(n)]
    os.remove(net_path)
    return bad, len(want)


def bom(b, path):
    """Parts list grouped by value and footprint."""
    import csv
    groups = {}
    for p in b.parts:
        groups.setdefault((p.value, p.footprint, p.lib_id), []).append(p.ref)

    def key(r):
        m = re.match(r"([A-Z]+)(\d+)", r)
        return (m.group(1), int(m.group(2))) if m else (r, 0)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["qty", "value", "footprint", "references", "side"])
        for (value, fp, lib), refs in sorted(groups.items(), key=lambda kv: key(sorted(kv[1], key=key)[0])):
            refs = sorted(refs, key=key)
            sides = sorted(set(next(p.side for p in b.parts if p.ref == r) for r in refs))
            w.writerow([len(refs), value, fp.split(":")[1], " ".join(refs),
                        "/".join({"F": "front", "B": "back"}[x] for x in sides)])


def run(which):
    b = design.BOARDS[which]()
    out_dir = os.path.join(HW, which)
    os.makedirs(out_dir, exist_ok=True)
    path, resolved, nc = build(b, out_dir)
    bad, n = check(b, path, resolved)
    print("== %s: %d nets, %d unused pins marked no-connect, netlist %s" % (
        b.name, n, nc, "matches the design" if not bad else "MISMATCH in %s" % sorted(bad)[:10]))
    out = os.path.join(out_dir, "output")
    os.makedirs(out, exist_ok=True)
    bom(b, os.path.join(out, b.name + "-bom.csv"))
    subprocess.run(["kicad-cli", "sch", "export", "pdf", "-o", os.path.join(out, b.name + "-schematic.pdf"),
                    path], check=True, stdout=subprocess.DEVNULL)
    return not bad


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    ok = all([run(w) for w in (["controller", "panel"] if which == "all" else [which])])
    sys.exit(0 if ok else 1)
