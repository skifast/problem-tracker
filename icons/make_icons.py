"""Launcher icons: one bold shape each, no text, readable at Desktop size.
Run from anywhere: writes launch-dashboard.svg / run-tracker-scan.svg next to this
file; render to PNG with `rsvg-convert -w 1024 -h 1024 X.svg -o X.png`.
Colors default to the dashboard's (skitheme.py); "portfolio" is the website's."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
PALETTE = "app"
PALETTES = {
    # dashboard (skitheme.py): navy / teal / hot pink / ice
    "app": dict(bg1="#124760", bg2="#0F2A3D", peak="#14899B", back="#5CC0CF", accent="#F0408F",
                accent_dark="#B8246A", snow="#FFFFFF", ink="#0F2A3D", sky2="#14899B", sky1="#BFE6EE"),
    # portfolio site: pink / berry / forest / mustard / cream
    "portfolio": dict(bg1="#F9D3DE", bg2="#F0A3BC", peak="#2F5D4A", back="#5E8C75", accent="#B8325F",
                      accent_dark="#8E2147", snow="#FFF4E8", ink="#3B1F2B", sky2="#F0A3BC", sky1="#FBE3EA"),
}

TILE = '''<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{bg1}"/><stop offset="1" stop-color="{bg2}"/></linearGradient>
  <filter id="sh" x="-10%" y="-10%" width="120%" height="125%"><feDropShadow dx="0" dy="14" stdDeviation="14" flood-color="#000" flood-opacity="0.28"/></filter>
  <clipPath id="tile"><rect x="100" y="100" width="824" height="824" rx="186"/></clipPath>
</defs>
<rect x="100" y="100" width="824" height="824" rx="186" fill="url(#bg)" filter="url(#sh)"/>
<g clip-path="url(#tile)">{body}</g>
</svg>'''

def mountain(p):
    # One big peak with a snowcap, a smaller peak behind, a flag on top, a sun.
    return f'''
<circle cx="700" cy="300" r="78" fill="{p['accent']}"/>
<path d="M 100 924 L 330 520 L 470 700 L 100 924 Z" fill="{p['back']}"/>
<path d="M 160 924 L 540 300 L 924 924 Z" fill="{p['peak']}"/>
<path d="M 540 300 L 445 456 L 500 430 L 545 470 L 590 428 L 640 462 Z" fill="{p['snow']}" opacity="0.95"/>
<path d="M 540 300 L 924 924 L 760 924 Z" fill="{p['ink']}" opacity="0.12"/>
<line x1="540" y1="304" x2="540" y2="190" stroke="{p['ink']}" stroke-width="16" stroke-linecap="round"/>
<path d="M 548 196 L 640 226 L 548 258 Z" fill="{p['accent']}"/>
'''

def ski(angle, p):
    # One ski: long rounded body, upturned tip at the top, binding in the middle.
    return f'''<g transform="rotate({angle} 512 540)">
<path d="M 470 905 L 470 255 Q 470 160 512 130 Q 554 160 554 255 L 554 905 Q 554 935 512 935 Q 470 935 470 905 Z"
      fill="{p['accent']}" stroke="{p['accent_dark']}" stroke-width="10"/>
<path d="M 495 250 Q 498 190 512 170" fill="none" stroke="{p['snow']}" stroke-width="12" stroke-linecap="round" opacity="0.8"/>
<rect x="458" y="500" width="108" height="86" rx="18" fill="{p['ink']}"/>
<rect x="480" y="520" width="64" height="46" rx="10" fill="{p['snow']}" opacity="0.35"/>
</g>'''

def skis(p):
    return f'''
<path d="M 100 790 Q 512 700 924 790 L 924 924 L 100 924 Z" fill="{p['snow']}" opacity="0.9"/>
{ski(-28, p)}{ski(28, p)}
'''

p = PALETTES[PALETTE]
for name, fn in [("launch-dashboard", mountain), ("run-tracker-scan", skis)]:
    with open(os.path.join(HERE, f"{name}.svg"), "w") as f:
        f.write(TILE.format(body=fn(p), **p))
