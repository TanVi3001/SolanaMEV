# SolanaMEV

GitHub repository: [TanVi3001/SolanaMEV](https://github.com/TanVi3001/SolanaMEV).

## Repository map

- The task tree mirrors the Notion tracker: [task index](tasks/README.md), [M1 outputs](tasks/M1/README.md), and milestone folders M2–M7 plus supplementary checks S.
- Project scope and research boundaries: [PROJECT_BRIEF.md](PROJECT_BRIEF.md).
- Repository working rules: [AGENTS.md](AGENTS.md).
- Source and runtime implementation: research/solana/.
- Large raw data, Parquet, local cache, and container images stay outside Git.

## Hướng nghiên cứu hiện tại

Project chuyển trọng tâm sang nghiên cứu MEV trên Solana. Bản đánh giá proposal đã hoàn tất ngày 02/11/2026; chưa bắt đầu triển khai detector, causal study hay replay engine.

- Paper gốc được giữ trong thư mục Paper bên ngoài repository; không commit vào repo này.
- Bản đánh giá proposal: [proposal assessment](research/solana/proposal-assessment-2026-11-02.md)
- Bài thực hành đọc một transaction Solana: [day 02](research/solana/learning/day02/solana_day02_transaction_analysis.md)
- Môi trường chạy Apptainer và hướng dẫn tái lập: [SolMEV environment](research/solana/environment/README.md)

## Điểm xuất phát được đề xuất

Bắt đầu bằng một feasibility gate khoảng hai tuần cho dữ liệu BAM và adoption theo validator/epoch. Trước khi mở rộng sang causal study, cần kiểm tra coverage lịch sử, thời điểm treatment, mapping leader sang block thực tế, chất lượng metadata, quyền sử dụng dữ liệu, khả năng tạo control group và cỡ mẫu/MDE.

Proposal ban đầu gộp nhiều câu hỏi: đo sandwich/sniping, phân tích bot, ước lượng tác động protocol và mô phỏng mitigation. Bản đánh giá khuyến nghị thu hẹp trước; leader schedule không tự tạo ra phân bổ ngẫu nhiên và on-chain wallet cluster không chứng minh danh tính operator. Chưa có căn cứ để tuyên bố novelty hoặc kết luận causal effect.

## Ranh giới bằng chứng

Bài thực hành day 02 đọc một giao dịch game Solana đã finalized. Nó không phải candidate MEV, nhãn sandwich hay ground truth. Không có reviewer độc lập hoặc nhãn mù đôi được ghi nhận cho hướng Solana.

## Repo Ethereum cũ

Repo Ethereum đã được lưu trên GitHub tại [TanVi3001/sandwich-verification](https://github.com/TanVi3001/sandwich-verification) trước khi xóa checkout cục bộ. Các file nghiên cứu Solana cần tiếp tục dùng nằm trong thư mục research/solana này. Paper gốc vẫn được giữ ở thư mục Paper bên ngoài.
