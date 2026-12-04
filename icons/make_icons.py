"""Generate the Problem Tracker launcher icons (vintage ski-club badges)."""
import math, os
from PIL import ImageFont

TOP = '''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1024" height="1024" viewBox="0 0 1024 1024">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F9D3DE"/><stop offset="1" stop-color="#F0A3BC"/></linearGradient>
  <filter id="shadow" x="-10%" y="-10%" width="120%" height="125%"><feDropShadow dx="0" dy="14" stdDeviation="14" flood-color="#3B1F2B" flood-opacity="0.28"/></filter>
  <clipPath id="badge"><circle cx="512" cy="500" r="292"/></clipPath>
  <path id="arcTop" d="M 182 500 A 330 330 0 0 1 842 500"/>
  <path id="arcBot" d="M 166 500 A 346 346 0 0 0 858 500"/>
</defs>
<rect x="100" y="100" width="824" height="824" rx="186" fill="url(#bg)" filter="url(#shadow)"/>
<rect x="128" y="128" width="768" height="768" rx="162" fill="none" stroke="#FFF4E8" stroke-width="6" stroke-dasharray="2 18" stroke-linecap="round"/>
<circle cx="512" cy="500" r="368" fill="#B8325F"/>
<circle cx="512" cy="500" r="356" fill="none" stroke="#FFF4E8" stroke-width="4"/>
<circle cx="512" cy="500" r="300" fill="#FFF4E8"/>
{arc_text}
<g clip-path="url(#badge)">
<rect x="200" y="190" width="624" height="620" fill="#FBE3EA"/>
<circle cx="640" cy="360" r="62" fill="#E3A92B"/>
<circle cx="640" cy="360" r="82" fill="none" stroke="#E3A92B" stroke-width="5" stroke-dasharray="6 14"/>
<path d="M 200 640 L 330 470 L 410 560 L 520 400 L 600 500 L 690 430 L 830 640 Z" fill="#F0A3BC"/>
'''
BOT = '''</g>
<circle cx="512" cy="500" r="292" fill="none" stroke="#8E2147" stroke-width="6"/>
<path d="M 268 742 L 316 742 L 316 818 L 268 818 L 292 780 Z" fill="#8E2147"/>
<path d="M 756 742 L 708 742 L 708 818 L 756 818 L 732 780 Z" fill="#8E2147"/>
<rect x="300" y="722" width="424" height="104" rx="10" fill="#B8325F" stroke="#FFF4E8" stroke-width="5"/>
<text x="512" y="801" text-anchor="middle" font-family="Yellowtail" font-size="84" fill="#FFF4E8">{label}</text>
</svg>'''

DASH = '''
<path d="M 200 700 L 300 590 L 360 640 L 450 520 L 520 590 L 620 450 L 830 700 Z" fill="#2F5D4A"/>
<path d="M 300 590 L 276 616 L 292 610 L 304 622 L 318 606 Z" fill="#FFF4E8"/>
<path d="M 450 520 L 418 556 L 438 548 L 452 562 L 470 544 L 482 552 Z" fill="#FFF4E8"/>
<path d="M 620 450 L 580 506 L 604 494 L 622 512 L 642 490 L 664 504 Z" fill="#FFF4E8"/>
<path d="M 240 690 L 300 610 L 360 650 L 450 540 L 520 600 L 620 470" fill="none" stroke="#B8325F" stroke-width="10" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1 22"/>
<line x1="620" y1="452" x2="620" y2="372" stroke="#3B1F2B" stroke-width="7" stroke-linecap="round"/>
<path d="M 623 374 L 676 390 L 623 408 Z" fill="#B8325F"/>
<path d="M 200 700 Q 512 650 830 700 L 830 820 L 200 820 Z" fill="#FFFDF8"/>
'''

def arrow(cx, cy, r, a0, a1):
    """Clockwise arc from a0 to a1 degrees with an arrowhead at a1."""
    p = lambda a: (cx + r*math.cos(math.radians(a)), cy + r*math.sin(math.radians(a)))
    (x0, y0), (x1, y1) = p(a0), p(a1)
    large = 1 if (a1 - a0) % 360 > 180 else 0
    t = math.radians(a1)
    tx, ty, nx, ny = -math.sin(t), math.cos(t), math.cos(t), math.sin(t)
    tip = (x1 + tx*36, y1 + ty*36)
    return (f'<path d="M {x0:.1f} {y0:.1f} A {r} {r} 0 {large} 1 {x1:.1f} {y1:.1f}" fill="none" '
            f'stroke="#E3A92B" stroke-width="18" stroke-linecap="round"/>'
            f'<path d="M {tip[0]:.1f} {tip[1]:.1f} L {x1+nx*30:.1f} {y1+ny*30:.1f} L {x1-nx*30:.1f} {y1-ny*30:.1f} Z" fill="#E3A92B"/>')

SKI = '''<g transform="rotate({a})">
<rect x="-17" y="-200" width="34" height="390" rx="17" fill="#B8325F" stroke="#8E2147" stroke-width="5"/>
<rect x="-22" y="-10" width="44" height="40" rx="6" fill="#3B1F2B"/></g>'''

SCAN = '''
<path d="M 200 700 L 330 560 L 430 640 L 560 500 L 830 700 Z" fill="#2F5D4A"/>
<path d="M 560 500 L 520 548 L 544 538 L 562 556 L 584 534 L 604 546 Z" fill="#FFF4E8"/>
<path d="M 330 560 L 302 592 L 320 584 L 334 598 L 352 580 Z" fill="#FFF4E8"/>
<path d="M 200 690 Q 512 640 830 690 L 830 820 L 200 820 Z" fill="#FFFDF8"/>
''' + arrow(512, 520, 200, 165, 285) + arrow(512, 520, 200, 345, 465) + \
    '<g transform="translate(512 520)">' + SKI.format(a=32) + SKI.format(a=-32) + '</g>'

def arc_text(text, cx=512, cy=500, r=318, size=46, spacing=7):
    """Lay out letters along the top of the ring, each rotated to the tangent
    (rsvg doesn't render textPath reliably, so place glyphs by hand)."""
    font = ImageFont.truetype(os.path.expanduser("~/.fonts/dm-serif-display-latin-400-normal.ttf"), size)
    widths = [font.getlength(ch) + spacing for ch in text]
    total = sum(widths) - spacing
    ang = -90 - math.degrees(total / 2 / r)          # start angle so text is centred at the top
    out = []
    for ch, w in zip(text, widths):
        mid = ang + math.degrees((w - spacing) / 2 / r)   # centre of this glyph
        x = cx + r * math.cos(math.radians(mid)); y = cy + r * math.sin(math.radians(mid))
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" transform="rotate({mid+90:.1f} {x:.1f} {y:.1f})" '
                   f'text-anchor="middle" dominant-baseline="central" font-family="DM Serif Display" '
                   f'font-size="{size}" fill="#FFF4E8">{ch}</text>')
        ang += math.degrees(w / r)
    return "\n".join(out)

TOP = TOP.replace("{arc_text}", arc_text("PROBLEM TRACKER"))

for name, body, label in [("dashboard", DASH, "Prep"), ("scan", SCAN, "Scan")]:
    open(f"{name}.svg", "w").write(TOP + body + BOT.format(label=label))
