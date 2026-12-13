# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The stereotype icons, drawn here as SVG paths in a 15x13 cell."""
import math
from .constants import TEXT_COLOR
from .errors import SpecError


# ---- icons: each returns markup in a 15x13 cell with top-left corner (x, y) --
# Drawn by hand after the stereotype icons in the ArchiMate 3.2 specification.
# Where the standard reuses the same symbol across layers, there is one glyph
# here (see the comments on TYPES). `fill` is the fill color of the box behind
# it: only needed where one shape in an icon must cover another (System
# Software).
def _icon(name, x, y, fill="#FCFCFA"):
    s = f'fill="none" stroke="{TEXT_COLOR}" stroke-width="1.15"'

    # ---- motivation ----------------------------------------------------
    if name == "driver":
        # steering wheel: rim, hub and four spokes — not a continuous cross,
        # which reads as a gunsight rather than a wheel
        return (f'<g {s}><circle cx="{x+7}" cy="{y+6.5}" r="6"/>'
                f'<circle cx="{x+7}" cy="{y+6.5}" r="1.9"/>'
                f'<path d="M{x+7},{y+0.5} L{x+7},{y+4.6} M{x+7},{y+8.4} L{x+7},{y+12.5} '
                f'M{x+1},{y+6.5} L{x+5.1},{y+6.5} M{x+8.9},{y+6.5} L{x+13},{y+6.5}"/></g>')
    if name == "goal":
        return (f'<g {s}><circle cx="{x+7}" cy="{y+6.5}" r="6"/>'
                f'<circle cx="{x+7}" cy="{y+6.5}" r="2.4"/></g>')
    if name == "outcome":
        # target with an arrow in it — the difference from Goal (no arrow)
        return (f'<g {s}><circle cx="{x+5.4}" cy="{y+8}" r="4.6"/>'
                f'<circle cx="{x+5.4}" cy="{y+8}" r="1.7" fill="{TEXT_COLOR}"/>'
                f'<path d="M{x+5.4},{y+8} L{x+13.6},{y+0.6}"/>'
                f'<path d="M{x+13.6},{y+0.6} L{x+10},{y+1.3} M{x+13.6},{y+0.6} '
                f'L{x+12.9},{y+4.1}"/></g>')
    if name == "principle":
        return (f'<g {s}><rect x="{x+2}" y="{y+1}" width="11" height="11" rx="1.7"/>'
                f'<path d="M{x+7.5},{y+3.4} L{x+7.5},{y+7.6}"/>'
                f'<circle cx="{x+7.5}" cy="{y+9.7}" r="0.85" fill="{TEXT_COLOR}"/></g>')
    if name == "requirement":
        return f'<path d="M{x+3},{y+1} L{x+14},{y+1} L{x+11},{y+12} L{x},{y+12} Z" {s}/>'
    if name == "constraint":
        # requirement plus a dividing stroke — the only difference the standard
        # makes
        return (f'<g {s}><path d="M{x+3},{y+1} L{x+14},{y+1} L{x+11},{y+12} L{x},{y+12} Z"/>'
                f'<path d="M{x+6.6},{y+1} L{x+3.6},{y+12}"/></g>')
    if name == "assessment":
        return (f'<g {s}><circle cx="{x+8.7}" cy="{y+4.6}" r="3.8"/>'
                f'<path d="M{x+6},{y+7.3} L{x+1.6},{y+11.9}"/></g>')
    if name == "meaning":
        return (f'<g {s}><path d="M{x+4.6},{y+9.6} a2.6,2.6 0 0 1 -0.3,-5.1 '
                f'a3.1,3.1 0 0 1 5.7,-1.4 a2.7,2.7 0 0 1 3.2,3.5 '
                f'a2.4,2.4 0 0 1 -1.7,3 Z"/>'
                f'<circle cx="{x+3}" cy="{y+11.4}" r="0.9"/>'
                f'<circle cx="{x+1.3}" cy="{y+12.6}" r="0.55"/></g>')
    if name == "value":
        return f'<ellipse cx="{x+7}" cy="{y+6.5}" rx="6.2" ry="4.2" {s}/>'

    # ---- active structure ----------------------------------------------
    if name == "actor":
        return (f'<g {s}><circle cx="{x+7}" cy="{y+3}" r="2.6"/>'
                f'<path d="M{x+7},{y+5.8} L{x+7},{y+10} M{x+3},{y+7.5} L{x+11},{y+7.5} '
                f'M{x+7},{y+10} L{x+4},{y+13} M{x+7},{y+10} L{x+10},{y+13}"/></g>')
    if name == "role":
        # horizontal cylinder with its right end face visible — also Stakeholder
        return (f'<g {s}><path d="M{x+2.6},{y+3.4} L{x+10.4},{y+3.4} '
                f'A2.2,3.1 0 0 1 {x+10.4},{y+9.6} L{x+2.6},{y+9.6} '
                f'A2.2,3.1 0 0 1 {x+2.6},{y+3.4} Z"/>'
                f'<path d="M{x+10.4},{y+3.4} A2.2,3.1 0 0 0 {x+10.4},{y+9.6}"/></g>')
    if name == "collaboration":
        return (f'<g {s}><circle cx="{x+4.9}" cy="{y+6.5}" r="4.5"/>'
                f'<circle cx="{x+9.6}" cy="{y+6.5}" r="4.5"/></g>')
    if name == "interface":
        return (f'<g {s}><path d="M{x},{y+6.5} L{x+6.2},{y+6.5}"/>'
                f'<circle cx="{x+9.8}" cy="{y+6.5}" r="3.6"/></g>')
    if name == "component":
        return (f'<g {s}><rect x="{x+3}" y="{y+1}" width="11" height="11"/>'
                f'<rect x="{x}" y="{y+3}" width="5" height="3"/>'
                f'<rect x="{x}" y="{y+7.5}" width="5" height="3"/></g>')
    if name == "node":
        return (f'<g {s}><rect x="{x}" y="{y+4}" width="10" height="8"/>'
                f'<path d="M{x},{y+4} l3.5,-3.5 l10,0 l0,8 l-3.5,3.5 M{x+10},{y+4} l3.5,-3.5"/></g>')
    if name == "device":
        return (f'<g {s}><rect x="{x+1}" y="{y+1.4}" width="12" height="8.4" rx="1.3"/>'
                f'<path d="M{x+5.4},{y+9.8} L{x+5},{y+11.4} M{x+8.6},{y+9.8} '
                f'L{x+9},{y+11.4} M{x+3.2},{y+11.9} L{x+10.8},{y+11.9}"/></g>')
    if name == "systemsoftware":
        # two discs, the front one covering the back one — hence `fill`
        return (f'<g {s}><circle cx="{x+8.7}" cy="{y+4.8}" r="4.2"/>'
                f'<circle cx="{x+6}" cy="{y+7.8}" r="4.2" fill="{fill}"/></g>')
    if name == "path":
        return (f'<g {s}><path d="M{x+3.6},{y+3.4} L{x+0.4},{y+6.5} L{x+3.6},{y+9.6}"/>'
                f'<path d="M{x+10.4},{y+3.4} L{x+13.6},{y+6.5} L{x+10.4},{y+9.6}"/>'
                f'<path d="M{x+5},{y+6.5} L{x+9},{y+6.5}"/></g>')
    if name == "network":
        d = [f'<g {s}><path d="M{x+3.6},{y+2.2} L{x+13},{y+4} L{x+10.4},{y+11} '
             f'L{x+1},{y+9.2} Z"/>']
        for px, py in ((3.6, 2.2), (13, 4), (10.4, 11), (1, 9.2)):
            d.append(f'<circle cx="{x+px}" cy="{y+py}" r="1.15" fill="{TEXT_COLOR}"/>')
        return "".join(d) + "</g>"
    if name == "equipment":
        d = [f'<g {s}>']
        for cx, cy, r in ((x + 5.3, y + 8.4, 3.1), (x + 10.7, y + 4.2, 2.2)):
            d.append(f'<circle cx="{cx}" cy="{cy}" r="{r * 0.5:.2f}"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="{r:.2f}"/>')
            for i in range(8):
                a = math.pi * i / 4
                d.append(f'<path d="M{cx + r * math.cos(a):.2f},{cy + r * math.sin(a):.2f} '
                         f'L{cx + (r + 1.4) * math.cos(a):.2f},'
                         f'{cy + (r + 1.4) * math.sin(a):.2f}"/>')
        return "".join(d) + "</g>"
    if name == "facility":
        return (f'<g {s}><path d="M{x+0.8},{y+12.2} L{x+0.8},{y+1.6} L{x+3.8},{y+1.6} '
                f'L{x+3.8},{y+12.2} Z"/>'
                f'<path d="M{x+3.8},{y+12.2} L{x+3.8},{y+7.8} L{x+7.4},{y+5.2} '
                f'L{x+7.4},{y+7.8} L{x+11},{y+5.2} L{x+11},{y+12.2} Z"/></g>')

    # ---- behavior -------------------------------------------------------
    if name == "process":
        return f'<path d="M{x},{y+3} l8,0 l0,-3 l6,6.5 l-6,6.5 l0,-3 l-8,0 z" {s}/>'
    if name == "function":
        return f'<path d="M{x+7},{y} l7,5.5 l0,7.5 l-7,-5 l-7,5 l0,-7.5 z" {s}/>'
    if name == "interaction":
        return (f'<g {s}><path d="M{x+6.3},{y+2} A4.5,4.5 0 0 0 {x+6.3},{y+11} Z"/>'
                f'<path d="M{x+8.3},{y+2} A4.5,4.5 0 0 1 {x+8.3},{y+11} Z"/></g>')
    if name == "event":
        # pennant: notch on the left, round head on the right — the difference
        # from the value stream, which comes to a point on the right
        return (f'<path d="M{x},{y+1} L{x+8},{y+1} A5.5,5.5 0 0 1 {x+8},{y+12} '
                f'L{x},{y+12} L{x+4.6},{y+6.5} Z" {s}/>')
    if name == "service":
        return f'<rect x="{x}" y="{y+2}" width="14" height="9" rx="4.5" ry="4.5" {s}/>'
    if name == "capability":
        return (f'<g {s}><rect x="{x+1}" y="{y+6}" width="6" height="6"/>'
                f'<rect x="{x+8}" y="{y+6}" width="6" height="6"/>'
                f'<rect x="{x+1}" y="{y}" width="6" height="5"/></g>')
    if name == "courseofaction":
        return (f'<g {s}><circle cx="{x+9.8}" cy="{y+4.2}" r="3.7"/>'
                f'<circle cx="{x+9.8}" cy="{y+4.2}" r="1.4" fill="{TEXT_COLOR}"/>'
                f'<path d="M{x+0.8},{y+12.4} L{x+6.3},{y+7.2}"/>'
                f'<path d="M{x+6.3},{y+7.2} L{x+2.9},{y+7.7} M{x+6.3},{y+7.2} '
                f'L{x+5.8},{y+10.6}"/></g>')
    if name == "valuestream":
        return f'<path d="M{x},{y+1} l9,0 l5,5.5 l-5,5.5 l-9,0 l5,-5.5 z" {s}/>'
    if name == "workpackage":
        cx, cy, r = x + 6.4, y + 6.4, 4.4
        a0, a1 = math.radians(15), math.radians(-30)
        p0 = (cx + r * math.cos(a0), cy + r * math.sin(a0))
        p1 = (cx + r * math.cos(a1), cy + r * math.sin(a1))
        tx, ty = -math.sin(a1), math.cos(a1)          # tangent, clockwise
        nx, ny = -ty, tx
        point = (p1[0] + 3 * tx, p1[1] + 3 * ty)
        return (f'<g {s}><path d="M{p0[0]:.2f},{p0[1]:.2f} A{r},{r} 0 1 1 '
                f'{p1[0]:.2f},{p1[1]:.2f}"/>'
                f'<path d="M{point[0]:.2f},{point[1]:.2f} '
                f'L{p1[0] + 1.9 * nx:.2f},{p1[1] + 1.9 * ny:.2f} '
                f'L{p1[0] - 1.9 * nx:.2f},{p1[1] - 1.9 * ny:.2f} Z" fill="{TEXT_COLOR}"/></g>')

    # ---- passive structure ---------------------------------------------
    if name == "object":
        return (f'<g {s}><rect x="{x}" y="{y+1}" width="14" height="11"/>'
                f'<path d="M{x},{y+4.5} L{x+14},{y+4.5}"/></g>')
    if name == "contract":
        # object plus a second stroke at the bottom — the difference the
        # standard makes
        return (f'<g {s}><rect x="{x}" y="{y+1}" width="14" height="11"/>'
                f'<path d="M{x},{y+4.2} L{x+14},{y+4.2} M{x},{y+8.8} L{x+14},{y+8.8}"/></g>')
    if name == "representation":
        # wavy bottom edge — also Deliverable
        return (f'<path d="M{x+0.5},{y+1} L{x+13.5},{y+1} L{x+13.5},{y+10.2} '
                f'q-3.25,2.6 -6.5,0 q-3.25,-2.6 -6.5,0 Z" {s}/>')
    if name == "product":
        return (f'<g {s}><rect x="{x}" y="{y+1}" width="14" height="11"/>'
                f'<path d="M{x},{y+5.2} L{x+6},{y+5.2} L{x+6},{y+1}"/></g>')
    if name == "artifact":
        return (f'<g {s}><path d="M{x+1},{y+1} l8,0 l4,4 l0,7.5 l-12,0 z"/>'
                f'<path d="M{x+9},{y+1} l0,4 l4,0"/></g>')
    if name == "material":
        return (f'<g {s}><path d="M{x+4},{y+1.4} L{x+10},{y+1.4} L{x+13},{y+6.5} '
                f'L{x+10},{y+11.6} L{x+4},{y+11.6} L{x+1},{y+6.5} Z"/>'
                f'<path d="M{x+4.2},{y+7.4} q1.4,2.4 2.8,0 q1.4,-2.4 2.8,0"/></g>')
    if name == "resource":
        return (f'<g {s}><rect x="{x}" y="{y+3.2}" width="11.6" height="7" rx="1.3"/>'
                f'<rect x="{x+11.6}" y="{y+5.2}" width="2.2" height="3"/>'
                f'<path d="M{x+3},{y+4.9} L{x+3},{y+8.5} M{x+5.8},{y+4.9} '
                f'L{x+5.8},{y+8.5} M{x+8.6},{y+4.9} L{x+8.6},{y+8.5}"/></g>')

    # ---- implementation & migration ------------------------------------
    if name == "plateau":
        return (f'<g stroke="{TEXT_COLOR}" stroke-width="1.9" fill="none">'
                f'<path d="M{x+1.5},{y+10} L{x+13},{y+10}"/>'
                f'<path d="M{x+4.5},{y+6.5} L{x+13},{y+6.5}"/>'
                f'<path d="M{x+7.5},{y+3} L{x+13},{y+3}"/></g>')
    if name == "gap":
        return (f'<g {s}><circle cx="{x+7}" cy="{y+6.5}" r="4.4"/>'
                f'<path d="M{x+0.6},{y+6.5} L{x+13.4},{y+6.5}"/></g>')
    if name == "distribution_network":
        return (f'<path d="M{x+0.4},{y+6.5} L{x+4.2},{y+2.6} L{x+4.2},{y+5} '
                f'L{x+9.8},{y+5} L{x+9.8},{y+2.6} L{x+13.6},{y+6.5} '
                f'L{x+9.8},{y+10.4} L{x+9.8},{y+8} L{x+4.2},{y+8} '
                f'L{x+4.2},{y+10.4} Z" {s}/>')

    # ---- other -----------------------------------------------------------
    if name == "location":
        return (f'<g {s}><path d="M{x+2.9},{y+7.4} A4.35,4.35 0 1 1 {x+11.1},{y+7.4} '
                f'L{x+7},{y+12.8} Z"/>'
                f'<circle cx="{x+7}" cy="{y+5.6}" r="1.6"/></g>')
    if name == "grouping":
        return (f'<g {s} stroke-dasharray="2.5 2"><path d="M{x},{y+3.5} l5,0 l0,-2.5 '
                f'l9,0 l0,11 l-14,0 z"/></g>')
    raise SpecError(f"unknown icon: {name}")
