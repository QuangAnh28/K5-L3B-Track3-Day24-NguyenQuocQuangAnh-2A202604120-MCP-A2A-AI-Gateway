# Báo cáo Day 24 · Track 3 · Nguyễn Quốc Quang Anh · 2A202604120

Fork: https://github.com/QuangAnh28/K5-L3B-Track3-Day24-NguyenQuocQuangAnh-2A202604120-MCP-A2A-AI-Gateway

## 0. Dự đoán (viết và commit TRƯỚC khi chạy thí nghiệm)

Commit dự đoán: ab48630

| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Vì sao |
|---|---|---|---|
| `fault=0` | 0 | 0 | Server khỏe, không tiêm lỗi. |
| `fault=0.05` | khoảng 21 | 0 | Với khoảng 400 truy vấn độc lập và tối đa 3 lần thử, số retry kỳ vọng là 400 × (0,05 + 0,05²), số truy vấn hết lượt khoảng 0,05. |
| `fault=0.2` | khoảng 96 | khoảng 3 | Cùng giả định, 400 × (0,2 + 0,2²) = 96 retry và 400 × 0,2³ = 3,2 truy vấn hết lượt. Ước lượng xem các lỗi cuối nằm ở các case khác nhau. |

Ở mức 0%, dự đoán đúng cả hai chỉ số. Ở mức 5%, đo được 19 retry và 0 case fallback, so với dự đoán 21 và 0. Ở mức 20%, đo được 81 retry và 3 case fallback, so với dự đoán 96 và 3. Ước lượng ban đầu dùng khoảng 400 truy vấn. Lần chạy 0% thực hiện 416 truy vấn. Việc tiêm lỗi ngẫu nhiên và việc dừng một case khi đã hết lượt thử làm thay đổi số truy vấn thực hiện.

## 1. Thí nghiệm độ bền

Bảng dưới lấy từ ba lần đo lại sau khi cố định LF cho workflow.py. Trước đó, bản Windows dùng CRLF và bản Git dùng LF nên có mã băm khác nhau. Logic xử lý giữ nguyên. Lịch sử đo cũ vẫn có trong results/runs.csv với mã 996184a1b855.

| `note` | `workflow_sha` | `requests` | `server_calls` | `retries` | `failures` | `fallback_cases` |
|---|---|---|---|---|---|---|
| `fault=0` | 35a6c60e5d53 | 416 | 416 | 0 | 0 | 0 |
| `fault=0.05` | 35a6c60e5d53 | 416 | 435 | 19 | 0 | 0 |
| `fault=0.2` | 35a6c60e5d53 | 412 | 493 | 81 | 3 | 3 |

Ở mức 5%, gateway thực hiện 19 retry trên 416 truy vấn, với 0 truy vấn hết lượt. Ở mức 20%, có 81 retry trên 412 truy vấn và 3 truy vấn vẫn lỗi sau ba lần thử. Cả ba lần đo đều có 0 cache hit. Chênh lệch giữa server_calls và requests do thử lại lần lượt là 0, 19 và 81 ở mức lỗi 0%, 5% và 20%.

Ở mức 20%, các case phải fallback gồm `L3A_MOCK_001`, `L3A_MOCK_025`, `L3A_MOCK_073`. CLI chuyển các case này sang insufficient_evidence, yêu cầu điều tra thủ công và đề nghị hoàn 0 BRL.

## 2. Naive so với resilient (`day24 simulate`)

~~~text
scenario           naive   calls | resilient calls retry dedup llm           detail
-----------------------------------------------------------------------------------
happy_path         OK          4 | OK            4     0     0 -
transient_timeout  CRASH       2 | OK            3     1     0 -             naive: TimeoutError: MCP tool get_payments timed out
server_503_twice   CRASH       1 | OK            4     2     0 -             naive: RuntimeError: MCP tool get_order failed: 503 service unavailable
hung_call          OK          2 | OK            3     1     0 -
full_outage        CRASH       2 | FALLBACK      4     2     0 -             transient -> insufficient_evidence
not_found          CRASH       1 | FALLBACK      1     0     0 -             not_found -> insufficient_evidence
bad_response       CRASH       2 | FALLBACK      2     0     0 -             invalid_response -> insufficient_evidence
duplicate_calls    OK          5 | OK            2     0     3 -
llm_primary_down   CRASH       1 | OK            1     0     0 secondary     naive: LLMError: overloaded
llm_bad_json       CRASH       1 | OK            1     0     0 secondary     naive: ValueError: no JSON object in response
llm_all_down       CRASH       1 | FALLBACK      1     0     0 rule_fallback LLM down -> rule
~~~

Trong kịch bản `duplicate_calls`, client naive gửi 5 lượt tới server. Gateway gửi 2 lượt, phục vụ 3 yêu cầu trùng bằng cache theo case, tool và đối số.

## 3. Phân tích 3 case

Ba case dưới đây dùng kết quả và chứng cứ của lần chạy `final` trên server có mức lỗi 0%.

### 3.1 Một case `insufficient_evidence`

L3A_MOCK_007 (final). Khách báo đã trả tiền nhưng chưa được phản hồi. Order-agent tra get_order (ev_MOCK_MsUdPaFI84pU9na3vr2D3brJssA3ve70) và không xác nhận được đơn. Verifier chuyển điều tra thủ công, confidence 0,20 và hoàn 0 BRL. Lời khách chưa đủ để quyết định giao dịch nào cần hoàn.

### 3.2 Một case có `data_conflicts`

L3A_MOCK_021 (final). Khách báo giao trễ 22 ngày. Mốc giao trên đơn (ev_MOCK_IofIbrLHHD_NWVp5KYZK-637aJg4gCu9) lệch với tracking (ev_MOCK_Y3XF1rFsz9f1nmJ6wtS_yKZcaRpDAP0F). Policy-agent tra data_sources (ev_MOCK_Y5vSVq3EnQcymM5ZhMietCbDUnyPzdYN) và chọn tracking. Theo mốc bàn giao và hạn giao cho hãng, trách nhiệm thuộc hãng vận chuyển. Hoàn phí vận chuyển 14,10 BRL theo late_delivery (ev_MOCK_pKn2SzHVaB0GglvZNIwP_pIHZEbkOQGQ), confidence 0,93.

### 3.3 Một case bạn làm sai hoặc không chắc

L3A_MOCK_005 (final). Khách báo hàng hết nhưng đã bị trừ tiền. Order-agent xác nhận trạng thái đơn (ev_MOCK_-CTpw4ni0xdVwNb8Z4hOJblCaI5Unn2D) và danh sách item rỗng (ev_MOCK_3xpiRdq4DYZzwOEio3s3GeDVXolhMi6U). Payment-agent xác nhận khoản thu (ev_MOCK_nFcIgqom3VjwWFupmr_85fvkP93bqLzX); refund-agent kiểm tra yêu cầu hoàn (ev_MOCK_4eujipPSDoPMGKETUVCIMjccMdI2CyBs). Policy refund (ev_MOCK_XbmW23XIoTHBlxGNV1qKLUbg0PnBE8rn) hỗ trợ hoàn 245,66 BRL. Workflow có confidence 0,93 cho kết luận chính. Phần quy trách nhiệm seller còn thiếu định danh người bán; cần thêm dữ liệu phân bổ hàng để xác nhận bên chịu trách nhiệm.

## 4. Giới hạn

Bốn đặc điểm của môi trường **mô phỏng** giới hạn cách diễn giải kết quả.

| Phần mô phỏng | Hệ quả cho kết luận |
|---|---|
| Dữ liệu theo cấu trúc Olist, có tình huống được tiêm thêm | Tần suất lỗi trong 100 case không ước lượng được tỷ lệ lỗi thật của Olist. |
| Lời khiếu nại sinh từ mẫu câu | Phân luồng theo từ khóa tiếng Anh có thể bỏ sót khách dùng tiếng lóng hoặc mô tả nhiều vấn đề. |
| Gateway chạy local, lỗi tiêm ngẫu nhiên theo `--fault-rate` | Retry ở lỗi ngẫu nhiên độc lập chưa đo được hậu quả khi một dịch vụ mất kết nối liên tục. |
| Chấm bằng scorer so với đáp án có sẵn | Điểm scorer không đo thời gian khách thực nhận tiền hay sự hài lòng sau xử lý. |

## 5. Ghi nhận hỗ trợ

Tôi sử dụng Codex (OpenAI) để phân tích đề, triển khai workflow điều tra khiếu nại và hai bài bonus MCP Apps, AG-UI. Codex cũng hỗ trợ lập dự đoán trước thí nghiệm, chạy kiểm thử, chụp ảnh demo, soạn báo cáo và đối chiếu số liệu với `results/runs.csv`. Các số đo ở mục 1 lấy từ những lần chạy workflow; bảng ở mục 2 lấy từ lệnh `day24 simulate`.

Tài liệu tham khảo chính gồm `README.md` và `docs/GUIDE.md` cho luồng xử lý case, `docs/mock-server.md` và `docs/resilience.md` cho cách lấy chứng cứ và xử lý lỗi. Phần bonus dựa trên hai đề trong `docs/advanced/`. Khi chuẩn bị bài nộp, tôi dùng `RULES.md`, `RUBRIC.md` và `SUBMISSION.md` để đối chiếu quy định, tiêu chí chấm và danh sách tệp cần nộp.

Về trao đổi với Coach, Coach đã cho phép sử dụng AI trong bài lab này.

## 6. Bonus

**MCP Apps.** Ảnh demo ghi lại phiên duyệt trước khi chuẩn hóa LF. Host local đã mở ba hồ sơ L3A_MOCK_007, L3A_MOCK_005 và L3A_MOCK_021 qua MCP. Trong hồ sơ 021, ngày giao giữa order và shipment khác nhau. Người duyệt có thể xem từng ref cùng agent đã sử dụng, kiểm tra khoản hoàn 14,10 BRL và đánh dấu DATA_CONFLICT. Demo đã ghi cờ này vào review/flags.jsonl. Test client in-process kiểm metadata, HTML resource, ref thiếu liên kết, tham số sai và việc đánh dấu hai lần.

![Hồ sơ 021 với chứng cứ, timeline và xác nhận đánh dấu](../../advanced/screenshots/case-review.png)

**AG-UI.** Ở mức lỗi 5%, phiên điều tra L3A_MOCK_021 ghi nhận 5 lời gọi MCP. Một lời gọi get_policy phải retry 1 lần. Phiên kết thúc với late_delivery_logistics, đề xuất hoàn 14,10 BRL. Khi hỏi “Ai chịu trách nhiệm?”, chat trả lời logistics_provider từ output của phiên. Test áp dụng các delta và kiểm các chuỗi sự kiện tool, step, tin nhắn, cùng sự kiện kết thúc khi solver gặp lỗi.

![Phiên AG-UI ở mức lỗi 5% với một retry, timeline và chat](../../advanced/screenshots/ag-ui.png)

[Hướng dẫn chạy hai demo và kiểm thử](../../advanced/README.md)
