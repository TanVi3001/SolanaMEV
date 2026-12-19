# Hướng dẫn gán nhãn (54 mục)

Mỗi dòng là một cặp giao dịch của cùng một ví (`suspect_wallet`) trong cùng một pool: một giao dịch đầu
(`tx_first`) và một giao dịch cuối (`tx_last`), cùng tối đa ba giao dịch của ví khác nằm giữa (`tx_middle_*`).
Mở từng link trên Solscan và trả lời: **đây có phải là một vụ sandwich không?**

Làm độc lập: không bàn với người kia, không xem file của người kia, không tra kết quả của công cụ khác.

## Ghi nhãn ở cột `label`
- `sandwich`: ví mua trước giao dịch của người khác cùng chiều, rồi bán lại ngay sau đó; giao dịch ở giữa bị
  giá xấu hơn vì lệnh đầu; lệnh cuối chốt lời (hoặc gần hoà) với cùng lượng token đã mua.
- `not`: thứ tự hoặc chiều không khớp, giao dịch ở giữa không bị ảnh hưởng (khác pool, ngược chiều, quá nhỏ),
  hoặc trông như giao dịch bình thường/arbitrage/market making trùng thời điểm.
- `unsure`: không đủ thông tin để quyết định. Ghi lý do ở cột `note`.

## Cần xem
1. Slot và vị trí trong block (Solscan: "Block" và thứ tự giao dịch). Đầu – giữa – cuối có đúng thứ tự không,
   cách nhau gần hay xa?
2. Chiều giao dịch: lệnh đầu và giao dịch ở giữa có cùng mua (hoặc cùng bán) token này không? Lệnh cuối có
   ngược chiều không?
3. Lượng token: lệnh cuối có bán lại gần hết lượng đã mua ở lệnh đầu không?
4. Kết quả: ví có lời sau phí không (so SOL vào/ra)?
5. Dấu hiệu khác (ghi vào `note` nếu thấy): cùng Jito bundle, tip cho Jito, ví/chương trình là bot đã biết.

Không cần điền gì khác. Thời gian ước tính 2–3 phút mỗi mục.
