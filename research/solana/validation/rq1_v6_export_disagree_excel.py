#!/usr/bin/env python3
"""Export Blinded Disagreement Excel Workbooks (epochs 946-990: SolMEV vs Liu [8] vs Heimbach [7]).
Produces disagree_946_990_TanVi.xlsx and disagree_946_990_GiaBao.xlsx with zero detector leakage.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

FORBIDDEN = {"disagreement_arm", "entity", "link_mode", "htype", "epoch", "slot", "ratio", "profitable_net", "profitable_gross"}


def export_one(data: dict, annotator: str, out_path: Path) -> None:
    rows = data["rows"]
    for r in rows:
        assert not (set(r.keys()) & FORBIDDEN), f"Leak detected: {set(r.keys()) & FORBIDDEN}"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cham_Mu_Bat_Dong_946_990"

    header_fill = PatternFill("solid", fgColor="1E3A5F")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10.5, color="111827")
    link_font = Font(name="Calibri", size=10.5, color="1D4ED8", underline="single")
    label_fill = PatternFill("solid", fgColor="FEF9C3")
    reason_fill = PatternFill("solid", fgColor="E0F2FE")
    thin = Border(
        left=Side(style="thin", color="CBD5E1"), right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"), bottom=Side(style="thin", color="CBD5E1"),
    )

    headers = [
        "Mã ca", "Sàn DEX", "Pool (rút gọn)", "Span (slots)", "tx_span",
        "Swaps/slot", "TX1 (Leg 1)", "TX2 (Giữa)", "TX3 (Leg 3)",
        "Nhãn (1 / 0 / ?)", "Lý do", "Ghi chú",
    ]
    ws.append(headers)
    ws.row_dimensions[1].height = 26
    for c in range(1, len(headers) + 1):
        cell = ws.cell(1, c)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin

    for idx, item in enumerate(rows, 2):
        ws.row_dimensions[idx].height = 21
        vals = [
            item["blind_id"], item["dex_venue"], item["pool_short"],
            item["span_slots"], item["tx_span"] if item["tx_span"] is not None else "cross-slot",
            item["slot_pool_swaps"], "Mở TX1", "Mở TX2", "Mở TX3", "", "", "",
        ]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(idx, c, v)
            cell.border = thin
            cell.font = body_font
            cell.alignment = Alignment(horizontal="center" if c not in (2, 3, 12) else "left", vertical="center")
            if c == 7:
                cell.hyperlink = item["solscan_tx1"]
                cell.font = link_font
            elif c == 8:
                cell.hyperlink = item["solscan_tx2_mid"]
                cell.font = link_font
            elif c == 9:
                cell.hyperlink = item["solscan_tx3"]
                cell.font = link_font
            elif c == 10:
                cell.fill = label_fill
                cell.font = Font(name="Calibri", size=11, bold=True)
            elif c == 11:
                cell.fill = reason_fill

    n_end = len(rows) + 1
    dv1 = DataValidation(type="list", formula1='"1,0,?"', allow_blank=True)
    ws.add_data_validation(dv1)
    dv1.add(f"J2:J{n_end}")

    dv2 = DataValidation(
        type="list",
        formula1='"sandwich_tight,sandwich_wide_or_crossslot,sandwich_multiwallet,arb_multihop,mm_rebalance,incidental_noise,unclear"',
        allow_blank=True,
    )
    ws.add_data_validation(dv2)
    dv2.add(f"K2:K{n_end}")

    for i, w in enumerate([10, 20, 24, 12, 11, 11, 12, 12, 12, 16, 26, 30], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"

    ws2 = wb.create_sheet("Huong_Dan")
    ws2.append(["CHẤM MÙ BẤT ĐỒNG BỘ DÒ (SOLMEV vs LIU [8] vs HEIMBACH [7], EPOCHS 946-990)", ""])
    ws2.append(["Người chấm", annotator])
    ws2.append(["Key Pre-Commit SHA-256", data["key_sha256_precommit"]])
    ws2.append(["Quy tắc", "Ẩn hoàn toàn tên bộ dò. Chấm 1 = Sandwich thật (kể cả cross-slot / multi-wallet nếu rõ ý đồ kẹp); 0 = Nhiễu / arb / MM; ? = Không chắc."])
    ws2.column_dimensions["A"].width = 28
    ws2.column_dimensions["B"].width = 96

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--blinded-json", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    data = json.loads(args.blinded_json.read_text(encoding="utf-8"))
    export_one(data, "Tan Vi (Annotator 1)", args.out_dir / "disagree_946_990_TanVi.xlsx")
    export_one(data, "Gia Bao (Annotator 2)", args.out_dir / "disagree_946_990_GiaBao.xlsx")
    print("Exported blinded disagreement Excel workbooks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
