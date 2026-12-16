#!/usr/bin/env python3
"""Blind human audit sample of strict-rule round trips (design fixed 2026-12-14, before any labelling).

Strata (546 Tier B clusters, cases of validation/evidence/strict-rule-20261212):
  A  40 main-class (same_slot_adjacent) cases from epochs < 920 (bands that pass the chance controls), random;
  B  all main-class cases from epochs >= 920 (bands that fail the controls; 14 cases);
  C  20 same_slot_distant (does not beat the order control);
  D  16 span_1 cross-slot round trips.
Items are shuffled and given neutral ids; class, stratum, epoch band and the Jito bundle check are withheld from
annotators and kept in key.csv. Two annotators label independently (sandwich / not / unsure) from the transaction
links; disagreements are adjudicated afterwards. Seed 20261214.
Outputs (in --out): annotator_1.xlsx, annotator_2.xlsx (identical blank sheets), key.csv, GUIDE.md, design.json.
"""
import argparse, csv, hashlib, json, random
from pathlib import Path

SEED = 20261214
STRATA = [("A", lambda c: c["tier"] == "same_slot_adjacent" and c["epoch"] < 920, 40),
          ("B", lambda c: c["tier"] == "same_slot_adjacent" and c["epoch"] >= 920, None),
          ("C", lambda c: c["tier"] == "same_slot_distant", 20),
          ("D", lambda c: c["tier"] == "span_1", 16)]
TX = "https://solscan.io/tx/"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="+", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--strata", default="A,B,C,D", help="subset of strata to include, e.g. A,B")
    a = ap.parse_args()
    keep = set(a.strata.split(","))
    cases = [json.loads(l) for f in a.cases for l in open(f, encoding="utf-8") if l.strip()]
    cases.sort(key=lambda c: (c["range"], c["slot"], c["entry_sigs"][0]))
    rng = random.Random(SEED)
    items = []
    for name, f, n in STRATA:
        if name not in keep:
            continue
        pool = [c for c in cases if f(c)]
        pick = pool if n is None or n >= len(pool) else rng.sample(pool, n)
        items += [(name, c) for c in pick]
    rng.shuffle(items)
    a.out.mkdir(parents=True, exist_ok=False)
    rows, key = [], []
    for i, (s, c) in enumerate(items, 1):
        iid = f"S{i:03d}"
        v = c["victim_sigs"][:3]
        rows.append({"item": iid, "slot": c["slot"], "venue": c["venue"], "token": c["target"],
                     "suspect_wallet": c["attacker"], "tx_first": TX + c["entry_sigs"][0],
                     "tx_middle_1": TX + v[0] if v else "", "tx_middle_2": TX + v[1] if len(v) > 1 else "",
                     "tx_middle_3": TX + v[2] if len(v) > 2 else "", "tx_last": TX + c["exit_sigs"][-1],
                     "label (sandwich/not/unsure)": "", "note": ""})
        key.append({"item": iid, "stratum": s, "tier": c["tier"], "epoch": c["epoch"], "range": c["range"],
                    "entry_sig": c["entry_sigs"][0], "victim_gap": c["victim_gap"], "interior": c["interior"]})
    from openpyxl import Workbook
    from openpyxl.styles import Font
    for n in (1, 2):
        wb = Workbook(); ws = wb.active; ws.title = "audit"
        ws.append(list(rows[0].keys()))
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(list(r.values()))
        for r in range(2, len(rows) + 2):
            for col in range(6, 11):
                cell = ws.cell(r, col)
                if cell.value:
                    cell.hyperlink = cell.value; cell.font = Font(color="0563C1", underline="single")
        ws.freeze_panes = "B2"
        for col, w in zip("ABCDEFGHIJKL", (7, 11, 16, 46, 46, 30, 30, 30, 30, 30, 26, 40)):
            ws.column_dimensions[col].width = w
        wb.save(a.out / f"annotator_{n}.xlsx")
    with open(a.out / "key.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(key[0])); w.writeheader(); w.writerows(key)
    design = {"seed": SEED, "strata": {s: sum(1 for x, _ in items if x == s) for s, _, _ in STRATA if s in keep}, "items": len(items),
              "cases_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in a.cases},
              "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (a.out / "design.json").write_text(json.dumps(design, indent=1))
    print(json.dumps(design, indent=1))


if __name__ == "__main__":
    main()
