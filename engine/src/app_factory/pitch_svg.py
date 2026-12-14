"""The pitch's pages as SVG (ADR-026 sections 3 and 4; M23 P3, P4, P6): the reply schema,
the cleaner every model SVG passes before it is rendered (hard rule 6), the HTML page the
renderer prints, the PDF page count, and the scripted model's two pages.

The cleaner parses with the standard library's `xml.etree.ElementTree` (no new
dependency). Its parser expands internal entities, so any text holding `<!DOCTYPE` or
`<!ENTITY` is refused before parsing (no entity bombs, no external entities). What is kept
is a fixed allow-list of SVG elements and attributes; everything else is dropped with its
subtree: `script`, `foreignObject`, `image`, `a`, animation, `style` elements, event
attributes (`on*`), and any link or `url(...)` that is not `#local`. The kept tree is
written out again as new text, so nothing of the model's markup survives that the list
does not name. Callers reach `clean_svg` through this module (`pitch_svg.clean_svg`), so
the switch-off plugin `off_rule6_svg_clean` can patch it.
"""

import re
import xml.etree.ElementTree as ET
from html import escape

from pydantic import BaseModel

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"
WIDTH = 1123
HEIGHT = 794
VIEWBOX = f"0 0 {WIDTH} {HEIGHT}"
"""Landscape A4 at 96 dpi (297 x 210 mm), as Jan's `/pitch` skill draws."""
SVG_MAX_CHARS = 300_000
"""The largest page accepted from the model."""
DEPTH_MAX = 40

ELEMENTS = frozenset(
    {
        "svg", "g", "defs", "symbol", "title", "desc",
        "rect", "circle", "ellipse", "line", "polyline", "polygon", "path",
        "text", "tspan",
        "linearGradient", "radialGradient", "stop",
        "marker", "clipPath", "use",
        "filter", "feDropShadow", "feGaussianBlur", "feOffset", "feFlood", "feComposite",
        "feMerge", "feMergeNode", "feBlend", "feColorMatrix",
    }
)  # fmt: skip
"""Shapes, paths, text, groups, gradients, markers, clip paths, `use` and plain filters."""

ATTRIBUTES = frozenset(
    {
        "id", "class", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry",
        "fx", "fy", "fr", "width", "height", "d", "points", "viewBox",
        "preserveAspectRatio", "transform", "opacity", "visibility", "display", "color",
        "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity",
        "stroke-dasharray", "stroke-dashoffset", "stroke-linecap", "stroke-linejoin",
        "stroke-miterlimit", "paint-order", "vector-effect", "shape-rendering",
        "font-family", "font-size", "font-weight", "font-style", "font-variant",
        "text-anchor", "dominant-baseline", "alignment-baseline", "baseline-shift",
        "letter-spacing", "word-spacing", "text-decoration", "text-rendering", "dx", "dy",
        "rotate", "textLength", "lengthAdjust", "offset", "stop-color", "stop-opacity",
        "gradientUnits", "gradientTransform", "spreadMethod", "markerWidth",
        "markerHeight", "markerUnits", "refX", "refY", "orient", "marker-start",
        "marker-mid", "marker-end", "clip-path", "clipPathUnits", "clip-rule", "filter",
        "filterUnits", "primitiveUnits", "stdDeviation", "in", "in2", "result", "mode",
        "operator", "k1", "k2", "k3", "k4", "values", "type", "flood-color",
        "flood-opacity", "style", "href",
    }
)  # fmt: skip
"""Presentation and geometry only: no event attribute, no `src`, no `xml:base`."""

LINK_ELEMENTS = frozenset({"use"})
"""The only elements whose `href` is kept, and only as `#local`."""

_ID = r"[A-Za-z][A-Za-z0-9_.\-]{0,63}"
_LOCAL = re.compile(rf"#{_ID}")
"""A local reference, exactly: no quotes, no space of any kind (review round 2)."""
_URL_LOCAL = re.compile(rf"url\(#{_ID}\)", re.IGNORECASE)
_URL_START = re.compile(r"url\(", re.IGNORECASE)
_VALUE_BAD = re.compile(
    r"\\|@|expression|javascript|image-set|cross-fade|image\(|element\(|paint\(|src\(|<|>",
    re.IGNORECASE,
)
"""Dropped from any attribute: CSS escapes (`u\\72l(`), at-rules, functions that load an
image, and markup (review fix 1, 11 December)."""
VALUE_MAX = 512
"""The longest attribute value kept, checked before any pattern (review round 2)."""
GEOMETRY_MAX = 20_000
"""The longest `d`, `points` or `values` kept: path data is long; it meets only linear
checks."""
GEOMETRY = frozenset({"d", "points", "values"})
STYLE_MAX = 2048
"""The longest `style` attribute considered."""
STYLE_PROPERTIES = frozenset(
    {
        "fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap",
        "stroke-linejoin", "opacity", "fill-opacity", "stroke-opacity", "font-family",
        "font-size", "font-weight", "font-style", "text-anchor", "dominant-baseline",
        "letter-spacing",
    }
)  # fmt: skip
"""The only properties a `style` attribute keeps."""
_UNITS = r"(?:px|pt|em|rem|ex|%|mm|cm|in)?"
_TOKEN_AT = re.compile(
    r"[ ]{0,8}(?:"
    r"#[0-9A-Fa-f]{3,8}"
    rf"|url\(#{_ID}\)"
    r"|rgba?\([0-9.%, ]{1,40}\)"
    rf"|-?[0-9]{{1,12}}(?:\.[0-9]{{1,12}})?{_UNITS}"
    rf"|-?\.[0-9]{{1,12}}{_UNITS}"
    r"|[A-Za-z][A-Za-z\-]{0,40}"
    r"|'[A-Za-z0-9 \-]{1,64}'"
    r'|"[A-Za-z0-9 \-]{1,64}"'
    r")(?=[ ,]|$)[ ]{0,8},?"
)
"""One value token (a colour, `url(#id)`, a number with a unit, a plain word, a quoted
font name) and its separator. Bounded quantifiers, none nested: no long backtracking."""
_REFUSED = re.compile(r"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_EMPTY = frozenset({"defs", "title", "desc"})


class PitchReply(BaseModel):
    """The model's two pages: complete SVG documents (`<svg ...>...</svg>`)."""

    page1_svg: str
    page2_svg: str


class SvgRefusedError(ValueError):
    """A page the cleaner refuses as a whole. `reason` is a fixed text, never the SVG."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _local(tag: str) -> str | None:
    """The SVG element's local name; None for an element of any other namespace."""
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return name if ns == SVG_NS else None
    return tag


def _attr_name(key: str) -> str | None:
    """`href` for `xlink:href`, the name for an attribute with no namespace, else None."""
    if key.startswith("{"):
        ns, _, name = key[1:].partition("}")
        return "href" if ns == XLINK_NS and name == "href" else None
    return key


def _urls_local(value: str) -> bool:
    """True when every `url(` in the value is exactly `url(#id)`."""
    return all(_URL_LOCAL.match(value, m.start()) for m in _URL_START.finditer(value))


def _printable(value: str) -> bool:
    return all(" " <= ch <= "~" for ch in value)


def _style_value_ok(value: str) -> bool:
    """True when the value is a run of `_TOKEN_AT` tokens, read left to right."""
    value = value.strip()
    if not value or len(value) > VALUE_MAX:
        return False
    pos = 0
    while pos < len(value):
        match = _TOKEN_AT.match(value, pos)
        if match is None or match.end() == pos:
            return False
        pos = match.end()
    return True


def _style(value: str) -> str | None:
    """The declarations of a `style` attribute whose property is in `STYLE_PROPERTIES` and
    whose value passes `_style_value_ok`, joined again; None when none is left."""
    if len(value) > STYLE_MAX:
        return None
    kept: list[str] = []
    for part in value.split(";"):
        prop, sep, val = part.partition(":")
        prop = prop.strip().lower()
        if sep and prop in STYLE_PROPERTIES and _style_value_ok(val):
            kept.append(f"{prop}: {val.strip()}")
    return "; ".join(kept) or None


def _kept_value(element: str, name: str, value: str) -> str | None:
    """The attribute's value as kept, or None when the attribute is dropped."""
    if name not in ATTRIBUTES or name.lower().startswith("on"):
        return None
    if len(value) > (
        GEOMETRY_MAX if name in GEOMETRY else STYLE_MAX if name == "style" else VALUE_MAX
    ):
        return None
    if not _printable(value):  # text content keeps any character; attributes do not
        return None
    if name == "href":
        ok = element in LINK_ELEMENTS and bool(_LOCAL.fullmatch(value))
        return value if ok else None
    if _VALUE_BAD.search(value) or ("url(" in value.lower() and not _urls_local(value)):
        return None
    return _style(value) if name == "style" else value


def _write(el: ET.Element, name: str, out: list[str], depth: int) -> None:
    attrs: list[tuple[str, str]] = []
    for key, value in el.attrib.items():
        attr = _attr_name(key)
        kept = None if attr is None else _kept_value(name, attr, value)
        if attr is not None and kept is not None:
            attrs.append((attr, kept))
    if depth == 0:
        given = dict(attrs)
        box = given.get("viewBox", "")
        if not re.fullmatch(r"\s*-?[\d.]+([\s,]+-?[\d.]+){3}\s*", box):
            box = VIEWBOX
        attrs = [(k, v) for k, v in attrs if k not in ("viewBox", "width", "height")]
        attrs = [
            ("xmlns", SVG_NS),
            ("viewBox", box.strip()),
            ("width", str(WIDTH)),
            ("height", str(HEIGHT)),
            *attrs,
        ]
    text = "".join(f' {k}="{escape(v, quote=True)}"' for k, v in attrs)
    out.append(f"<{name}{text}>")
    if el.text:
        out.append(escape(el.text, quote=False))
    for child in el:
        _child(child, out, depth + 1)
    out.append(f"</{name}>")


def _child(el: ET.Element, out: list[str], depth: int) -> None:
    name = _local(el.tag) if isinstance(el.tag, str) else None
    if name in ELEMENTS and name != "svg" and depth < DEPTH_MAX:
        _write(el, name, out, depth)
    if el.tail:  # text after a dropped element belongs to its parent
        out.append(escape(el.tail, quote=False))


def _drawn(el: ET.Element) -> bool:
    """True when the cleaned tree draws something: an element other than `defs`,
    `title` and `desc` under the root."""
    return any(_local(str(c.tag)) not in _EMPTY for c in el)


def clean_svg(text: str) -> str:
    """The page rebuilt from the allow-lists (see the module's doc). `SvgRefusedError` for
    a page that is too large, holds a DOCTYPE or ENTITY, does not parse, whose root is
    not `svg`, or that draws nothing once cleaned."""
    if not isinstance(text, str) or len(text) > SVG_MAX_CHARS:
        raise SvgRefusedError("the page is too large")
    if _REFUSED.search(text):
        raise SvgRefusedError("the page holds a DOCTYPE or an ENTITY")
    try:
        root = ET.fromstring(text.strip())
    except ET.ParseError:
        raise SvgRefusedError("the page is not well-formed XML") from None
    if _local(str(root.tag)) != "svg":
        raise SvgRefusedError("the page's root is not svg")
    out: list[str] = []
    _write(root, "svg", out, 0)
    cleaned = "".join(out)
    if not _drawn(ET.fromstring(cleaned)):
        raise SvgRefusedError("the page is empty after cleaning")
    return cleaned


# --- the page the renderer prints (P4) ---

PAGE_CSS = (
    "@page { size: 297mm 210mm; margin: 0; }"
    " html, body { margin: 0; padding: 0; background: #ffffff; }"
    " .page { width: 1123px; height: 794px; overflow: hidden; position: relative; }"
    " .page > svg { display: block; width: 1123px; height: 794px; }"
    " @media print {"
    "   .page { width: 297mm; height: 209.9mm; break-inside: avoid; }"
    "   .page > svg { width: 297mm; height: 209.9mm; }"
    "   .page + .page { break-before: page; }"
    " }"
    " svg { font-family: 'Noto Sans', 'DejaVu Sans', 'Liberation Sans', sans-serif; }"
)


def page_html(pages: list[str]) -> str:
    """One HTML page holding the cleaned SVG pages, each in a landscape A4 box that
    starts a new printed page. No script, no outside resource."""
    body = "".join(f'<div class="page" id="p{n}">{svg}</div>' for n, svg in enumerate(pages, 1))
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none';"
        " style-src 'unsafe-inline'\">"
        f"<style>{PAGE_CSS}</style></head><body>{body}</body></html>"
    )


_PAGE_OBJECT = re.compile(rb"/Type\s*/Page(?![A-Za-z])")


def pdf_pages(data: bytes) -> int:
    """The number of page objects in a PDF (`/Type /Page`, not `/Pages`). Chromium writes
    its page dictionaries uncompressed, so no PDF library is needed."""
    return len(_PAGE_OBJECT.findall(data))


# --- the scripted model's pages (P6) ---

_FONT = "font-family=\"'Noto Sans', 'DejaVu Sans', sans-serif\""

SCRIPTED_PAGE1 = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1123 794">
<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto">
<path d="M0,0 L10,5 L0,10 z" fill="#2f6fde"/></marker></defs>
<rect width="1123" height="794" fill="#ffffff"/>
<text x="60" y="80" font-size="34" font-weight="bold" fill="#1d2433"
{_FONT}>Your app at a glance</text>
<rect x="60" y="130" width="600" height="560" rx="28" fill="none" stroke="#2f6fde"
stroke-width="3" stroke-dasharray="10 8"/>
<text x="84" y="166" font-size="18" fill="#2f6fde" {_FONT}>The app</text>
<rect x="110" y="230" width="150" height="270" rx="22" fill="#eef3fd" stroke="#1d2433"
stroke-width="3"/>
<rect x="128" y="262" width="114" height="200" rx="6" fill="#ffffff" stroke="#9aa6b8"/>
<circle cx="185" cy="482" r="8" fill="#9aa6b8"/>
<text x="185" y="540" font-size="16" text-anchor="middle" fill="#1d2433"
{_FONT}>You, on the page</text>
<line x1="270" y1="360" x2="440" y2="360" stroke="#2f6fde" stroke-width="3"
marker-end="url(#arrow)"/>
<text x="355" y="345" font-size="14" text-anchor="middle" fill="#4a5568" {_FONT}>what you do</text>
<rect x="450" y="290" width="170" height="140" rx="14" fill="#fff6e5" stroke="#d98a00"
stroke-width="3"/>
<text x="535" y="368" font-size="16" text-anchor="middle" fill="#1d2433" {_FONT}>Your data</text>
<g {_FONT} font-size="18" fill="#1d2433">
<text x="700" y="190">&#8226; What it is: one small app, built from an idea.</text>
<text x="700" y="240">&#8226; Who it is for: anyone with the idea.</text>
<text x="700" y="290">&#8226; One pass: open it, do the task, see the result.</text>
<text x="700" y="340">&#8226; Built and checked by App Factory.</text>
<text x="700" y="390">&#8226; Runs offline in the browser.</text>
</g>
</svg>"""

SCRIPTED_PAGE2 = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1123 794">
<defs><marker id="arrow2" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto">
<path d="M0,0 L10,5 L0,10 z" fill="#1d2433"/></marker></defs>
<rect width="1123" height="794" fill="#ffffff"/>
<text x="60" y="80" font-size="34" font-weight="bold" fill="#1d2433" {_FONT}>How it is built</text>
<g {_FONT} font-size="18" fill="#1d2433" text-anchor="middle">
<rect x="80" y="300" width="220" height="110" rx="14" fill="#eef3fd" stroke="#2f6fde"
stroke-width="3"/>
<text x="190" y="362">The page</text>
<rect x="450" y="300" width="220" height="110" rx="14" fill="#eef3fd" stroke="#2f6fde"
stroke-width="3"/>
<text x="560" y="362">The app's logic</text>
<rect x="820" y="300" width="220" height="110" rx="14" fill="#fff6e5" stroke="#d98a00"
stroke-width="3"/>
<text x="930" y="362">Stored data</text>
</g>
<line x1="300" y1="355" x2="445" y2="355" stroke="#1d2433" stroke-width="3"
marker-end="url(#arrow2)"/>
<line x1="670" y1="355" x2="815" y2="355" stroke="#1d2433" stroke-width="3"
marker-end="url(#arrow2)"/>
<g {_FONT} font-size="14" fill="#4a5568">
<rect x="80" y="640" width="24" height="16" rx="4" fill="#eef3fd" stroke="#2f6fde"/>
<text x="114" y="653">a part of the app</text>
<rect x="300" y="640" width="24" height="16" rx="4" fill="#fff6e5" stroke="#d98a00"/>
<text x="334" y="653">a store</text>
<line x1="480" y1="648" x2="530" y2="648" stroke="#1d2433" stroke-width="3"
marker-end="url(#arrow2)"/>
<text x="540" y="653">the main flow</text>
</g>
</svg>"""
"""Two small valid pages: what the scripted model answers for the `pitch` role."""
