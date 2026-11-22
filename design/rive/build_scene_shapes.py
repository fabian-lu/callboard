"""Assemble scene.rml for the Callboard avatar from the imported SVG shapes."""
import re, sys
src = open(sys.argv[1]).read().splitlines()
out_path = sys.argv[2]

def block(start_line):  # 1-based line of '<Shape', returns lines through matching '</Shape>'
    i = start_line - 1
    assert src[i].strip().startswith("<Shape"), src[i]
    j = i
    while src[j].strip() != "</Shape>":
        j += 1
    return src[i:j + 1]

def ded(lines, name, ind, shift=(0, 0), extra=""):
    """Re-indent a shape block, rename it and optionally shift its x/y."""
    first = lines[0]
    x = float(re.search(r' x="([-\d.]+)"', first).group(1)) + shift[0]
    y = float(re.search(r' y="([-\d.]+)"', first).group(1)) + shift[1]
    head = f'<Shape x="{x:.2f}" y="{y:.2f}" name="{name}"{extra}>'
    base = len(lines[0]) - len(lines[0].lstrip())
    body = [" " * ind + head] + [" " * ind + l[base:] for l in lines[1:]]
    return body

pinR, pinL, line = block(4), block(13), block(22)
badge, bandL, bandR, cap = block(28), block(39), block(76), block(111)
smile, body = block(167), block(224)

BX, BY = 2180.55, 2643.38          # body centre
HY = 3251.5                        # hinge (split line) y
EYES = {"L": (1640.85, 2520.64, 313.5, 1687.56, 2520.23), "R": (2718.0, 2520.8, 313.9, 2668.05, 2520.3)}
PUP_R = 129.2

def eye(side, set_, ox, oy, ind, ids):
    ex, ey, r, px, py = EYES[side]
    eid, pid = ids
    s = " " * ind
    return [
        f'{s}<Node x="{ex - ox:.2f}" y="{ey - oy:.2f}" name="Eye{side}{set_}" id="{eid}">',
        f'{s}    <Shape x="{px - ex:.2f}" y="{py - ey:.2f}" name="Pupil" id="{pid}">',
        f'{s}        <Ellipse width="{2*PUP_R}" height="{2*PUP_R}" name="Path"/>',
        f'{s}        <Fill name="Fill"><SolidColor colorValue="FF1C1C1C" name="Color"/></Fill>',
        f'{s}    </Shape>',
        f'{s}    <Shape name="White">',
        f'{s}        <Ellipse width="{2*r}" height="{2*r}" name="Path"/>',
        f'{s}        <Fill name="Fill"><SolidColor colorValue="FFFFFFFF" name="Color"/></Fill>',
        f'{s}    </Shape>',
        f'{s}</Node>',
    ]

# upper flap outline: the body's flared top unchanged, straight sides down to the hinge
body_txt = "\n".join(body)
verts = re.findall(r'<Cubic\w+Vertex [^>]*/>', body_txt)
top = verts[:12]                    # the flare, left to right
hy = HY - BY
flap_path = (top + [
    '<StraightVertex x="1130.2" y="-812.6"/>',
    f'<StraightVertex x="1130.2" y="{hy:.2f}"/>',
    f'<StraightVertex x="-1130.9" y="{hy:.2f}"/>',
    '<StraightVertex x="-1130.9" y="-813.2"/>',
])

L = []
a = L.append
a('<Rive version="1" kind="fragment">')
a('    <Artboard defaultStateMachineId="0:7" viewModelId="0:40" viewModelInstanceId="0:42" width="500" height="500" styleId="0:5" name="Avatar" id="0:2">')
a('        <LayoutComponentStyle name="Artboard Style" id="0:5"/>')
a('        <Node x="-54.5085" y="-46.7796" scaleX="0.139735" scaleY="0.139735" name="Content" id="0:3">')
# front-most: split line and pins
L += ded(pinR, "PinR", 12); L += ded(pinL, "PinL", 12); L += ded(line, "SplitLine", 12)
# cap
a('            <Node x="2180" y="1013" name="Cap" id="0:20">')
for blk, nm in ((badge, "Badge"), (bandL, "BandL"), (bandR, "BandR"), (cap, "CapShape")):
    L += ded(blk, nm, 16, shift=(-2180, -1013))
a('            </Node>')
# the flap: pivots on the hinge
a(f'            <Node x="{BX}" y="{HY}" name="Flap" id="0:10">')
L += eye("L", "F", BX, HY, 16, ("0:11", "0:12"))
L += eye("R", "F", BX, HY, 16, ("0:13", "0:14"))
a(f'                <Shape x="0" y="{BY - HY:.2f}" name="FlapFace">')
a('                    <PointsPath isClosed="true" name="Path">')
for v in flap_path:
    a('                        ' + v)
a('                    </PointsPath>')
a('                    <Fill name="Fill"><SolidColor colorValue="FF1C1C1C" name="Color" id="0:15"/></Fill>')
a('                </Shape>')
a('            </Node>')
# the face behind the flap (revealed while it falls)
L += eye("L", "B", 0, 0, 12, ("0:16", "0:17"))
L += eye("R", "B", 0, 0, 12, ("0:18", "0:19"))
L += ded(smile, "Smile", 12)
L += ded(body, "Body", 12)
a('        </Node>')
open(out_path + ".head", "w").write("\n".join(L) + "\n")
