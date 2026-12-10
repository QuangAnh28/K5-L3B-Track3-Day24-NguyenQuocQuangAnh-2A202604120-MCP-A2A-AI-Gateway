# Báo cáo Day 24 · Track 3 · Nguyễn Quốc Quang Anh · 2A202604120

Fork: https://github.com/QuangAnh28/K5-L3B-Track3-Day24-NguyenQuocQuangAnh-2A202604120-MCP-A2A-AI-Gateway

## 0. Dự đoán (viết và commit TRƯỚC khi chạy thí nghiệm)


| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Vì sao |
|---|---|---|---|
| `fault=0` | 0 | 0 | Server khỏe, không tiêm lỗi. |
| `fault=0.05` | khoảng 21 | 0 | Với khoảng 400 truy vấn độc lập và tối đa 3 lần thử, số retry kỳ vọng là 400 × (0,05 + 0,05²), số truy vấn hết lượt khoảng 0,05. |
| `fault=0.2` | khoảng 96 | khoảng 3 | Cùng giả định, 400 × (0,2 + 0,2²) = 96 retry và 400 × 0,2³ = 3,2 truy vấn hết lượt. Ước lượng xem các lỗi cuối nằm ở các case khác nhau. |
