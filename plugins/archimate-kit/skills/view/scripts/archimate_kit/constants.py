# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The fixed sizes and styles of a view: margins, header bands, line heights, colors, CSS and markers."""


# ---- layout constants --------------------------------------------------------
# Each constant says where its value comes from. "Chosen by eye, not measured"
# means that no record gives a reason: the value may change, and the goldens
# and the regression set show what that does. A spec requirement names the
# constant, not its value, so the value lives here alone.
MARGIN = 26            # canvas margin; chosen by eye, not measured
TITLE_H = 42           # where the first root starts, below the title line, and
                       # what an ON TITLE fix points to; chosen by eye, not measured
FOOTER_H = 30          # space at the bottom for the provenance line; chosen by
                       # eye, not measured
PADDING = 13           # inner margin of a container, and the indent of a label;
                       # chosen by eye, not measured
HEADER_TOP = 11        # header band of a container: space above the first label
HEADER_BOTTOM = 5      # line, and below the last; layout.header_band() adds the
                       # lines. Chosen by eye, not measured
GAP = 15               # space between siblings; chosen by eye, not measured.
                       # Too short for any relation label; set `gap`
# The widest diagram the chain shows at full size: the PNG of `--chain` is
# min(diagram, MAX_WIDTH) px wide, and the 2D layout weighs anything wider as
# a cost. rasterizer.py reads this same constant, so there is only one.
MAX_WIDTH = 1400
MIN_W, MIN_H = 134, 46  # smallest leaf; chosen by eye, not measured
LEAF_PAD_Y = 9         # space above and below the label of a leaf; chosen by
                       # eye, not measured
# The router draws a straight line between two boxes only when they overlap by
# more than ALIGN_MIN px on one axis, otherwise an L route. The bend diagnosis,
# CLOSE PARALLEL and the draw.io export use the same threshold. Chosen by eye,
# not measured.
ALIGN_MIN = 16
POINT_D = 18           # diameter of a junction — a point, not a box; its label
                       # (usually empty) goes below it. Deliberately more than
                       # ALIGN_MIN, so a line to a junction can be aligned in 1D
                       # (test_twins.py guards that).
MAX_TEXT_W = 168       # wrap width of a label, in px; chosen by eye, not measured
ICON_SPACE = 21        # reserved to the right of the label for the icon
ICON_X, ICON_Y = 3, 7  # where the icon starts: ICON_X into ICON_SPACE, ICON_Y
                       # below the top edge; chosen by eye, not measured
ICON_W, ICON_H = 15, 13  # the nominal area icons.py draws an icon in
LINE_H = 13.5          # line height of a label; chosen by eye, not measured
REL_LINE_H = 12.5      # line height inside a multi-line relation label
# The opaque area under a relation label (routing.rel_label_size): the
# estimated text width times REL_CHAR_SCALE plus REL_PAD_W, and the lines times
# REL_LINE_H plus REL_PAD_H. Chosen by eye, not measured.
REL_CHAR_SCALE = 0.92
REL_PAD_W, REL_PAD_H = 8, 4
HEADER_OFFSET = 23     # height of the header bar for shape "header" — enough to
                       # keep the bar below the stereotype icon instead of
                       # cutting straight through it
WIDTH_PER_CHAR = 6.35  # estimate at font-size LABEL_FONT — deliberately generous
# Checks that compare two edges allow PX_TOLERANCE of sub-pixel noise (OVERLAP,
# IN HEADER BAND, OUTSIDE PARENT, DETACHED END and OFF CANVAS). Chosen by eye,
# not measured.
PX_TOLERANCE = 0.5
# A line or a label area must reach more than BOX_INSET px into a box to count
# as running through it (THROUGH BOX, LABEL ON BOX). Chosen by eye, not measured.
BOX_INSET = 1

# ---- typography --------------------------------------------------------------
LABEL_FONT = 11.5      # .lbl, the size WIDTH_PER_CHAR is estimated at
HEADER_FONT = 12       # .hdr, bold; chosen by eye, not measured
TITLE_FONT = 15        # .ttl, bold
TITLE_SUFFIX_FONT = 13 # .ttl-suffix
TITLE_BOLD = 1.15      # extra width of the bold title over the estimate;
                       # chosen by eye, not measured
TITLE_BASELINE = 27    # y of the title line
TITLE_DESCENT = 5      # depth of the title font below its baseline
# The title zone of ON TITLE: the band of the drawn title line, with its
# descent, not the whole TITLE_H reservation; with the reservation as the zone,
# the published docs/rollout.json (an element at y=34) would turn red.
TITLE_Y0, TITLE_Y1 = TITLE_BASELINE - TITLE_FONT, TITLE_BASELINE + TITLE_DESCENT
LINE_COLOR = "#5A5A5A"
TEXT_COLOR = "#1A1A1A"
FONT = ("ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, "
        "sans-serif")
FOOTER_DEFAULT = ""

STYLE = f"""
  text{{font-family:{FONT};}}
  .hdr{{fill:{TEXT_COLOR};font-size:{HEADER_FONT}px;font-weight:700;}}
  .lbl{{fill:{TEXT_COLOR};font-size:{LABEL_FONT}px;}}
  .ttl{{fill:#2c2c2a;font-size:{TITLE_FONT}px;font-weight:700;}}
  .ttl-suffix{{fill:#8c8a82;font-size:{TITLE_SUFFIX_FONT}px;font-weight:400;}}
  .rel{{fill:#4a4a48;font-size:10.5px;}}
  .macro{{fill:#7a7872;font-size:8.7px;}}
  .ftr{{fill:#8c8a82;font-size:10px;}}
  .ln{{stroke:{LINE_COLOR};stroke-width:1.4;fill:none;}}
"""

# The marker ids carry a prefix: two inline SVGs on one page share one id
# namespace, and `amk-` keeps ours apart from the host page's. The notation data
# (source_marker/target_marker in data/archimate-3.2.json) holds the names
# without it; render_svg.py and library.py put MARKER_PREFIX in front.
MARKER_PREFIX = "amk-"

MARKERS = f"""
  <marker id="{MARKER_PREFIX}arrow-filled" markerWidth="11" markerHeight="9" refX="10" refY="4.5" orient="auto">
    <path d="M0,0 L10,4.5 L0,9 Z" fill="{LINE_COLOR}"/></marker>
  <marker id="{MARKER_PREFIX}arrow-open" markerWidth="13" markerHeight="11" refX="11" refY="5.5" orient="auto">
    <path d="M0,0 L11,5.5 L0,11" fill="none" stroke="{LINE_COLOR}" stroke-width="1.4"/></marker>
  <marker id="{MARKER_PREFIX}arrow-small" markerWidth="10" markerHeight="8" refX="8" refY="4" orient="auto">
    <path d="M0,0 L8,4 L0,8" fill="none" stroke="{LINE_COLOR}" stroke-width="1.2"/></marker>
  <marker id="{MARKER_PREFIX}triangle-open" markerWidth="13" markerHeight="11" refX="12" refY="5.5" orient="auto">
    <path d="M0,0 L12,5.5 L0,11 Z" fill="#FCFCFA" stroke="{LINE_COLOR}" stroke-width="1.3"/></marker>
  <marker id="{MARKER_PREFIX}diamond-filled" markerWidth="15" markerHeight="10" refX="0" refY="5" orient="auto">
    <path d="M0,5 L7,0 L14,5 L7,10 Z" fill="{LINE_COLOR}"/></marker>
  <marker id="{MARKER_PREFIX}diamond-open" markerWidth="15" markerHeight="10" refX="0" refY="5" orient="auto">
    <path d="M0,5 L7,0 L14,5 L7,10 Z" fill="#FCFCFA" stroke="{LINE_COLOR}" stroke-width="1.3"/></marker>
  <marker id="{MARKER_PREFIX}dot" markerWidth="8" markerHeight="8" refX="4" refY="4" orient="auto">
    <circle cx="4" cy="4" r="3.2" fill="{LINE_COLOR}"/></marker>
"""
