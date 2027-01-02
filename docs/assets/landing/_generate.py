# Generates the light-pastel, enterprise-grade landing graphics for the README:
#   hero.png, governance.png, capabilities.png
# Shared pastel design system. Emits SVGs; a separate step renders them to PNG.
import os

HERE = os.path.dirname(__file__)
FONT = "system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"

# ---- pastel design system -------------------------------------------------- #
WHITE = "#FFFFFF"
PAGE = "#FBFCFF"
INK = "#2D3350"  # headings
BODY = "#5B6379"  # body text
MUTE = "#9099AD"  # muted
ACCENT = "#6B74C9"  # soft indigo
ACCENT2 = "#8E96DB"

# card pastels: (fill, border, badge)
BLUE = ("#EAF1FE", "#C3D6F7", "#5B78C9")
LAV = ("#EFECFB", "#D2C9F1", "#7A6BC9")
MINT = ("#E6F6EE", "#BCE4CE", "#3FA877")
PEACH = ("#FDEFE5", "#F5CFB5", "#D98A52")
ROSE = ("#FCEAF1", "#F3C5D6", "#CE6E93")
SKY = ("#E6F5FB", "#B8DEED", "#3C92B4")


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SVG:
    def __init__(self, w, h, bg=None):
        self.w, self.h = w, h
        self.parts = []
        self.defs = []

    def add(self, s):
        self.parts.append(s)

    def rect(self, x, y, w, h, rx, fill, stroke=None, sw=1.5, shadow=False, opacity=None):
        o = f' opacity="{opacity}"' if opacity is not None else ""
        st = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        fil = ' filter="url(#soft)"' if shadow else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{st}{fil}{o}/>'
        )

    def circle(self, cx, cy, r, fill, stroke=None, sw=1.5, shadow=False):
        st = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        fil = ' filter="url(#soft)"' if shadow else ""
        self.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}"{st}{fil}/>')

    def line(self, x1, y1, x2, y2, stroke, sw=2, dash=None, marker=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.add(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"{d}{m} stroke-linecap="round"/>'
        )

    def path(self, d, fill="none", stroke=None, sw=2, linejoin="round", cap="round"):
        st = (
            f' stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="{linejoin}" stroke-linecap="{cap}"'
            if stroke
            else ""
        )
        self.add(f'<path d="{d}" fill="{fill}"{st}/>')

    def text(self, x, y, s, size, fill, weight=400, anchor="start", spacing=None, mono=False):
        fam = "ui-monospace, SFMono-Regular, Consolas, monospace" if mono else FONT
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.add(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
            f'text-anchor="{anchor}" font-family="{fam}"{ls}>{esc(s)}</text>'
        )

    def render(self):
        defs = (
            "<defs>"
            '<filter id="soft" x="-20%" y="-20%" width="140%" height="140%">'
            '<feDropShadow dx="0" dy="3" stdDeviation="7" flood-color="#6B74C9" flood-opacity="0.13"/>'
            "</filter>"
            '<linearGradient id="hero" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#F3F1FD"/>'
            '<stop offset="0.5" stop-color="#EAF2FE"/>'
            '<stop offset="1" stop-color="#E7F7F0"/>'
            "</linearGradient>"
            '<linearGradient id="accentbar" x1="0" y1="0" x2="1" y2="0">'
            '<stop offset="0" stop-color="#8E96DB"/><stop offset="0.5" stop-color="#7FB5D6"/>'
            '<stop offset="1" stop-color="#83CBAE"/></linearGradient>'
            + "".join(self.defs)
            + "</defs>"
        )
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" font-family="{FONT}">'
        )
        return head + defs + "".join(self.parts) + "</svg>"


def shield(s, cx, cy, scale, fill, stroke, sw=2, check=True):
    """A rounded shield glyph centred at (cx,cy)."""
    w = 26 * scale
    top = cy - 30 * scale
    d = (
        f"M {cx-w} {top+6*scale} "
        f"Q {cx-w} {top} {cx-w+6*scale} {top} "
        f"L {cx+w-6*scale} {top} Q {cx+w} {top} {cx+w} {top+6*scale} "
        f"L {cx+w} {cy+6*scale} "
        f"Q {cx+w} {cy+26*scale} {cx} {cy+40*scale} "
        f"Q {cx-w} {cy+26*scale} {cx-w} {cy+6*scale} Z"
    )
    s.path(d, fill=fill, stroke=stroke, sw=sw)
    if check:
        s.path(
            f"M {cx-11*scale} {cy+2*scale} L {cx-3*scale} {cy+11*scale} L {cx+13*scale} {cy-9*scale}",
            stroke=stroke,
            sw=3.2 * scale,
        )


# =========================================================================== #
# 1. HERO
# =========================================================================== #
def build_hero():
    W, H = 1200, 360
    s = SVG(W, H)
    s.rect(0, 0, W, H, 0, "url(#hero)")
    s.rect(0, 0, W, 6, 0, "url(#accentbar)")
    # decorative concentric fortress walls (right)
    for i, col in enumerate(["#Dfe7fb", "#E7EFFC", "#EFF4FE"]):
        r = 250 - i * 55
        s.circle(1090, 180, r, "none", col, sw=14)
    # shield emblem
    shield(s, 1055, 150, 2.05, "#FFFFFF", ACCENT, sw=3.2)
    s.circle(1055, 150, 7, ACCENT)

    # title block (left)
    s.text(70, 120, "AgentFortress", 62, INK, 800, spacing="-1.5")
    s.rect(72, 140, 150, 5, 2, "url(#accentbar)")
    s.text(72, 188, "The control plane for AI agents in the enterprise.", 25, ACCENT, 700)
    s.text(
        72,
        228,
        "Run any AI agent inside a hardened harness where every action is governed by",
        18,
        BODY,
        400,
    )
    s.text(
        72,
        254,
        "code — not by trusting the model to behave. Secure by design. Fully audited.",
        18,
        BODY,
        400,
    )

    # chips
    chips = [
        ("Guardrails in code", MINT),
        ("Full audit trail", BLUE),
        ("Any agent, any framework", LAV),
    ]
    x = 72
    for label, (fill, border, badge) in chips:
        w = 22 + len(label) * 9.1
        s.rect(x, 286, w, 36, 18, fill, border, sw=1.4)
        s.circle(x + 18, 304, 4.5, badge)
        s.text(x + 32, 310, label, 14.5, INK, 600)
        x += w + 14
    return s.render(), W, H


# =========================================================================== #
# 2. GOVERNANCE FLOW (three layers)
# =========================================================================== #
def build_governance():
    W, H = 1200, 520
    s = SVG(W, H)
    s.rect(0, 0, W, H, 0, PAGE)
    s.text(W / 2, 58, "Three layers of governance around every agent", 30, INK, 800, "middle")
    s.text(
        W / 2,
        90,
        "What goes in, what the agent does, and what comes out — each checked in code, fail-closed.",
        17,
        BODY,
        400,
        "middle",
    )

    # lane y
    cy = 250
    box_h = 150
    # untrusted input (left)
    s.rect(40, cy - 45, 150, 90, 14, "#F2F3F7", "#D8DCE6", sw=1.4, shadow=True)
    s.text(115, cy - 8, "Untrusted", 15, BODY, 700, "middle")
    s.text(115, cy + 14, "inputs", 15, BODY, 700, "middle")
    s.text(115, cy + 34, "web · files · email", 11, MUTE, 400, "middle")

    # three layer cards
    cards = [
        (
            "1",
            "Prompt Firewall",
            "Blocks prompt injection,",
            "jailbreaks & poisoned data",
            "before the model sees it.",
            LAV,
        ),
        (
            "2",
            "Guardrail Engine",
            "Judges every action the",
            "agent attempts — allow,",
            "deny or require approval.",
            BLUE,
        ),
        (
            "3",
            "Output Guard",
            "Strips secrets & PII and",
            "enforces format before",
            "anything is released.",
            MINT,
        ),
    ]
    cw, gap = 244, 22
    x0 = 212
    centers = []
    for i, (num, title, l1, l2, l3, (fill, border, badge)) in enumerate(cards):
        x = x0 + i * (cw + gap)
        centers.append((x, x + cw))
        s.rect(x, cy - box_h / 2, cw, box_h, 16, fill, border, sw=1.6, shadow=True)
        s.circle(x + 30, cy - box_h / 2 + 30, 16, badge)
        s.text(x + 30, cy - box_h / 2 + 35, num, 17, WHITE, 800, "middle")
        s.text(x + 56, cy - box_h / 2 + 35, title, 18.5, INK, 800)
        ty = cy - box_h / 2 + 66
        for ln in (l1, l2, l3):
            s.text(x + 20, ty, ln, 13.5, BODY, 400)
            ty += 20
        s.rect(x + 20, cy + box_h / 2 - 26, cw - 40, 1, 0, border)
        s.text(x + 20, cy + box_h / 2 - 9, "enforced in code · fail-closed", 11.5, badge, 700)

    # released output (right)
    rx = 1010
    s.rect(rx, cy - 45, 150, 90, 14, "#E7F7F0", "#B8E0CC", sw=1.4, shadow=True)
    s.text(rx + 75, cy - 8, "Governed", 15, "#2F7F58", 700, "middle")
    s.text(rx + 75, cy + 14, "output", 15, "#2F7F58", 700, "middle")
    s.text(rx + 75, cy + 34, "safe to release", 11, MUTE, 400, "middle")

    # arrows
    def arrow(x1, x2):
        s.line(x1, cy, x2, cy, "#AEB6CC", 2.4, marker="ar")

    arrow(190, 210)
    for i in range(2):
        xa = centers[i][1] + 2
        xb = centers[i + 1][0] - 2
        arrow(xa, xb)
    arrow(centers[2][1] + 2, rx - 2)

    s.defs.append(
        '<marker id="ar" markerWidth="11" markerHeight="11" refX="7" refY="4" orient="auto">'
        '<path d="M0,0 L8,4 L0,8 Z" fill="#AEB6CC"/></marker>'
    )

    # audit band underneath
    by = cy + box_h / 2 + 46
    s.rect(40, by, W - 80, 62, 14, "#F0EEFB", "#D2C9F1", sw=1.5, shadow=True)
    s.circle(84, by + 31, 15, LAV[2])
    s.path(
        f"M {84-7} {by+31-6} H {84+7} M {84-7} {by+31} H {84+7} M {84-7} {by+31+6} H {84+3}",
        stroke=WHITE,
        sw=2.2,
    )
    s.text(116, by + 27, "Immutable, tamper-evident audit ledger", 17, INK, 800)
    s.text(
        116,
        by + 48,
        "Every model call, tool call, inter-agent message and guardrail decision is recorded — hash-chained and verifiable.",
        13,
        BODY,
        400,
    )
    return s.render(), W, H


# =========================================================================== #
# 3. CAPABILITIES GRID
# =========================================================================== #
def icon(s, kind, cx, cy, col):
    if kind == "engine":
        shield(s, cx, cy - 4, 0.72, "none", col, sw=2.4)
    elif kind == "firewall":
        # brick wall
        for r in range(3):
            yy = cy - 12 + r * 10
            off = 7 if r % 2 else 0
            for c in range(-1, 2):
                s.rect(cx + c * 14 - 7 + off, yy, 12, 8, 2, "none", col, sw=1.8)
    elif kind == "output":
        # gate/door with check
        s.rect(cx - 12, cy - 14, 24, 28, 4, "none", col, sw=2.2)
        s.line(cx, cy - 14, cx, cy + 14, col, 1.8)
    elif kind == "a2a":
        s.circle(cx - 12, cy + 6, 6, "none", col, sw=2.2)
        s.circle(cx + 12, cy + 6, 6, "none", col, sw=2.2)
        s.circle(cx, cy - 12, 6, "none", col, sw=2.2)
        s.line(cx - 9, cy + 2, cx - 3, cy - 8, col, 1.8)
        s.line(cx + 9, cy + 2, cx + 3, cy - 8, col, 1.8)
    elif kind == "onboard":
        s.rect(cx - 13, cy - 2, 26, 16, 3, "none", col, sw=2.2)
        s.path(
            f"M {cx} {cy-18} L {cx} {cy-2} M {cx-6} {cy-8} L {cx} {cy-2} L {cx+6} {cy-8}",
            stroke=col,
            sw=2.2,
        )
    elif kind == "audit":
        s.circle(cx, cy, 13, "none", col, sw=2.2)
        s.circle(cx, cy, 4, col)
        s.line(cx, cy, cx, cy - 8, col, 2)


def build_capabilities():
    W, H = 1200, 700
    s = SVG(W, H)
    s.rect(0, 0, W, H, 0, PAGE)
    s.text(W / 2, 58, "Enterprise-grade by design", 30, INK, 800, "middle")
    s.text(
        W / 2,
        90,
        "Six controls that make autonomous agents safe to deploy across the organisation.",
        17,
        BODY,
        400,
        "middle",
    )

    cards = [
        (
            "engine",
            "Guardrail Engine",
            "Every action is judged before it runs — allow, deny or require a human. Deny-by-default, fail-closed.",
            BLUE,
        ),
        (
            "firewall",
            "Prompt Firewall",
            "Stops prompt injection, jailbreaks and poisoned content from reaching the model. Trust by source, not content.",
            LAV,
        ),
        (
            "output",
            "Output Guard",
            "Redacts secrets and personal data, enforces schema and citations, before any answer leaves the agent.",
            MINT,
        ),
        (
            "a2a",
            "Agent-to-Agent Governance",
            "A default-deny matrix controls which agent may delegate to which, with signed messages and depth limits.",
            SKY,
        ),
        (
            "onboard",
            "Agent Auto-Onboarding",
            "Import any agent — any language or framework — and govern it from the outside. Its source is never modified.",
            PEACH,
        ),
        (
            "audit",
            "Observability & Audit",
            "A tamper-evident ledger plus metrics and OpenTelemetry export give a complete, verifiable record.",
            ROSE,
        ),
    ]
    cols = 3
    mx, gap = 40, 24
    cw = (W - 2 * mx - (cols - 1) * gap) / cols
    ch = 250
    top = 120
    for i, (ik, title, body, (fill, border, badge)) in enumerate(cards):
        r, c = divmod(i, cols)
        x = mx + c * (cw + gap)
        y = top + r * (ch + 28)
        s.rect(x, y, cw, ch, 18, fill, border, sw=1.6, shadow=True)
        # badge
        s.rect(x + 26, y + 26, 58, 58, 16, WHITE, border, sw=1.4)
        icon(s, ik, x + 26 + 29, y + 26 + 29, badge)
        s.text(x + 28, y + 122, title, 20, INK, 800)
        # wrap body (~34 chars per line at this width)
        words = body.split()
        lines, cur = [], ""
        for w in words:
            if len(cur) + len(w) + 1 > 40:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        if cur:
            lines.append(cur)
        ty = y + 152
        for ln in lines[:5]:
            s.text(x + 28, ty, ln, 14.5, BODY, 400)
            ty += 22
        s.rect(x, y, 6, ch, 0, badge, opacity=0.0)  # keep left clean
        s.rect(x + 26, y + ch - 30, 40, 4, 2, badge)
    return s.render(), W, H


def main():
    for name, builder in [
        ("hero", build_hero),
        ("governance", build_governance),
        ("capabilities", build_capabilities),
    ]:
        svg, w, h = builder()
        out = os.path.join(HERE, f"landing_{name}.svg")
        with open(out, "w", encoding="utf-8") as f:
            f.write(svg)
        print("wrote", out, f"{w}x{h}")


if __name__ == "__main__":
    main()
