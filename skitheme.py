"""Visual theme for the dashboard: a retro pink ski-poster look.

All graphics are inline SVG (served as data URIs) so there are no image assets
to ship and no emoji in the UI.
"""
import base64

SKIER_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#CFEFF6"/><stop offset=".65" stop-color="#F3FAFC"/><stop offset="1" stop-color="#FFE4F0"/>
    </linearGradient>
    <linearGradient id="m1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8CCBD8"/><stop offset="1" stop-color="#C5E6EE"/></linearGradient>
    <linearGradient id="m2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3F9FB5"/><stop offset="1" stop-color="#8CCBD8"/></linearGradient>
    <linearGradient id="hair" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFE08A"/><stop offset=".6" stop-color="#F2C14E"/><stop offset="1" stop-color="#D9A233"/></linearGradient>
    <linearGradient id="jacket" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#DCEBF1"/></linearGradient>
    <linearGradient id="pants" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2A4D6B"/><stop offset="1" stop-color="#16324A"/></linearGradient>
    <linearGradient id="skin" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FAD9C4"/><stop offset="1" stop-color="#EFBFA3"/></linearGradient>
    <linearGradient id="lens" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#BDEBFF"/><stop offset="1" stop-color="#5BB6DF"/></linearGradient>
    <clipPath id="frame"><rect width="420" height="260" rx="18"/></clipPath>
  </defs>
  <g clip-path="url(#frame)">
    <rect width="420" height="260" fill="url(#sky)"/>
    <circle cx="352" cy="64" r="26" fill="#FFC2DD" opacity=".9"/>
    <circle cx="352" cy="64" r="16" fill="#FF8FC2"/>
    <!-- far mountains -->
    <path d="M-10 190 L60 96 L100 142 L150 84 L240 190 Z" fill="url(#m1)"/>
    <path d="M150 84 L172 112 L158 108 L150 122 L140 106 L128 112 Z" fill="#fff"/>
    <path d="M60 96 L80 120 L68 116 L60 128 L50 114 L42 118 Z" fill="#fff"/>
    <path d="M250 200 L330 90 L372 140 L400 118 L440 200 Z" fill="url(#m2)"/>
    <path d="M330 90 L350 114 L338 110 L330 122 L320 108 L310 114 Z" fill="#fff"/>
    <!-- pines -->
    <g fill="#1F6F78">
      <path d="M18 208 l12 -36 l12 36 z M22 192 l8 -26 l8 26 z M25 178 l5 -18 l5 18 z"/>
      <path d="M382 214 l10 -30 l10 30 z M385 200 l7 -22 l7 22 z"/>
      <path d="M356 218 l8 -24 l8 24 z M358 206 l6 -18 l6 18 z"/>
    </g>
    <!-- snow -->
    <path d="M-10 214 C90 206 220 236 430 248 L430 270 L-10 270 Z" fill="#fff"/>
    <path d="M-10 228 C100 222 230 248 430 258" fill="none" stroke="#DCEFF5" stroke-width="3"/>
    <path d="M140 250 C200 246 300 252 360 258" fill="none" stroke="#E6F3F8" stroke-width="2"/>

    <!-- ===== skier ===== -->
    <g transform="translate(250 246) scale(.92) translate(-250 -246)">
    <g stroke-linecap="round" stroke-linejoin="round">
      <!-- ground shadow -->
      <ellipse cx="256" cy="246" rx="86" ry="5" fill="#B7D9E4" opacity=".7"/>
      <!-- far pole (behind) -->
      <path d="M300 124 L322 244" stroke="#8AA3B3" stroke-width="2.4" fill="none"/>
      <circle cx="322" cy="244" r="4" fill="none" stroke="#8AA3B3" stroke-width="1.8"/>
      <!-- far ski -->
      <path d="M186 238 L318 238 q16 0 22 -9" fill="none" stroke="#C93B80" stroke-width="6"/>
      <g transform="translate(249 62) scale(1.2) translate(-249 -62)">
      <!-- hair back -->
      <path d="M233 40 C226 10 276 6 273 42 C282 62 292 84 284 112 C276 104 276 92 270 80 L238 78 C236 92 226 102 220 112 C212 88 226 64 233 40 Z" fill="url(#hair)"/>
      <path d="M262 70 C272 86 282 98 282 112 C274 104 272 92 266 80Z" fill="#D9A233" opacity=".55"/>
      </g>
      <!-- far leg -->
      <path d="M244 136 L266 136 L264 188 L252 230 L238 230 L244 188 Z" fill="#12293D"/>
      <!-- far boot -->
      <path d="M234 226 L258 226 L266 236 L266 240 L232 240 Z" fill="#1B2E40"/>
      <!-- near ski -->
      <path d="M176 244 L310 244 q18 0 24 -10" fill="none" stroke="#9E2B63" stroke-width="8.5"/>
      <path d="M176 244 L310 244 q18 0 24 -10" fill="none" stroke="#FF5FA8" stroke-width="5.5"/>
      <path d="M200 244 L232 244" stroke="#fff" stroke-width="2.2"/>
      <!-- near leg -->
      <path d="M231 134 L262 134 L270 186 L257 230 L238 230 L238 188 Z" fill="url(#pants)"/>
      <path d="M254 140 L266 186" stroke="#3A6584" stroke-width="1.6" opacity=".7" fill="none"/>
      <!-- near boot -->
      <path d="M232 226 L258 226 L270 240 L274 246 L228 246 Z" fill="#fff" stroke="#C8DDE6" stroke-width="1.2"/>
      <path d="M236 232 h18" stroke="#FF5FA8" stroke-width="3"/>
      <!-- hips / jacket hem -->
      <path d="M231 112 C229 124 228 132 229 140 L269 140 C270 132 268 124 267 112 Z" fill="url(#jacket)"/>
      <path d="M229 137 L269 137 L269 142 L229 142 Z" fill="#FF5FA8"/>
      <!-- torso -->
      <path d="M231 75 C238 69 260 69 267 75 L272 96 C268 104 266 110 267 120 L231 120 C232 110 229 104 226 96 Z" fill="url(#jacket)"/>
      <path d="M249 72 L249 146" stroke="#E2434F" stroke-width="0" fill="none"/>
      <path d="M249 74 L249 146" stroke="#C3D6DF" stroke-width="1.4" fill="none"/>
      <path d="M236 98 q6 -6 12 0" stroke="#C3D6DF" stroke-width="1.2" fill="none"/>
      <path d="M262 92 l8 2" stroke="#FF5FA8" stroke-width="2.4"/>
      <!-- shaded side -->
      <path d="M262 76 L276 96 C274 106 270 112 268 118 L258 118 C262 104 264 90 262 76Z" fill="#C9DEE8" opacity=".55"/>
      <!-- near arm (hand on hip) -->
      <path d="M272 78 C290 88 296 104 290 118 L278 126" fill="none" stroke="#C3D6DF" stroke-width="11.5"/>
      <path d="M272 78 C290 88 296 104 290 118 L278 126" fill="none" stroke="url(#jacket)" stroke-width="9.5"/>
      <path d="M276 114 l10 6" stroke="#FF5FA8" stroke-width="4"/>
      <circle cx="277" cy="127" r="7" fill="#FF5FA8"/>
      <!-- pole arm (viewer's left) -->
      <path d="M228 78 C214 88 208 104 212 122" fill="none" stroke="#C3D6DF" stroke-width="11.5"/>
      <path d="M228 78 C214 88 208 104 212 122" fill="none" stroke="url(#jacket)" stroke-width="9.5"/>
      <path d="M205 112 l14 3" stroke="#FF5FA8" stroke-width="4"/>
      <path d="M212 128 L190 246" stroke="#B5C7D3" stroke-width="2.6" fill="none"/>
      <circle cx="190" cy="245" r="4.2" fill="none" stroke="#B5C7D3" stroke-width="1.8"/>
      <circle cx="212" cy="128" r="7.5" fill="#FF5FA8"/>
      <path d="M206 126 q6 8 12 0" stroke="#D9387F" stroke-width="1.3" fill="none"/>
      <!-- neck -->
      <path d="M241 56 L241 72 C245 77 253 77 257 72 L257 56 Z" fill="#EFBFA3"/>
      <!-- scarf -->
      <path d="M232 66 C240 76 258 76 267 66 L270 74 C258 84 240 84 229 74 Z" fill="#FF5FA8"/>
      <path d="M232 66 C240 76 258 76 267 66" fill="none" stroke="#FF8CC2" stroke-width="1.6"/>
      <path d="M262 76 C268 88 270 96 266 106 L258 104 C262 96 260 88 256 80 Z" fill="#FF5FA8"/>
      <path d="M262 100 l5 1 M261 94 l5 1" stroke="#fff" stroke-width="1.4" opacity=".8"/>
      <g transform="translate(249 62) scale(1.2) translate(-249 -62)">
      <!-- ear + face -->
      <path d="M249 58 C236 58 234 44 235 34 C236 22 262 22 263 34 C264 46 262 58 249 58 Z" fill="url(#skin)"/>
      <path d="M258 52 C261 49 262 44 262 38 C262 46 260 52 255 56 Z" fill="#E2A98C" opacity=".3"/>
      <!-- cheeks -->
      <ellipse cx="241.5" cy="46.5" rx="4.2" ry="2.8" fill="#FFA9C4" opacity=".4"/>
      <ellipse cx="257.5" cy="46.5" rx="4.2" ry="2.8" fill="#FFA9C4" opacity=".4"/>
      <!-- eyes -->
      <g>
        <ellipse cx="243.5" cy="40" rx="4.2" ry="3.3" fill="#fff"/>
        <ellipse cx="256.5" cy="40" rx="4.2" ry="3.3" fill="#fff"/>
        <circle cx="243.5" cy="40.2" r="2.7" fill="#5DB4EE"/><circle cx="256.5" cy="40.2" r="2.7" fill="#5DB4EE"/>
        <circle cx="243.5" cy="40.2" r="1.2" fill="#1B3F5E"/><circle cx="256.5" cy="40.2" r="1.2" fill="#1B3F5E"/>
        <circle cx="244.5" cy="39.2" r=".9" fill="#fff"/><circle cx="257.5" cy="39.2" r=".9" fill="#fff"/>
        <path d="M239.4 38.6 q4.1 -3 8.2 0" fill="none" stroke="#9A7440" stroke-width=".8"/>
        <path d="M252.4 38.6 q4.1 -3 8.2 0" fill="none" stroke="#9A7440" stroke-width=".8"/>
      </g>
      <!-- brows -->
      <path d="M239.5 34.6 q4 -2 8 -.4" fill="none" stroke="#D9AE5A" stroke-width=".9"/>
      <path d="M252.5 34.2 q4 -1.6 8 .4" fill="none" stroke="#D9AE5A" stroke-width=".9"/>
      <!-- nose -->
      <path d="M248.8 44.6 q1.2 1.4 2.6 0" fill="none" stroke="#E2A98C" stroke-width=".9"/>
      <!-- smile -->
      <path d="M245.2 50.4 q4.8 4.2 9.6 0 q-4.8 1.2 -9.6 0Z" fill="#F0668F"/>
      <path d="M245.2 50.4 q4.8 4.2 9.6 0" fill="none" stroke="#E04A7A" stroke-width=".7"/>
      <!-- front hair / bangs -->
      <path d="M234 38 C232 20 244 12 252 13 C264 14 266 28 264 40 C262 30 256 24 246 25 C240 26 236 32 234 38 Z" fill="url(#hair)"/>
      <path d="M246 25 C254 26 260 30 264 40" fill="none" stroke="#FFE9A8" stroke-width="1.2" opacity=".8"/>
      <!-- beanie -->
      <path d="M233 28 C230 8 268 4 266 28 C256 22 242 22 233 28 Z" fill="#FF5FA8"/>
      <path d="M233 28 C242 21 256 21 266 28 L266 33 C256 27 242 27 233 33 Z" fill="#FF8CC2"/>
      <path d="M240 17 v9 M246 14 v10 M252 13 v10 M258 15 v10" stroke="#E2438F" stroke-width="1" opacity=".4"/>
      <circle cx="250" cy="5" r="6" fill="#fff"/>
      <circle cx="248" cy="3.5" r="2" fill="#EAF4F8"/>
      <!-- goggles on beanie -->
      <path d="M232 22 C246 14 262 14 268 22" fill="none" stroke="#fff" stroke-width="3.2"/>
      <rect x="236" y="14" width="26" height="10" rx="5" fill="url(#lens)" stroke="#fff" stroke-width="2"/>
      <path d="M240 17 l8 -1" stroke="#fff" stroke-width="1.4" opacity=".9"/>
      </g>
    </g>
    </g>
    <!-- snow spray + sparkles -->
    <g fill="#fff"><circle cx="178" cy="240" r="4"/><circle cx="168" cy="244" r="2.6"/><circle cx="186" cy="248" r="2.2"/></g>
    <g fill="#fff" stroke="#FF5FA8" stroke-width="1">
      <path d="M60 52 l3 9 9 3 -9 3 -3 9 -3 -9 -9 -3 9 -3 z"/>
      <path d="M180 36 l2 6 6 2 -6 2 -2 6 -2 -6 -6 -2 6 -2 z"/>
      <path d="M392 150 l2.5 7 7 2.5 -7 2.5 -2.5 7 -2.5 -7 -7 -2.5 7 -2.5 z"/>
    </g>
  </g>
</svg>"""


def _uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _icon(body: str, size: int = 20) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}">'
        f"{body}</svg>"
    )


# Trail-difficulty markers, ski-resort style.
DIFFICULTY_TRAIL = {
    "Easy":   ("Green circle",  _icon('<circle cx="12" cy="12" r="9" fill="#2E9E4F" stroke="#14532D" stroke-width="2"/>')),
    "Medium": ("Blue square",   _icon('<rect x="3.5" y="3.5" width="17" height="17" rx="2" fill="#2F6FDE" stroke="#1B3A82" stroke-width="2"/>')),
    "Hard":   ("Black diamond", _icon('<path d="M12 1.5 22.5 12 12 22.5 1.5 12Z" fill="#1A1A1A" stroke="#000" stroke-width="2" stroke-linejoin="round"/>')),
}

# Plain-text glyphs for widgets that can't render images (e.g. multiselect options).
DIFFICULTY_GLYPH = {"Easy": "● Green circle", "Medium": "■ Blue square", "Hard": "◆ Black diamond"}


def difficulty_badge_html(difficulty) -> str:
    entry = DIFFICULTY_TRAIL.get(difficulty)
    if not entry:
        return ""
    label, svg = entry
    return f'<img src="{_uri(svg)}" alt="{label}" title="{label}" style="vertical-align:middle">'


def star_html(size: int = 18) -> str:
    svg = _icon(
        '<path d="M12 2.5l2.9 6.3 6.9.8-5.1 4.7 1.4 6.8L12 17.7 5.9 21.1l1.4-6.8L2.2 9.6l6.9-.8z" '
        'fill="#F0408F" stroke="#B3236A" stroke-width="1.5" stroke-linejoin="round"/>', size
    )
    return f'<img src="{_uri(svg)}" alt="starred" style="vertical-align:text-bottom">'


def banner_html(title: str, subtitle: str, kicker: str = "Spaced repetition") -> str:
    head, _, tail = title.rpartition(" ")
    return (
        '<div class="ski-banner"><div class="ski-banner-text">'
        f'<div class="ski-kicker">{kicker}</div><h1>{head} <span>{tail}</span></h1><p>{subtitle}</p></div>'
        f'<img class="ski-banner-art" src="{_uri(SKIER_SVG)}" alt="Skier illustration"></div>'
    )


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700&display=swap');
:root {
    --navy: #0F2A3D; --teal: #14899B; --ice: #E6F4F8; --mist: #F4FAFC;
    --pink: #F0408F; --pink-soft: #FFE3F0; --line: #D5E7ED;
}
html, body, .stApp, button, input, textarea { font-family: 'Outfit', system-ui, sans-serif !important; }
.stApp { background: linear-gradient(180deg, #E3F4F8 0, #F4FAFC 260px, #FFFFFF 100%); }
header[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 2.2rem; max-width: 1180px; }

/* hero */
.ski-banner {
    position: relative; overflow: hidden; display: flex; align-items: stretch; justify-content: space-between;
    background: linear-gradient(115deg, #0F2A3D 0%, #124760 60%, #14899B 130%);
    border-radius: 24px; margin-bottom: 22px; min-height: 250px;
    box-shadow: 0 18px 40px -18px rgba(15, 42, 61, 0.55);
}
.ski-banner::before {
    content: ""; position: absolute; width: 380px; height: 380px; left: -120px; top: -200px; border-radius: 50%;
    background: radial-gradient(circle, rgba(240, 64, 143, 0.35), transparent 70%);
}
.ski-banner-text { position: relative; padding: 34px 40px; align-self: center; }
.ski-kicker { color: #F59BC4; font-size: 0.78rem; font-weight: 600; letter-spacing: 0.28em; text-transform: uppercase; }
.ski-banner h1 {
    color: #fff; margin: 6px 0 8px; padding: 0; font-size: 2.6rem; line-height: 1.05; font-weight: 600; letter-spacing: -0.01em;
}
.ski-banner h1 span { color: var(--pink); }
.ski-banner p { margin: 0; color: #A9D4DE; font-size: 1.02rem; font-weight: 400; }
.ski-banner-art { height: 250px; width: auto; display: block; flex-shrink: 0; }
@media (max-width: 760px) { .ski-banner-art { display: none; } .ski-banner h1 { font-size: 2rem; } }

/* tabs */
[role="tablist"] { gap: 6px; background: #fff; padding: 5px; border-radius: 999px; width: fit-content;
    border: 1px solid var(--line); box-shadow: 0 4px 14px -8px rgba(15, 42, 61, 0.3); }
[data-testid="stTab"] { background: transparent; border-radius: 999px; padding: 7px 18px !important; height: auto; white-space: nowrap; transition: background .15s; box-shadow: none !important; border: none !important; }
[data-testid="stTab"]:hover { background: var(--ice); }
[data-testid="stTab"][aria-selected="true"] { background: var(--navy); }
[data-testid="stTab"][aria-selected="true"] * { color: #fff !important; }
[role="tablist"]::after, [role="tablist"]::before, [data-testid="stTab"]::after, [data-testid="stTab"]::before, [data-testid="stTabs"] [role="tablist"] ~ div[aria-hidden] { display: none !important; }
[data-testid="stTabs"] [data-baseweb="tab-border"], [data-testid="stTabs"] [data-baseweb="tab-highlight"] { display: none; }

/* cards */
div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #fff; border: 1px solid var(--line) !important; border-radius: 18px !important;
    box-shadow: 0 10px 24px -18px rgba(15, 42, 61, 0.45);
}
div[data-testid="stMetric"] {
    background: #fff; border: 1px solid var(--line); border-left: 4px solid var(--pink);
    border-radius: 14px; padding: 14px 18px; box-shadow: 0 10px 24px -18px rgba(15, 42, 61, 0.45);
}
div[data-testid="stMetric"] label p { color: var(--teal); font-weight: 600; text-transform: uppercase; letter-spacing: .08em; font-size: .72rem; }
div[data-testid="stMetricValue"] { color: var(--navy); font-weight: 600; }
div[data-testid="stForm"] { border: none; border-radius: 14px; background: var(--mist); padding: 14px 16px; }
div[data-testid="stExpander"] { border: 1px solid var(--line); border-radius: 14px; background: #fff; box-shadow: none; }
div[data-testid="stExpander"] summary:hover { color: var(--pink); }

/* controls */
.stButton button, div[data-testid="stFormSubmitButton"] button {
    border-radius: 999px; border: 1px solid var(--line); background: #fff; color: var(--navy);
    font-weight: 500; transition: all .15s;
}
.stButton button:hover, div[data-testid="stFormSubmitButton"] button:hover {
    border-color: var(--pink); color: var(--pink); background: var(--pink-soft); transform: translateY(-1px);
}
div[data-testid="stFormSubmitButton"] button:active { background: var(--pink); color: #fff; }
div[data-baseweb="input"], div[data-baseweb="select"] > div { border-radius: 12px; background: #fff; border-color: var(--line); }
span[data-tag] { background: var(--navy) !important; border-radius: 999px; }
span[data-tag] * { color: #fff !important; }
[role="tablist"] *::after, [role="tablist"] *::before { display: none !important; }
[data-testid="stTab"] * { border-bottom: none !important; box-shadow: none !important; }
div[data-testid="stAlert"] { border-radius: 14px; border: none; }
code { background: var(--ice) !important; color: var(--teal) !important; border-radius: 6px; padding: 1px 7px !important; font-size: .8em; }
a { color: var(--teal) !important; font-weight: 500; }
h2, h3 { color: var(--navy); font-weight: 600; letter-spacing: -0.01em; }
hr { border-color: var(--line); }
.chip { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .72rem; font-weight: 600;
    letter-spacing: .04em; text-transform: uppercase; color: #fff; vertical-align: middle; }
/* coach drill cards (Next up) */
.drill-card { border-left: 4px solid var(--pink); padding: 2px 0 2px 14px; margin-bottom: 4px; }
.drill-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; }
.drill-title { font-weight: 600; color: var(--navy); font-size: 1.05rem; margin-right: 2px; }
.chip.drill-time { background: var(--ice); color: var(--navy); text-transform: none; letter-spacing: 0; }
.drill-desc { color: var(--navy); line-height: 1.5; margin-bottom: 8px; }
.drill-src { color: #6B8796; font-size: .82rem; }
/* week calendar (This Week tab) */
.wk-head { display:flex; align-items:center; justify-content:space-between; gap:12px;
    background: linear-gradient(110deg, #FFD6E8 0%, #FFE3F0 45%, #E6F4F8 100%);
    border-radius: 22px; padding: 16px 22px; margin: 4px 0 14px; border: 1px solid #F7C3DA; }
.wk-head h3 { margin:0; padding:0; color: var(--navy); font-size:1.35rem; }
.wk-head .wk-sub { color:#B8246A; font-size:.85rem; font-weight:600; letter-spacing:.04em; }
.wk-head .wk-total { background:#fff; color:var(--navy); border-radius:999px; padding:6px 14px; font-weight:600;
    font-size:.85rem; box-shadow: 0 6px 14px -10px rgba(240,64,143,.6); white-space:nowrap; }
.wk-scroll { overflow-x:auto; padding-bottom:6px; }
.wk-grid { display:grid; grid-template-columns: repeat(7, minmax(120px, 1fr)); gap:8px; min-width: 880px; }
.wk-day { position:relative; border-radius:18px; padding:12px 10px 10px; min-height: 250px;
    background-color:#FFF8FB;
    background-image: radial-gradient(#F9CFE2 1.2px, transparent 1.3px), radial-gradient(#DDF0F5 1.2px, transparent 1.3px);
    background-size: 18px 18px; background-position: 0 0, 9px 9px;
    border:1px solid #F6D3E3; box-shadow: 0 10px 22px -18px rgba(15,42,61,.45); }
.wk-day.today { border:2px solid var(--pink); box-shadow: 0 0 0 4px #FFE3F0, 0 14px 26px -16px rgba(240,64,143,.7); }
.wk-day.past { opacity:.78; }
.wk-dow { font-size:.7rem; font-weight:700; letter-spacing:.16em; text-transform:uppercase; color:#B8246A; }
.wk-num { font-size:1.7rem; font-weight:700; color:var(--navy); line-height:1.05; }
.wk-today { position:absolute; top:10px; right:10px; background:var(--pink); color:#fff; border-radius:999px;
    font-size:.62rem; font-weight:700; letter-spacing:.1em; padding:2px 8px; }
.wk-block { background:#fff; border-radius:12px; padding:7px 9px; margin-top:8px; font-size:.78rem; line-height:1.3;
    color:var(--navy); border-left:4px solid var(--teal); box-shadow: 0 4px 10px -8px rgba(15,42,61,.4); }
.wk-block.design { border-left-color: var(--pink); }
.wk-block.event { border-left-color: var(--navy); background: var(--navy); color:#fff; }
.wk-block.done { background:#F1FBF8; }
.wk-block.done .wk-title { text-decoration: line-through; text-decoration-color: rgba(15,42,61,.35); }
.wk-kind { font-size:.62rem; font-weight:700; letter-spacing:.12em; text-transform:uppercase; color:#6B8796; }
.wk-block.design .wk-kind { color:#B8246A; }
.wk-block.event .wk-kind { color:#F59BC4; }
.wk-title { font-weight:600; margin-top:1px; }
.wk-meta { color:#6B8796; font-size:.72rem; margin-top:2px; }
.wk-block.event .wk-meta { color:#A9D4DE; }
.wk-check { float:right; color:#fff; background:var(--pink); border-radius:50%; width:18px; height:18px;
    font-size:.7rem; line-height:18px; text-align:center; font-weight:700; }
.wk-rest { margin-top:10px; font-size:.78rem; color:#6B8796; font-style:italic; }
.wk-foot { margin-top:10px; font-size:.7rem; font-weight:600; color:#B8246A; }
</style>
"""
