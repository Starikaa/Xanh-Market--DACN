# Xanh Story Quality — Trợ lý Kiểm định & Hỗ trợ Hiệu đính Nội dung Nông sản AI (CO4029)

Ứng dụng PoC cho Đồ án Chuyên ngành (**CO4029** — Trường Đại học Bách Khoa, ĐHQG-HCM), triển khai kiến trúc kiểm định chất lượng đa chiều (**D1–D4**), cây phân loại lỗi (**Failure Taxonomy**), xác thực trích dẫn bằng chứng bằng code (**Anchor Validator**), quy trình hiệu đính tuần tự 3 bước bám bằng chứng, đo phản hồi ngầm (**Edit Ratio** & **Active Review Seconds**), và giao diện web 3 cột có thể thay đổi kích thước theo phong cách NotebookLM.

---

## 1. Kiến trúc thư mục

```text
xanh-market-dacn-v4/
├── .gitignore                        # Bỏ qua .venv, .idea, .env, data/, __pycache__
├── README.md                         # Tài liệu hướng dẫn dự án (hiển thị trang chủ GitHub)
└── xanh-market-dacn/                 # Thư mục mã nguồn chính của ứng dụng
    ├── main.py                       # Điểm khởi chạy ứng dụng web (http://127.0.0.1:8000)
    ├── pyproject.toml                # Khai báo gói Python và cấu hình pytest
    ├── requirements.txt              # Danh sách thư viện phụ thuộc
    ├── .env.example                  # Mẫu biến môi trường chọn provider/model LLM
    ├── README.md                     # Bản sao hướng dẫn trong thư mục mã nguồn
    ├── app/
    │   ├── __init__.py
    │   ├── server.py                 # FastAPI RESTful API (NFR6) & phục vụ giao diện web
    │   └── static/                   # Giao diện web 3 cột theo phong cách NotebookLM
    │       ├── index.html            # Giao diện Đăng nhập, Danh sách bài viết & Không gian 3 cột
    │       ├── styles.css            # Hệ thống giao diện Sáng / Tối & thanh kéo giãn cột
    │       └── app.js                # Logic tương tác, đồng hồ đo thời gian rà soát & luồng 3 bước
    ├── config/
    │   ├── config.yaml               # Cấu hình provider/model LLM, ngưỡng anchor, retry, trọng số
    │   ├── tone_rules.yaml           # Bộ quy tắc cảnh báo ngôn ngữ phóng đại / quảng cáo (D3)
    │   └── checklists/               # Checklist D2 cấu hình theo từng nhóm nông sản (NFR5)
    │       ├── fresh_produce.yaml    # Rau củ tươi
    │       ├── specialty_fruit.yaml  # Trái cây đặc sản
    │       └── processed.yaml        # Nông sản chế biến
    ├── src/aqp/                      # Lõi pipeline kiểm định (tách biệt hoàn toàn khỏi giao diện)
    │   ├── __init__.py
    │   ├── schemas.py                # Hợp đồng dữ liệu Pydantic v2 (Enum & Model)
    │   ├── config.py                 # Nạp cấu hình YAML, .env, checklist và prompt
    │   ├── llm.py                    # Wrapper OpenAI SDK cho Ollama/LM Studio (json_schema, retry 3 lần)
    │   ├── normalize.py              # Chuẩn hóa đầu vào, SHA-256, trải phẳng JSON & đọc .docx/.pdf/.xlsx/.csv/.txt
    │   ├── claims.py                 # Tách luận điểm nguyên tử (atomic claims) & định vị span chính xác
    │   ├── retrieve.py               # Đóng gói và lập chỉ mục ngữ cảnh bằng chứng
    │   ├── verify.py                 # Đối chiếu 2 tầng: quy tắc tất định (số/ngày) + LLM-as-a-Judge
    │   ├── anchors.py                # Xác thực trích dẫn bằng code (NFR4 — chống bịa excerpt)
    │   ├── completeness.py           # Kiểm tra checklist thông tin cốt lõi (D2) & nhắc ảnh thực tế
    │   ├── tone.py                   # Cảnh báo văn phong (D3) & bình dân hóa thông số kỹ thuật (D4)
    │   ├── diagnose.py               # Ánh xạ trạng thái sang mã lỗi ERR_* & cờ Cần rà soát
    │   ├── recommend.py              # Sinh gợi ý chỉnh sửa bám sát bằng chứng
    │   ├── editmetrics.py            # Tính Edit Ratio (%) cấp từ và thống kê thêm/xóa/sửa
    │   ├── pipeline.py               # Điều phối luồng đánh giá toàn phần & luồng tuần tự 3 bước
    │   ├── storage.py                # Lưu trữ SQLite bất biến & xuất báo cáo JSON / Excel (.xlsx)
    │   └── prompts/                  # Bộ prompt đánh phiên bản (.v1.md)
    │       ├── claim_extract.v1.md   # Prompt tách luận điểm nguyên tử
    │       ├── judge.v1.md           # Prompt giám khảo đối chiếu bằng chứng
    │       ├── completeness.v1.md    # Prompt kiểm tra tính đầy đủ thông tin (D2)
    │       ├── tone.v1.md            # Prompt rà soát văn phong & bình dân hóa thông số (D3/D4)
    │       └── rewrite.v1.md         # Prompt gợi ý sửa câu & bổ sung dữ kiện bám nguồn
    ├── benchmark/cases/case_001/     # Ca mẫu kiểm thử tổng hợp (Xoài Cát Hòa Lộc lô XHL-09)
    │   ├── article.txt
    │   ├── evidence.json
    │   └── meta.json
    └── tests/
        └── test_aqp_core.py          # Bộ kiểm thử đơn vị (pytest)
```

---

## 2. Thiết lập môi trường (Windows / Python 3.11+)

### Bước 1: Khởi chạy một LLM server cục bộ
- **LM Studio:** nạp model, rồi bật Local Server tại `http://localhost:1234`.
- **Ollama:** tải model bằng `ollama pull <model>` và đảm bảo Ollama đang chạy tại `http://localhost:11434`.
- Khi chạy ứng dụng, chọn provider và model từ danh sách server trong terminal. Nếu server không trả danh sách, có thể nhập model ID thủ công.

### Bước 2: Cài đặt thư viện Python
```powershell
cd Xanh-Market--DACN
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

### Bước 3: Khởi chạy ứng dụng
```powershell
python main.py
```
Có thể bỏ qua lựa chọn tương tác bằng các tham số:
```powershell
python main.py --provider ollama --model llama3.1
python main.py --provider lmstudio --model qwen3-8b
```
Truy cập trình duyệt tại **http://127.0.0.1:8000**.

Ứng dụng dùng OpenAI-compatible API của hai server, nên các endpoint và hợp đồng API của ứng dụng không thay đổi. Có thể đặt `LLM_PROVIDER` và `LLM_MODEL` trong `.env`; `LLM_BASE_URL` và `LLM_API_KEY` chỉ cần khai báo khi muốn ghi đè mặc định của provider.

---

## 3. Quy trình sử dụng trên giao diện 3 cột

1. **Đăng nhập & Quản lý bài viết:** Đăng ký tài khoản cục bộ, chọn **Dùng bài viết mẫu** hoặc bấm **+ Tạo bài viết mới** và chọn đúng nhóm nông sản (*Rau củ tươi*, *Trái cây đặc sản*, *Nông sản chế biến*).
2. **Nạp tài liệu nguồn (Cột trái):** Tải lên một hoặc nhiều tệp bằng chứng (`.docx`, `.pdf` văn bản, `.xlsx`, `.json`, `.csv`, `.txt`) hoặc dán trực tiếp văn bản/JSON. Bấm vào tên tệp để xem trước từng đoạn dữ liệu đã bóc tách.
3. **Soạn thảo bài viết (Cột giữa):** Dán hoặc nhập nội dung bài viết giới thiệu nông sản cần kiểm định.
4. **Kiểm định & Hiệu đính tuần tự 3 bước (Cột phải):**
   - **Bước 1 — Đối chiếu nguồn:** Tách luận điểm nguyên tử, đối chiếu với bằng chứng và xác thực trích dẫn. Di chuột vào nút số mờ cuối mỗi luận điểm để chọn **Xem chi tiết** hoặc **Xem gợi ý chỉnh sửa** (*Chấp nhận chỉnh sửa*, *Sửa & Áp dụng*, *Xóa câu*, hoặc *Bỏ qua*).
   - **Bước 2 — Thông tin cốt lõi:** Kiểm tra các thuộc tính bắt buộc theo nhóm sản phẩm trên văn bản vừa hiệu đính và gợi ý bổ sung thông tin có sẵn từ hồ sơ nguồn.
   - **Bước 3 — Văn phong & Thông số:** Rà soát cụm từ phóng đại/quảng cáo quá đà và gợi ý diễn giải dễ hiểu cho các thông số kỹ thuật (Brix, pH, EC, độ ẩm...).
5. **Lưu phiên bản & Xuất báo cáo:**
   - Đồng hồ đo thời gian rà soát (`active_review_seconds`) tự động chạy khi có kết quả và tạm dừng khi rời cửa sổ làm việc.
   - Bấm **Lưu bản hiệu đính** để tạo phiên bản mới (`v2`, `v3`... — bảo toàn bản gốc `v1`) và tính chỉ số `Edit Ratio (%)`.
   - Bấm **Đánh giá lại** để kiểm chứng phiên bản mới, hoặc xuất kết quả qua **Xuất JSON**, **Xuất Excel** (chi tiết từng luận điểm kèm 2 sheet giải thích cột Tiếng Việt & Tiếng Anh), và **Excel tóm tắt**.

---

## 4. Chạy kiểm thử đơn vị

```powershell
cd xanh-market-dacn
pytest -q
```
