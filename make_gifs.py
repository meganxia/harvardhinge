"""
Draws the chat GIFs in static/gifs/: animated stickers starring Yardley,
Harvard Hinge's mascot, a chibi yeti (named for Harvard
Yard). Each sticker is a plain SVG that animates itself with SVG's built-in
<animate> tags, so it moves like a GIF in an <img> but stays tiny and sharp
at any size.

The sticker names must match GIFS in helpers.py.

Run again after changing a color or pose:  python make_gifs.py

AI citation: generated with the help of Claude (Anthropic). Yardley is an
original character drawn in a soft chibi style (thick outlines, pastel colors).
"""

import os

OUT = os.path.join("static", "gifs")

LINE = "#2b3550"        # the thick navy outline
FUR = "#ffffff"
FACE = "#bfe0f7"        # light blue face, paws, and feet
HORN = "#f6dc8a"
CAPTION = "#a51c30"     # Harvard crimson words
CAP = "#8fc1ea"         # the nightcap
BLUSH = "#f5a3b5"
STROKE = 'stroke="#2b3550" stroke-width="3.4" stroke-linejoin="round" stroke-linecap="round"'


def sparkle(x, y, size=5, delay=0):
    """A little four-pointed twinkle that fades in and out."""
    s = size
    return (f'<path d="M{x} {y - s} Q{x} {y} {x + s} {y} Q{x} {y} {x} {y + s} Q{x} {y} {x - s} {y} Q{x} {y} {x} {y - s} Z" '
            f'fill="{LINE}"><animate attributeName="opacity" values="1;0.2;1" dur="1.6s" begin="{delay}s" '
            'repeatCount="indefinite"/></path>')


def arm(x, y, angle, anim=""):
    """A stubby arm with a blue paw, shoulder at (x, y), pointing down at angle 0."""
    return f"""<g transform="translate({x} {y}) rotate({angle})">{anim}
  <rect x="-7.5" y="-4" width="15" height="25" rx="7.5" fill="{FUR}" {STROKE}/>
  <path d="M-6 13 h12 v1.5 a6 6 0 0 1 -12 0 Z" fill="{FACE}"/>
</g>"""


def eyes(kind):
    if kind == "closed":
        return (f'<path d="M66 93 Q70.5 97 75 93 M85 93 Q89.5 97 94 93" stroke="{LINE}" stroke-width="2.8" '
                'fill="none" stroke-linecap="round"/>')
    if kind == "side":      # glancing over, for "wyd?"
        return (f'<ellipse cx="74" cy="93" rx="3" ry="3.8" fill="{LINE}"/><ellipse cx="92" cy="93" rx="3" ry="3.8" fill="{LINE}"/>'
                '<circle cx="75.2" cy="91.6" r="1.1" fill="#fff"/><circle cx="93.2" cy="91.6" r="1.1" fill="#fff"/>')
    blink = '<animate attributeName="ry" values="3.8;3.8;0.4;3.8" keyTimes="0;0.9;0.95;1" dur="3s" repeatCount="indefinite"/>'
    return (f'<ellipse cx="70.5" cy="93" rx="3" ry="3.8" fill="{LINE}">{blink}</ellipse>'
            f'<ellipse cx="89.5" cy="93" rx="3" ry="3.8" fill="{LINE}">{blink}</ellipse>'
            '<circle cx="71.7" cy="91.6" r="1.1" fill="#fff"/><circle cx="90.7" cy="91.6" r="1.1" fill="#fff"/>')


def mouth(kind):
    if kind == "open":
        return f'<path d="M77 99.5 Q80 104.5 83 99.5 Z" fill="{LINE}"/>'
    if kind == "sleep":
        return f'<ellipse cx="80" cy="101" rx="1.8" ry="1.4" fill="{LINE}"/>'
    return f'<path d="M77.5 99.5 Q80 102.5 82.5 99.5" stroke="{LINE}" stroke-width="2.2" fill="none" stroke-linecap="round"/>'


def yeti(eye="open", mouth_kind="smile", left_arm=None, right_arm=None, extra_back="", extra_front=""):
    """Yardley, standing in the middle of a 160x160 sticker: a chubby white
    snowball of fur with a big light-blue face under a swept fringe, crescent
    horns, and blue paws and feet."""
    left_arm = left_arm if left_arm is not None else arm(46, 104, 16)
    right_arm = right_arm if right_arm is not None else arm(114, 104, -16)
    # A wide gumdrop body with a softly tufted bottom edge.
    body = ("M42 118 L42 90 C42 52 118 52 118 90 L118 118 "
            "Q114 128 106 124 Q100 130 93 125 Q86 131 80 126 Q74 131 67 125 Q60 130 54 124 Q46 128 42 118 Z")
    return f"""
<g>
  {extra_back}
  <!-- feet -->
  <ellipse cx="66" cy="128" rx="11" ry="6.5" fill="{FACE}" {STROKE}/>
  <ellipse cx="94" cy="128" rx="11" ry="6.5" fill="{FACE}" {STROKE}/>
  <!-- crescent horns with ridges, curling in at the tips -->
  <path d="M50 72 C34 62 36 42 54 38 C46 48 50 58 62 62 Z" fill="{HORN}" {STROKE}/>
  <path d="M42 52 L49 54 M45 44 L51 48" stroke="{LINE}" stroke-width="1.8" stroke-linecap="round"/>
  <path d="M110 72 C126 62 124 42 106 38 C114 48 110 58 98 62 Z" fill="{HORN}" {STROKE}/>
  <path d="M118 52 L111 54 M115 44 L109 48" stroke="{LINE}" stroke-width="1.8" stroke-linecap="round"/>
  <!-- body -->
  <path d="{body}" fill="{FUR}" {STROKE}/>
  <!-- fur tufts -->
  <path d="M70 114 l3 4 l3 -4 M84 114 l3 4 l3 -4 M50 100 l3 3 M110 100 l-3 3" stroke="{LINE}" stroke-width="1.8"
        fill="none" stroke-linecap="round" opacity="0.5"/>
  <!-- big round face -->
  <path d="M55 92 C55 76 105 76 105 92 C105 104 95 109 80 109 C65 109 55 104 55 92 Z" fill="{FACE}" {STROKE}/>
  {eyes(eye)}
  <ellipse cx="62" cy="99.5" rx="4" ry="2.5" fill="{BLUSH}"/>
  <ellipse cx="98" cy="99.5" rx="4" ry="2.5" fill="{BLUSH}"/>
  {mouth(mouth_kind)}
  <!-- fringe: a fluffy, side-swept bang with a scalloped edge -->
  <path d="M50 86 C46 64 64 54 84 56 C102 58 114 70 110 86 C107 81 103 80 100 84 C98 78 93 76 89 80
           C86 74 79 73 75 79 C71 75 65 76 62 82 C58 79 53 81 50 86 Z" fill="{FUR}" {STROKE}/>
  {left_arm}
  {right_arm}
  {extra_front}
</g>"""


def sticker(label, caption, body, behind="", bounce=True, caption_color=CAPTION, caption_outline=True, lift=-5):
    move = ('<animateTransform attributeName="transform" type="translate" values="0 0;0 -4;0 0" '
            'dur="1.2s" repeatCount="indefinite"/>') if bounce else ""
    outline = 'stroke="#ffffff" stroke-width="4" paint-order="stroke"' if caption_outline else ""
    words = (f'<text x="80" y="153" font-family="-apple-system, system-ui, sans-serif" font-size="18" font-weight="800" '
             f'fill="{caption_color}" {outline} text-anchor="middle">{caption}</text>') if caption else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 160" role="img" aria-label="{label}">
<!-- "{label}" sticker starring Yardley the yeti, drawn by make_gifs.py (AI citation: drawn with Claude). -->
{behind}
<g transform="translate(0 {lift})"><g>{move}{body}</g></g>
{words}
</svg>
"""


def wave():
    waving = arm(114, 100, -150, '<animateTransform attributeName="transform" type="rotate" additive="sum" '
                                 'values="0;-28;8;-28;0" dur="1s" repeatCount="indefinite"/>')
    behind = sparkle(30, 100, 5) + sparkle(130, 40, 6, 0.5) + sparkle(122, 70, 4, 1)
    # No words: the wave says hi on its own, so Yardley sits lower.
    return sticker("Wave hello", "", yeti(mouth_kind="open", right_arm=waving), behind=behind, lift=6)


def morning():
    sun = (f'<g transform="translate(132 30)"><g><animateTransform attributeName="transform" type="rotate" values="0;360" '
           'dur="8s" repeatCount="indefinite"/>'
           + "".join(f'<rect x="-1.6" y="-17" width="3.2" height="6" rx="1.6" fill="#f2b632" transform="rotate({a})"/>'
                     for a in range(0, 360, 45))
           + '</g><circle r="9" fill="#ffd66b" stroke="#2b3550" stroke-width="2.4"/></g>')
    stretch_l = arm(46, 98, 160, '<animateTransform attributeName="transform" type="rotate" additive="sum" values="0;14;0" dur="1.5s" repeatCount="indefinite"/>')
    stretch_r = arm(114, 98, -160, '<animateTransform attributeName="transform" type="rotate" additive="sum" values="0;-14;0" dur="1.5s" repeatCount="indefinite"/>')
    return sticker("Good morning", "good morning!",
                   yeti(mouth_kind="open", left_arm=stretch_l, right_arm=stretch_r),
                   behind=sun + sparkle(28, 36, 5) + sparkle(24, 96, 4, 0.6))


def night():
    sky = ('<path d="M34 18 A13 13 0 1 0 44 40 A10 10 0 1 1 34 18 Z" fill="#fff1a8" stroke="#2b3550" stroke-width="2.4" stroke-linejoin="round"/>'
           + sparkle(20, 70, 4) + sparkle(140, 92, 4, 0.8))
    zzz = """<g font-family="-apple-system, system-ui, sans-serif" font-weight="800" fill="#2b3550">
  <text x="122" y="80" font-size="14">z<animate attributeName="y" values="86;64" dur="2s" repeatCount="indefinite"/>
    <animate attributeName="opacity" values="0;1;0" dur="2s" repeatCount="indefinite"/></text>
  <text x="132" y="70" font-size="18">Z<animate attributeName="y" values="78;52" dur="2s" begin="0.7s" repeatCount="indefinite"/>
    <animate attributeName="opacity" values="0;1;0" dur="2s" begin="0.7s" repeatCount="indefinite"/></text>
</g>"""
    cap = (f'<path d="M54 70 Q80 40 110 56 L122 36 Q92 24 52 62 Z" fill="{CAP}" {STROKE}/>'
           f'<circle cx="123" cy="35" r="6" fill="#fff" {STROKE}/>')
    body = yeti(eye="closed", mouth_kind="sleep", left_arm=arm(50, 106, -38), right_arm=arm(110, 106, 38), extra_front=cap)
    breathing = ('<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -2;0 0" '
                 f'dur="2.4s" repeatCount="indefinite"/>{body}</g>')
    return sticker("Good night", "good night", breathing, behind=sky + zzz, bounce=False, caption_color="#2b3550")


def wyd():
    marks = """<g font-family="-apple-system, system-ui, sans-serif" font-weight="900" fill="#2b3550">
  <text x="114" y="52" font-size="22">?<animate attributeName="opacity" values="0;1;1;0" dur="2s" repeatCount="indefinite"/></text>
  <text x="128" y="40" font-size="15">?<animate attributeName="opacity" values="0;1;1;0" dur="2s" begin="0.5s" repeatCount="indefinite"/></text>
</g>"""
    chin = arm(48, 104, -140)    # paw up at the chin, thinking
    body = yeti(eye="side", left_arm=chin)
    tilt = ('<g><animateTransform attributeName="transform" type="rotate" values="0 80 128;-7 80 128;-7 80 128;0 80 128" '
            f'keyTimes="0;0.3;0.7;1" dur="2.4s" repeatCount="indefinite"/>{body}</g>')
    return sticker("wyd?", "wyd?", tilt, behind=marks + sparkle(28, 104, 4), bounce=False)


def hmu():
    phone = f"""<g transform="translate(120 74) rotate(14)">
  <rect x="-8" y="-14" width="16" height="28" rx="4" fill="#2b3550"/>
  <rect x="-5.5" y="-10.5" width="11" height="19" rx="1.5" fill="#cfe8fb"/>
  <path d="M0 2 c-4 -3 -4 -7 -1 -7 c0.6 0 1 0.6 1 0.6 c0 0 0.4 -0.6 1 -0.6 c3 0 3 4 -1 7z" fill="{CAPTION}">
    <animateTransform attributeName="transform" type="scale" values="1;1.25;1" dur="0.9s" repeatCount="indefinite"/></path>
</g>"""
    waves = """<g fill="none" stroke="#a51c30" stroke-width="2.6" stroke-linecap="round">
  <path d="M128 58 q6 6 0 12"><animate attributeName="opacity" values="0;1;0" dur="1.2s" repeatCount="indefinite"/></path>
  <path d="M134 52 q10 12 0 24"><animate attributeName="opacity" values="0;1;0" dur="1.2s" begin="0.3s" repeatCount="indefinite"/></path>
</g>"""
    holding = arm(114, 100, -165)
    return sticker("hmu", "hmu", yeti(mouth_kind="open", right_arm=holding, extra_front=phone),
                   behind=waves + sparkle(26, 40, 5) + sparkle(30, 108, 4, 0.7))


STICKERS = {"wave": wave, "morning": morning, "night": night, "wyd": wyd, "hmu": hmu}


def main():
    os.makedirs(OUT, exist_ok=True)
    for name in os.listdir(OUT):            # remove stickers we no longer draw
        if name.endswith(".svg") and name[:-4] not in STICKERS:
            os.remove(os.path.join(OUT, name))
    for name, draw in STICKERS.items():
        with open(os.path.join(OUT, f"{name}.svg"), "w") as file:
            file.write(draw())
    print(f"Wrote {len(STICKERS)} Yardley stickers to {OUT}/")


if __name__ == "__main__":
    main()
