#!/usr/bin/env python3
"""Fig. 2, wallet recognition model as implemented in m5v2_dual_train.py (hybrid variant). One spec -> .drawio, .pdf, .png.
Usage: draw_fig2_wallet_model.py <output path without extension>"""
import html, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, Rectangle
plt.rcParams.update({"font.family": "Times New Roman", "mathtext.fontset": "stix", "pdf.fonttype": 42})
INK, W, H = "#1F2D3D", 1360, 720
GREY, BLUE, RED, GREEN, YEL, ORG, PUR, WHITE = "#F4F6F8", "#DCE9F7", "#F9D9DC", "#DDEFD9", "#FFF2B8", "#FCDCC0", "#E4D7F2", "#FFFFFF"
B, L, T = [], [], []
def box(x, y, w, h, t="", fill=WHITE, fs=17, bold=False, dash=False, rot=False, shape="box"): B.append((x, y, w, h, t, fill, fs, bold, dash, rot, shape))
def line(*p, dash=False, red=False, arrow=True): L.append((p, dash, red, arrow))
def text(x, y, w, h, t, fs=17, bold=False, al="center"): T.append((x, y, w, h, t, fs, bold, al))
# input
box(15, 20, 165, 575, fill=GREY)
text(20, 30, 155, 60, "Candidate set", 19, True); text(20, 85, 155, 110, "21 wallet windows\nfrom one cluster:\n1 target,\n20 matched", 16)
box(40, 225, 115, 40, "target", ORG)
for i, t in enumerate(("matched 1", "matched 2", "…", "matched 20")): box(40, 275 + 48 * i, 115, 40, t, WHITE, 16)
text(20, 480, 155, 100, "Window: swaps of\none wallet in one\n64-slot cluster", 16)
# A
box(215, 20, 815, 290, dash=True); text(228, 26, 600, 30, "A. Swap sequence stream", 19, True, "left")
box(230, 135, 105, 90, "Swaps\n≤128 × 34\nfeatures", WHITE, 16)
box(360, 135, 85, 90, "Linear\nGELU\nLinear", RED, 16)
box(475, 62, 365, 232, fill=GREY); text(480, 66, 355, 28, "Transformer encoder (× 2, 4 heads)", 17, True)
for x, t, f, w in ((492, "LayerNorm", YEL, 34), (542, "Self-\nattention", ORG, 85), (679, "LayerNorm", YEL, 34), (729, "Feed\nforward", BLUE, 62)): box(x, 130, w, 100, t, f, 15, rot=w == 34)
box(641, 168, 24, 24, "+", shape="circ"); box(805, 168, 24, 24, "+", shape="circ")
box(870, 115, 140, 130, "Pooling\nmean, max,\nattention,\nlog length", PUR, 16)
# B, C
box(215, 325, 815, 125, dash=True); text(228, 331, 600, 30, "B. Pool context stream", 19, True, "left")
box(230, 368, 180, 68, "Traded pools\n≤16 × 18 features", WHITE, 16); box(500, 368, 250, 68, "MLP (2 layers, GELU)\nshared across pools", RED, 16); box(830, 368, 180, 68, "Pooling\nmean, attention", PUR, 16)
box(215, 470, 815, 125, dash=True); text(228, 476, 600, 30, "C. Window statistics stream", 19, True, "left")
box(230, 513, 180, 68, "32 statistics\n+ missing flags", WHITE, 16); box(500, 513, 250, 68, "MLP (2 layers, GELU)", RED, 16)
# fusion
box(1065, 165, 50, 30, "$h_S$", ORG); box(1065, 387, 50, 30, "$h_P$", BLUE); box(1065, 532, 50, 30, "$h_X$", GREEN)
text(1058, 196, 64, 24, "193", 15); text(1058, 418, 64, 24, "128", 15); text(1058, 563, 64, 24, "64", 15)
box(1150, 20, 195, 575, dash=True); text(1152, 26, 191, 30, "D. Fusion and ranking", 18, True)
for y, t, f in ((70, "Concat (385)", WHITE), (122, "LayerNorm", YEL), (174, "Linear, GELU", RED), (226, "Linear", RED), (290, "Score per window", GREY)): box(1180, y, 140, 36, t, f, 16)
box(1168, 362, 164, 66, "Rank the 21\nwindows of the set", GREEN, 16); box(1168, 470, 164, 66, "Target ranked\nfirst? (hit@1)", WHITE, 16)
# training
box(215, 625, 400, 70, "Attacker wallets from the strict rule;\ntarget windows contain no attack", YEL, 16); box(760, 625, 270, 70, "Listwise softmax loss\nover the set (training)", YEL, 16)
line((615, 660), (760, 660), dash=True, red=True); line((1030, 660), (1353, 660), (1353, 308), (1320, 308), dash=True, red=True)
for y, x in ((180, 230), (402, 230), (547, 230)): line((180, y), (x, y))
for a, b in ((335, 360), (445, 492), (526, 542), (627, 641), (665, 679), (713, 729), (791, 805), (829, 870), (1010, 1065)): line((a, 180), (b, 180))
line((468, 180), (468, 108), (653, 108), (653, 168)); line((672, 180), (672, 108), (817, 108), (817, 168))
for a, b in ((410, 500), (750, 830), (1010, 1065)): line((a, 402), (b, 402))
for a, b in ((410, 500), (750, 1065)): line((a, 547), (b, 547))
line((1115, 402), (1134, 402), arrow=False); line((1115, 180), (1134, 180), arrow=False); line((1115, 547), (1134, 547), (1134, 88), (1180, 88))
for a, b in ((106, 122), (158, 174), (210, 226), (262, 290), (326, 362), (428, 470)): line((1250, a), (1250, b))
out = sys.argv[1]
# matplotlib
fig = plt.figure(figsize=(W / 100, H / 100)); ax = fig.add_axes([0, 0, 1, 1]); ax.set(xlim=(0, W), ylim=(H, 0)); ax.axis("off")
for x, y, w, h, t, f, fs, b, d, r, s in B:
    if s == "circ": ax.add_patch(Circle((x + w / 2, y + h / 2), w / 2, fc=f, ec=INK, lw=1.3, zorder=4))
    else: ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={5 if w < 300 else 10}", fc=f if not d else "none", ec=INK if not d else "#64748B", lw=1.3, ls="--" if d else "-", zorder=1 if h > 200 else 3))
    if t: ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=fs * .72, color=INK, rotation=90 if r else 0, weight="bold" if b else "normal", zorder=5, linespacing=1.15)
for x, y, w, h, t, fs, b, al in T: ax.text(x if al == "left" else x + w / 2, y + h / 2, t, ha=al, va="center", fontsize=fs * .72, color=INK, weight="bold" if b else "normal", zorder=5, linespacing=1.15)
for p, d, r, a in L:
    c = "#C0392B" if r else INK; ax.plot(*zip(*p), color=c, lw=1.4, ls="--" if d else "-", zorder=2)
    if a: ax.annotate("", p[-1], p[-2], arrowprops=dict(arrowstyle="-|>", color=c, lw=0.1, shrinkA=0, shrinkB=0, mutation_scale=11), zorder=6)
fig.savefig(out + ".pdf"); fig.savefig(out + ".png", dpi=170)
# drawio
C, n = [], 2
def rich(t):
    for k in "SPX": t = t.replace(f"$h_{k}$", f"<i>h</i><sub>{k}</sub>")
    return html.escape(t.replace("\n", "<br>"), quote=True)
for x, y, w, h, t, f, fs, b, d, r, s in sorted(B, key=lambda q: -q[2] * q[3]):
    st = ("ellipse;" if s == "circ" else "rounded=1;absoluteArcSize=1;arcSize=10;") + f"whiteSpace=wrap;html=1;fillColor={'none' if d else f};strokeColor={'#64748B' if d else INK};fontColor={INK};fontFamily=Times New Roman;fontSize={fs};fontStyle={int(b)};" + ("dashed=1;" if d else "") + ("horizontal=0;" if r else "")
    C.append(f'<mxCell id="{n}" value="{rich(t)}" style="{st}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'); n += 1
for x, y, w, h, t, fs, b, al in T:
    C.append(f'<mxCell id="{n}" value="{rich(t)}" style="text;html=1;whiteSpace=wrap;align={al};verticalAlign=middle;fontColor={INK};fontFamily=Times New Roman;fontSize={fs};fontStyle={int(b)};" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'); n += 1
for p, d, r, a in L:
    pts = "".join(f'<mxPoint x="{u}" y="{v}"/>' for u, v in p[1:-1]); st = f"html=1;rounded=0;strokeWidth=1.5;strokeColor={'#C0392B' if r else INK};endArrow={'block' if a else 'none'};endFill=1;endSize=5;" + ("dashed=1;" if d else "")
    C.append(f'<mxCell id="{n}" style="{st}" edge="1" parent="1"><mxGeometry relative="1" as="geometry"><mxPoint x="{p[0][0]}" y="{p[0][1]}" as="sourcePoint"/><mxPoint x="{p[-1][0]}" y="{p[-1][1]}" as="targetPoint"/>' + (f'<Array as="points">{pts}</Array>' if pts else "") + '</mxGeometry></mxCell>'); n += 1
open(out + ".drawio", "w", encoding="utf-8").write(f'<mxfile host="app.diagrams.net"><diagram name="Fig2" id="fig2"><mxGraphModel dx="1400" dy="800" grid="1" gridSize="10" page="1" pageWidth="{W}" pageHeight="{H}" math="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>{"".join(C)}</root></mxGraphModel></diagram></mxfile>')
