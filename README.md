# Xanh Story Quality — PoC Đánh giá & Hỗ trợ Cải thiện Nội dung Nông sản AI (CO4029)

Ứng dụng PoC hoàn chỉnh cho Đồ án Chuyên ngành (CO4029), triển khai kiến trúc kiểm định đa chiều (D1–D4), cây phân loại lỗi (Failure Taxonomy), truy vết bằng chứng (Anchor Validator), cơ chế gợi ý bám bằng chứng (Bảng 27), đo phản hồi ngầm (Edit Ratio + Active Review Seconds), và giao diện web 3 cột theo phong cách NotebookLM.

## 1. Kiến trúc thư mục

```text
xanh-market-dacn/
├── main.py                       # Điểm chạy ứng dụng web (http://127.0.0.1:8000)
├── config/
│   ├── config.yaml               # Cấu hình LM Studio (qwen3-8b), ngưỡng anchor, retry
│   ├── tone_rules.yaml           # Bộ quy tắc cảnh báo văn phong / quảng cáo (D3)
│   └── checklists/               # Checklist D2 theo từng loại nông sản (NFR5)
├── src/aqp/                      # Lõi pipeline kiểm định (100% tách biệt UI)
│   ├── schemas.py                # Hợp đồng dữ liệu Pydantic v2 (Enum & Model)
│   ├── config.py                 # Nạp cấu hình YAML/.env/Prompt
│   ├── llm.py                    # Wrapper OpenAI SDK -> LM Studio (json_schema, retry 3 lần)
│   ├── normalize.py              # Chuẩn hóa đầu vào, SHA-256, đọc .docx/.pdf/.xlsx/.json/.csv/.txt
│   ├── claims.py                 # Tách luận điểm nguyên tử + span chính xác
│   ├── retrieve.py               # Định dạng ngữ cảnh bằng chứng
│   ├── verify.py                 # Đối chiếu 2 tầng: quy tắc tất định + LLM-as-a-Judge
│   ├── anchors.py                # Xác thực trích dẫn bằng code (NFR4)
│   ├── completeness.py           # Kiểm tra checklist D2 + nhắc ảnh FR6
│   ├── tone.py                   # Cảnh báo văn phong D3 + thuật ngữ kỹ thuật FR7
│   ├── diagnose.py               # Ánh xạ mã lỗi ERR_* (Bảng 23) & cờ Cần rà soát
│   ├── recommend.py              # Sinh gợi ý bám evidence (Bảng 27, Mục 5.6.3)
│   ├── editmetrics.py            # Tính Edit Ratio (Công thức 4) và diff cấp từ
│   ├── pipeline.py               # Điều phối luồng & xử lý ngoại lệ (Bảng 26)
│   ├── storage.py                # SQLite bất biến & xuất JSON/CSV (UC-04)
│   └── prompts/                  # Các prompt có đánh phiên bản (.v1.md)
├── app/
│   ├── server.py                 # FastAPI RESTful API (NFR6) + phục vụ giao diện
│   └── static/                   # Giao diện NotebookLM (Sáng mặc định + nút chuyển Tối)
├── benchmark/cases/case_001/     # Ca mẫu kiểm thử tổng hợp (UC-01 AC1)
└── tests/test_aqp_core.py        # Bộ kiểm thử đơn vị (pytest)
```

## 2. Thiết lập môi trường (Windows / Python 3.11+)

### Bước 1: Bật LM Studio với model `qwen3-8b`
1. Mở **LM Studio** → tải/nạp model `qwen3-8b` (GGUF Q4_K_M).
2. Vào tab **Developer** → bật **Local Server** tại cổng mặc định `http://localhost:1234`.
3. Kiểm tra tên định danh model trong tab Developer khớp với `model: "qwen3-8b"` trong `config/config.yaml` (nếu tên định danh khác, sửa tại `config/config.yaml` hoặc `.env`).

### Bước 2: Cài đặt thư viện Python
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

### Bước 3: Chạy ứng dụng
```powershell
python main.py
```
Mở trình duyệt tại **http://127.0.0.1:8000**:
1. Đăng ký tài khoản cục bộ và đăng nhập.
2. Bấm **Nạp ca mẫu Benchmark** hoặc **+ Tạo bài viết mới**.
3. Cột trái: tải tệp bằng chứng (`.docx`, `.pdf`, `.xlsx`, `.json`, `.csv`, `.txt`) hoặc dán văn bản/JSON.
4. Cột giữa: dán nội dung bài viết AI.
5. Cột phải: bấm **Đánh giá**.
6. Sau khi đánh giá xong, đồng hồ đo thời gian rà soát (`active_review_seconds`) tự động chạy (tự tạm dừng khi chuyển tab). Di chuột vào nút số mờ cuối mỗi luận điểm để chọn **Xem chi tiết** hoặc **Xem gợi ý chỉnh sửa** (có **Chấp nhận chỉnh sửa** / **Sửa & Áp dụng** / **Bỏ qua**).
7. Bấm **Lưu bản hiệu đính** để tính `Edit Ratio (%)`, sau đó có thể **Đánh giá lại** hoặc **Xuất JSON / CSV**.

## 3. Chạy kiểm thử đơn vị
```powershell
pytest -q
```
