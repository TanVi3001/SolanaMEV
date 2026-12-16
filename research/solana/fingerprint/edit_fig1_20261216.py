#!/usr/bin/env python3
"""Fig. 1: bring Fig1_fixed.drawio in line with the current study. Reads the source, writes a new file. Args: source.drawio out.drawio"""
import sys, xml.etree.ElementTree as E
t = E.parse(sys.argv[1]); root = next(t.getroot().iter("root")); C = {c.get("id"): c for c in root.findall("mxCell")}
def geo(i, **k):
    for a, b in k.items(): C[i].find("mxGeometry").set(a, str(b))
def val(i, v, **st):
    C[i].set("value", v); style(i, **st)
def style(i, **st):
    s = dict(x.split("=", 1) if "=" in x else (x, None) for x in C[i].get("style").split(";") if x); s.update({k: str(v) for k, v in st.items()})
    C[i].set("style", ";".join(k if v is None else f"{k}={v}" for k, v in s.items()) + ";")
def drop(*ids):
    for i in ids: root.remove(C.pop(str(i)))
def shift(i, dy):
    g = C[i].find("mxGeometry")
    if C[i].get("edge"):
        for p in g.iter("mxPoint"): p.set("y", str(float(p.get("y", 0)) + dy))
    else: g.set("y", str(float(g.get("y", 0)) + dy))
def new(i, v, x, y, w, h, st):
    c = E.SubElement(root, "mxCell", id=i, value=v, style=st, vertex="1", parent="1"); E.SubElement(c, "mxGeometry", {"x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"}); C[i] = c
BOX = "rounded=1;arcSize=12;html=1;whiteSpace=wrap;fontFamily=Times New Roman;fontSize=20;fontColor=#1F2D3D;strokeColor=#1F2D3D;strokeWidth=1.5;spacing=0;fillColor="
val("5", "Phase II: Pattern Detection<br>&amp; Wallet Recognition"); val("32", "<b>Swaps Parquet</b><br>(Swaps, Launches)"); geo("32", height=48)
# 2: what is the main class, and how it is checked
drop(68, 69, 70, 235)
new("n1", "Main: one wallet,<br>same slot", 4393, 2128, 191, 50, BOX + "#DCEAF7;"); new("n2", "Chance controls", 4393, 2186, 191, 32, BOX + "#FBDCC0;"); new("n3", "Victim slippage limit", 4393, 2226, 191, 32, BOX + "#DDEFD9;")
geo("71", y=2280); geo("72", y=2312)
# 3: current model
val("76", "③ Wallet<br>Recognition"); val("78", "<b>A. Swap sequence</b><br>≤128 swaps"); val("79", "<b>B. Pool context</b><br>≤16 pools"); val("81", "<b>C. Window stats</b><br>32 features")
shift("253", -84)
for i in ("88", "89", "90", "91", "83", "84", "85", "86", "87"): shift(i, 84)
style("78", fillColor="#FBDCC0"); style("79", fillColor="#DCEAF7")
val("92", "<b>Attacker rank</b>"); val("95", "Attacker wallets<br>(strict rule)"); val("100", "Wallet<br>windows"); val("102", "attacker<br>wallets")
drop(98, 265, 266, 267, 103, 104, 202, 203); geo("75", height=564)
style("99", entryY=round(.389 * 686 / 564, 4))
# outcomes and cases come from detection, not from the wallet model
C["200"].set("source", "36"); style("200", exitY=.9096, entryY=.9096); val("201", "Per-slot outcomes", labelBackgroundColor="#FFFFFF"); geo("201", x=4726, y=2358, width=160, height=24)
root.remove(C["201"]); root.append(C["201"])
C["206"].set("source", "36"); val("207", "Detected cases"); geo("207", x=5030, width=130)
a = C["206"].find("mxGeometry").find("Array")
for p in list(a): a.remove(p)
for x in (4488.5, 5344): E.SubElement(a, "mxPoint", x=str(x), y="1726")
# 4: pre-registered model, neutral sketch
val("108", "BAM: FE Poisson"); drop(112, 113); a = C["111"].find("mxGeometry"); a.remove(a.find("Array"))
for p in a.iter("mxPoint"): p.set("y", "1945")
val("158", "Fees"); val("160", "Launches"); val("161", "Alpenglow: Step<br>Change (e1064)")
val("173", "CPMM", fontSize=17); val("174", "Bonding curve", fontSize=17)
val("268", "<b>Jito Bundles</b><br>Check + tip sample")
style("111", jumpStyle="none"); geo("268", x=4398, width=180)
t.write(sys.argv[2], encoding="utf-8")
