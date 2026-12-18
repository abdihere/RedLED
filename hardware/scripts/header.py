"""Draw docs/img/header.png: the controller and the LED panel, lit, for the README.

Positions come from design.py, so the picture follows the real layout.
  pip install cairocffi && python3 header.py
"""
import math
import os

import cairocffi as cairo

import design

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "docs", "img", "header.png")

W, H = 1800, 640
S = 4.3                                  # pixels per millimetre
MASK = (0.79, 0.81, 0.76)                # pale solder mask, as on the original boards
SILK = (0.98, 0.98, 0.96)
FONT = "DejaVu Sans"


def rrect(c, x, y, w, h, r):
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()


def shadow(c, x, y, w, h, r):
    for i in range(18, 0, -1):
        c.set_source_rgba(0, 0, 0, 0.035)
        rrect(c, x - i + 10, y - i + 16, w + 2 * i, h + 2 * i, r + i)
        c.fill()


def glow(c, x, y, r, rgb, a=0.55):
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    g.add_color_stop_rgba(0, rgb[0], rgb[1], rgb[2], a)
    g.add_color_stop_rgba(0.35, rgb[0], rgb[1], rgb[2], a * 0.35)
    g.add_color_stop_rgba(1, rgb[0], rgb[1], rgb[2], 0)
    c.set_source(g)
    c.arc(x, y, r, 0, 2 * math.pi)
    c.fill()


def led(c, x, y, d_mm, lit=True, rgb=(1, 1, 1)):
    r = d_mm / 2 * S
    c.set_source_rgba(0, 0, 0, 0.25)
    c.arc(x + 2, y + 3, r * 1.08, 0, 2 * math.pi)
    c.fill()
    g = cairo.RadialGradient(x - r * 0.3, y - r * 0.35, r * 0.1, x, y, r)
    if lit:
        g.add_color_stop_rgb(0, 1, 1, 1)
        g.add_color_stop_rgb(0.55, 0.93 * rgb[0] + 0.05, 0.95 * rgb[1] + 0.03, 0.98 * rgb[2])
        g.add_color_stop_rgb(1, 0.70 * rgb[0], 0.74 * rgb[1], 0.80 * rgb[2])
    else:
        g.add_color_stop_rgb(0, 0.95, 0.85, 0.85)
        g.add_color_stop_rgb(1, 0.55 * rgb[0], 0.3, 0.3)
    c.set_source(g)
    c.arc(x, y, r, 0, 2 * math.pi)
    c.fill()
    c.set_source_rgba(1, 1, 1, 0.9)
    c.arc(x - r * 0.35, y - r * 0.4, r * 0.18, 0, 2 * math.pi)
    c.fill()


def text(c, s, x, y, size, rgb=SILK, bold=False, anchor="middle", alpha=1.0):
    c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    c.set_font_size(size)
    x_bearing, _yb, width, _h, _xa, _ya = c.text_extents(s)
    dx = {"middle": -width / 2 - x_bearing, "start": 0, "end": -width - x_bearing}[anchor]
    c.move_to(x + dx, y)
    c.set_source_rgba(rgb[0], rgb[1], rgb[2], alpha)
    c.show_text(s)


SEG = {"4": "bcfg", "0": "abcdef", " ": ""}


def seven(c, x, y, w, h, ch):
    t = w * 0.18
    segs = {"a": (x + t, y, w - 2 * t, t), "g": (x + t, y + h / 2 - t / 2, w - 2 * t, t),
            "d": (x + t, y + h - t, w - 2 * t, t), "f": (x, y + t, t, h / 2 - t), "b": (x + w - t, y + t, t, h / 2 - t),
            "e": (x, y + h / 2, t, h / 2 - t), "c": (x + w - t, y + h / 2, t, h / 2 - t)}
    on = SEG.get(ch, "")
    for k, (sx, sy, sw, sh) in segs.items():
        if k in on:
            glow(c, sx + sw / 2, sy + sh / 2, max(sw, sh) * 1.2, (1, 0.15, 0.1), 0.35)
            c.set_source_rgb(1, 0.22, 0.16)
        else:
            c.set_source_rgb(0.22, 0.06, 0.06)
        rrect(c, sx + 1, sy + 1, sw - 2, sh - 2, 1.5)
        c.fill()


def panel(c, ox, oy):
    b = design.panel()
    w, h = b.width * S, b.height * S
    shadow(c, ox, oy, w, h, 12)
    c.set_source_rgb(*MASK)
    rrect(c, ox, oy, w, h, 10)
    c.fill()
    for (hx, hy) in b.holes:
        c.set_source_rgb(0.72, 0.72, 0.70)
        c.arc(ox + hx * S, oy + hy * S, 3.2 * S, 0, 2 * math.pi)
        c.fill()
        c.set_source_rgb(0.55, 0.56, 0.55)
        c.arc(ox + hx * S, oy + hy * S, 1.6 * S, 0, 2 * math.pi)
        c.fill()
    leds = [p for p in b.parts if p.ref.startswith("D")]
    for p in leds:                                     # halos first, then the LEDs on top
        glow(c, ox + p.x * S, oy + p.y * S, 8.5 * S, (1.0, 1.0, 1.0), 0.75)
    for p in leds:
        led(c, ox + p.x * S, oy + p.y * S, 3.0 if p.ref == "D101" else 5.0)
    return ox + 60 * S, oy + 4.2 * S                   # the connector, for the wires


def controller(c, ox, oy):
    b = design.controller()
    w, h = b.width * S, b.height * S
    shadow(c, ox, oy, w, h, 10)
    c.set_source_rgb(*MASK)
    rrect(c, ox, oy, w, h, 8)
    c.fill()
    bg = (0.08, 0.09, 0.11)
    for (sx, sy, sw, sh) in b.slots:                    # the two side slots
        c.set_source_rgb(*bg)
        c.rectangle(ox + sx * S, oy + sy * S, sw * S + 2, sh * S)
        c.fill()
    for (x1, y1, x2, y2, side) in b.lines:
        c.set_source_rgba(*SILK, 0.9)
        c.set_line_width(1.6)
        c.move_to(ox + x1 * S, oy + y1 * S)
        c.line_to(ox + x2 * S, oy + y2 * S)
        c.stroke()
    for (hx, hy) in b.holes:
        c.set_source_rgb(0.75, 0.75, 0.73)
        c.arc(ox + hx * S, oy + hy * S, 3.0 * S, 0, 2 * math.pi)
        c.fill()
        c.set_source_rgb(*bg)
        c.arc(ox + hx * S, oy + hy * S, 1.6 * S, 0, 2 * math.pi)
        c.fill()
    P = {p.ref: p for p in b.parts}

    def at(ref):
        return ox + P[ref].x * S, oy + P[ref].y * S

    # rocker switch
    x, y = at("SW1")
    c.set_source_rgb(0.06, 0.06, 0.07)
    rrect(c, x - 7.5 * S, y - 10.5 * S, 15 * S, 21 * S, 4)
    c.fill()
    g = cairo.LinearGradient(0, y - 8 * S, 0, y + 8 * S)
    g.add_color_stop_rgb(0, 0.22, 0.22, 0.24)
    g.add_color_stop_rgb(1, 0.08, 0.08, 0.09)
    c.set_source(g)
    rrect(c, x - 5.8 * S, y - 8.6 * S, 11.6 * S, 17.2 * S, 3)
    c.fill()
    text(c, "O", x, y - 3.2 * S, 22, (0.9, 0.9, 0.9))
    text(c, "I", x, y + 6.5 * S, 22, (0.9, 0.9, 0.9))
    # capacitors
    for ref, d, body, top in (("C1", 8, (0.30, 0.20, 0.16), (0.72, 0.72, 0.74)),
                              ("C2", 8, (0.30, 0.20, 0.16), (0.72, 0.72, 0.74)),
                              ("C3", 10, (0.30, 0.56, 0.80), (0.78, 0.80, 0.82))):
        x, y = at(ref)
        r = d / 2 * S
        c.set_source_rgba(0, 0, 0, 0.3)
        c.arc(x + 3, y + 4, r, 0, 2 * math.pi)
        c.fill()
        c.set_source_rgb(*body)
        c.arc(x, y, r, 0, 2 * math.pi)
        c.fill()
        g = cairo.RadialGradient(x - r * 0.3, y - r * 0.3, 1, x, y, r * 0.86)
        g.add_color_stop_rgb(0, 0.95, 0.95, 0.96)
        g.add_color_stop_rgb(1, *top)
        c.set_source(g)
        c.arc(x, y, r * 0.86, 0, 2 * math.pi)
        c.fill()
        c.set_source_rgba(0.4, 0.4, 0.42, 0.8)
        c.set_line_width(2)
        for a in (0, math.pi / 2):
            c.move_to(x - r * 0.5 * math.cos(a), y - r * 0.5 * math.sin(a))
            c.line_to(x + r * 0.5 * math.cos(a), y + r * 0.5 * math.sin(a))
        c.stroke()
    # barrel jack
    x, y = at("J1")
    c.set_source_rgb(0.07, 0.07, 0.08)
    rrect(c, x - 8 * S, y - 5.5 * S, 14 * S, 11 * S, 3)
    c.fill()
    c.set_source_rgb(0.25, 0.25, 0.27)
    c.arc(x - 8 * S + 4, y, 3 * S, -math.pi / 2, math.pi / 2)
    c.fill()
    # PROG header
    x, y = at("J3")
    c.set_source_rgb(0.08, 0.08, 0.09)
    c.rectangle(x - 7.6 * S, y - 1.25 * S, 15.24 * S, 2.5 * S)
    c.fill()
    for i in range(6):
        c.set_source_rgb(0.85, 0.70, 0.30)
        c.rectangle(x + (-6.35 + i * 2.54) * S - 2.5, y - 2.5, 5, 5)
        c.fill()
    # MOSFET, TO-220 lying down
    x, y = at("Q1")
    c.set_source_rgb(0.70, 0.71, 0.73)
    rrect(c, x - 10 * S, y - 5 * S, 9 * S, 10 * S, 3)
    c.fill()
    c.set_source_rgb(*MASK)
    c.arc(x - 6 * S, y, 1.8 * S, 0, 2 * math.pi)
    c.fill()
    c.set_source_rgb(0.08, 0.08, 0.09)
    c.rectangle(x - 1.5 * S, y - 5 * S, 9 * S, 10 * S)
    c.fill()
    text(c, "IOR", x + 3 * S, y + 1.5 * S, 12, (0.6, 0.6, 0.6))
    for i in (-2.54, 0, 2.54):
        c.set_source_rgb(0.80, 0.80, 0.82)
        c.rectangle(x + 7.5 * S, y + i * S - 2, 3 * S, 4)
        c.fill()
    # display
    x, y = at("DS1")
    c.set_source_rgb(0.05, 0.05, 0.06)
    rrect(c, x - 11.2 * S, y - 5 * S, 22.4 * S, 10 * S, 3)
    c.fill()
    for i, ch in enumerate(" 40"):
        seven(c, x + (-9.2 + i * 6.9) * S, y - 3.6 * S, 4.6 * S, 7.2 * S, ch)
    # knob
    x, y = at("ENC1")
    c.set_source_rgba(0, 0, 0, 0.35)
    c.arc(x + 4, y + 6, 6.4 * S, 0, 2 * math.pi)
    c.fill()
    g = cairo.RadialGradient(x - 8, y - 10, 2, x, y, 6.2 * S)
    g.add_color_stop_rgb(0, 0.78, 0.79, 0.80)
    g.add_color_stop_rgb(1, 0.45, 0.46, 0.48)
    c.set_source(g)
    c.arc(x, y, 6.2 * S, 0, 2 * math.pi)
    c.fill()
    c.set_source_rgb(0.30, 0.31, 0.33)
    c.set_line_width(1)
    for k in range(36):
        a = k * math.pi / 18
        c.move_to(x + 5.6 * S * math.cos(a), y + 5.6 * S * math.sin(a))
        c.line_to(x + 6.2 * S * math.cos(a), y + 6.2 * S * math.sin(a))
    c.stroke()
    c.set_source_rgb(0.15, 0.80, 0.35)
    c.set_line_width(5)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.move_to(x + 1.2 * S, y - 1.0 * S)
    c.line_to(x + 4.6 * S, y - 3.9 * S)
    c.stroke()
    # CENTRE button
    x, y = at("SW2")
    c.set_source_rgb(0.08, 0.08, 0.09)
    rrect(c, x - 3 * S, y - 3 * S, 6 * S, 6 * S, 2)
    c.fill()
    c.set_source_rgb(0.18, 0.18, 0.2)
    c.arc(x, y, 1.7 * S, 0, 2 * math.pi)
    c.fill()
    # USB-C and panel connector
    x, y = at("J4")
    c.set_source_rgb(0.76, 0.77, 0.79)
    rrect(c, x - 4.5 * S, oy - 1.2 * S, 9 * S, 7.5 * S, 6)
    c.fill()
    c.set_source_rgb(0.15, 0.15, 0.16)
    rrect(c, x - 3.3 * S, oy - 1.2 * S, 6.6 * S, 2.2 * S, 4)
    c.fill()
    x, y = at("J2")
    c.set_source_rgb(0.96, 0.95, 0.90)
    c.rectangle(x - 5 * S, y - 2.9 * S, 10 * S, 5.8 * S)
    c.fill()
    # mode LEDs: HERTZ lit
    x, y = at("D2")
    glow(c, x, y, 9 * S, (1, 1, 1), 0.45)
    led(c, x, y, 3.0)
    x, y = at("D3")
    led(c, x, y, 3.0, lit=False, rgb=(1, 0.3, 0.3))
    for (s, tx, ty, size, side, rot) in b.texts:
        if side == "F":
            text(c, s, ox + tx * S, oy + ty * S + size * S * 0.35, size * S * 0.95)
    return ox + P["J2"].x * S, oy + P["J2"].y * S


def wires(c, a, b):
    for i, rgb in enumerate(((0.85, 0.12, 0.10), (0.08, 0.08, 0.09), (0.95, 0.95, 0.95))):
        dx = (i - 1) * 2.5 * S
        x0, y0 = a[0] + dx, a[1]
        x1, y1 = b[0] + dx, b[1]
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_source_rgba(0, 0, 0, 0.35)
        c.set_line_width(9)
        c.move_to(x0 + 3, y0 + 5)
        c.curve_to(x0 + 3, y0 - 75, x1 + 3, y1 - 330, x1 + 3, y1 + 5)
        c.stroke()
        c.set_source_rgb(*rgb)
        c.set_line_width(7)
        c.move_to(x0, y0)
        c.curve_to(x0, y0 - 75, x1, y1 - 330, x1, y1)
        c.stroke()


def main():
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    c = cairo.Context(surf)
    g = cairo.LinearGradient(0, 0, W, H)
    g.add_color_stop_rgb(0, 0.10, 0.11, 0.14)
    g.add_color_stop_rgb(1, 0.05, 0.06, 0.07)
    c.set_source(g)
    c.paint()
    glow(c, 330, 330, 520, (0.55, 0.70, 1.0), 0.16)

    p_conn = panel(c, 70, 60)
    c_conn = controller(c, 1320 - 50 * S, 250)
    wires(c, p_conn, c_conn)

    text(c, "redled", 655, 330, 96, (0.97, 0.97, 0.97), bold=True, anchor="start")
    text(c, "flicker LED stimulator", 660, 378, 30, (0.78, 0.80, 0.84), anchor="start")
    text(c, "firmware  \u00b7  PC software  \u00b7  hardware", 660, 418, 22, (0.55, 0.58, 0.64), anchor="start")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    surf.write_to_png(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
