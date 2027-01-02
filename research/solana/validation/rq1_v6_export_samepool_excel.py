#!/usr/bin/env python3
"""Export two strictly blinded Excel workbooks for N=80 Same-Pool Human Audit:
  - samepool_blind_80_TanVi.xlsx
  - samepool_blind_80_GiaBao.xlsx

Enforces zero-leakage blinding:
  - Excludes epoch, slot, era, BAM status, validator/leader, detector label, Jito, and slippage flags.
  - Provides clickable Solscan links, Excel DataValidation dropdowns for 3-class label (1/0/?)
    and structured reason code, plus a clear Vietnamese + English adjudication rubric sheet.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

REQUIRED_BLIND_COLS = [
    "blind_id",
    "dex_venue",
    "pool_short",
    "tx_span",
    "slot_pool_swaps",
    "solscan_tx1",
    "solscan_tx2_mid",
    "solscan_tx3",
]

FORBIDDEN_KEYS = {
    "epoch", "slot", "turn", "era", "leader",
    "bam_trillium", "bam_trillium_bnc", "bam_pda_raw", "bam_pda_cf",
    "is_strict_positive", "arm", "stratum", "control_tier", "control_subtype",
    "attacker", "net_profit_raw", "ratio", "jito_result", "slippage_flag",
}


def build_workbook(blind_data: dict, annotator_name: str, out_path: Path) -> None:
    rows = blind_data["rows"]
    key_sha = blind_data["key_sha256_precommit"]
    assert len(rows) == 80, f"Expected 80 blinded rows, got {len(rows)}"

    # Hard anti-leakage assertion on input payload
    for r in rows:
        leaked = set(r.keys()) & FORBIDDEN_KEYS
        assert not leaked, f"ANTI-LEAKAGE VIOLATION: forbidden keys found in blinded row: {leaked}"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cham_Mu_80_Ca"

    # Styling palette (clean IEEE-grade spreadsheet aesthetic)
    header_fill = PatternFill("solid", fgColor="1E3A5F")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10.5, color="111827")
    id_font = Font(name="Calibri", size=10.5, bold=True, color="1E3A5F")
    link_font = Font(name="Calibri", size=10.5, color="1D4ED8", underline="single")
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    white_fill = PatternFill("solid", fgColor="FFFFFF")
    label_fill = PatternFill("solid", fgColor="FEF9C3")   # soft yellow for required 1/0/?
    reason_fill = PatternFill("solid", fgColor="E0F2FE")  # soft blue for reason code
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    headers = [
        "Mã ca",
        "Sàn DEX",
        "Pool (rút gọn)",
        "tx_span",
        "Swaps/slot",
        "TX1 (Leg 1)",
        "TX2 (Giữa)",
        "TX3 (Leg 3)",
        "Nhãn (1 / 0 / ?)",
        "Lý do (chọn mã)",
        "Ghi chú (tùy chọn)",
    ]
    ws.append(headers)
    ws.row_dimensions[1].height = 28

    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border

    for r_idx, item in enumerate(rows, start=2):
        ws.row_dimensions[r_idx].height = 21
        row_fill = zebra_fill if (r_idx % 2 == 0) else white_fill

        vals = [
            item["blind_id"],
            item["dex_venue"],
            item["pool_short"],
            int(item["tx_span"]),
            int(item["slot_pool_swaps"]),
            "Mở TX1",
            "Mở TX2",
            "Mở TX3",
            "",
            "",
            "",
        ]
        for c_idx, v in enumerate(vals, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=v)
            cell.border = thin_border
            if c_idx == 1:
                cell.font = id_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in (4, 5):
                cell.font = body_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx in (2, 3):
                cell.font = body_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif c_idx == 6:
                cell.hyperlink = item["solscan_tx1"]
                cell.font = link_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx == 7:
                cell.hyperlink = item["solscan_tx2_mid"]
                cell.font = link_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx == 8:
                cell.hyperlink = item["solscan_tx3"]
                cell.font = link_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx == 9:
                cell.font = Font(name="Calibri", size=11, bold=True, color="111827")
                cell.fill = label_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif c_idx == 10:
                cell.font = body_font
                cell.fill = reason_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.font = body_font
                cell.fill = row_fill
                cell.alignment = Alignment(horizontal="left", vertical="center")

    # Data validation dropdowns
    dv_label = DataValidation(type="list", formula1='"1,0,?"', allow_blank=True)
    dv_label.error = "Chỉ chọn 1 (Sandwich), 0 (Không phải), hoặc ? (Không chắc)."
    dv_label.errorTitle = "Nhãn không hợp lệ"
    ws.add_data_validation(dv_label)
    dv_label.add("I2:I81")

    dv_reason = DataValidation(
        type="list",
        formula1='"sandwich,arb_multihop,mm_rebalance,wide_incidental,unprofitable_or_partial,diff_wallet_or_dir,unclear"',
        allow_blank=True,
    )
    dv_reason.error = "Chọn mã lý do trong danh sách thả xuống."
    dv_reason.errorTitle = "Mã lý do không hợp lệ"
    ws.add_data_validation(dv_reason)
    dv_reason.add("J2:J81")

    # Column widths & freeze pane
    widths = [11, 20, 24, 10, 12, 13, 13, 13, 17, 24, 34]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:K81"

    # Sheet 2: Rubric & Protocol Instructions (Vietnamese + English)
    ws2 = wb.create_sheet("Huong_Dan_Tieu_Chi")
    rubric_rows = [
        ("HƯỚNG DẪN CHẤM MÙ 80 CA CÙNG POOL (SAME-POOL BLINDED ADJUDICATION — IEEE TDSC)", ""),
        ("Người chấm (Annotator)", annotator_name),
        ("Key Pre-Commit SHA-256", key_sha),
        ("Quy mô & Cấu trúc ẩn", "80 bộ ba (TX1, TX2, TX3) diễn ra trên CÙNG 1 POOL trong cùng 1 slot, đã trộn ngẫu nhiên 100% giữa giai đoạn sớm & muộn, và giữa validator BAM & không-BAM."),
        ("", ""),
        ("QUY TẮC CHẤM ĐỘC LẬP (BẮT BUỘC)", "Chi tiết"),
        ("1. Độc lập tuyệt đối", "Tấn Vĩ và Gia Bảo chấm RIÊNG BIỆT, KHÔNG trao đổi đáp án, KHÔNG nhìn bài nhau trước khi nộp file."),
        ("2. Không phá mù", "KHÔNG mở file samepool_blind_80_key.json, KHÔNG tra trạng thái BAM/validator của slot, KHÔNG soi Jito Bundle API để suy luận nhãn."),
        ("3. Thao tác trên Solscan", "Bấm trực tiếp 'Mở TX1', 'Mở TX2', 'Mở TX3' ở sheet Cham_Mu_80_Ca. Kiểm tra bảng Token Balance Change / Swap Summary trên đúng pool đang xét."),
        ("", ""),
        ("TIÊU CHÍ CHẤM NHÃN 3 LỚP (Cột I: Nhãn)", "Điều kiện cụ thể"),
        ("1  (Confirmed Sandwich / Đúng là Sandwich)", "Đạt ĐỦ 5 tiêu chí: (a) TX1 & TX3 là CÙNG 1 ví (hoặc cùng fee-payer/bot rõ ràng) khác ví TX2; (b) TX1 & TX2 đi CÙNG chiều trên pool đó, TX3 đi NGƯỢC chiều; (c) TX3 đóng gần như toàn bộ lượng token mua ở TX1 (~95–100%); (d) Có lãi ròng SOL/quote sau phí; (e) Hành vi mang tính kẹp mục tiêu (front-run/back-run thực sự, KHÔNG phải đa chặng arb qua nhiều pool hoặc nhiễu tình cờ ở khoảng cách rất xa không có tác động giá rõ)."),
        ("0  (Not Sandwich / Không phải Sandwich)", "Vi phạm ít nhất 1 tiêu chí trên: khác ví giữa TX1 & TX3, TX2 đi ngược chiều TX1, giao dịch đa chặng arbitrage nhiều pool (arb_multihop), market-maker đảo kho / đóng 1 phần hoặc lỗ (mm_rebalance / unprofitable_or_partial), hoặc vòng lặp tình cờ cách nhau quá xa trong pool đông giao dịch (wide_incidental)."),
        ("?  (Uncertain / Không chắc chắn)", "Giao dịch quá phức tạp (quá nhiều inner instructions / router ẩn), lỗi hiển thị Solscan, hoặc bằng chứng kẹp nửa vời không thể kết luận chắc chắn 1 hay 0."),
        ("", ""),
        ("MÃ LÝ DO BẮT BUỘC (Cột J: Lý do)", "Khi nào chọn"),
        ("sandwich", "Khi chọn Nhãn = 1 (kẹp sandwich rõ ràng)."),
        ("arb_multihop", "Khi Nhãn = 0: TX1 hoặc TX3 là arbitrage đa pool / đa hop (không phải kẹp 1 pool)."),
        ("mm_rebalance", "Khi Nhãn = 0: Bot market-making / cân bằng tồn kho liên tục, không nhằm kẹp nạn nhân."),
        ("wide_incidental", "Khi Nhãn = 0: Cùng ví mua-bán có lãi nhưng khoảng cách tx_span xa trong pool đông, mang tính trùng hợp ngẫu nhiên hơn là kẹp chủ đích."),
        ("unprofitable_or_partial", "Khi Nhãn = 0: Cùng ví nhưng lỗ sau phí hoặc chỉ bán lại 1 phần nhỏ lượng mua (không đóng vị thế)."),
        ("diff_wallet_or_dir", "Khi Nhãn = 0: TX1 và TX3 khác ví độc lập, hoặc TX2 đi ngược chiều TX1."),
        ("unclear", "Khi Nhãn = ? (không đủ bằng chứng kết luận)."),
        ("", ""),
        ("HOÀN TẤT", "Chấm đủ cả 80 dòng (cột I và cột J không để trống) -> bấm Save (Ctrl+S) -> gửi lại đúng file .xlsx này để chạy script mở khóa SHA-256 và tính Cohen's kappa + hiệu chuẩn BAM."),
    ]
    for r_i, (k, v) in enumerate(rubric_rows, start=1):
        ws2.cell(row=r_i, column=1, value=k)
        ws2.cell(row=r_i, column=2, value=v)
        c1 = ws2.cell(row=r_i, column=1)
        c2 = ws2.cell(row=r_i, column=2)
        c1.alignment = Alignment(vertical="top", wrap_text=True)
        c2.alignment = Alignment(vertical="top", wrap_text=True)
        if r_i == 1:
            c1.font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
            c1.fill = header_fill
            c2.fill = header_fill
            ws2.merge_cells("A1:B1")
            ws2.row_dimensions[1].height = 28
        elif k in ("QUY TẮC CHẤM ĐỘC LẬP (BẮT BUỘC)", "TIÊU CHÍ CHẤM NHÃN 3 LỚP (Cột I: Nhãn)", "MÃ LÝ DO BẮT BUỘC (Cột J: Lý do)"):
            c1.font = Font(name="Calibri", size=11, bold=True, color="1E3A5F")
            c2.font = Font(name="Calibri", size=11, bold=True, color="1E3A5F")
            c1.fill = PatternFill("solid", fgColor="DBEAFE")
            c2.fill = PatternFill("solid", fgColor="DBEAFE")
            ws2.row_dimensions[r_i].height = 22
        else:
            c1.font = Font(name="Calibri", size=10.5, bold=bool(k), color="111827")
            c2.font = Font(name="Calibri", size=10.5, color="111827")
            if k:
                c1.border = thin_border
                c2.border = thin_border
                ws2.row_dimensions[r_i].height = 42 if len(v) > 140 else (28 if len(v) > 70 else 21)

    ws2.column_dimensions["A"].width = 34
    ws2.column_dimensions["B"].width = 96

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--blinded-json", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()

    data = json.loads(args.blinded_json.read_text(encoding="utf-8"))
    f_tv = args.out_dir / "samepool_blind_80_TanVi.xlsx"
    f_gb = args.out_dir / "samepool_blind_80_GiaBao.xlsx"
    build_workbook(data, "Tan Vi (Annotator 1)", f_tv)
    build_workbook(data, "Gia Bao (Annotator 2)", f_gb)
    print(f"Exported blinded workbooks:\n  1. {f_tv}\n  2. {f_gb}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
