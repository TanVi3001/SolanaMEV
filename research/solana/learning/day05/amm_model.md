# Bài A — Mô hình AMM đơn giản

> **Phạm vi:** Đây là **ví dụ giả lập, không phí** (không tính phí swap, phí mạng hay phí ưu tiên). Mô hình sử dụng một pool AMM kiểu *constant product* với hai token X và Y. Các phép tính không phải kết quả của một giao dịch Solana thực tế.

## 1. Công thức và ý nghĩa

Trong mô hình AMM *constant product*:

\[
x \times y = k
\]

- **\(x\)**: lượng token **X** đang có trong quỹ dự trữ (*reserve*) của pool.
- **\(y\)**: lượng token **Y** đang có trong quỹ dự trữ của pool.
- **\(k\)**: tích hai lượng dự trữ, được giữ không đổi qua một swap lý tưởng **không phí**, khi không có hành động thêm/rút thanh khoản.

Nếu người dùng đưa \(\Delta x\) token X vào pool để đổi lấy Y, ta có:

\[
x' = x + \Delta x, \qquad y' = \frac{k}{x'}, \qquad \Delta y = y - y'
\]

Trong đó \(\Delta y\) là lượng Y người dùng nhận được.

## 2. Ví dụ: pool 100 X / 100 Y, swap 10 X

**Trạng thái ban đầu:**

\[
x_0=100,\quad y_0=100,\quad k=100\times100=10\,000
\]

Người dùng gửi **10 X** vào pool:

\[
x_1=100+10=110
\]

Lượng Y còn lại sau swap:

\[
y_1=\frac{10\,000}{110}\approx90{,}909091
\]

Lượng Y trả cho người dùng:

\[
\Delta y_1=100-90{,}909091\approx\boxed{9{,}090909\ \text{Y}}
\]

**Kết quả:** Người dùng đưa 10 X và nhận khoảng **9,090909 Y**. Pool còn **110 X / 90,909091 Y**.

## 3. So sánh thứ tự giao dịch: V đứng đầu và có swap 10 X trước V

**Giả định so sánh:**

- **V** (*victim*, chỉ là nhãn mô phỏng): giao dịch đổi **10 X lấy Y**.
- **P**: một giao dịch khác cũng đổi **10 X lấy Y**, được đặt **trước V** ở kịch bản thứ hai.
- Cả hai kịch bản xuất phát từ **cùng trạng thái pool ban đầu 100 X / 100 Y**; không có giao dịch khác, không có phí và không thêm/rút thanh khoản.

### Kịch bản A — V đứng đầu

V trực tiếp swap trên pool 100 X / 100 Y:

\[
Y_{V,A}=100-\frac{10\,000}{110}\approx\boxed{9{,}090909\ \text{Y}}
\]

Pool sau V: **110 X / 90,909091 Y**.

### Kịch bản B — Có P swap 10 X trước V

**Bước 1 — P swap 10 X:**

\[
x_P=110,\qquad y_P=\frac{10\,000}{110}\approx90{,}909091
\]

**Bước 2 — V swap 10 X trên trạng thái mới:**

\[
x_{V,B}=110+10=120,\qquad y_{V,B}=\frac{10\,000}{120}\approx83{,}333333
\]

Y mà **riêng V** nhận:

\[
Y_{V,B}=\frac{10\,000}{110}-\frac{10\,000}{120}
\approx\boxed{7{,}575758\ \text{Y}}
\]

Pool sau cả P và V: **120 X / 83,333333 Y**.

### Bảng đối chiếu

| Tiêu chí | A: V đứng đầu | B: P swap 10 X trước V |
|---|---:|---:|
| Dự trữ trước khi V swap (X / Y) | 100 / 100 | 110 / 90,909091 |
| X do V đưa vào | 10 X | 10 X |
| Y mà V nhận | **9,090909 Y** | **7,575758 Y** |
| Tỷ lệ Y nhận trên 1 X của V | 0,909091 | 0,757576 |

**Chênh lệch của V:**

\[
9{,}090909-7{,}575758\approx\boxed{1{,}515152\ \text{Y}}
\]

Tính theo lượng Y V nhận khi đứng đầu:

\[
\frac{1{,}515152}{9{,}090909}\times100\%\approx\boxed{16{,}67\%}
\]

**Nhận xét:** Cùng đổi 10 X, V nhận **ít hơn khoảng 1,515152 Y (16,67%)** nếu có một giao dịch mua Y bằng 10 X trước đó. Nguyên nhân là swap trước đã thay đổi lượng dự trữ X/Y và vì vậy làm thay đổi tỷ giá thực hiện của V. **Chỉ riêng sự thay đổi này chưa chứng minh có sandwich attack hay ý đồ thao túng**; cần thêm dữ liệu về giao dịch trước/sau và quan hệ giữa chúng.

## 4. Hai hạn chế của mô hình

1. **Đơn giản hóa cấu trúc pool:** Chỉ xét một pool hai token với công thức constant-product và thanh khoản cố định ngoài các swap. Các DEX/pool Solana thực tế có thể sử dụng concentrated liquidity (CLMM), định tuyến qua nhiều pool hoặc cơ chế định giá khác.
2. **Không mô phỏng đầy đủ điều kiện thực thi on-chain:** Bỏ qua phí, các ràng buộc `minimum amount out`/slippage, giao dịch lỗi và cơ chế sắp xếp giao dịch. Vì vậy kết quả số học không xác nhận rằng các giao dịch sẽ được thực thi theo đúng chuỗi mô phỏng, cũng không đủ kết luận về MEV.

**Kết luận:** Trong AMM constant-product, **thứ tự swap ảnh hưởng trực tiếp tới số token đầu ra**. Đây là minh họa cơ chế price impact, không phải bằng chứng thực nghiệm về một cuộc tấn công trên Solana.
