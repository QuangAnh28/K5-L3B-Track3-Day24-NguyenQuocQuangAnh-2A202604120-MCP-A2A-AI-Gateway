# Duyệt kết quả và điều tra trực tiếp

Chạy các lệnh từ thư mục gốc repo trong môi trường Python của lab. MCP Apps đọc kết quả của lần chạy chính trong `outputs/` và `traces/trace.jsonl`. AG-UI cần bộ input đã tải, dữ liệu mock đã dựng và key trong `.env`.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,advanced]"
```

**Terminal 1** mở Evidence Gateway riêng cho demo với xác suất tiêm lỗi 5%.

```powershell
.\.venv\Scripts\day24.exe mock-server --port 18865 --fault-rate 0.05 --audit mock-data/bonus-audit.jsonl
```

**Terminal 2** mở host local. Dùng một tiến trình web để bộ nhớ phiên chat và bộ ghi cờ dùng chung trong tiến trình đó.

```powershell
$env:MCP_ENDPOINT = "http://127.0.0.1:18865/mcp"
.\.venv\Scripts\python.exe -m uvicorn advanced.web:app --host 127.0.0.1 --port 18866
```

## MCP Apps

Mở [Duyệt kết quả](http://127.0.0.1:18866/). Chọn lần lượt 007, 005 và 021. Xem các ref, agent đã dùng chúng, timeline, số tiền và xung đột nguồn. Trong hồ sơ 021, chọn `DATA_CONFLICT` rồi nhấn **Đánh dấu hồ sơ**. Cặp hồ sơ và lý do chỉ xuất hiện một lần trong `review/flags.jsonl`. Các hồ sơ có độ tin cậy thấp, hoàn tiền lớn hoặc xung đột giữa tracking và đơn hàng đều có thể chuyển sang bước duyệt này.

Host đọc HTML của resource qua MCP Client và nhúng vào iframe sandbox. Iframe nhận tool result sau khi hoàn tất ui/initialize. Nút đánh dấu gọi tool qua postMessage. Chỉ dữ liệu duyệt và sự kiện quan sát được đi qua kênh iframe. File cấu hình, key và nội dung suy luận nằm ngoài dữ liệu trả về. Tách server duyệt khỏi gateway cho phép duyệt lại hồ sơ khi gateway đã dừng.

Để kết nối với một MCP Apps host khác, dùng stdio với executable là Python của venv, đối số `-m advanced.review`, thư mục chạy là gốc repo. Server cung cấp `list_cases`, `review_case`, `list_flagged` và tool dành cho UI `flag_case`.

## AG-UI

Mở [Điều tra trực tiếp](http://127.0.0.1:18866/live), nhập mã hồ sơ và bấm **Điều tra**. Mỗi lời gọi hiển thị số retry thực đo. Do lỗi được tiêm ngẫu nhiên, một lượt có thể kết thúc với 0 retry. Sau khi có kết quả, thử hỏi “Ai chịu trách nhiệm?”, “Hoàn bao nhiêu?” hoặc “Bằng chứng nào?”.

Backend chạy solve_case với gateway và trace writer có lớp quan sát. Mỗi lượt điều tra gửi snapshot khởi đầu. Delta cập nhật timeline, output và trạng thái trong cùng phiên. Snapshot thích hợp khi mở lại giao diện hoặc mất chuỗi delta. Kết quả tool gửi ref, domain, trạng thái và số retry để UI đối chiếu truy vấn mà không cần nhận toàn bộ bản ghi khách hàng. Đóng kết nối SSE sẽ hủy tác vụ đang chạy và đóng kết nối MCP. Trace của demo ghi vào `traces/agui-trace.jsonl`. Chat đọc output theo threadId trong bộ nhớ của tiến trình web.

## Kiểm thử và ảnh demo

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests advanced
```

Test MCP dùng client in-process và thư mục tạm. Test AG-UI chạy solver thật với mock gateway, kiểm thứ tự sự kiện, áp dụng state delta, hỏi tiếp và thử solver phát sinh lỗi. Để chụp lại hai ảnh tương tác bằng Edge khi cả hai server đang chạy:

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m advanced.demo
```

Ảnh được lưu vào `advanced/screenshots/`.
