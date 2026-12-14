"""Build the two-page App Factory overview: page1.svg, page2.svg and the PDF.

    uv run --no-project --with cairosvg --with pypdf --with pillow \
        python docs/overview/build.py [PREVIEW_DIR]

Writes page1.svg, page2.svg and app-factory-at-a-glance.pdf beside this file, and a PNG
preview of each page into PREVIEW_DIR (default: a temporary folder, printed). The pages are
hand-placed SVG (landscape A4, 297 x 210 mm); text is wrapped by measuring the real font.
Render approach after ~/.claude/skills/pitch/scripts/render.py.
"""

from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

import cairosvg
from PIL import ImageFont
from pypdf import PdfReader, PdfWriter

HERE = Path(__file__).resolve().parent
W, H = 1188, 840  # 4 units per mm

FONT = "Noto Sans"
FONT_FILES = {
    False: "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    True: "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
}

INK = "#1F2937"
MUTED = "#5B6472"
LINE = "#CBD5E1"
BLUE = "#2563EB"
BLUE_DARK = "#1E3A8A"
BLUE_BG = "#EEF3FE"
AMBER = "#C26A06"
AMBER_BG = "#FDF1DC"
GREEN = "#047857"
GREEN_BG = "#E5F4EE"
GREY_BG = "#F3F4F6"
GREY = "#6B7280"


# ---------------------------------------------------------------- helpers
_fonts: dict = {}


def text_width(s: str, size: float, bold: bool = False) -> float:
    key = (bold, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(FONT_FILES[bold], size=int(size * 10))
    return _fonts[key].getlength(s) / 10


def wrap(s: str, size: float, width: float, bold: bool = False) -> list[str]:
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if text_width(trial, size, bold) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def T(x, y, s, size=13, bold=False, fill=INK, anchor="start", italic=False, extra=""):
    weight = "700" if bold else "400"
    style = ' font-style="italic"' if italic else ""
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}"{style} {extra}>{escape(s)}</text>'
    )


def lines(x, y, rows, size=13, lh=None, **kw):
    lh = lh or size * 1.35
    return "".join(T(x, y + i * lh, r, size=size, **kw) for i, r in enumerate(rows))


def rect(x, y, w, h, fill="#fff", stroke=LINE, sw=1.5, rx=10, extra=""):
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{sw}" {extra}/>'
    )


def head(x, y, angle, color, size=10):
    """A filled arrowhead with its tip at (x, y), pointing along angle (radians)."""
    a1, a2 = angle + math.radians(152), angle - math.radians(152)
    p = [
        (x, y),
        (x + size * math.cos(a1), y + size * math.sin(a1)),
        (x + size * 0.55 * math.cos(angle + math.pi), y + size * 0.55 * math.sin(angle + math.pi)),
        (x + size * math.cos(a2), y + size * math.sin(a2)),
    ]
    pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in p)
    return f'<polygon points="{pts}" fill="{color}"/>'


def arrow(points, color=INK, sw=2, both=False, dash=None, size=10):
    """A polyline with an arrowhead at the end (and the start if both)."""
    (x1, y1), (x2, y2) = points[-2], points[-1]
    ang = math.atan2(y2 - y1, x2 - x1)
    # stop the line short so its end hides under the head
    ex, ey = x2 - math.cos(ang) * size * 0.5, y2 - math.sin(ang) * size * 0.5
    pts = list(points[:-1]) + [(ex, ey)]
    out = head(x2, y2, ang, color, size)
    if both:
        (sx, sy), (nx, ny) = points[0], points[1]
        ang0 = math.atan2(sy - ny, sx - nx)
        pts[0] = (sx - math.cos(ang0) * size * 0.5, sy - math.sin(ang0) * size * 0.5)
        out += head(sx, sy, ang0, color, size)
    d = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    line = (
        f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
        f'stroke-linejoin="round" stroke-linecap="round"{da}/>'
    )
    return line + out


def curve(d, end, angle_deg, color=INK, sw=2, dash=None, size=10):
    da = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"{da}/>'
        + head(end[0], end[1], math.radians(angle_deg), color, size)
    )


def svg(body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" '
        f'viewBox="0 0 {W} {H}" font-family="{FONT}">\n'
        f'<rect width="{W}" height="{H}" fill="#ffffff"/>\n{body}\n</svg>\n'
    )


def gear(cx, cy, r, color):
    teeth = []
    for i in range(8):
        a = i * math.pi / 4
        teeth.append(
            f'<rect x="{cx - r * 0.22:.1f}" y="{cy - r * 1.28:.1f}" width="{r * 0.44:.1f}" '
            f'height="{r * 0.5:.1f}" rx="1.5" fill="{color}" '
            f'transform="rotate({math.degrees(a):.0f} {cx} {cy})"/>'
        )
    return (
        "".join(teeth)
        + f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"/>'
        + f'<circle cx="{cx}" cy="{cy}" r="{r * 0.42:.1f}" fill="{BLUE_DARK}"/>'
    )


def cylinder(x, y, w, h, stroke, fill):
    ry = w * 0.18
    return (
        f'<path d="M{x},{y + ry} v{h - 2 * ry} a{w / 2},{ry} 0 0 0 {w},0 v{-(h - 2 * ry)}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
        f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="1.5"/>'
        f'<path d="M{x},{y + h / 2} a{w / 2},{ry} 0 0 0 {w},0" fill="none" stroke="{stroke}" '
        f'stroke-width="1.2"/>'
    )


def key_icon(x, y, color, s=1.0):
    """A small key, ring at (x, y)."""
    return (
        f'<g transform="translate({x},{y}) scale({s})">'
        f'<circle cx="0" cy="0" r="6" fill="none" stroke="{color}" stroke-width="2.4"/>'
        f'<path d="M6,0 H20 M15,0 V5 M19,0 V4" stroke="{color}" stroke-width="2.4" '
        f'stroke-linecap="round" fill="none"/></g>'
    )


def lock_icon(x, y, color, s=1.0):
    return (
        f'<g transform="translate({x},{y}) scale({s})">'
        f'<path d="M-5,-2 V-6 a5,5 0 0 1 10,0 V-2" fill="none" stroke="{color}" stroke-width="2"/>'
        f'<rect x="-7.5" y="-2" width="15" height="11" rx="2" fill="{color}"/></g>'
    )


def git_branch(x, y, color, s=1.0):
    """A generic branch glyph (two dots on a line, one forking off)."""
    return (
        f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" '
        f'stroke-width="2.6" stroke-linecap="round">'
        f'<path d="M0,-12 V12"/><path d="M14,-6 C14,4 0,2 0,10"/>'
        f'<circle cx="0" cy="-14" r="3.6" fill="{color}"/><circle cx="0" cy="14" r="3.6" fill="{color}"/>'
        f'<circle cx="14" cy="-8" r="3.6" fill="{color}"/></g>'
    )


def repo_icon(x, y, color, s=1.0):
    """A generic repository: a book-like box with a spine and a bookmark tab."""
    return (
        f'<g transform="translate({x},{y}) scale({s})">'
        f'<rect x="-18" y="-24" width="36" height="44" rx="4" fill="#fff" stroke="{color}" stroke-width="2.6"/>'
        f'<path d="M-10,-24 V20" stroke="{color}" stroke-width="2.6"/>'
        f'<path d="M-4,-12 H10 M-4,-4 H10 M-4,4 H6" stroke="{color}" stroke-width="2.2" stroke-linecap="round"/>'
        f'<path d="M-14,18 V30 L-10,26 L-6,30 V18" fill="{color}"/></g>'
    )


# ---------------------------------------------------------------- page 1
def page1() -> str:
    b = []
    b.append(T(40, 58, "App Factory at a glance", size=32, bold=True))
    b.append(
        T(40, 86, "Say an idea into your phone. Get a built app on your computer, approved by you twice.",
          size=16, fill=MUTED)
    )

    # the aggregate outline
    b.append(rect(36, 114, 978, 456, fill="#F7F9FE", stroke=BLUE, sw=2.5, rx=30))
    b.append(rect(62, 99, 156, 32, fill=BLUE, stroke=BLUE, sw=0, rx=16))
    b.append(T(140, 121, "App Factory", size=17, bold=True, fill="#fff", anchor="middle"))

    # --- speech bubble + phone
    b.append(rect(52, 158, 196, 62, fill="#fff", stroke=LINE, sw=1.5, rx=16))
    b.append('<polygon points="128,219 150,219 140,244" fill="#fff" stroke="none"/>')
    b.append(f'<polyline points="128,219.5 140,244 150,219.5" fill="none" stroke="{LINE}" stroke-width="1.5"/>')
    b.append(T(150, 184, "“A tool that splits a", size=13.5, italic=True, anchor="middle"))
    b.append(T(150, 204, "bill between friends”", size=13.5, italic=True, anchor="middle"))

    px, py, pw, ph = 80, 252, 120, 232
    b.append(rect(px, py, pw, ph, fill=INK, stroke=INK, sw=0, rx=20))
    b.append(rect(px + 8, py + 22, pw - 16, ph - 44, fill="#fff", stroke="none", sw=0, rx=6))
    b.append(rect(px + 44, py + 9, 32, 5, fill="#4B5563", stroke="none", sw=0, rx=2.5))
    b.append(f'<circle cx="{px + pw / 2}" cy="{py + ph - 11}" r="5" fill="#4B5563"/>')
    # screen: app bar, idea lines, mic button with sound waves
    b.append(rect(px + 8, py + 22, pw - 16, 24, fill=BLUE, stroke="none", sw=0, rx=6))
    b.append(f'<rect x="{px + 8}" y="{py + 36}" width="{pw - 16}" height="10" fill="{BLUE}"/>')
    b.append(T(px + pw / 2, py + 39, "New idea", size=11, bold=True, fill="#fff", anchor="middle"))
    for i, w in enumerate((80, 64, 72)):
        b.append(rect(px + 20, py + 60 + i * 13, w, 6, fill="#E5E7EB", stroke="none", sw=0, rx=3))
    mx, my = px + pw / 2, py + 150
    b.append(f'<circle cx="{mx}" cy="{my}" r="27" fill="{AMBER}"/>')
    b.append(rect(mx - 6, my - 15, 12, 20, fill="#fff", stroke="none", sw=0, rx=6))
    b.append(
        f'<path d="M{mx - 11},{my - 2} a11,11 0 0 0 22,0 M{mx},{my + 9} V{my + 15} M{mx - 6},{my + 15} H{mx + 6}" '
        f'fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/>'
    )
    for k, r in enumerate((36, 44)):
        op = 0.9 - k * 0.35
        b.append(
            f'<path d="M{mx - r * 0.7:.1f},{my - r * 0.7:.1f} a{r},{r} 0 0 0 0,{r * 1.4:.1f}" fill="none" '
            f'stroke="{AMBER}" stroke-width="2.4" stroke-linecap="round" opacity="{op}"/>'
        )
        b.append(
            f'<path d="M{mx + r * 0.7:.1f},{my - r * 0.7:.1f} a{r},{r} 0 0 1 0,{r * 1.4:.1f}" fill="none" '
            f'stroke="{AMBER}" stroke-width="2.4" stroke-linecap="round" opacity="{op}"/>'
        )
    b.append(T(px + pw / 2, 512, "Phone app", size=15, bold=True, anchor="middle"))
    b.append(T(px + pw / 2, 531, "speak an idea", size=13, fill=MUTED, anchor="middle"))

    # --- GitHub (ideas repository)
    gx, gy, gw, gh = 318, 262, 172, 168
    b.append(rect(gx, gy, gw, gh, fill="#fff", stroke=GREY, sw=1.8, rx=14))
    b.append(repo_icon(gx + gw / 2, gy + 42, INK, 0.95))
    b.append(T(gx + gw / 2, gy + 100, "GitHub", size=16, bold=True, anchor="middle"))
    b.append(T(gx + gw / 2, gy + 119, "(ideas repository)", size=13, anchor="middle"))
    b.append(rect(gx + 22, gy + 132, gw - 44, 22, fill=GREY_BG, stroke="none", sw=0, rx=5))
    b.append(T(gx + gw / 2, gy + 147, "ideas/split-bill.md", size=11.5, fill=MUTED, anchor="middle"))
    b.append(T(gx + gw / 2, gy + gh + 24, "only the mailbox", size=13, italic=True, fill=MUTED, anchor="middle"))

    b.append(arrow([(px + pw + 4, 346), (gx - 4, 346)], color=INK))
    b.append(T((px + pw + gx) / 2, 334, "idea committed", size=13, bold=True, anchor="middle"))

    # --- engine
    ex, ey, ew, eh = 606, 168, 186, 362
    b.append(rect(ex + 4, ey + 6, ew, eh, fill="#DCE5F7", stroke="none", sw=0, rx=14))
    b.append(rect(ex, ey, ew, eh, fill="#fff", stroke=BLUE_DARK, sw=2, rx=14))
    b.append(f'<path d="M{ex},{ey + 14} a14,14 0 0 1 14,-14 h{ew - 28} a14,14 0 0 1 14,14 v44 h{-ew} z" fill="{BLUE_DARK}"/>')
    b.append(gear(ex + 28, ey + 29, 10, "#fff"))
    b.append(T(ex + 50, ey + 26, "Engine", size=17, bold=True, fill="#fff"))
    b.append(T(ex + 50, ey + 45, "on your computer", size=12, fill="#C7D5F5"))
    stages = ["Intake", "Shape", "Approve spec", "Plan", "Build", "Checks", "Taste review",
              "Approve result", "Learn / Deliver"]
    cx0, cw = ex + 18, 136
    for i, s in enumerate(stages):
        y = ey + 72 + i * 27
        appr = s.startswith("Approve")
        fill, stroke, col = (AMBER_BG, AMBER, AMBER) if appr else (BLUE_BG, "#B8C9F0", BLUE_DARK)
        b.append(rect(cx0, y, cw, 21, fill=fill, stroke=stroke, sw=1.2, rx=10.5))
        b.append(T(cx0 + cw / 2, y + 15, s, size=11.5, bold=appr, fill=col, anchor="middle"))
        if i:
            b.append(f'<line x1="{cx0 + cw / 2}" y1="{y - 6}" x2="{cx0 + cw / 2}" y2="{y}" stroke="#9DB2E6" stroke-width="1.5"/>')
    # fix loop: taste review -> build
    yb, yr = ey + 72 + 4 * 27 + 10.5, ey + 72 + 6 * 27 + 10.5
    xr = cx0 + cw
    b.append(curve(f"M{xr + 2},{yr} C{xr + 24},{yr} {xr + 24},{yb} {xr + 5},{yb}", (xr + 2, yb), 180,
                   color=BLUE, sw=1.8, size=8))
    # saved state
    sy = ey + 72 + 9 * 27 + 4
    b.append(cylinder(ex + 22, sy, 20, 26, BLUE_DARK, BLUE_BG))
    b.append(T(ex + 52, sy + 11, "progress saved", size=11.5, fill=MUTED))
    b.append(T(ex + 52, sy + 26, "after every stage", size=11.5, fill=MUTED))

    b.append(arrow([(gx + gw + 4, 346), (ex - 4, 346)], color=INK))
    b.append(T((gx + gw + ex) / 2, 316, "engine pulls", size=13, bold=True, anchor="middle"))
    b.append(T((gx + gw + ex) / 2, 334, "new ideas", size=13, bold=True, anchor="middle"))

    # --- desktop app (monitor)
    dx, dy, dw, dh = 878, 214, 124, 98
    b.append(rect(dx - 6, dy - 6, dw + 12, dh + 12, fill=INK, stroke="none", sw=0, rx=8))
    b.append(rect(dx, dy, dw, dh, fill="#fff", stroke="none", sw=0, rx=3))
    b.append(f'<path d="M{dx + dw / 2 - 11},{dy + dh + 6} h22 l5,20 h-32 z" fill="#4B5563"/>')
    b.append(rect(dx + dw / 2 - 30, dy + dh + 25, 60, 6, fill="#4B5563", stroke="none", sw=0, rx=3))
    b.append(f'<rect x="{dx}" y="{dy}" width="{dw}" height="13" fill="#E5E7EB"/>')
    for k, c in enumerate(("#EF8A7A", "#F2C46B", "#7FCB9A")):
        b.append(f'<circle cx="{dx + 9 + k * 9}" cy="{dy + 6.5}" r="2.8" fill="{c}"/>')
    b.append(f'<rect x="{dx}" y="{dy + 13}" width="22" height="{dh - 13}" fill="{BLUE_BG}"/>')
    for k in range(4):
        b.append(rect(dx + 5, dy + 22 + k * 14, 12, 5, fill="#B8C9F0", stroke="none", sw=0, rx=2.5))
    # mini live diagram
    nodes = [(dx + 38, dy + 34), (dx + 62, dy + 34), (dx + 86, dy + 34), (dx + 110, dy + 34)]
    b.append(f'<polyline points="{" ".join(f"{a},{c}" for a, c in nodes)}" fill="none" stroke="#9DB2E6" stroke-width="2"/>')
    for k, (a, c) in enumerate(nodes):
        col = BLUE if k < 2 else (AMBER if k == 2 else "#D1D5DB")
        b.append(f'<circle cx="{a}" cy="{c}" r="6" fill="{col}"/>')
    b.append(rect(dx + 30, dy + 52, 86, 6, fill="#E5E7EB", stroke="none", sw=0, rx=3))
    b.append(rect(dx + 30, dy + 63, 60, 6, fill="#E5E7EB", stroke="none", sw=0, rx=3))
    b.append(rect(dx + 58, dy + 75, 58, 16, fill=AMBER, stroke="none", sw=0, rx=8))
    b.append(T(dx + 87, dy + 87, "Approve", size=10, bold=True, fill="#fff", anchor="middle"))
    b.append(T(dx + dw / 2, 380, "Desktop app", size=15, bold=True, anchor="middle"))
    b.append(T(dx + dw / 2, 399, "runs, approvals, rules", size=12.5, fill=MUTED, anchor="middle"))

    b.append(arrow([(ex + ew + 6, 270), (dx - 10, 270)], color=AMBER, both=True, sw=2.2))
    b.append(T((ex + ew + dx) / 2, 240, "live events,", size=12.5, bold=True, fill=AMBER, anchor="middle"))
    b.append(T((ex + ew + dx) / 2, 257, "approvals", size=12.5, bold=True, fill=AMBER, anchor="middle"))

    # --- result: built app in a git workspace (outside the outline)
    fx, fy = 1052, 432
    b.append(f'<path d="M{fx},{fy + 8} a6,6 0 0 1 6,-6 h28 l8,9 h52 a6,6 0 0 1 6,6 v62 a6,6 0 0 1 -6,6 h-88 a6,6 0 0 1 -6,-6 z" fill="{GREEN}"/>')
    b.append(f'<path d="M{fx},{fy + 22} h100 v52 a6,6 0 0 1 -6,6 h-88 a6,6 0 0 1 -6,-6 z" fill="#0B9A70"/>')
    b.append(git_branch(fx + 44, fy + 50, "#fff", 0.95))
    b.append(T(fx + 50, 538, "Built app", size=15, bold=True, anchor="middle"))
    b.append(T(fx + 50, 557, "a git repository", size=12.5, fill=MUTED, anchor="middle"))
    b.append(T(fx + 50, 574, "in its workspace", size=12.5, fill=MUTED, anchor="middle"))
    b.append(arrow([(ex + ew + 6, 478), (fx - 8, 478)], color=GREEN, sw=2.2))
    b.append(T(930, 467, "the result", size=13, bold=True, fill=GREEN, anchor="middle"))

    # --- bullets
    bullets = [
        "Speak an idea into the phone app. It is saved as a short note in your ideas repository.",
        "GitHub is only the mailbox. The engine on your computer pulls new ideas from it.",
        "The engine shapes the idea into a spec and asks at most three questions. "
        "Nothing is built until you approve the spec.",
        "A coding agent builds the app. Checks run, and a reviewer compares the result "
        "with your approved taste rules.",
        "You accept the result, or correct it and say why. The correction becomes a proposed "
        "rule, used only after you approve it.",
        "Everything runs on your computer. Keys never leave the engine, and nothing is pushed "
        "without your approval.",
    ]
    b.append(f'<line x1="40" y1="608" x2="{W - 40}" y2="608" stroke="{LINE}" stroke-width="1.2"/>')
    col_x, col_w = (40, 616), 494
    for i, s in enumerate(bullets):
        cx, cy = col_x[i // 3], 646 + (i % 3) * 62
        b.append(f'<circle cx="{cx + 13}" cy="{cy - 5}" r="13" fill="{BLUE}"/>')
        b.append(T(cx + 13, cy, str(i + 1), size=13.5, bold=True, fill="#fff", anchor="middle"))
        b.append(lines(cx + 38, cy, wrap(s, 15, col_w), size=15, lh=21))
    return svg("\n".join(b))


# ---------------------------------------------------------------- page 2
def card(x, y, w, h, title, body, *, fill="#fff", stroke=LINE, tcol=INK, size=12, sw=1.5):
    out = [rect(x, y, w, h, fill=fill, stroke=stroke, sw=sw, rx=10)]
    out.append(T(x + 14, y + 24, title, size=14, bold=True, fill=tcol))
    yy = y + 46
    for para in body:
        rows = wrap(para, size, w - 36)
        out.append(f'<circle cx="{x + 18}" cy="{yy - 4}" r="2.2" fill="{MUTED}"/>')
        out.append(lines(x + 26, yy, rows, size=size, lh=size * 1.32, fill=INK))
        yy += len(rows) * size * 1.32 + 5
    return "".join(out)


def stage(x, y, w, h, label, approval=False):
    if approval:
        k = 12
        pts = f"{x},{y + h / 2} {x + k},{y} {x + w - k},{y} {x + w},{y + h / 2} {x + w - k},{y + h} {x + k},{y + h}"
        return (
            f'<polygon points="{pts}" fill="{AMBER_BG}" stroke="{AMBER}" stroke-width="1.8"/>'
            + lines(x + w / 2, y + h / 2 - 2.5, label.split(" ", 1), size=12, lh=15, bold=True,
                    fill=AMBER, anchor="middle")
        )
    return rect(x, y, w, h, fill="#fff", stroke=BLUE, sw=1.6, rx=8) + T(
        x + w / 2, y + h / 2 + 4.5, label, size=12.5, bold=True, fill=BLUE_DARK, anchor="middle"
    )


def page2() -> str:
    b = []
    b.append(T(40, 52, "App Factory: the architecture", size=28, bold=True))
    b.append(T(40, 78, "How the parts fit together. Everything except GitHub and the model service runs on your computer.",
               size=15, fill=MUTED))

    # ---- trust boundary + engine box
    EX, EY, EW, EH = 262, 104, 640, 648
    b.append(rect(EX - 12, EY - 8, EW + 24, EH + 22, fill="none", stroke=INK, sw=1.6, rx=18,
                  extra='stroke-dasharray="7 5"'))
    b.append(rect(EX, EY, EW, EH, fill=BLUE_BG, stroke=BLUE, sw=2, rx=14))
    b.append(gear(EX + 24, EY + 24, 8, BLUE))
    b.append(f'<circle cx="{EX + 24}" cy="{EY + 24}" r="3.4" fill="{BLUE_BG}"/>')
    b.append(T(EX + 42, EY + 30, "Engine", size=17, bold=True, fill=BLUE_DARK))
    b.append(T(EX + 106, EY + 30, "Python service on your computer", size=13, fill=BLUE_DARK))
    # keys chip
    b.append(rect(EX + EW - 186, EY + 12, 172, 26, fill="#fff", stroke=INK, sw=1.2, rx=13))
    b.append(key_icon(EX + EW - 168, EY + 25, INK, 0.75))
    b.append(T(EX + EW - 146, EY + 30, "keys: the env file", size=12, bold=True, fill=INK))

    # ---- stage graph
    SX, SY, SW, SH = EX + 16, EY + 50, EW - 32, 240
    b.append(rect(SX, SY, SW, SH, fill="#fff", stroke="#B8C9F0", sw=1.4, rx=10))
    b.append(T(SX + 14, SY + 23, "Stage graph (LangGraph)", size=14, bold=True, fill=INK))
    b.append(T(SX + 196, SY + 23, "one node per stage; the run waits at each approval", size=12, fill=MUTED))
    nw, nh, gap = 104, 42, 18
    xs = [SX + 18 + i * (nw + gap) for i in range(5)]
    r1, r2 = SY + 44, SY + 150
    row1 = [("Intake", False), ("Shape", False), ("Approve spec", True), ("Plan", False), ("Build", False)]
    for (lab, ap), x in zip(row1, xs):
        b.append(stage(x, r1, nw, nh, lab, ap))
    for i in range(4):
        b.append(arrow([(xs[i] + nw + 2, r1 + nh / 2), (xs[i + 1] - 2, r1 + nh / 2)], color=BLUE_DARK, sw=1.6, size=8))
    row2 = {4: ("Checks", False), 3: ("Taste review", False), 2: ("Approve result", True), 1: ("Learn", False), 0: ("Deliver", False)}
    for i, (lab, ap) in row2.items():
        b.append(stage(xs[i], r2, nw, nh, lab, ap))
    # build -> checks (down, right of centre)
    bx = xs[4] + nw / 2 + 18
    b.append(arrow([(bx, r1 + nh + 2), (bx, r2 - 2)], color=BLUE_DARK, sw=1.6, size=8))
    # row 2 right to left
    for i in (4, 3, 1):
        b.append(arrow([(xs[i] - 2, r2 + nh / 2), (xs[i - 1] + nw + 2, r2 + nh / 2)], color=BLUE_DARK, sw=1.6, size=8))
    b.append(arrow([(xs[2] - 2, r2 + nh / 2), (xs[1] + nw + 2, r2 + nh / 2)], color=AMBER, sw=1.6, size=8))
    b.append(T((xs[1] + nw + xs[2]) / 2, r2 - 10, "correct + why", size=11.5, fill=AMBER, anchor="middle"))
    # accept: approve result -> deliver, below row 2
    ay = r2 + nh + 16
    b.append(arrow([(xs[2] + nw / 2, r2 + nh + 2), (xs[2] + nw / 2, ay), (xs[0] + nw / 2, ay), (xs[0] + nw / 2, r2 + nh + 2)],
                   color=AMBER, sw=1.6, size=8))
    b.append(rect((xs[1] + nw / 2) - 24, ay - 9, 48, 18, fill="#fff", stroke="none", sw=0, rx=4))
    b.append(T(xs[1] + nw / 2, ay + 4, "accept", size=11.5, fill=AMBER, anchor="middle"))
    # fix loop: taste review -> build
    fx0 = xs[3] + nw / 2
    my = (r1 + nh + r2) / 2
    tx = xs[4] + nw / 2 - 18
    b.append(arrow([(fx0, r2 - 2), (fx0, my), (tx, my), (tx, r1 + nh + 2)], color=BLUE, sw=1.6, size=8))
    b.append(T(fx0 - 8, my + 4, "fix loop, at most 2 rounds", size=11.5, fill=BLUE, anchor="end"))
    # stop note
    b.append(T(SX + SW - 14, SY + SH - 9, "a cap reached or the spec rejected: the run stops, state saved",
               size=11.5, fill=MUTED, anchor="end"))

    # ---- components
    cw_, ch_ = 192, 160
    cxs = [EX + 16, EX + 16 + cw_ + 16, EX + 16 + 2 * (cw_ + 16)]
    ry1 = SY + SH + 14
    ry2 = ry1 + ch_ + 14
    b.append(card(cxs[0], ry1, cw_, ch_, "Run record",
                  ["SQLite checkpoint after every stage",
                   "every run, stage, model call, cost",
                   "a resumed run never repeats a paid step"]))
    b.append(cylinder(cxs[0] + cw_ - 34, ry1 + 10, 18, 22, BLUE_DARK, BLUE_BG))
    b.append(card(cxs[1], ry1, cw_, ch_, "Caps",
                  ["steps, wall-clock time, cost and retries",
                   "reaching one stops the run cleanly",
                   "the reason is recorded and shown"]))
    b.append(card(cxs[2], ry1, cw_, ch_, "One model entry point",
                  ["every model call goes through it",
                   "deadline and cost accounting",
                   "unknown cost counts at worst case"]))
    b.append(card(cxs[0], ry2, cw_, ch_, "Builder plug",
                  ["built-in: an OpenRouter agent with four narrow tools",
                   "external: Claude Code, Codex or Grok",
                   "works only in its workspace"]))
    b.append(card(cxs[1], ry2, cw_, ch_, "Rulebook",
                  ["one Markdown file per rule",
                   "learn proposes; you approve in the inbox",
                   "only approved rules are used"]))
    b.append(card(cxs[2], ry2, cw_, ch_, "Local API",
                  ["127.0.0.1 only, token required",
                   "runs, answers, rules, the graph",
                   "live events as a stream (SSE)"]))

    # ---- left column: phone, GitHub, workspace, publish
    LX, LW = 30, 192
    b.append(card(LX, 104, LW, 60, "Phone app", ["Idea to Repo: speak an idea"], fill="#fff", stroke=GREY))
    b.append(arrow([(LX + 40, 166), (LX + 40, 194)], color=INK))
    b.append(T(LX + 52, 185, "idea committed", size=12, bold=True))
    b.append(card(LX, 196, LW, 104, "GitHub", ["ideas repository, only the mailbox",
                                               "the engine pulls new ideas"], fill=GREY_BG, stroke=GREY))
    b.append(repo_icon(LX + LW - 26, 212, GREY, 0.4))
    # GitHub -> intake
    iy = r1 + nh / 2
    b.append(arrow([(LX + LW + 2, iy), (xs[0] - 2, iy)], color=INK))

    wy, wh = 474, 168
    b.append(card(LX, wy, LW, wh, "Workspace folder",
                  ["one git repository per run",
                   "builders are confined to it (checked after resolving symlinks)",
                   "the built app stays here"],
                  fill=GREEN_BG, stroke=GREEN, tcol=GREEN))
    b.append(git_branch(LX + LW - 24, wy + 20, GREEN, 0.55))
    # deliver -> workspace
    dxc = xs[0] + nw / 2
    b.append(arrow([(xs[0] - 2, r2 + nh / 2 + 8), (LX + LW / 2 + 30, r2 + nh / 2 + 8), (LX + LW / 2 + 30, wy - 2)],
                   color=GREEN, sw=2))
    b.append(T(LX + LW / 2 + 40, wy - 40, "deliver:", size=12, bold=True, fill=GREEN))
    b.append(T(LX + LW / 2 + 40, wy - 24, "one commit", size=12, bold=True, fill=GREEN))
    # builder -> workspace
    by_ = ry2 + 50
    b.append(arrow([(cxs[0] - 2, by_), (LX + LW + 2, by_)], color=GREEN, sw=2))
    b.append(rect((LX + LW + cxs[0]) / 2 - 20, by_ - 22, 40, 16, fill="#fff", stroke="none", sw=0, rx=3))
    b.append(T((LX + LW + cxs[0]) / 2, by_ - 10, "build", size=12, bold=True, fill=GREEN, anchor="middle"))

    py_ = 690
    k = 14
    pts = f"{LX},{py_ + 34} {LX + k},{py_} {LX + LW - k},{py_} {LX + LW},{py_ + 34} {LX + LW - k},{py_ + 68} {LX + k},{py_ + 68}"
    b.append(f'<polygon points="{pts}" fill="{AMBER_BG}" stroke="{AMBER}" stroke-width="1.8"/>')
    b.append(T(LX + LW / 2, py_ + 29, "Publish (push)", size=14, bold=True, fill=AMBER, anchor="middle"))
    b.append(T(LX + LW / 2, py_ + 48, "only after its own approval", size=12, fill=AMBER, anchor="middle"))
    b.append(arrow([(LX + LW / 2, wy + wh + 2), (LX + LW / 2, py_ - 2)], color=AMBER, dash="6 4"))

    # ---- right column: OpenRouter, desktop app, legend
    RX, RW = 950, 208
    # OpenRouter aligned with the model entry point card
    oy = ry1 + 32
    b.append(card(RX, oy, RW, 96, "OpenRouter", ["model service on the internet", "every call is metered"],
                  fill=GREY_BG, stroke=GREY))
    b.append(arrow([(cxs[2] + cw_ + 2, oy + 48), (RX - 2, oy + 48)], color=INK))
    b.append(rect((cxs[2] + cw_ + RX) / 2 - 20, oy + 25, 40, 16, fill="#fff", stroke="none", sw=0, rx=3))
    b.append(T((cxs[2] + cw_ + RX) / 2, oy + 37, "calls", size=12, bold=True, anchor="middle"))
    # desktop app aligned with local API card
    dy_ = ry2
    b.append(card(RX, dy_, RW, ch_, "Desktop app (Flutter)",
                  ["Runs, and each run's live diagram", "the two approvals",
                   "Inbox of proposed rules", "Rulebook"],
                  fill="#fff", stroke=GREY, tcol=INK))
    ay_ = dy_ + 80
    b.append(arrow([(cxs[2] + cw_ + 2, ay_), (RX - 2, ay_)], color=AMBER, both=True, sw=2))
    b.append(rect((cxs[2] + cw_ + RX) / 2 - 24, ay_ - 36, 48, 32, fill="#fff", stroke="none", sw=0, rx=3))
    b.append(T((cxs[2] + cw_ + RX) / 2, ay_ - 22, "token,", size=11.5, bold=True, fill=AMBER, anchor="middle"))
    b.append(T((cxs[2] + cw_ + RX) / 2, ay_ - 8, "events", size=11.5, bold=True, fill=AMBER, anchor="middle"))

    # legend (top right)
    ly = 104
    b.append(rect(RX, ly, RW, 278, fill="#fff", stroke=LINE, sw=1.2, rx=10))
    b.append(T(RX + 14, ly + 24, "Legend", size=14, bold=True))
    items_y = ly + 50
    sp = 28
    # engine part
    b.append(rect(RX + 14, items_y - 12, 30, 18, fill="#fff", stroke=BLUE, sw=1.6, rx=4))
    b.append(T(RX + 54, items_y + 2, "engine stage or part", size=12))
    # approval
    y = items_y + sp
    b.append(f'<polygon points="{RX + 14},{y - 3} {RX + 21},{y - 12} {RX + 37},{y - 12} {RX + 44},{y - 3} {RX + 37},{y + 6} {RX + 21},{y + 6}" fill="{AMBER_BG}" stroke="{AMBER}" stroke-width="1.6"/>')
    b.append(T(RX + 54, y + 2, "you approve (run waits)", size=12))
    y += sp
    b.append(rect(RX + 14, y - 12, 30, 18, fill=GREEN_BG, stroke=GREEN, sw=1.6, rx=4))
    b.append(T(RX + 54, y + 2, "the built app", size=12))
    y += sp
    b.append(rect(RX + 14, y - 12, 30, 18, fill=GREY_BG, stroke=GREY, sw=1.6, rx=4))
    b.append(T(RX + 54, y + 2, "outside service", size=12))
    y += sp
    b.append(rect(RX + 14, y - 12, 30, 18, fill="#fff", stroke=GREY, sw=1.6, rx=4))
    b.append(T(RX + 54, y + 2, "app you use", size=12))
    y += sp
    b.append(arrow([(RX + 14, y - 3), (RX + 44, y - 3)], color=INK, sw=1.8, size=8))
    b.append(T(RX + 54, y + 2, "data or control flow", size=12))
    y += sp
    b.append(arrow([(RX + 14, y - 3), (RX + 44, y - 3)], color=AMBER, sw=1.8, dash="5 3", size=8))
    b.append(T(RX + 54, y + 2, "needs its own approval", size=12))
    y += sp
    b.append(f'<line x1="{RX + 14}" y1="{y - 3}" x2="{RX + 44}" y2="{y - 3}" stroke="{INK}" stroke-width="1.6" stroke-dasharray="6 4"/>')
    b.append(T(RX + 54, y + 2, "trust boundary", size=12))

    # trust boundary label, bottom
    b.append(lock_icon(EX + 8, EY + EH + 32, INK, 0.9))
    b.append(T(EX + 22, EY + EH + 36,
               "Trust boundary: the keys live in the engine's env file and are never readable from a workspace.",
               size=12.5, bold=True, fill=INK))
    return svg("\n".join(b))


# ---------------------------------------------------------------- render
def main() -> int:
    preview = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    preview.mkdir(parents=True, exist_ok=True)
    pages = [HERE / "page1.svg", HERE / "page2.svg"]
    pages[0].write_text(page1(), encoding="utf-8")
    pages[1].write_text(page2(), encoding="utf-8")
    out = HERE / "app-factory-at-a-glance.pdf"
    writer = PdfWriter()
    for i, page in enumerate(pages, 1):
        part = preview / f"p{i}.pdf"
        cairosvg.svg2pdf(url=str(page), write_to=str(part))
        cairosvg.svg2png(url=str(page), write_to=str(preview / f"p{i}.png"), scale=1.4)
        for p in PdfReader(str(part)).pages:
            writer.add_page(p)
    with out.open("wb") as fh:
        writer.write(fh)
    n = len(PdfReader(str(out)).pages)
    print(f"{out}: {n} page(s); previews in {preview}")
    return 0 if n == 2 else 1


if __name__ == "__main__":
    sys.exit(main())
