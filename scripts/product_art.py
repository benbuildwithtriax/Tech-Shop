"""Original flat-vector product artwork for the demo catalogue.

Dependency-free. Every drawing is a generic, fictional device built from the
same small set of gradients and stroke treatments (light from the top-left),
so the whole catalogue reads as one photo shoot.

    render(archetype, palette, view)            -> standalone SVG string
    write_product_images(slug, archetype, ...)  -> writes hero/detail/context

Run ``python scripts/product_art.py <out_dir>`` to write a review set.
"""
from __future__ import annotations

import os
import sys

VIEWS = ("hero", "detail", "context")

DEFAULT_PALETTE = {
    "body": "#D9DCE3",
    "body_dark": "#8D94A4",
    "accent": "#FF5A36",
    "screen_a": "#3D5AFE",
    "screen_b": "#14C8C0",
    "backdrop_a": "#FFFFFF",
    "backdrop_b": "#E3E6ED",
    "ink": "#0C0E12",
}

_BLACK = "#08090B"


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def _f(v) -> str:
    v = round(float(v), 1)
    return str(int(v)) if v == int(v) else str(v)


def _rgb(h: str):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a: str, b: str, t: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


def _lum(h: str) -> float:
    r, g, b = _rgb(h)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def o(v) -> str:
    return f' opacity="{v}"'


def tf(t: str) -> str:
    return f' transform="{t}"'


def sk(c: str, w, extra: str = "") -> str:
    return f' stroke="{c}" stroke-width="{w}"{extra}'


RC = ' stroke-linecap="round"'
RJ = ' stroke-linejoin="round"'


def R(x, y, w, h, r, f, a=""):
    rx = f' rx="{_f(r)}"' if r else ""
    return f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}"{rx} fill="{f}"{a}/>'


def E(cx, cy, rx, ry, f, a=""):
    return f'<ellipse cx="{_f(cx)}" cy="{_f(cy)}" rx="{_f(rx)}" ry="{_f(ry)}" fill="{f}"{a}/>'


def C(cx, cy, r, f, a=""):
    return f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}" fill="{f}"{a}/>'


def P(d, f, a=""):
    return f'<path d="{d}" fill="{f}"{a}/>'


def L(d, c, w, a=""):
    cap = "" if "stroke-linecap" in a else RC
    return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w}"{cap}{a}/>'


def G(s, a=""):
    return f"<g{a}>{s}</g>"


class _K:
    """Drawing context: palette colours plus references to the shared defs."""

    def __init__(self, pal: dict, pre: str):
        self.pal = pal
        self.pre = pre
        self.n = 0
        self.extra_defs = ""
        self.body = pal["body"]
        self.dark = pal["body_dark"]
        self.acc = pal["accent"]
        self.deep = _mix(pal["body_dark"], "#000000", 0.35)
        for g in "BVWDSAHLXYTUMN":
            setattr(self, g, f"url(#{pre}{g})")

    def rim(self, x, y, w, h, r):
        """Thin top-left highlight stroke on a rounded rectangle."""
        return R(x + 1.5, y + 1.5, w - 3, h - 3, max(r - 1.5, 0), "none", sk(self.H, 3))

    def prim(self, d):
        return P(d, "none", sk(self.H, 3))

    def screen(self, x, y, w, h, r):
        """Abstract wallpaper: gradient, two soft blobs and a light streak."""
        self.n += 1
        cid = f"{self.pre}c{self.n}"
        self.extra_defs += f'<clipPath id="{cid}">{R(x, y, w, h, r, "#000")}</clipPath>'
        inner = (
            R(x, y, w, h, 0, self.S)
            + E(x + w * 0.2, y + h * 0.18, w * 0.6, h * 0.6, self.X)
            + E(x + w * 0.88, y + h * 0.92, w * 0.6, h * 0.6, self.Y)
            + P(f"M{_f(x + w * 0.5)} {_f(y)}h{_f(w * 0.2)}L{_f(x + w * 0.34)} {_f(y + h)}h{_f(-w * 0.2)}z",
                "#fff", o(".09"))
        )
        return f'<g clip-path="url(#{cid})">{inner}</g>'


def _defs(p: dict, pre: str) -> dict:
    body, dark, acc = p["body"], p["body_dark"], p["accent"]
    hi = _mix(body, "#FFFFFF", 0.42)

    def st(off, c, op=None):
        return f'<stop offset="{off}" stop-color="{c}"' + (f' stop-opacity="{op}"' if op is not None else "") + "/>"

    def lg(i, x2, y2, stops):
        return f'<linearGradient id="{pre}{i}" x1="0" y1="0" x2="{x2}" y2="{y2}">{stops}</linearGradient>'

    def rg(i, cx, cy, r, stops):
        return f'<radialGradient id="{pre}{i}" cx="{cx}" cy="{cy}" r="{r}">{stops}</radialGradient>'

    def pat(i, c, op):
        return (f'<pattern id="{pre}{i}" width="16" height="16" patternUnits="userSpaceOnUse">'
                f'<g fill="{c}" opacity="{op}"><circle cx="4" cy="4" r="2.6"/><circle cx="12" cy="12" r="2.6"/></g></pattern>')

    return {
        # body: diagonal, vertical, and cylinder (lit from the left)
        "B": lg("B", 1, 1, st(0, hi) + st(".45", body) + st(1, dark)),
        "V": lg("V", 0, 1, st(0, _mix(body, "#FFFFFF", 0.3)) + st(1, dark)),
        "W": lg("W", 1, 0, st(0, _mix(body, dark, 0.5)) + st(".24", hi) + st(".6", body)
                + st(1, _mix(dark, "#000000", 0.2))),
        # dark material (bezels, rubber, lens barrels)
        "D": lg("D", 1, 1, st(0, "#4A4F5A") + st(".4", "#1C1F25") + st(1, "#090A0D")),
        "S": lg("S", 1, 1, st(0, p["screen_a"]) + st(1, p["screen_b"])),
        "A": lg("A", 1, 1, st(0, _mix(acc, "#FFFFFF", 0.38)) + st(".5", acc) + st(1, _mix(acc, "#000000", 0.28))),
        # rim highlight
        "H": lg("H", 1, 1, st(0, "#fff", ".85") + st(".45", "#fff", "0") + st(1, "#000", ".18")),
        # lens glass
        "L": rg("L", ".36", ".32", ".75", st(0, _mix(p["screen_a"], "#FFFFFF", 0.45)) + st(".3", _mix(p["screen_a"], "#000000", 0.55))
                + st(".7", "#0B0E16") + st(1, "#020305")),
        "X": rg("X", ".5", ".5", ".5", st(0, "#fff", ".5") + st(1, "#fff", "0")),
        "Y": rg("Y", ".5", ".5", ".5", st(0, _mix(p["screen_b"], acc, 0.6), ".85") + st(1, _mix(p["screen_b"], acc, 0.6), "0")),
        # top-to-bottom shading overlay for rounded volumes
        "T": lg("T", 0, 1, st(0, "#fff", ".3") + st(".4", "#fff", "0") + st(".6", "#000", "0") + st(1, "#000", ".38")),
        # bare metal
        "U": lg("U", 1, 1, st(0, "#FAFBFC") + st(".5", "#C3C8D0") + st(1, "#7E8591")),
        "M": pat("M", "#000", ".22"),
        "N": pat("N", "#fff", ".2"),
    }


# --------------------------------------------------------------------------
# archetypes — each returns (svg, bbox, focus) in a local space centred on 0,0
# --------------------------------------------------------------------------
def _laptop(k):
    s = R(-312, -262, 624, 412, 26, k.B) + R(-304, -254, 608, 396, 19, _BLACK)
    s += k.screen(-288, -238, 576, 356, 6) + C(0, -246, 4, "#2B303B") + k.rim(-312, -262, 624, 412, 26)
    s += R(-312, 144, 624, 8, 0, "#000", o(".4"))
    s += P("M-312 150H312L404 246H-404Z", k.V)
    s += P("M-288 159H288L350 216H-350Z", _BLACK, o(".82"))
    for i, y in enumerate((168, 180.5, 193.5, 207)):
        half = 288 + (y - 159) / 57 * 62 - 12
        s += L(f"M{_f(-half)} {_f(y)}H{_f(half)}", "#fff", 8 + i, ' stroke-linecap="butt" stroke-dasharray="33 6"' + o(".24"))
    s += P("M-76 223H76L84 240H-84Z", "#fff", o(".28"))
    s += P("M-404 246H404V254Q404 268 384 268H-384Q-404 268 -404 254Z", k.dark)
    s += P("M-62 246H62V250Q62 257 54 257H-54Q-62 257 -62 250Z", "#000", o(".28"))
    s += L("M-403 246H403", "#fff", 2, o(".7"))
    return s, (-404, -262, 404, 268), (-190, 70)


def _phone(k):
    back = R(-150, -310, 300, 620, 50, k.B) + k.rim(-150, -310, 300, 620, 50)
    back += R(-155, -150, 6, 84, 3, k.dark)
    back += R(-126, -286, 84, 196, 42, "#000", o(".16")) + R(-126, -286, 84, 196, 42, "none", sk("#fff", 2, o(".35")))
    for cy in (-244, -168):
        back += C(-84, cy, 29, k.D) + C(-84, cy, 27.5, "none", sk(k.H, 3)) + C(-84, cy, 16, k.L)
    back += C(-84, -108, 6, "#fff", o(".8")) + C(-20, -262, 9, "#fff", o(".7")) + C(-20, -262, 9, "none", sk(k.acc, 3))
    front = R(-164, -298, 300, 620, 50, "#000", o(".2"))
    front += R(150, -150, 6, 96, 3, k.dark) + R(-150, -310, 300, 620, 50, k.V)
    front += R(-143, -303, 286, 606, 44, _BLACK) + k.screen(-134, -294, 268, 588, 36)
    front += C(0, -268, 8, _BLACK) + k.rim(-150, -310, 300, 620, 50)
    s = G(back, tf("translate(-118 -8) rotate(-8)")) + G(front, tf("translate(112 16) rotate(6)"))
    return s, (-316, -338, 300, 344), (-150, -170)


def _tablet(k):
    s = R(-400, -280, 720, 560, 42, k.B) + R(-391, -271, 702, 542, 34, _BLACK)
    s += k.screen(-372, -252, 664, 504, 16) + C(-40, -262, 4, "#2B303B") + k.rim(-400, -280, 720, 560, 42)
    s += P("M354 188h22l-8 48q-3 7-6 0z", k.D) + R(352, -240, 26, 436, 13, k.W)
    s += R(352, -176, 26, 12, 0, k.A) + R(352, 150, 26, 4, 0, "#000", o(".2"))
    return s, (-400, -280, 378, 280), (240, 150)


def _headphones(k):
    s = L("M-270 40C-270 -392 270 -392 270 40", k.B, 48)
    s += L("M-178 -214C-100 -268 100 -268 178 -214", k.D, 30)
    s += L("M-238 -214C-150 -330 150 -330 238 -214", "#fff", 3, o(".55"))

    def cup(sx):
        c = R(-284, -30, 28, 120, 8, k.U)
        c += R(-262, 62, 74, 270, 37, k.D) + R(-250, 86, 40, 222, 20, "#fff", o(".06"))
        c += R(-348, 40, 112, 312, 56, k.B) + R(-348, 176, 112, 14, 0, k.A)
        c += R(-326, 76, 30, 80, 15, "#fff", o(".22")) if sx > 0 else R(-326, 76, 30, 80, 15, "#000", o(".1"))
        c += k.rim(-348, 40, 112, 312, 56)
        return G(c, tf(f"scale({sx} 1) rotate(4 -270 40)"))

    s += cup(1) + cup(-1)
    return s, (-362, -310, 362, 362), (-235, 110)


def _earbuds(k):
    s = R(-230, -40, 460, 190, 84, k.dark) + R(-204, -18, 408, 150, 62, "#000", o(".3"))
    s += C(-96, 52, 40, "#000", o(".25")) + C(96, 52, 40, "#000", o(".25"))
    s += R(-60, 96, 120, 30, 6, k.deep)
    s += R(-230, 70, 460, 244, 100, k.B) + k.rim(-230, 70, 460, 244, 100)
    s += R(-40, 70, 80, 10, 5, "#000", o(".22")) + C(0, 150, 7, k.A)

    def bud(tx, sx):
        b = E(48, -54, 25, 38, k.D, tf("rotate(24 48 -54)"))
        b += R(-17, -24, 34, 150, 17, k.V) + R(-17, 104, 34, 22, 0, k.A) + R(-17, 112, 34, 14, 7, k.A)
        b += C(0, -46, 58, k.B) + C(0, -46, 56.5, "none", sk(k.H, 3))
        b += E(-16, -64, 14, 6, "#000", o(".3") + tf("rotate(-35 -16 -64)"))
        return G(b, tf(f"translate({tx} -212) scale({sx} 1)"))

    s += bud(-104, 1) + bud(104, -1)
    return s, (-230, -318, 230, 314), (-70, -150)


def _speaker(k):
    s = L("M236 -150C270 -290 400 -250 318 -128", k.A, 20)
    s += R(-360, -160, 720, 320, 160, k.D)
    s += R(-236, -160, 472, 320, 0, k.B) + R(-236, -160, 472, 320, 0, k.M)
    s += R(-360, -160, 720, 320, 160, k.T)
    s += R(-236, -160, 6, 320, 0, "#000", o(".25")) + R(230, -160, 6, 320, 0, "#000", o(".25"))
    s += E(-300, 0, 30, 104, "#000", o(".35")) + E(-300, 0, 20, 82, k.A) + E(-300, 0, 8, 40, "#000", o(".2"))
    for x, r, f in ((-84, 22, k.D), (0, 30, k.A), (84, 22, k.D)):
        s += C(x, 2, r + 5, "#000", o(".22")) + C(x, 0, r, f) + C(x, 0, r - 1.5, "none", sk(k.H, 3))
    s += L("M-300 -146H300", "#fff", 3, o(".35"))
    return s, (-360, -250, 366, 160), (190, -70)


def _smartwatch(k):
    strap = "M-114 -150L-98 -388Q-96 -402 -82 -402H82Q96 -402 98 -388L114 -150Z"
    s = P(strap, k.A) + P(strap, k.A, tf("scale(1 -1)")) + P(strap, k.T, tf("scale(1 -1)") + o(".5"))
    s += L("M-98 -386L-112 -160", "#fff", 3, o(".4"))
    for y in (236, 274, 312, 350):
        s += R(-10, y, 20, 12, 6, "#000", o(".32"))
    s += R(170, -52, 18, 66, 8, k.V) + R(168, 36, 10, 52, 5, k.dark)
    s += R(-172, -192, 344, 384, 96, k.B) + R(-158, -178, 316, 356, 84, _BLACK)
    s += k.screen(-142, -162, 284, 324, 70)
    s += C(0, 0, 84, "none", sk("#fff", 18, o(".2")))
    s += L("M0 -84A84 84 0 1 1 -80 -26", "#fff", 18, o(".9"))
    s += C(0, 0, 52, "none", sk("#fff", 14, o(".16")))
    s += L("M0 -52A52 52 0 0 1 37 37", k.acc, 14)
    s += k.rim(-172, -192, 344, 384, 96)
    return s, (-176, -402, 190, 402), (70, -30)


def _monitor(k):
    s = P("M-48 196H48L58 300H-58Z", k.W) + R(-196, 294, 392, 26, 13, k.V) + L("M-184 296H184", "#fff", 2, o(".6"))
    s += R(-400, -300, 800, 504, 22, _BLACK) + k.screen(-390, -290, 780, 452, 12)
    s += P("M-400 172H400V182Q400 204 378 204H-378Q-400 204 -400 182Z", k.V)
    s += R(354, 185, 22, 5, 2.5, k.A) + k.rim(-400, -300, 800, 504, 22)
    return s, (-400, -300, 400, 320), (210, 130)


def _keyboard(k):
    rows = (
        (("x", 1),) + (("a", 1),) * 12 + (("m", 2),),
        (("m", 1.5),) + (("a", 1),) * 12 + (("a", 1.5),),
        (("m", 1.75),) + (("a", 1),) * 11 + (("x", 2.25),),
        (("m", 2.25),) + (("a", 1),) * 10 + (("m", 1.75), ("x", 1)),
        (("m", 1.25),) * 3 + (("a", 6.25), ("m", 1), ("m", 1), ("x", 1), ("x", 1), ("x", 1)),
    )
    d = {"a": "", "m": "", "x": ""}
    for r, row in enumerate(rows):
        x = -375.0
        for kind, w in row:
            d[kind] += f"M{_f(x + 8)} {_f(-117 + r * 50)}h{_f(w * 50 - 16)}v34h{_f(-(w * 50 - 16))}z"
            x += w * 50
    cols = {"a": _mix(k.body, "#FFFFFF", 0.55), "m": _mix(k.body, k.dark, 0.75), "x": k.acc}
    s = L("M250 -150C250 -236 336 -196 336 -290", k.A, 14)
    s += R(214, -166, 72, 26, 8, k.D)
    s += R(-400, -150, 800, 300, 32, k.B) + R(-386, -136, 772, 272, 20, _BLACK, o(".86"))
    s += k.rim(-400, -150, 800, 300, 32)
    for kind in "amx":
        pid = f"{k.pre}k{kind}"
        k.extra_defs += f'<path id="{pid}" d="{d[kind]}"/>'
        c = cols[kind]
        s += f'<use href="#{pid}" y="5" fill="{_mix(c, "#000000", 0.5)}" stroke="{_mix(c, "#000000", 0.5)}" stroke-width="10"{RJ}/>'
        s += f'<use href="#{pid}" fill="{c}" stroke="{c}" stroke-width="10"{RJ}/>'
        s += f'<use href="#{pid}" y="-3" fill="#fff" opacity=".2"/>'
    return s, (-400, -296, 400, 150), (-250, -40)


def _mouse(k):
    d = "M0 -310C130 -310 192 -200 192 -40V110C192 240 122 310 0 310C-122 310 -192 240 -192 110V-40C-192 -200 -130 -310 0 -310Z"
    s = P(d, k.B)
    s += P("M-192 -20V110C-192 190 -166 244 -128 276C-160 180 -164 70 -150 -20Z", "#000", o(".1"))
    s += P("M192 -20V110C192 190 166 244 128 276C160 180 164 70 150 -20Z", "#000", o(".16"))
    s += E(-86, -160, 50, 120, "#fff", o(".2") + tf("rotate(16 -86 -160)"))
    s += L("M-190 -22C-100 14 100 14 190 -22", "#000", 4, o(".3")) + L("M0 -308V4", "#000", 4, o(".3"))
    s += R(-25, -236, 50, 118, 25, _BLACK) + R(-13, -222, 26, 90, 13, k.A)
    s += L("M-13 -200h26M-13 -177h26M-13 -154h26", "#000", 4, ' stroke-linecap="butt"' + o(".3"))
    s += R(-13, -96, 26, 40, 11, "#000", o(".35"))
    s += L("M-104 262C-50 292 50 292 104 262", k.acc, 9) + k.prim(d)
    return s, (-192, -310, 192, 310), (10, -170)


def _controller(k):
    d = ("M-250 -170C-330 -170 -380 -90 -395 40C-410 170 -400 250 -340 262C-280 272 -240 190 -190 122H190"
         "C240 190 280 272 340 262C400 250 410 170 395 40C380 -90 330 -170 250 -170Z")
    s = R(-330, -198, 196, 90, 40, k.dark) + R(134, -198, 196, 90, 40, k.dark)
    s += R(-330, -198, 196, 90, 40, "#000", o(".2")) + R(134, -198, 196, 90, 40, "#000", o(".2"))
    s += P(d, k.B)
    s += P("M-395 40C-410 170 -400 250 -340 262C-280 272 -240 190 -190 122C-260 160 -340 150 -395 40Z", "#000", o(".1"))
    s += P("M395 40C410 170 400 250 340 262C280 272 240 190 190 122C260 160 340 150 395 40Z", "#000", o(".16"))
    for cx, cy in ((-232, -52), (125, 64)):
        s += C(cx, cy, 64, "#000", o(".28")) + C(cx, cy, 52, k.D) + C(cx, cy, 34, "#fff", o(".07"))
        s += C(cx, cy, 50.5, "none", sk(k.H, 3))
    s += C(-125, 64, 70, "#000", o(".12"))
    s += P("M-142 14h34v33h33v34h-33v33h-34v-33h-33v-34h33z", "#1C1F25", sk("#1C1F25", 10, RJ))
    s += C(-125, 64, 9, "#fff", o(".1"))
    for dx, dy, f in ((0, -48, k.D), (48, 0, k.A), (0, 48, k.A), (-48, 0, k.D)):
        s += C(232 + dx, -50 + dy, 26, "#000", o(".25")) + C(232 + dx, -52 + dy, 24, f)
        s += C(232 + dx, -52 + dy, 22.5, "none", sk(k.H, 3))
    s += R(-78, -126, 156, 88, 20, "#000", o(".2")) + R(-78, -126, 156, 88, 20, "none", sk("#fff", 2, o(".3")))
    s += R(-118, -110, 24, 12, 6, "#000", o(".4")) + R(94, -110, 24, 12, 6, "#000", o(".4"))
    s += C(0, 4, 19, k.D) + C(0, 4, 19, "none", sk(k.acc, 4)) + R(-44, -160, 88, 7, 3.5, k.A)
    s += k.prim(d)
    return s, (-405, -200, 405, 266), (190, -40)


def _console(k):
    s = R(-232, 338, 470, 30, 15, k.D)
    s += R(-120, -350, 330, 700, 40, k.dark) + R(-120, -350, 330, 700, 40, "#000", o(".28"))
    s += R(-200, -350, 330, 700, 40, k.B) + k.rim(-200, -350, 330, 700, 40)
    s += R(-164, -314, 216, 216, 14, k.M)
    s += R(84, -318, 10, 636, 5, k.A)
    s += R(-164, -40, 216, 12, 6, "#000", o(".5")) + R(-164, -26, 216, 3, 1.5, "#fff", o(".35"))
    s += C(-136, 262, 24, k.D) + C(-136, 262, 24, "none", sk(k.acc, 4)) + C(-136, 262, 8, "#fff", o(".25"))
    s += R(-84, 250, 50, 22, 6, "#000", o(".55")) + R(-20, 250, 50, 22, 6, "#000", o(".55"))
    s += R(-78, 264, 38, 3, 1.5, "#fff", o(".3")) + R(-14, 264, 38, 3, 1.5, "#fff", o(".3"))
    return s, (-232, -350, 238, 368), (-50, 190)


def _camera(k):
    s = P("M-116 -146L-88 -228Q-84 -240 -70 -240H70Q84 -240 88 -228L116 -146Z", k.V)
    s += R(-44, -220, 88, 34, 8, _BLACK, o(".75"))
    s += R(168, -192, 118, 46, 8, k.D) + L("M178 -170H276", "#fff", 30, ' stroke-linecap="butt" stroke-dasharray="3 7"' + o(".14"))
    s += R(-292, -184, 76, 36, 10, k.U) + R(-292, -160, 76, 8, 0, k.A)
    s += R(-350, -150, 700, 400, 48, k.B)
    s += R(-350, -84, 700, 276, 0, "#17191E") + R(-350, -84, 700, 276, 0, k.N)
    s += R(-350, -84, 700, 4, 0, "#000", o(".35")) + k.rim(-350, -150, 700, 400, 48)
    s += R(-350, -112, 146, 336, 44, k.D) + R(-338, -96, 26, 300, 13, "#fff", o(".08"))
    cx, cy = 46, 54
    s += C(cx + 8, cy + 10, 192, "#000", o(".3")) + C(cx, cy, 190, k.V) + C(cx, cy, 188.5, "none", sk(k.H, 3))
    s += C(cx, cy, 170, k.D) + C(cx, cy, 152, "none", sk(k.acc, 5)) + C(cx, cy, 138, _BLACK)
    s += C(cx, cy, 138, "none", sk("#fff", 2, o(".18"))) + C(cx, cy, 108, k.L)
    s += L(f"M{cx - 78} {cy - 22}A82 82 0 0 1 {cx - 22} {cy - 78}", "#fff", 10, o(".35"))
    s += C(cx + 40, cy + 44, 14, "#fff", o(".14"))
    s += C(-166, -116, 11, "#fff", o(".7")) + C(280, 170, 17, k.U) + C(280, -116, 9, k.A)
    return s, (-350, -240, 350, 250), (-60, -60)


def _powerbank(k):
    s = R(-172, -312, 380, 660, 62, k.deep) + R(190, -130, 9, 80, 4, k.dark)
    s += R(-190, -330, 380, 660, 62, k.B) + k.rim(-190, -330, 380, 660, 62)
    s += R(-150, -294, 300, 70, 24, "#000", o(".3")) + R(-150, -294, 300, 70, 24, "none", sk("#fff", 2, o(".25")))
    s += R(-122, -270, 74, 22, 11, _BLACK) + R(-22, -274, 84, 30, 5, _BLACK) + R(-14, -262, 68, 8, 2, "#fff", o(".55"))
    s += R(86, -270, 44, 22, 11, _BLACK)
    for i, x in enumerate((-66, -22, 22, 66)):
        s += C(x, -166, 10, k.A) if i < 3 else C(x, -166, 10, "#000", o(".22"))
    s += L("M-150 " + "M-150 ".join(f"{y}h300" for y in range(-80, 300, 30)), "#000", 8, o(".1"))
    s += L("M-150 " + "M-150 ".join(f"{y}h300" for y in range(-76, 304, 30)), "#fff", 2, o(".3"))
    return G(s, tf("rotate(-10)")), (-262, -366, 284, 372), (-110, -220)


def _charger(k):
    s = L("M-130 215C-130 404 240 424 300 214C336 92 250 30 250 -84", k.A, 20)
    s += L("M-130 215C-130 404 240 424 300 214C336 92 250 30 250 -84", "#fff", 3, tf("translate(-5 -4)") + o(".35"))
    for x in (-204, -90):
        s += R(x, -304, 34, 124, 6, k.U) + C(x + 17, -272, 7, "#000", o(".3"))
    s += R(-158, 156, 56, 76, 12, k.V)
    s += R(-286, -176, 340, 340, 58, k.deep)
    s += R(-300, -190, 340, 340, 58, k.B) + k.rim(-300, -190, 340, 340, 58)
    s += R(-260, -150, 260, 260, 36, "#fff", o(".14")) + R(-260, -150, 260, 260, 36, "none", sk("#000", 2, o(".1")))
    s += C(-130, 108, 7, k.A)
    s += R(233, -206, 34, 50, 9, k.U) + R(221, -166, 58, 94, 14, k.V) + R(221, -92, 58, 6, 0, "#000", o(".2"))
    return s, (-300, -304, 334, 374), (-110, -110)


def _ssd(k):
    s = L("M300 0C400 0 420 -110 350 -168", k.D, 16) + R(330, -196, 40, 54, 9, k.U, tf("rotate(-52 350 -168)"))
    s += R(274, -30, 44, 60, 10, k.D)
    s += R(-268, -164, 560, 360, 62, k.deep)
    s += R(-280, -180, 560, 360, 62, k.B)
    s += P("M-218 -180H-128V180H-218Q-280 180 -280 118V-118Q-280 -180 -218 -180Z", k.A)
    s += R(-240, -140, 72, 72, 26, "#000", o(".4")) + R(-240, -140, 72, 72, 26, "none", sk("#fff", 2, o(".3")))
    s += L("M-128 -178V178", "#000", 3, o(".25"))
    s += L("M" + "M".join(f"{x} 150l150 -300" for x in range(-70, 110, 30)), "#000", 9, o(".08"))
    s += R(196, 126, 36, 8, 4, k.A) + k.rim(-280, -180, 560, 360, 62)
    return G(s, tf("rotate(-8)")), (-306, -236, 408, 232), (-150, -50)


def _router(k):
    def node(led=True):
        n = P("M-180 -210V240A180 52 0 0 0 180 240V-210Z", k.W)
        n += E(0, -210, 180, 52, _mix(k.body, "#FFFFFF", 0.5)) + E(0, -210, 178.5, 50.5, "none", sk(k.H, 3))
        n += E(0, -208, 132, 34, "#000", o(".07"))
        n += L("M-180 214A180 52 0 0 0 180 214", "#000", 4, o(".16"))
        if led:
            n += R(-30, 158, 60, 16, 8, "#000", o(".2")) + R(-26, 160, 52, 12, 6, k.A)
        return n

    s = G(node(), tf("translate(232 96) scale(.6)"))
    s += G(node(), tf("translate(-84 0)"))
    for r, op in ((104, ".95"), (168, ".55"), (232, ".28")):
        a = r * 0.7071
        s += L(f"M{_f(-84 - a)} {_f(-218 - a)}A{r} {r} 0 0 1 {_f(-84 + a)} {_f(-218 - a)}", k.acc, 14, o(op))
    return s, (-264, -450, 340, 292), (-84, -230)


def _smart_speaker(k):
    d = "M-300 60C-300 -180 -160 -300 0 -300C160 -300 300 -180 300 60C300 210 220 290 0 290C-220 290 -300 210 -300 60Z"
    s = E(0, 250, 246, 62, k.acc, o(".3")) + E(0, 246, 232, 58, k.A)
    s += P(d, k.B) + P(d, k.M) + P(d, k.T)
    s += E(-120, -120, 150, 96, "#fff", o(".16") + tf("rotate(-38 -120 -120)"))
    s += E(0, -262, 128, 27, k.D) + E(0, -262, 126.5, 25.5, "none", sk(k.H, 3))
    for i, x in enumerate((-42, -14, 14, 42)):
        s += C(x, -260, 6, k.acc if i in (1, 2) else "#fff", o(".9"))
    s += k.prim(d)
    return s, (-300, -300, 300, 312), (-20, -190)


def _microphone(k):
    s = E(0, 322, 232, 46, k.deep) + E(0, 306, 232, 46, k.B) + E(0, 306, 230.5, 44.5, "none", sk(k.H, 3))
    s += E(0, 300, 96, 16, "#000", o(".12"))
    s += R(-17, 150, 34, 152, 0, k.W)
    s += L("M-178 -120V56C-178 192 178 192 178 56V-120", k.B, 30)
    s += L("M-190 -118V56C-190 150 -120 166 -60 166", "#fff", 3, o(".4"))
    s += R(-114, -372, 228, 300, 114, k.D) + R(-114, -372, 228, 300, 114, k.N)
    s += R(-114, -372, 228, 300, 114, "none", sk("#fff", 3, o(".2")))
    s += P("M-114 -136H114V-32Q114 82 0 82Q-114 82 -114 -32Z", k.W)
    s += R(-114, -148, 228, 18, 0, k.A) + R(-114, -130, 228, 4, 0, "#000", o(".22"))
    s += C(0, -22, 36, "#000", o(".22")) + C(0, -26, 34, k.D) + C(0, -26, 32.5, "none", sk(k.H, 3))
    s += L("M0 -52V-36", k.acc, 5) + C(0, -92, 7, k.A)
    for x in (-178, 178):
        s += C(x, -120, 30, k.D) + C(x, -120, 28.5, "none", sk(k.H, 3)) + C(x, -120, 11, k.U)
    return s, (-232, -372, 232, 368), (10, -130)


def _webcam(k):
    s = P("M-150 122H150L122 212Q118 224 104 224H-104Q-118 224 -122 212Z", k.dark)
    s += R(-104, 206, 208, 8, 4, "#000", o(".3"))
    s += R(-196, 84, 392, 44, 16, k.V) + L("M-184 86H184", "#fff", 2, o(".6"))
    s += R(-42, 24, 84, 66, 8, k.W) + C(0, 58, 15, k.D)
    s += R(-336, -244, 672, 276, 138, k.B) + k.rim(-336, -244, 672, 276, 138)
    s += R(-310, -218, 620, 224, 112, _BLACK) + R(-310, -218, 620, 224, 112, k.N, o(".25"))
    s += C(0, -106, 96, k.D) + C(0, -106, 94.5, "none", sk(k.H, 3)) + C(0, -106, 80, "none", sk(k.acc, 5))
    s += C(0, -106, 70, _BLACK) + C(0, -106, 54, k.L)
    s += L("M-40 -116A42 42 0 0 1 -10 -146", "#fff", 7, o(".4")) + C(20, -84, 7, "#fff", o(".16"))
    s += C(-206, -106, 9, k.A) + C(-206, -106, 18, k.acc, o(".22"))
    for x in (176, 204, 232):
        s += C(x, -106, 6, "#fff", o(".28"))
    return s, (-336, -244, 336, 224), (-70, -100)


def _vr_headset(k):
    d = ("M-250 -170H250C330 -170 372 -110 372 -20C372 90 322 172 230 172H112C70 172 60 108 0 108"
         "C-60 108 -70 172 -112 172H-230C-322 172 -372 90 -372 -20C-372 -110 -330 -170 -250 -170Z")
    s = E(0, -150, 306, 128, "none", sk(k.D, 46)) + E(0, -154, 306, 128, "none", sk("#fff", 3, o(".14")))
    s += R(-52, -300, 104, 60, 16, k.dark) + R(-52, -300, 104, 60, 16, "none", sk(k.H, 3))
    s += P(d, k.B) + P(d, k.T, o(".6"))
    s += P(d, _BLACK, tf("translate(0 -6) scale(.9 .8)"))
    s += P("M-300 -100C-150 -146 150 -146 300 -100C150 -116 -150 -116 -300 -100Z", "#fff", o(".2"))
    s += P("M-306 -60C-290 -110 -250 -128 -200 -128L-300 60C-316 30 -316 -20 -306 -60Z", "#fff", o(".05"))
    for x, y in ((-262, -84), (262, -84), (-236, 72), (236, 72)):
        s += C(x, y, 17, k.D) + C(x, y, 17, "none", sk("#fff", 2, o(".25"))) + C(x, y, 7, k.L)
    s += R(-56, -112, 112, 8, 4, k.A) + k.prim(d)
    return s, (-372, -304, 372, 172), (-190, -40)


def _drone(k):
    s = R(-48, -218, 96, 80, 26, k.D) + C(0, -194, 21, k.L) + C(0, -194, 21, "none", sk(k.acc, 3))
    pts = ((-1, -1, 28), (1, -1, -32), (-1, 1, -24), (1, 1, 36))
    for sx, sy, ang in pts:
        s += L(f"M{sx * 60} {sy * 96}L{sx * 250} {sy * 232}", k.dark, 38)
        s += L(f"M{sx * 60} {sy * 96 - 12}L{sx * 250} {sy * 232 - 12}", "#fff", 3, o(".35"))
    for sx, sy, ang in pts:
        x, y = sx * 250, sy * 232
        s += C(x, y, 138, "#000", o(".07")) + C(x, y, 138, "none", sk("#fff", 2, o(".6")))
        s += E(x, y, 136, 15, k.D, tf(f"rotate({ang} {x} {y})") + o(".88"))
        s += C(x, y, 42, k.D) + C(x, y, 40.5, "none", sk(k.H, 3))
        s += C(x, y, 15, k.A if sy > 0 else k.U)
    s += R(-98, -172, 196, 344, 84, k.B) + k.rim(-98, -172, 196, 344, 84)
    s += R(-56, -70, 112, 170, 40, "#000", o(".2")) + R(-56, -70, 112, 170, 40, "none", sk("#fff", 2, o(".25")))
    for i, x in enumerate((-30, -10, 10, 30)):
        s += C(x, 62, 6, k.acc if i < 3 else "#000", o(".9" if i < 3 else ".3"))
    s += R(-30, -128, 60, 12, 6, "#000", o(".3"))
    return s, (-388, -370, 388, 370), (-170, -170)


_DRAW = {
    "laptop": _laptop,
    "phone": _phone,
    "tablet": _tablet,
    "headphones": _headphones,
    "earbuds": _earbuds,
    "speaker": _speaker,
    "smartwatch": _smartwatch,
    "monitor": _monitor,
    "keyboard": _keyboard,
    "mouse": _mouse,
    "controller": _controller,
    "console": _console,
    "camera": _camera,
    "powerbank": _powerbank,
    "charger": _charger,
    "ssd": _ssd,
    "router": _router,
    "smart_speaker": _smart_speaker,
    "microphone": _microphone,
    "webcam": _webcam,
    "vr_headset": _vr_headset,
    "drone": _drone,
}

ARCHETYPES: tuple[str, ...] = tuple(_DRAW)


# --------------------------------------------------------------------------
# views
# --------------------------------------------------------------------------
def render(archetype: str, palette: dict | None = None, view: str = "hero") -> str:
    """Returns a complete standalone SVG document (string), viewBox 0 0 1200 1200."""
    if archetype not in _DRAW:
        raise ValueError(f"unknown archetype {archetype!r}; expected one of {', '.join(ARCHETYPES)}")
    if view not in VIEWS:
        raise ValueError(f"unknown view {view!r}; expected one of {', '.join(VIEWS)}")
    pal = dict(DEFAULT_PALETTE)
    pal.update({key: v for key, v in (palette or {}).items() if v})
    idx = ARCHETYPES.index(archetype)
    pre = f"p{idx}{view[0]}"
    k = _K(pal, pre)
    art, (x0, y0, x1, y1), (fx, fy) = _DRAW[archetype](k)
    w, h = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    s0 = min(800 / w, 790 / h, 1.3)
    acc = pal["accent"]
    # Soft contact shadows are radial gradients, not blur filters: a
    # blur is re-rasterised at every size the picture is shown at and
    # costs seconds of main-thread time on a phone; a gradient is free.
    defs = (f'<radialGradient id="{pre}f"><stop offset="0" stop-color="#000" stop-opacity=".46"/>'
            f'<stop offset=".5" stop-color="#000" stop-opacity=".2"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')

    def place(s, tx, ty, rot=0):
        t = f"translate({_f(tx)} {_f(ty)})" + (f" rotate({rot})" if rot else "") + f" scale({round(s, 3)})"
        return G(art, tf(t))

    def shadow(x, y, rx, op):
        return (E(x, y, rx + 34, max(16, rx * 0.075) + 30, f"url(#{pre}f)", o(op))
                + E(x, y - 2, rx * 0.72 + 26, max(7, rx * 0.028) + 22, f"url(#{pre}f)", o(op)))

    if view == "hero":
        defs += (f'<radialGradient id="{pre}bg" cx=".5" cy=".42" r=".75"><stop offset="0" stop-color="{pal["backdrop_a"]}"/>'
                 f'<stop offset="1" stop-color="{pal["backdrop_b"]}"/></radialGradient>')
        oy = 582
        out = R(0, 0, 1200, 1200, 0, f"url(#{pre}bg)")
        out += shadow(600, oy + h * s0 / 2 + 22, w * s0 * 0.47, ".3")
        out += place(s0, 600 - cx * s0, oy - cy * s0)
    elif view == "detail":
        s = s0 * 1.7
        ink = pal["ink"]
        defs += (f'<radialGradient id="{pre}bg" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="{acc}" stop-opacity=".5"/>'
                 f'<stop offset=".55" stop-color="{acc}" stop-opacity=".14"/><stop offset="1" stop-color="{acc}" stop-opacity="0"/></radialGradient>'
                 f'<linearGradient id="{pre}vg" x1="0" y1="0" x2="0" y2="1"><stop offset=".55" stop-color="{ink}" stop-opacity="0"/>'
                 f'<stop offset="1" stop-color="{ink}" stop-opacity=".45"/></linearGradient>')
        out = R(0, 0, 1200, 1200, 0, ink)
        out += C(640, 560, 760, f"url(#{pre}bg)")
        out += C(640, 560, 520, "none", sk(_mix(acc, "#FFFFFF", 0.3), 2, o(".22")))
        out += place(s, 600 - fx * s, 600 - fy * s)
        out += R(0, 0, 1200, 1200, 0, f"url(#{pre}vg)")
    else:
        s = s0 * 0.64
        v = idx % 3
        flip = -1 if v == 1 else 1
        px, py = 600 + flip * 36, 640
        rot = (-7, 6, -4)[v]
        top = _mix(pal["backdrop_a"], acc, 0.14)
        bot = _mix(pal["backdrop_b"], acc, 0.44)
        tint = _mix(acc, "#FFFFFF", 0.12)
        defs += (f'<linearGradient id="{pre}bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{top}"/>'
                 f'<stop offset="1" stop-color="{bot}"/></linearGradient>')
        out = R(0, 0, 1200, 1200, 0, f"url(#{pre}bg)")
        mir = tf("translate(1200 0) scale(-1 1)") if flip < 0 else ""
        deco = P("M-80 760L760 -80H1040L-80 1040Z", "#fff", o(".2"))
        if v == 2:
            deco += P("M110 1200A490 490 0 0 1 1090 1200Z", tint, o(".3"))
            deco += C(600, 1200, 560, "none", sk("#fff", 3, o(".6")))
            deco += C(930, 250, 120, "none", sk(tint, 26, o(".3")))
        else:
            deco += C(800, 520, 400, tint, o(".26"))
            deco += C(800, 520, 470, "none", sk("#fff", 3, o(".65")))
            deco += L("M330 520A470 470 0 0 1 800 50", tint, 26, o(".3") + tf("translate(-46 -46)"))
        dots = "".join(f"M96 {y}h230" for y in range(900, 1100, 38))
        deco += L(dots, _mix(acc, "#000000", 0.2), 9, ' stroke-dasharray="0 38"' + o(".5"))
        out += G(deco, mir)
        out += shadow(px, py + h * s / 2 + 26, w * s * 0.5, ".34")
        out += place(s, px - cx * s, py - cy * s, rot)

    used = "".join(d for g, d in _defs(pal, pre).items() if f"#{pre}{g})" in out)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 1200" width="1200" height="1200">'
            f"<defs>{defs}{used}{k.extra_defs}</defs>{out}</svg>")


def write_product_images(slug: str, archetype: str, palette: dict | None, out_dir: str) -> list[str]:
    """Writes <slug>-1.svg (hero), <slug>-2.svg (detail), <slug>-3.svg (context) into out_dir
    (creating it), returns the three file names in that order."""
    os.makedirs(out_dir, exist_ok=True)
    names = []
    for i, view in enumerate(VIEWS, 1):
        name = f"{slug}-{i}.svg"
        with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render(archetype, palette, view))
        names.append(name)
    return names


REVIEW_PALETTES = {
    "silver": {},
    "graphite": {
        "body": "#3A3F4B", "body_dark": "#16181D", "accent": "#35E0A1",
        "screen_a": "#7B3FF2", "screen_b": "#FF4D8D", "backdrop_a": "#FBFAF7", "backdrop_b": "#E6E1D8",
    },
    "sand": {
        "body": "#EADBC8", "body_dark": "#B08F6E", "accent": "#2F6BFF",
        "screen_a": "#FF8A3D", "screen_b": "#FFD25E", "backdrop_a": "#F7FAFF", "backdrop_b": "#DCE5F2",
    },
}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python scripts/product_art.py <out_dir>")
        return 2
    total = count = 0
    for arche in ARCHETYPES:
        for pname, pal in REVIEW_PALETTES.items():
            for name in write_product_images(f"{arche}-{pname}", arche, pal, argv[1]):
                total += os.path.getsize(os.path.join(argv[1], name))
                count += 1
    print(f"wrote {count} files to {argv[1]} (average {total / count / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
