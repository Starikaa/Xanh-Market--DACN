# Xanh Story Quality — PoC Đánh giá & Hỗ trợ Cải thiện Nội dung Nông sản AI (CO4029)

Nguyên mẫu kiểm chứng tính khả thi (Proof-of-Feasibility / PoC) cho Đồ án Chuyên ngành (CO4029), triển khai mô hình kiểm định chất lượng đa chiều (**D1–D4**), cây phân loại lỗi biên tập (**Failure Taxonomy**), đối chiếu bằng chứng 2 tầng (quy tắc tất định + `LLM-as-a-Judge`), xác thực trích dẫn nguồn (**Anchor Validator**), cơ chế gợi ý cải thiện bám bằng chứng, đo phản hồi ngầm (**Edit Ratio** + **Active Review Seconds**), và giao diện web 3 cột theo phong cách NotebookLM.

---

## 1. Tính năng chính

* **Nạp tài liệu bằng chứng đa định dạng:** Hỗ trợ tải lên đồng thời nhiều tệp `.docx`, `.pdf` (dạng văn bản), `.xlsx`, `.json`, `.csv`, `.txt` hoặc dán trực tiếp văn bản/JSON, tự động bóc tách thành các bản ghi có định danh cố định (`source_id`, `record_id`) và lưu vết bất biến bằng mã băm SHA-256.
* **Kiểm định chất lượng tuần tự 3 bước:**
  1. **Bước 1 — Đối chiếu nguồn (D1 & D4):** Tách bài viết thành các luận điểm nguyên tử (*atomic claims*), kiểm tra sai lệch số đo/ngày tháng bằng quy tắc tất định trước khi gọi `LLM-as-a-Judge`, xác thực đoạn trích dẫn nguồn bằng thuật toán so khớp chuỗi (`rapidfuzz`) và gợi ý chỉnh sửa hoặc lược bỏ câu sai/thiếu căn cứ.
  2. **Bước 2 — Kiểm tra thông tin cốt lõi (D2):** Đối chiếu bài viết sau khi sửa Bước 1 với danh mục (*checklist*) cấu hình riêng theo từng nhóm nông sản (`fresh_produce`, `specialty_fruit`, `processed`), gợi ý bổ sung các trường còn thiếu vốn có sẵn trong hồ sơ nguồn và nhắc đính kèm hình ảnh/video thực tế khi có thông số kỹ thuật.
  3. **Bước 3 — Rà soát văn phong & thông số (D3 & D4):** Cảnh báo từ ngữ phóng đại, khẳng định tuyệt đối hoặc tuyên bố công dụng chữa bệnh (kèm lưu ý chỉ mang tính hỗ trợ biên tập viên rà soát, không phải kết luận pháp lý) và đề xuất bình dân hóa các thông số kỹ thuật thô (`Brix`, `pH`, `EC`, độ ẩm...) sang ngôn ngữ dễ hiểu.
* **Đo lường phản hồi ngầm & quản lý phiên bản:** Tự động tính `Edit Ratio (%)`, thống kê số từ thêm/xóa/thay thế, ghi nhận thời gian rà soát chủ động (`active_review_seconds`, tự tạm dừng khi rời tab/cửa sổ) và lưu lịch sử phiên bản không ghi đè bản gốc.
* **Xuất dữ liệu thực nghiệm:** Hỗ trợ xuất log kiểm định đầy đủ ra **JSON** (`.json`), **Excel chi tiết cấp luận điểm** (`.xlsx`) và **Excel tóm tắt** (`.xlsx`) kèm 2 sheet giải thích ý nghĩa từng cột bằng Tiếng Việt và Tiếng Anh.

---

## 2. Kiến trúc thư mục

```text
xanh-market-dacn/
├── main.py                       # Điểm khởi chạy ứng dụng web (http://127.0.0.1:8000)
├── pyproject.toml                # Khai báo gói Python và cấu hình pytest
├── requirements.txt              # Danh sách thư viện Python phụ thuộc
├── package.json                  # Cấu hình biên dịch TypeScript cho giao diện
├── tsconfig.json                 # Cấu hình trình biên dịch TypeScript (ES2021, strict)
├── .env.example                  # Mẫu biến môi trường cấu hình LLM & SQLite
├── config/
│   ├── config.yaml               # Cấu hình LM Studio (qwen3-8b), ngưỡng anchor, retry
│   ├── tone_rules.yaml           # Bộ quy tắc cảnh báo văn phong / quảng cáo (D3)
│   └── checklists/               # Danh mục thông tin cốt lõi D2 theo từng nhóm nông sản
│       ├── fresh_produce.yaml
│       ├── processed.yaml
│       └── specialty_fruit.yaml
├── src/aqp/                      # Lõi pipeline kiểm định (tách biệt hoàn toàn với UI)
│   ├── schemas.py                # Hợp đồng dữ liệu Pydantic v2 (Enum & Model)
│   ├── config.py                 # Nạp cấu hình YAML / .env / Prompt
│   ├── llm.py                    # Wrapper OpenAI SDK -> LM Studio (json_schema, retry 3 lần)
│   ├── normalize.py              # Chuẩn hóa đầu vào, SHA-256, đọc .docx/.pdf/.xlsx/.json/.csv/.txt
│   ├── claims.py                 # Tách luận điểm nguyên tử kèm vị trí span chính xác
│   ├── retrieve.py               # Đóng gói ngữ cảnh bằng chứng có định danh
│   ├── verify.py                 # Đối chiếu 2 tầng: quy tắc tất định + LLM-as-a-Judge
│   ├── anchors.py                # Xác thực trích dẫn bằng code (NFR4)
│   ├── completeness.py           # Kiểm tra tính đầy đủ D2 + nhắc đính kèm ảnh thực tế
│   ├── tone.py                   # Cảnh báo văn phong D3 + bình dân hóa thông số kỹ thuật
│   ├── diagnose.py               # Ánh xạ mã lỗi biên tập ERR_* & cờ Cần rà soát
│   ├── recommend.py              # Sinh gợi ý chỉnh sửa bám bằng chứng
│   ├── editmetrics.py            # Tính Edit Ratio (%) và khoảng cách chỉnh sửa cấp từ
│   ├── pipeline.py               # Điều phối luồng kiểm định & xử lý ngoại lệ
│   ├── storage.py                # Lưu trữ SQLite bất biến & xuất JSON / Excel (.xlsx)
│   └── prompts/                  # Các tệp prompt có đánh phiên bản (.v1.md)
├── app/
│   ├── server.py                 # FastAPI RESTful API & phục vụ giao diện web
│   ├── frontend/
│   │   └── app.ts                # Mã nguồn TypeScript của giao diện
│   └── static/
│       ├── index.html            # Giao diện 3 cột (Đăng nhập, Danh sách bài viết, Không gian làm việc)
│       ├── styles.css            # Giao diện Sáng mặc định & chế độ Tối
│       └── app.js                # Tệp JavaScript được biên dịch từ app/frontend/app.ts
├── benchmark/cases/              # Bộ ca kiểm thử mẫu đa định dạng
│   ├── case_001/                 # Xoài Cát Hòa Lộc (JSON) — Ca kiểm thử tổng hợp
│   ├── case_002/                 # Cải bó xôi Đà Lạt (CSV + XLSX) — Ca đạt chuẩn
│   ├── case_003/                 # Mật ong hoa cà phê (DOCX + TXT) — Sai số liệu & thiếu thông tin
│   └── case_004/                 # Sầu riêng Ri6 Cần Thơ (PDF) — Văn phong phóng đại & thông số thô
└── tests/
    └── test_aqp_core.py          # Bộ kiểm thử đơn vị tự động (pytest)
```

---

## 3. Yêu cầu hệ thống & Cài đặt

* **Python:** 3.11 trở lên
* **LM Studio:** Đã cài đặt và nạp sẵn mô hình `qwen3-8b` (GGUF `Q4_K_M`) hoặc mô hình tương thích OpenAI API
* **Node.js (tùy chọn):** Chỉ cần thiết nếu bạn chỉnh sửa mã nguồn TypeScript tại `app/frontend/app.ts`

### Bước 1: Khởi động máy chủ mô hình trên LM Studio
1. Mở **LM Studio**, tải và nạp mô hình `qwen3-8b` (bản lượng tử hóa `Q4_K_M`).
2. Chuyển sang tab **Developer** → nhấn **Start Server** tại địa chỉ mặc định `http://localhost:1234`.
3. Kiểm tra tên định danh mô hình đang chạy khớp với `model: "qwen3-8b"` trong `config/config.yaml` (hoặc chỉnh lại qua biến `LLM_MODEL` trong tệp `.env`).

### Bước 2: Cài đặt môi trường Python
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

### Bước 3: Biên dịch Frontend TypeScript (nếu có chỉnh sửa `app.ts`)
Thư mục `app/static/app.js` đã có sẵn bản biên dịch hoàn chỉnh. Nếu bạn chỉnh sửa `app/frontend/app.ts`, chạy lệnh sau để cập nhật `app.js`:
```powershell
npm install
npm run build
```

---

## 4. Hướng dẫn chạy và sử dụng

### Khởi chạy ứng dụng web
```powershell
python main.py
```
Mở trình duyệt tại địa chỉ **http://127.0.0.1:8000** và thực hiện theo luồng sau:
1. **Đăng ký / Đăng nhập:** Tạo tài khoản cục bộ để quản lý riêng các phiên bài viết.
2. **Khởi tạo bài viết:** Nhấn **Dùng bài viết mẫu** để nạp nhanh `case_001`, hoặc nhấn **+ Tạo bài viết mới** và chọn nhóm sản phẩm phù hợp.
3. **Nạp bằng chứng (Cột trái):** Tải lên các tệp nguồn (`.docx`, `.pdf`, `.xlsx`, `.json`, `.csv`, `.txt`) hoặc dán văn bản/JSON nguồn.
4. **Nhập bài viết (Cột giữa) & Chạy đánh giá (Cột phải):** Dán bài viết cần kiểm định và bấm **Đánh giá**.
5. **Hiệu đính tuần tự 3 bước:**
   * Ở **Bước 1**, chuyển sang tab *Xem đánh giá (Luận điểm)*, di chuột vào nút số mờ cuối mỗi luận điểm để chọn **Xem chi tiết** hoặc **Xem gợi ý chỉnh sửa** (*Chấp nhận chỉnh sửa*, *Sửa & Áp dụng*, *Xóa câu*, hoặc *Bỏ qua*).
   * Chuyển tiếp sang **Bước 2** (*Kiểm tra thông tin cốt lõi*) và **Bước 3** (*Rà soát văn phong & thông số*) để hoàn thiện văn bản.
   * Đồng hồ đo thời gian rà soát (`active_review_seconds`) ở góc trên bên phải tự động chạy trong lúc bạn làm việc và tạm dừng khi rời cửa sổ.
6. **Lưu phiên bản & Xuất báo cáo:** Bấm **Lưu bản hiệu đính** để tạo phiên bản mới (`v2`, `v3`...) và ghi nhận `Edit Ratio (%)`; sau đó có thể bấm **Đánh giá lại** hoặc tải kết quả qua **Xuất JSON** / **Xuất Excel** / **Excel tóm tắt**.

---

## 5. Kiểm thử tự động

Chạy bộ kiểm thử đơn vị (`pytest`) để kiểm tra các cơ chế lõi (chuẩn hóa dữ liệu, đọc `.docx`/`.xlsx`, quy tắc tất định phát hiện mâu thuẫn, xác thực trích dẫn nguồn, ánh xạ mã lỗi, tính `Edit Ratio` và xử lý ngoại lệ):

```powershell
pytest -q
```