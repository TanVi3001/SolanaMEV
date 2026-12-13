#!/usr/bin/env python3
"""Two label workbooks (same cases, different order) and a separate key. The workbooks carry no stratum or rule output."""
import csv, json, random, sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import CellIsRule
SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True); D = json.loads(SRC.read_text())
Q = {"So11111111111111111111111111111111111111112": ("SOL", 9), "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": ("USDC", 6),
     "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": ("USDT", 6), "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB": ("USD1", 6)}
F = "Arial"; HD = PatternFill("solid", fgColor="1F3A5F"); C1 = PatternFill("solid", fgColor="FCE4D6"); C2 = PatternFill("solid", fgColor="DDEBF7"); CV = PatternFill("solid", fgColor="FFF2CC"); GR = PatternFill("solid", fgColor="EDEDED")
thin = Side(style="thin", color="BFBFBF"); BX = Border(left=thin, right=thin, top=thin, bottom=thin); W = Alignment(wrap_text=True, vertical="top")
RULES = [
 ("h", "Nhiệm vụ"),
 ("p", "Mỗi ca là một nhóm giao dịch thật trên Solana: chân trước, nạn nhân nghi vấn, chân sau. Hãy quyết định đây có phải một vụ sandwich nhắm vào nạn nhân hay không."),
 ("p", "Các ca được trộn từ nhiều nguồn. Không có tỷ lệ \"đúng\" định trước, nên đừng cố cân bằng số ca SANDWICH và KHÔNG."),
 ("h", "Ba nhãn"),
 ("t", "SANDWICH", "Câu 1, 2, 3 đều đạt, có ít nhất một dấu hiệu nhắm vào nạn nhân ở câu 4, và không có cách giải thích khác hợp lý ngang bằng."),
 ("t", "KHÔNG", "Có ít nhất một câu trong câu 1, 2, 3 rõ ràng không đạt, hoặc cách giải thích khác hợp lý hơn."),
 ("t", "KHÔNG CHẮC", "Bằng chứng thiếu hoặc mâu thuẫn. Đây là nhãn hợp lệ, không cần đoán cho bằng được."),
 ("h", "Bốn câu hỏi, trả lời lần lượt"),
 ("t", "Câu 1. Cùng người điều khiển?", "Đạt nếu hai chân cùng ví, hoặc khác ví nhưng có bằng chứng liên kết: cùng ví trả phí, chuyển tiền trực tiếp cho nhau, hoặc cùng được một ví riêng nạp tiền gần thời điểm đó. Cùng nhận tiền từ sàn giao dịch KHÔNG phải bằng chứng. Khác ví mà không tìm được liên kết: ghi \"Không rõ\", và không được chọn SANDWICH."),
 ("t", "Câu 2. Nạn nhân bị kẹp giữa?", "Đạt nếu nạn nhân nằm giữa hai chân, cùng chiều với chân trước, là người khác, và chịu giá xấu hơn giá trước khi chân trước vào."),
 ("t", "Câu 3. Chân sau đóng vị thế của chân trước?", "Đạt nếu chân sau bán lại phần lớn đúng lượng vừa mua. Nếu bán nhiều hơn hẳn lượng vừa mua, hoặc chỉ bán một phần nhỏ, thì ghi \"Không\"."),
 ("t", "Câu 4. Có nhắm vào nạn nhân?", "Dấu hiệu CÓ: chân trước nằm ngay trước nạn nhân; chân sau thoát ngay sau nạn nhân; ví hầu như chỉ giao dịch khi có người để kẹp.\nDấu hiệu KHÔNG: ví mua bán đều đặn bất kể có ai; hai chân cách xa nhau với nhiều giao dịch không liên quan ở giữa; nhiều người cùng mua ồ ạt; ví đang kinh doanh chênh lệch giá hoặc tạo khối lượng."),
 ("h", "Lưu ý khi chấm"),
 ("p", "1. Có lãi không tự động là SANDWICH, và lỗ không tự động là KHÔNG. Sandwich thất bại vẫn là sandwich nếu đủ bằng chứng nhắm vào nạn nhân."),
 ("p", "2. Có nhiều nạn nhân nghi vấn: chỉ cần một người đạt câu 2 và câu 4 là đủ."),
 ("p", "3. Số liệu \"lãi/lỗ\" chưa trừ phí mạng và tip. Giá đã gồm phí pool nên chênh khoảng 1% là bình thường."),
 ("p", "4. Số giao dịch của ví chỉ tính trong đoạn dữ liệu ngắn của ca (48 slot, khoảng 20 giây), không phải toàn bộ lịch sử."),
 ("h", "Được làm và không được làm"),
 ("p", "ĐƯỢC: bấm link Solscan để xem giao dịch, xem lịch sử ví và nguồn nạp tiền."),
 ("p", "KHÔNG: tra Jito Explorer hoặc xem giao dịch có chung bundle hay không. Dữ liệu này được dùng để kiểm tra riêng. Nếu lỡ thấy, ghi \"đã thấy bundle\" vào cột Ghi chú."),
 ("p", "KHÔNG: dựa vào nhãn có sẵn trên Solscan như \"MEV\", \"Sandwich\" hay \"Bot\". Hãy tự kết luận từ các giao dịch."),
 ("p", "KHÔNG: trao đổi với người chấm kia, xem file của họ, hoặc nhờ AI chấm thay. Nếu không, hệ số đồng thuận không còn giá trị."),
 ("h", "Quy trình"),
 ("p", "1. Cả hai người làm 10 ca ở sheet \"Chấm thử\", sau đó cùng thảo luận để hiểu quy tắc giống nhau. 10 ca này không tính vào kết quả."),
 ("p", "2. Nếu cần sửa quy tắc, sửa ngay lúc đó. Sau khi bắt đầu 150 ca chính thì không đổi quy tắc nữa."),
 ("p", "3. Mỗi người tự chấm 150 ca ở sheet \"Chấm chính\", khoảng 3-5 phút mỗi ca. Nên chia thành nhiều buổi, và không bỏ trống nhãn."),
 ("p", "4. Nộp cả hai file rồi mới tính Cohen's kappa. Chỉ sau đó mới thảo luận các ca lệch nhau, và giữ nguyên bản nhãn gốc."),
 ("h", "Ví dụ (tự đặt, không phải ca thật)"),
 ("t", "SANDWICH", "Ví W1 mua 5 SOL ở vị trí 100, W2 mua 2 SOL ở vị trí 101 với giá cao hơn, W1 bán hết ở vị trí 102 và lãi. W1 không có giao dịch nào khác."),
 ("t", "KHÔNG", "Ví W1 mua rồi bán 30 lần trong đoạn, mỗi lần cách nhau vài slot, dù có hay không có người mua ở giữa. W2 chỉ tình cờ mua xen vào."),
 ("t", "KHÔNG CHẮC", "W1 mua, W2 mua, W3 bán đúng lượng W1 vừa mua. Không tìm được liên kết giữa W1 và W3."),
]
COL = ["Mã ca", "Câu 1: cùng người?", "Câu 2: bị kẹp?", "Câu 3: đóng vị thế?", "Câu 4: nhắm nạn nhân?", "NHÃN", "Độ tin cậy (1-3)", "Ghi chú lý do", "Đã đủ?"]
def num(x): return round(x, 6) if abs(x) < 1 else round(x, 4)
def block(ws, r, cid, c, home, hr):
    R = c["rows"]; e0 = next(x for x in R if x["role"] == "entry"); A, B = e0["tin"], e0["tout"]; nm, dec = Q.get(A, ("A", None))
    t = lambda x: x["trader"] or x["payer"]; al = {}
    for x in sorted((x for x in R if x["role"]), key=lambda x: {"entry": 0, "victim": 1, "exit": 2}[x["role"]]): al.setdefault(t(x), f"W{len(al)+1}")
    for x in R: al.setdefault(t(x), f"W{len(al)+1}")
    en = [x for x in R if x["role"] == "entry"]; ex = [x for x in R if x["role"] == "exit"]
    paid = sum(int(x["ain"]) for x in en); got = sum(int(x["aout"]) for x in en); sold = sum(int(x["ain"]) for x in ex); back = sum(int(x["aout"]) for x in ex); p0 = int(en[0]["ain"]) / int(en[0]["aout"])
    u = (lambda v: num(v / 10**dec)) if dec else (lambda v: round(v / paid * 100, 2))
    ws.cell(r, 1, f"CA {cid}").font = Font(name=F, bold=True, size=13, color="FFFFFF")
    for k in range(1, 12): ws.cell(r, k).fill = HD
    q = ws.cell(r, 9, "<< về bảng chấm"); q.hyperlink = Hyperlink(ref=q.coordinate, location=f"'{home}'!F{hr}"); q.font = Font(name=F, color="FFFFFF", underline="single")
    unit = nm if dec else "% số tiền chân trước"
    ws.cell(r + 1, 1, f"Sàn: {e0['venue']}. Chân trước trả {u(paid)} {unit}, chân sau nhận về {u(back)} {unit}: {'lãi' if back > paid else 'lỗ'} {abs(u(back - paid))} {unit} (chưa trừ phí). Chân sau bán lại {sold / got * 100:.1f}% lượng vừa mua.")
    ln = r + 2
    for w in dict.fromkeys(t(x) for x in en + ex):
        s = c["wallets"][w]; role = " và ".join(n for n, g in (("chân trước", en), ("chân sau", ex)) if any(t(x) == w for x in g))
        ws.cell(ln, 1, f"Ví {al[w]} ({role}): {s['swaps_in_pool']} giao dịch ở pool này, {s['swaps_all']} ở {s['pools']} pool; {s['round_trips']} vòng mua-bán, trong đó {s['round_trips_with_other_buyer']} vòng có người khác mua xen giữa."); ln += 1
    for k in range(r + 1, ln): ws.cell(k, 1).font = Font(name=F, size=10)
    for k, h in enumerate(("Slot (+)", "Vị trí", "Ví", "Vai trò", "Chiều", f"Số tiền ({unit})", "Token (% chân trước)", "Giá (chân trước = 100)", "Ví trả phí", "Giao dịch", "Xem ví"), 1):
        x = ws.cell(ln, k, h); x.font = Font(name=F, bold=True, size=10); x.fill = GR; x.border = BX; x.alignment = W
    ws.row_dimensions[ln].height = 30
    s0 = e0["slot"]; prev = None; ln += 1; name = {"entry": "CHÂN TRƯỚC", "exit": "CHÂN SAU", "victim": "Nạn nhân?"}; fill = {"entry": C1, "exit": C2, "victim": CV}
    for x in R:
        if prev is not None and x["i"] != prev + 1:
            ws.cell(ln, 1, f"... bỏ qua {x['i'] - prev - 1} giao dịch ...").font = Font(name=F, italic=True, size=9, color="7F7F7F"); ln += 1
        prev = x["i"]; buy = x["tin"] == A; am, tk = (int(x["ain"]), int(x["aout"])) if buy else (int(x["aout"]), int(x["ain"])); same = {x["tin"], x["tout"]} == {A, B}
        v = [x["slot"] - s0, x["txi"], al[t(x)], name.get(x["role"], ""), ("MUA" if buy else "BÁN") if same else "token khác", u(am) if same else "", round(tk / got * 100, 2) if same else "",
             round(am / tk / p0 * 100, 2) if same and tk else "", "chính ví" if x["payer"] == t(x) else al.get(x["payer"], x["payer"][:6] + "…"), "Solscan", "Ví"]
        for k, y in enumerate(v, 1):
            z = ws.cell(ln, k, y); z.font = Font(name=F, size=10, bold=x["role"] in ("entry", "exit")); z.border = BX
            if x["role"]: z.fill = fill[x["role"]]
        ws.cell(ln, 10).hyperlink = "https://solscan.io/tx/" + x["sig"]; ws.cell(ln, 11).hyperlink = "https://solscan.io/account/" + t(x)
        for k in (10, 11): ws.cell(ln, k).font = Font(name=F, size=10, color="0563C1", underline="single")
        ln += 1
    return ln + 1
def sheet(wb, title, det, cases):
    ws = wb.create_sheet(title); wd = wb.create_sheet(det); r = 1
    for k, (h, w) in enumerate(zip(COL, (9, 16, 14, 16, 18, 16, 14, 60, 10)), 1):
        c = ws.cell(1, k, h); c.font = Font(name=F, bold=True, color="FFFFFF"); c.fill = HD; c.alignment = W; ws.column_dimensions["ABCDEFGHI"[k - 1]].width = w
    for i, (cid, c) in enumerate(cases, 2):
        x = ws.cell(i, 1, cid); x.hyperlink = Hyperlink(ref=x.coordinate, location=f"'{det}'!A{r}"); x.font = Font(name=F, color="0563C1", underline="single"); ws.cell(i, 9, f'=IF(COUNTA(B{i}:G{i})=6,"Đủ","Thiếu")')
        for k in range(1, 10): ws.cell(i, k).border = BX; ws.cell(i, k).alignment = W
        for k in range(2, 10): ws.cell(i, k).font = Font(name=F)
        r = block(wd, r, cid, c, title, i)
    n = len(cases) + 1
    for rng, opt, msg in ((f"B2:E{n}", '"Có,Không,Không rõ"', "Chọn Có, Không hoặc Không rõ."), (f"F2:F{n}", '"SANDWICH,KHÔNG,KHÔNG CHẮC"', "Chọn một trong ba nhãn."), (f"G2:G{n}", '"1,2,3"', "1 = thấp, 2 = vừa, 3 = cao.")):
        dv = DataValidation(type="list", formula1=opt, allow_blank=True, showErrorMessage=True, error=msg, errorTitle="Giá trị không hợp lệ"); ws.add_data_validation(dv); dv.add(rng)
    ws.conditional_formatting.add(f"I2:I{n}", CellIsRule(operator="equal", formula=['"Đủ"'], fill=PatternFill("solid", bgColor="C6EFCE")))
    ws.freeze_panes = "B2"; wd.sheet_view.showGridLines = False
    for k, w in zip("ABCDEFGHIJK", (10, 9, 8, 14, 11, 18, 16, 16, 16, 11, 8)): wd.column_dimensions[k].width = w
order = list(range(len(D["cases"]))); random.Random("label-ids-v1").shuffle(order); P_, M_ = [], []
for i in order: (P_ if D["cases"][i]["split"] == "dev" else M_).append(i)
P_ = [(f"T{k:02d}", D["cases"][i]) for k, i in enumerate(P_, 1)]; M_ = [(f"C{k:03d}", D["cases"][i]) for k, i in enumerate(M_, 1)]
for who in (1, 2):
    wb = Workbook(); g = wb.active; g.title = "Hướng dẫn"; g.sheet_view.showGridLines = False; g.column_dimensions["A"].width = 34; g.column_dimensions["B"].width = 100
    g["A1"] = "Hướng dẫn chấm nhãn sandwich trên Solana"; g["A1"].font = Font(name=F, bold=True, size=16); g["A2"] = f"Phiên bản 1, 12/12/2026. File của người chấm {who}."; g["A2"].font = Font(name=F, color="7F7F7F")
    g["A3"] = "Họ tên người chấm:"; g["A3"].font = Font(name=F, bold=True); g["B3"].fill = CV; r = 5
    for k, *t in RULES:
        if k == "h": r += 1; g.cell(r, 1, t[0]).font = Font(name=F, bold=True, size=12, color="1F3A5F")
        elif k == "p": g.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2); c = g.cell(r, 1, t[0]); c.font = Font(name=F); c.alignment = W; g.row_dimensions[r].height = 15 * (1 + len(t[0]) // 125)
        else:
            a = g.cell(r, 1, t[0]); b = g.cell(r, 2, t[1]); a.font = Font(name=F, bold=True); b.font = Font(name=F); a.alignment = b.alignment = W; a.border = b.border = BX
            g.row_dimensions[r].height = 15 * max(1 + len(t[0]) // 32, sum(1 + len(q) // 95 for q in t[1].split("\n")))
        r += 1
    L = M_[:]; random.Random(f"order-{who}").shuffle(L); sheet(wb, "Chấm thử", "Chi tiết thử", P_); sheet(wb, "Chấm chính", "Chi tiết chính", L); wb.save(OUT / f"cham_nhan_nguoi_{who}.xlsx")
key = OUT.parent / "label_key_DO_NOT_SHARE.csv"
with open(key, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["case_id", "split", "stratum", "stratum_population", "range", "pool", "entry_sig"])
    for cid, c in P_ + M_: w.writerow([cid, c["split"], c["stratum"], D["population"][f"{c['split']}/{c['stratum']}"], c["range"], c["pool"], next(x["sig"] for x in c["rows"] if x["role"] == "entry")])
print(len(P_), len(M_), key)
