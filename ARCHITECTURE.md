# Thiết kế hệ điều tra khiếu nại Day 24

## 1. Luồng xử lý

CLI đọc từng case và tạo trace. Coordinator trong `workflow.py` xác nhận đơn và khách hàng, rồi chuyển lời khiếu nại tới luồng giao hàng hoặc thanh toán trong `investigation.py`. Các agent lấy chứng cứ và chính sách qua MCP. Verifier kiểm bản nháp trước khi CLI ghi kết quả.

## 2. Phạm vi tác nhân

| Tác nhân | Công cụ | Kết quả bàn giao |
|---|---|---|
| Coordinator | Điều phối nội bộ | Phân công theo case và loại khiếu nại |
| Order | get_order, get_order_items | Chủ đơn, trạng thái, dòng hàng, người bán và phí |
| Payment | get_payments | Giao dịch đã thu và số tiền |
| Shipment | get_shipment | Mốc bàn giao, ngày giao và hãng vận chuyển |
| Refund | get_refunds | Trạng thái và số tiền của yêu cầu hoàn |
| Policy | get_policy | Quy tắc áp dụng cho quyết định |
| Verifier | Kiểm tra cục bộ | Kết quả kiểm và mã quyết định |

## 3. Giao việc

Mỗi lượt giao việc mang cùng case_id, tên tool và order_id hoặc topic. Agent trả dữ liệu và ref sau khi gateway xác thực hợp đồng. Trace ghi task_assigned, tool_result_consumed, handoff và verification_completed. Các nhánh chạy tuần tự và kết thúc sau số lần truy vấn hữu hạn.

## 4. Vòng đời chứng cứ

Danh sách ref được tạo mới cho từng case. Mỗi ref gắn với một lời gọi đã trả dữ liệu trong trace. Mã đơn và khách hàng phải khớp đầu vào. ID dòng hàng, giao dịch và vận đơn lấy từ các bản ghi tương ứng. Khi các mốc giao hàng khác nhau, agent tra chính sách data_sources và lưu quyết định vào data_conflicts.

## 5. Xử lý lỗi

Gateway giới hạn 60 giây mỗi lần thử, tối đa 3 lần tính cả lần đầu. Lỗi tạm thời được thử lại với thời gian chờ tăng dần và jitter. Cache phân biệt case, tool và đối số. Nếu gateway báo lỗi cuối cùng, CLI ghi fallback và tiếp tục case kế tiếp. Nếu thiếu chứng cứ nghiệp vụ, coordinator bàn giao cho verifier để đưa case vào diện điều tra, với confidence thấp và tiền hoàn bằng 0.

## 6. Kiểm chứng

Verifier kiểm schema, case_id, nguồn của ref, tổng các dòng hoàn tiền và sự nhất quán giữa trạng thái, hành động và số tiền. Các agent ràng buộc phạm vi thực thể khi lấy dữ liệu. Bản nháp vi phạm điều kiện kiểm được hạ xuống insufficient_evidence.

## 7. Tái lập

Chạy trên CPU, một case mỗi lượt, dùng luật Python. Cài dependency theo pyproject.toml bằng `pip install -e ".[dev]"`. Chạy `day24 mock-server` rồi `day24 run --note dev` và `day24 validate`. Ba mức lỗi của thí nghiệm là 0, 0.05 và 0.2. Ghi số thực đo vì server tạo lỗi ngẫu nhiên. Lần final dùng server khỏe, sau đó chạy package và verify.
Môi trường đo trên Windows dùng Python 3.14.10, mcp 2.3.0, httpx2 2.18.1, jsonschema 4.26.0 và pytest 8.4.2. Mỗi mức lỗi dùng một tiến trình mock-server mới với độ trễ tiêm 0 ms. CLI dùng seed mặc định ngẫu nhiên cho lỗi và jitter.
