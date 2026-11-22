"""Write the moving versions of the character poses.

Reads the still drawings in web/public/brand/characters/ and writes
web/public/brand/characters/motion/<pose>.svg: the same paths, with the moving
parts wrapped in groups and a small <style> block. Browsers run CSS animations
inside SVG images, so the site keeps loading them as plain <img> files.

    python3 design/characters/build_motion.py

Groups name paths by their index in the still file (0 = first path).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "web/public/brand/characters"
OUT = SRC / "motion"

# shared: three blinks every 6 s, one single and one double (same as the assistant avatar)
BLINK = """
.eye { transform-box: fill-box; transform-origin: 50% 50%; animation: blink 6s linear infinite; }
@keyframes blink {
  0%, 33.3% { transform: scaleY(1); } 34.7% { transform: scaleY(0.08); } 36.9% { transform: scaleY(1); }
  80% { transform: scaleY(1); } 81.4% { transform: scaleY(0.08); } 83.6%, 86.7% { transform: scaleY(1); }
  88.1% { transform: scaleY(0.08); } 90.3%, 100% { transform: scaleY(1); }
}"""

STILL = "@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }"

# Each group: (class, path indices, pivot). A pivot (x, y) in drawing units rotates or scales
# around that point; None uses the group's own box (set in the CSS).
POSES = {
    "avatar": {
        "groups": [("eye", [1, 2], None), ("eye", [3, 4], None)],
        "css": BLINK,
    },
    "thinking": {
        # the raised hand scratches the head now and then
        "groups": [("eye", [2, 3], None), ("eye", [4, 5], None), ("scratch", [14, 16], (3000, 2180))],
        "css": BLINK + """
.scratch { transform-box: view-box; animation: scratch 3.4s ease-in-out infinite; }
@keyframes scratch {
  0%, 52%, 100% { transform: rotate(0deg); }
  59% { transform: rotate(-9deg); } 66% { transform: rotate(1deg); }
  73% { transform: rotate(-9deg); } 80% { transform: rotate(1deg); } 87% { transform: rotate(0deg); }
}""",
    },
    "presenting": {
        # the departure board refreshes its times and statuses, cell by cell
        "groups": [("eye", [134, 135], None), ("eye", [136, 137], None)]
        + [(f"flip f{n}", list(range(a, b)), None) for n, (a, b) in enumerate(
            [(87, 102), (50, 60), (102, 118), (60, 73), (118, 132), (73, 87)])],
        "css": BLINK + """
.flip { transform-box: fill-box; transform-origin: 50% 50%; animation: flip 5s infinite; }
.f1 { animation-delay: 0.09s; } .f2 { animation-delay: 0.18s; } .f3 { animation-delay: 0.27s; }
.f4 { animation-delay: 0.36s; } .f5 { animation-delay: 0.45s; }
@keyframes flip {
  0%, 84% { transform: scaleY(1); animation-timing-function: ease-in; }
  86.5% { transform: scaleY(0.06); animation-timing-function: ease-out; }
  89%, 100% { transform: scaleY(1); }
}""",
    },
    "happy": {
        # two hops, the cap lifting off at the top of each, then a short rest.
        # An <img> clips at its box, so this one gets headroom above the cap.
        "viewBox": "22 -204 4315 4315",
        "groups": [("hop", list(range(0, 14)), None)],
        "nested": {"hop": [("cap", [4, 5, 6, 7], None)]},
        "css": """
.hop { transform-box: fill-box; transform-origin: 50% 100%; animation: hop 2.2s ease-in-out infinite; }
.cap { transform-box: fill-box; transform-origin: 50% 100%; animation: cap 2.2s ease-in-out infinite; }
@keyframes hop {
  0%, 78%, 100% { transform: translateY(0) scale(1, 1); }
  7%, 41% { transform: translateY(0) scale(1.04, 0.94); }
  19%, 53% { transform: translateY(-260px) scale(0.98, 1.03); }
  31%, 65% { transform: translateY(0) scale(1.03, 0.97); }
  36%, 70% { transform: translateY(0) scale(1, 1); }
}
@keyframes cap {
  0%, 12%, 30%, 46%, 64%, 100% { transform: translateY(0) rotate(0deg); }
  20%, 54% { transform: translateY(-140px) rotate(-8deg); }
}""",
    },
    "waiting": {
        # legs swinging under the bench, and a slow, sleepy blink
        "groups": [("sleepy", [4], None), ("sleepy", [5], None),
                   ("swing", [14, 16], (2448, 3096)), ("swing alt", [15, 17], (1900, 3093))],
        "css": """
.sleepy { transform-box: fill-box; transform-origin: 50% 0%; animation: sleepy 5.5s ease-in-out infinite; }
@keyframes sleepy { 0%, 62%, 100% { transform: scaleY(1); } 72%, 76% { transform: scaleY(0.12); } 86% { transform: scaleY(1); } }
.swing { transform-box: view-box; animation: swing 2.6s ease-in-out infinite; }
.alt { animation-delay: -1.3s; }
@keyframes swing { 0%, 100% { transform: rotate(9deg); } 50% { transform: rotate(-9deg); } }""",
    },
}

SHAPE = re.compile(r"<(?:path|rect|circle|ellipse)\b[^>]*/>")


def build(pose: str, spec: dict) -> str:
    text = (SRC / f"{pose}.svg").read_text()
    head = re.search(r"<svg\b[^>]*>", text).group(0)
    shapes = SHAPE.findall(text)
    nested = spec.get("nested", {})
    owner: dict[int, tuple] = {}
    for g in spec["groups"]:
        for i in g[1]:
            owner[i] = g

    def group(g: tuple, depth: int) -> str:
        cls, idx, pivot = g
        style = f' style="transform-origin: {pivot[0]}px {pivot[1]}px"' if pivot else ""
        inner_groups = {i: n for n in nested.get(cls, []) for i in n[1]}
        parts, done = [], set()
        for i in idx:
            if i in done:
                continue
            if i in inner_groups:
                n = inner_groups[i]
                parts.append(group(n, depth + 1))
                done.update(n[1])
            else:
                parts.append(shapes[i])
                done.add(i)
        pad = "\n" + "  " * (depth + 1)
        return f'<g class="{cls}"{style}>{pad}{pad.join(parts)}\n{"  " * depth}</g>'

    body, emitted = [], set()
    for i, s in enumerate(shapes):
        if i in emitted:
            continue
        if i in owner:
            g = owner[i]
            body.append(group(g, 0))
            emitted.update(g[1])
        else:
            body.append(s)
            emitted.add(i)
    if "viewBox" in spec:
        head = re.sub(r'viewBox="[^"]*"', f'viewBox="{spec["viewBox"]}"', head)
    css = spec["css"].strip() + "\n" + STILL
    return f"{head}\n<style>\n{css}\n</style>\n" + "\n".join(body) + "\n</svg>\n"


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for pose, spec in POSES.items():
        svg = build(pose, spec)
        (OUT / f"{pose}.svg").write_text(svg)
        print(f"{pose}: {len(SHAPE.findall(svg))} shapes, {len(svg)} bytes")
