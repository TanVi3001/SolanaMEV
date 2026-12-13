#!/usr/bin/env python3
"""Version 2 of the label workbooks: 60 new cases, clarified questions 2-4, required notes and a consistency check column."""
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
 ("p", "Bộ này gồm toàn ca mới. Các câu 2, 3, 4 đã được làm rõ so với phiên bản 1, hãy đọc lại trước khi chấm."),
 ("h", "Bốn câu hỏi, trả lời lần lượt"),
 ("t", "Câu 1. Cùng người điều khiển?", "CÓ: hai chân cùng ví; hoặc khác ví nhưng có bằng chứng liên kết (cùng ví trả phí, chuyển tiền trực tiếp cho nhau, hoặc cùng được một ví riêng nạp tiền gần thời điểm đó). Cùng nhận tiền từ sàn giao dịch KHÔNG phải bằng chứng.\nKHÔNG RÕ: khác ví và đã mở Solscan nhưng không tìm được liên kết.\nKHÔNG: có bằng chứng hai ví thuộc hai người khác nhau."),
 ("t", "Câu 2. Có nạn nhân bị kẹp giữa?", "Xem TẤT CẢ lệnh MUA của ví khác nằm giữa hai chân, không chỉ W2. Chỉ cần một lệnh đạt là đủ. Ghi rõ ví nào là nạn nhân.\nSo giá của lệnh đó với mốc 100, tức giá mua của chính chân trước.\nCÓ: giá từ 100.1 trở lên.   KHÔNG RÕ: giá trên 100 nhưng dưới 100.1.   KHÔNG: mọi lệnh đều có giá từ 100 trở xuống.\nLệnh bụi (token dưới 0,1% chân trước, xem cột Token) không tính là nạn nhân. Nếu ở giữa chỉ có lệnh bụi: KHÔNG RÕ.\nNếu \"nạn nhân\" mua đúng bằng cỡ lệnh của chân trước rồi bán lại ngay sau chân sau, có thể là ví cùng nhóm: KHÔNG RÕ, trừ khi còn nạn nhân khác."),
 ("t", "Câu 3. Chân sau đóng vị thế của chân trước?", "Xem tỷ lệ \"Chân sau bán lại ...% lượng vừa mua\" ở đầu mỗi ca.\nCÓ: 80% đến 120%.   KHÔNG: dưới 50% hoặc trên 150%.   KHÔNG RÕ: các mức còn lại."),
 ("t", "Câu 4. Có nhắm vào nạn nhân?", "Trước hết xem hai chân gần hay xa.\nGẦN: cách nhau 0 hoặc 1 slot và có tối đa 10 giao dịch ở giữa. Chọn CÓ nếu chân trước vào sát trước nạn nhân, hoặc chân sau thoát sát sau nạn nhân. Không có cả hai: KHÔNG RÕ.\nXA: cách từ 2 slot hoặc có trên 10 giao dịch ở giữa. Chỉ chọn CÓ khi đủ cả hai: (a) chân trước vào sát trước nạn nhân, và (b) ví lặp lại kiểu này, tức có từ 3 vòng mua-bán và ít nhất 2/3 số vòng có người khác mua xen giữa. Chỉ có một trong hai: KHÔNG RÕ. Không có cả hai: KHÔNG.\n\"Sát\" nghĩa là giữa hai lệnh có nhiều nhất một giao dịch khác.\nĐếm giao dịch ở giữa = đếm số dòng trong bảng nằm giữa hai lệnh. KHÔNG lấy hiệu số ở cột Vị trí, vì cột này là thứ tự trong cả block, gồm cả giao dịch của pool khác."),
 ("t", "Câu 4, hai trường hợp chọn KHÔNG dù hai chân gần", "1. Ví mua bán đều đặn bất kể có ai: từ 3 vòng mua-bán và chưa tới một nửa số vòng có người khác mua xen giữa.\n2. Nhiều người cùng mua ồ ạt (từ 5 ví khác nhau trở lên ở giữa hai chân, không tính lệnh bụi) và ví không lặp lại kiểu kẹp như điểm (b)."),
 ("h", "Từ bốn câu trả lời ra nhãn"),
 ("t", "SANDWICH", "Cả bốn câu đều \"Có\"."),
 ("t", "KHÔNG", "Có ít nhất một câu \"Không\"."),
 ("t", "KHÔNG CHẮC", "Không có câu nào \"Không\", nhưng có ít nhất một câu \"Không rõ\". Đây là nhãn hợp lệ, không cần đoán cho bằng được."),
 ("p", "Các con số ở câu 2, 3, 4 là mốc để hai người chấm giống cách hiểu. Nếu bằng chứng cụ thể của một ca cho thấy mốc không hợp lý, hãy trả lời theo đánh giá của bạn và giải thích trong cột Ghi chú."),
 ("h", "Cột Ghi chú và cột Kiểm tra"),
 ("p", "Ghi chú là bắt buộc. Viết bằng lời của bạn, 1-2 câu, đủ hai ý: ví nào là nạn nhân, và điều gì làm bạn tin (hoặc không tin) là có nhắm vào nạn nhân. Đừng chỉ chép lại số liệu."),
 ("p", "Nếu đã mở Solscan để tìm liên kết giữa hai ví, ghi bạn thấy gì, kể cả khi không thấy liên kết."),
 ("p", "Cột Kiểm tra: \"Thiếu\" là còn ô trống; \"Xem lại\" là nhãn không khớp với bốn câu trả lời; \"Đủ\" là xong."),
 ("h", "Lưu ý khi chấm"),
 ("p", "1. Có lãi không tự động là SANDWICH, và lỗ không tự động là KHÔNG. Sandwich thất bại vẫn là sandwich nếu đủ bằng chứng nhắm vào nạn nhân."),
 ("p", "2. Số liệu \"lãi/lỗ\" chưa trừ phí mạng và tip. Giá mua và giá bán lệch nhau khoảng 1% vì phí pool là bình thường, nên ở câu 2 chỉ so lệnh mua với lệnh mua."),
 ("p", "3. Số giao dịch của ví chỉ tính trong đoạn dữ liệu ngắn của ca (48 slot, khoảng 20 giây), không phải toàn bộ lịch sử."),
 ("h", "Được làm và không được làm"),
 ("p", "ĐƯỢC: bấm link Solscan để xem giao dịch, xem lịch sử ví và nguồn nạp tiền."),
 ("p", "KHÔNG: tra Jito Explorer hoặc xem giao dịch có chung bundle hay không. Dữ liệu này được dùng để kiểm tra riêng. Nếu lỡ thấy, ghi \"đã thấy bundle\" vào cột Ghi chú."),
 ("p", "KHÔNG: dựa vào nhãn có sẵn trên Solscan như \"MEV\", \"Sandwich\" hay \"Bot\". Hãy tự kết luận từ các giao dịch."),
 ("p", "KHÔNG: trao đổi với người chấm kia, xem file của họ, hoặc dùng AI hay script để chấm, để viết ghi chú hoặc để điền file. Nếu không, hệ số đồng thuận không còn giá trị."),
 ("h", "Quy trình"),
 ("p", "1. Cả hai người làm 5 ca ở sheet \"Chấm thử\", sau đó cùng thảo luận để hiểu quy tắc giống nhau. 5 ca này không tính vào kết quả."),
 ("p", "2. Nếu cần sửa quy tắc, báo Vĩ để sửa ngay lúc đó. Sau khi bắt đầu 60 ca chính thì không đổi quy tắc nữa."),
 ("p", "3. Mỗi người tự chấm 60 ca ở sheet \"Chấm chính\", khoảng 3-5 phút mỗi ca. Nên chia thành nhiều buổi."),
 ("p", "4. Nộp cả hai file rồi mới tính Cohen's kappa. Chỉ sau đó mới thảo luận các ca lệch nhau, và giữ nguyên bản nhãn gốc."),
 ("h", "Ví dụ từ bộ cũ (không có trong bộ này)"),
 ("t", "C036, câu 4: KHÔNG", "Hai chân cách 7 slot, có 38 giao dịch ở giữa. Ví W1 có 3/3 vòng có người mua xen giữa, nhưng thứ đi ngay sau chân trước là một lệnh bán và một lệnh bụi, rồi mới tới W3. Vì vậy chân trước không vào sát nạn nhân."),
 ("t", "C087, câu 2: CÓ", "W2 mua ở giá 99.89 nên không đạt. Nhưng W11, W12, W13 và W5 cũng mua ở giữa hai chân với giá từ 102.77 đến 117.87, nên câu 2 vẫn là \"Có\"."),
 ("t", "C101, câu 3 và 4", "Chân sau bán lại 73.7% nên câu 3 là \"Không rõ\". Hai chân cách 7 slot và ví chỉ có 1 vòng mua-bán, nên điểm (b) không đạt. Giữa chân trước và W2 chỉ có một giao dịch nên điểm (a) còn tùy W2 có phải nạn nhân không: W2 mua ở 99.95, không đạt câu 2. Người mua đạt câu 2 là W3 (100.34), không sát chân trước. Câu 4 là \"Không\", nhãn KHÔNG."),
]
COL = ["Mã ca", "Câu 1: cùng người?", "Câu 2: bị kẹp?", "Câu 3: đóng vị thế?", "Câu 4: nhắm nạn nhân?", "NHÃN", "Độ tin cậy (1-3)", "Ghi chú lý do (bắt buộc)", "Kiểm tra"]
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
        x = ws.cell(i, 1, cid); x.hyperlink = Hyperlink(ref=x.coordinate, location=f"'{det}'!A{r}"); x.font = Font(name=F, color="0563C1", underline="single"); ws.cell(i, 9, f'=IF(COUNTA(B{i}:H{i})<7,"Thiếu",IF(F{i}=IF(COUNTIF(B{i}:E{i},"Không")>0,"KHÔNG",IF(COUNTIF(B{i}:E{i},"Không rõ")>0,"KHÔNG CHẮC","SANDWICH")),"Đủ","Xem lại"))')
        for k in range(1, 10): ws.cell(i, k).border = BX; ws.cell(i, k).alignment = W
        for k in range(2, 10): ws.cell(i, k).font = Font(name=F)
        r = block(wd, r, cid, c, title, i)
    n = len(cases) + 1
    for rng, opt, msg in ((f"B2:E{n}", '"Có,Không,Không rõ"', "Chọn Có, Không hoặc Không rõ."), (f"F2:F{n}", '"SANDWICH,KHÔNG,KHÔNG CHẮC"', "Chọn một trong ba nhãn."), (f"G2:G{n}", '"1,2,3"', "1 = thấp, 2 = vừa, 3 = cao.")):
        dv = DataValidation(type="list", formula1=opt, allow_blank=True, showErrorMessage=True, error=msg, errorTitle="Giá trị không hợp lệ"); ws.add_data_validation(dv); dv.add(rng)
    ws.conditional_formatting.add(f"I2:I{n}", CellIsRule(operator="equal", formula=['"Đủ"'], fill=PatternFill("solid", bgColor="C6EFCE")))
    ws.conditional_formatting.add(f"I2:I{n}", CellIsRule(operator="equal", formula=['"Xem lại"'], fill=PatternFill("solid", bgColor="FFC7CE")))
    ws.freeze_panes = "B2"; wd.sheet_view.showGridLines = False
    for k, w in zip("ABCDEFGHIJK", (10, 9, 8, 14, 11, 18, 16, 16, 16, 11, 8)): wd.column_dimensions[k].width = w
order = list(range(len(D["cases"]))); random.Random("label-ids-v2").shuffle(order); P_, M_ = [], []
for i in order: (P_ if D["cases"][i]["split"] == "dev" else M_).append(i)
P_ = [(f"P{k:02d}", D["cases"][i]) for k, i in enumerate(P_, 1)]; M_ = [(f"N{k:02d}", D["cases"][i]) for k, i in enumerate(M_, 1)]
for who in (1, 2):
    wb = Workbook(); g = wb.active; g.title = "Hướng dẫn"; g.sheet_view.showGridLines = False; g.column_dimensions["A"].width = 34; g.column_dimensions["B"].width = 100
    g["A1"] = "Hướng dẫn chấm nhãn sandwich trên Solana"; g["A1"].font = Font(name=F, bold=True, size=16); g["A2"] = f"Phiên bản 2.1, 13/12/2026 (sửa ngưỡng lệnh bụi và cách đếm giao dịch ở giữa). File của người chấm {who}."; g["A2"].font = Font(name=F, color="7F7F7F")
    g["A3"] = "Họ tên người chấm:"; g["A3"].font = Font(name=F, bold=True); g["B3"].fill = CV; r = 5
    for k, *t in RULES:
        if k == "h": r += 1; g.cell(r, 1, t[0]).font = Font(name=F, bold=True, size=12, color="1F3A5F")
        elif k == "p": g.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2); c = g.cell(r, 1, t[0]); c.font = Font(name=F); c.alignment = W; g.row_dimensions[r].height = 15 * (1 + len(t[0]) // 125)
        else:
            a = g.cell(r, 1, t[0]); b = g.cell(r, 2, t[1]); a.font = Font(name=F, bold=True); b.font = Font(name=F); a.alignment = b.alignment = W; a.border = b.border = BX
            g.row_dimensions[r].height = 15 * max(1 + len(t[0]) // 32, sum(1 + len(q) // 95 for q in t[1].split("\n")))
        r += 1
    L = M_[:]; random.Random(f"order-v2-{who}").shuffle(L); sheet(wb, "Chấm thử", "Chi tiết thử", P_); sheet(wb, "Chấm chính", "Chi tiết chính", L); wb.save(OUT / f"cham_nhan_v2_nguoi_{who}.xlsx")
key = OUT.parent / "label_key_DO_NOT_SHARE.csv"
with open(key, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["case_id", "split", "stratum", "stratum_population", "range", "pool", "entry_sig"])
    for cid, c in P_ + M_: w.writerow([cid, c["split"], c["stratum"], D["population"][f"{c['split']}/{c['stratum']}"], c["range"], c["pool"], next(x["sig"] for x in c["rows"] if x["role"] == "entry")])
print(len(P_), len(M_), key)
