from __future__ import annotations

import hashlib
import io
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aqp.normalize import compute_bytes_sha256, compute_sha256
from aqp.schemas import EditingMetrics, Evaluation, EvidenceRecord, SessionState


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_password(password: str, salt: str | None = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100_000)
    return f"{salt_hex}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    salt_hex, _ = stored_hash.split("$", 1)
    return secrets.compare_digest(_hash_password(password, salt_hex), stored_hash)


class Storage:
    """Lưu trữ SQLite cục bộ: người dùng, bài viết, phiên bản bất biến, nguồn bằng chứng và log đánh giá."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS auth_tokens (
                    token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS articles (
                    article_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    case_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    product_type TEXT NOT NULL,
                    session_state TEXT NOT NULL,
                    current_version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS article_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    article_id TEXT NOT NULL REFERENCES articles(article_id) ON DELETE CASCADE,
                    version INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    sha256_hash TEXT NOT NULL,
                    editing_metrics_json TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE(article_id, version)
                );

                CREATE TABLE IF NOT EXISTS evidence_sources (
                    source_id TEXT PRIMARY KEY,
                    article_id TEXT NOT NULL REFERENCES articles(article_id) ON DELETE CASCADE,
                    filename TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    sha256_hash TEXT NOT NULL,
                    records_json TEXT NOT NULL,
                    record_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS evaluations (
                    evaluation_id TEXT PRIMARY KEY,
                    article_id TEXT NOT NULL REFERENCES articles(article_id) ON DELETE CASCADE,
                    session_id TEXT NOT NULL,
                    article_version INTEGER NOT NULL,
                    run_status TEXT NOT NULL,
                    evaluation_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    # --- Quản lý người dùng & phiên đăng nhập ---
    def register_user(self, username: str, password: str, display_name: str = "") -> dict[str, str]:
        uname = username.strip().lower()
        if len(uname) < 3:
            raise ValueError("Tên đăng nhập phải có ít nhất 3 ký tự.")
        if len(password) < 4:
            raise ValueError("Mật khẩu phải có ít nhất 4 ký tự.")
        user_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
        name = display_name.strip() or username.strip()
        now = _utc_now()
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO users(user_id, username, display_name, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                    (user_id, uname, name, _hash_password(password), now),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Tên đăng nhập đã tồn tại.") from exc
        token = self._create_token(user_id)
        return {"user_id": user_id, "username": uname, "display_name": name, "token": token}

    def login_user(self, username: str, password: str) -> dict[str, str]:
        uname = username.strip().lower()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            raise ValueError("Sai tên đăng nhập hoặc mật khẩu.")
        token = self._create_token(row["user_id"])
        return {
            "user_id": row["user_id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "token": token,
        }

    def _create_token(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO auth_tokens(token, user_id, created_at) VALUES (?, ?, ?)",
                (token, user_id, _utc_now()),
            )
        return token

    def get_user_by_token(self, token: str) -> dict[str, str] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.user_id, u.username, u.display_name
                FROM auth_tokens t JOIN users u ON u.user_id = t.user_id
                WHERE t.token = ?
                """,
                (token,),
            ).fetchone()
        return dict(row) if row else None

    def logout_token(self, token: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))

    # --- Quản lý bài viết (Notebook) ---
    def create_article(
        self,
        *,
        user_id: str,
        title: str = "Bài viết nông sản mới",
        product_type: str = "specialty_fruit",
        initial_text: str = "",
        case_id: str | None = None,
    ) -> dict[str, Any]:
        article_id = f"ART-{uuid.uuid4().hex[:8].upper()}"
        cid = case_id or f"CASE-{uuid.uuid4().hex[:8].upper()}"
        sid = f"SESSION-{uuid.uuid4().hex[:8].upper()}"
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO articles(
                    article_id, user_id, case_id, session_id, title,
                    product_type, session_state, current_version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (article_id, user_id, cid, sid, title.strip() or "Bài viết mới", product_type, SessionState.DRAFT.value, now, now),
            )
            conn.execute(
                """
                INSERT INTO article_versions(article_id, version, text, sha256_hash, editing_metrics_json, created_at)
                VALUES (?, 1, ?, ?, NULL, ?)
                """,
                (article_id, initial_text, compute_sha256(initial_text), now),
            )
        return self.get_article_detail(article_id, user_id)

    def list_articles(self, user_id: str, search: str = "") -> list[dict[str, Any]]:
        query = """
            SELECT a.*,
                   (SELECT COUNT(*) FROM evidence_sources e WHERE e.article_id = a.article_id) AS source_count,
                   (SELECT COUNT(*) FROM evaluations ev WHERE ev.article_id = a.article_id) AS evaluation_count
            FROM articles a
            WHERE a.user_id = ?
        """
        params: list[Any] = [user_id]
        if search.strip():
            query += " AND LOWER(a.title) LIKE ?"
            params.append(f"%{search.strip().lower()}%")
        query += " ORDER BY a.updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def delete_article(self, article_id: str, user_id: str) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM articles WHERE article_id = ? AND user_id = ?",
                (article_id, user_id),
            )
        if cur.rowcount == 0:
            raise KeyError("Không tìm thấy bài viết.")

    def update_article_meta(
        self,
        *,
        article_id: str,
        user_id: str,
        title: str | None = None,
        product_type: str | None = None,
        draft_text: str | None = None,
    ) -> dict[str, Any]:
        detail = self.get_article_detail(article_id, user_id)
        now = _utc_now()
        with self._connect() as conn:
            if title is not None or product_type is not None:
                conn.execute(
                    """
                    UPDATE articles
                    SET title = COALESCE(?, title),
                        product_type = COALESCE(?, product_type),
                        updated_at = ?
                    WHERE article_id = ? AND user_id = ?
                    """,
                    (title.strip() if title is not None else None, product_type, now, article_id, user_id),
                )
            # Chỉ cập nhật bản nháp v1 khi chưa có evaluation nào (bảo toàn tính bất biến sau đánh giá - NFR7)
            if draft_text is not None:
                if detail["evaluations"]:
                    raise ValueError(
                        "Bài viết đã được đánh giá; hãy dùng chức năng 'Lưu bản hiệu đính' để tạo phiên bản mới."
                    )
                conn.execute(
                    """
                    UPDATE article_versions
                    SET text = ?, sha256_hash = ?
                    WHERE article_id = ? AND version = 1
                    """,
                    (draft_text, compute_sha256(draft_text), article_id),
                )
                new_state = SessionState.READY.value if draft_text.strip() else SessionState.DRAFT.value
                conn.execute(
                    "UPDATE articles SET session_state = ?, updated_at = ? WHERE article_id = ?",
                    (new_state, now, article_id),
                )
        return self.get_article_detail(article_id, user_id)

    def add_evidence_source(
        self,
        *,
        article_id: str,
        user_id: str,
        filename: str,
        file_type: str,
        raw_bytes: bytes,
        records: list[EvidenceRecord],
    ) -> dict[str, Any]:
        self.get_article_detail(article_id, user_id)
        source_id = records[0].source_id if records else f"SRC-{uuid.uuid4().hex[:6].upper()}"
        # Đảm bảo source_id không trùng khóa chính trong bảng
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM evidence_sources WHERE source_id = ?", (source_id,)
            ).fetchone()
            if exists:
                source_id = f"{source_id}-{uuid.uuid4().hex[:4].upper()}"
                records = [r.model_copy(update={"source_id": source_id}) for r in records]

            now = _utc_now()
            conn.execute(
                """
                INSERT INTO evidence_sources(
                    source_id, article_id, filename, file_type, sha256_hash,
                    records_json, record_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    article_id,
                    filename,
                    file_type,
                    compute_bytes_sha256(raw_bytes),
                    json.dumps([r.model_dump() for r in records], ensure_ascii=False),
                    len(records),
                    now,
                ),
            )
            conn.execute("UPDATE articles SET updated_at = ? WHERE article_id = ?", (now, article_id))
        return {
            "source_id": source_id,
            "filename": filename,
            "file_type": file_type,
            "record_count": len(records),
            "records": [r.model_dump() for r in records],
        }

    def delete_evidence_source(self, article_id: str, user_id: str, source_id: str) -> None:
        detail = self.get_article_detail(article_id, user_id)
        if detail["evaluations"]:
            raise ValueError(
                "Không thể xóa nguồn bằng chứng sau khi đã có kết quả đánh giá (bảo toàn truy vết NFR7)."
            )
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM evidence_sources WHERE article_id = ? AND source_id = ?",
                (article_id, source_id),
            )
        if cur.rowcount == 0:
            raise KeyError("Không tìm thấy nguồn bằng chứng.")

    def get_all_evidence_records(self, article_id: str, user_id: str) -> list[EvidenceRecord]:
        self.get_article_detail(article_id, user_id)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT records_json FROM evidence_sources WHERE article_id = ? ORDER BY created_at ASC",
                (article_id,),
            ).fetchall()
        records: list[EvidenceRecord] = []
        for row in rows:
            for item in json.loads(row["records_json"]):
                records.append(EvidenceRecord.model_validate(item))
        return records

    def save_evaluation(self, article_id: str, user_id: str, evaluation: Evaluation) -> None:
        self.get_article_detail(article_id, user_id)
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO evaluations(
                    evaluation_id, article_id, session_id, article_version,
                    run_status, evaluation_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evaluation.evaluation_id,
                    article_id,
                    evaluation.session_id,
                    evaluation.article_version,
                    evaluation.run_status.value,
                    evaluation.model_dump_json(),
                    evaluation.created_at,
                ),
            )
            conn.execute(
                "UPDATE articles SET session_state = ?, updated_at = ? WHERE article_id = ?",
                (SessionState.EVALUATED.value, now, article_id),
            )

    def update_evaluation_payload(self, article_id: str, user_id: str, evaluation: Evaluation) -> None:
        """Cập nhật quyết định người dùng (accepted/edited/ignored) hoặc editing metrics gắn với evaluation."""
        self.get_article_detail(article_id, user_id)
        with self._connect() as conn:
            conn.execute(
                "UPDATE evaluations SET evaluation_json = ? WHERE evaluation_id = ? AND article_id = ?",
                (evaluation.model_dump_json(), evaluation.evaluation_id, article_id),
            )

    def save_edited_version(
        self,
        *,
        article_id: str,
        user_id: str,
        edited_text: str,
        metrics: EditingMetrics,
    ) -> dict[str, Any]:
        """Lưu phiên bản hiệu đính mới (không ghi đè bản gốc - NFR7; Bảng 26: không tạo phiên bản giả nếu không đổi)."""
        detail = self.get_article_detail(article_id, user_id)
        if metrics.unchanged:
            return {
                "created_new_version": False,
                "version": detail["current_version"],
                "message": "Không ghi nhận thay đổi nào trên văn bản. Tỷ lệ chỉnh sửa Edit Ratio = 0%",
                "editing_metrics": metrics.model_dump(),
            }

        next_version = detail["current_version"] + 1
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO article_versions(
                    article_id, version, text, sha256_hash, editing_metrics_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    article_id,
                    next_version,
                    edited_text,
                    compute_sha256(edited_text),
                    metrics.model_dump_json(),
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE articles
                SET current_version = ?, session_state = ?, updated_at = ?
                WHERE article_id = ?
                """,
                (next_version, SessionState.EDITED.value, now, article_id),
            )

        # Gắn editing metrics vào evaluation gần nhất để export log đầy đủ (Mục 5.7.3)
        if detail["evaluations"]:
            latest_eval = Evaluation.model_validate(detail["evaluations"][0])
            latest_eval = latest_eval.model_copy(update={"editing": metrics})
            self.update_evaluation_payload(article_id, user_id, latest_eval)

        return {
            "created_new_version": True,
            "version": next_version,
            "message": f"Đã lưu phiên bản v{next_version}.",
            "editing_metrics": metrics.model_dump(),
        }

    def get_article_detail(self, article_id: str, user_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            art = conn.execute(
                "SELECT * FROM articles WHERE article_id = ? AND user_id = ?",
                (article_id, user_id),
            ).fetchone()
            if not art:
                raise KeyError("Không tìm thấy bài viết hoặc bạn không có quyền truy cập.")

            versions = conn.execute(
                "SELECT * FROM article_versions WHERE article_id = ? ORDER BY version ASC",
                (article_id,),
            ).fetchall()
            sources = conn.execute(
                "SELECT * FROM evidence_sources WHERE article_id = ? ORDER BY created_at ASC",
                (article_id,),
            ).fetchall()
            evals = conn.execute(
                "SELECT * FROM evaluations WHERE article_id = ? ORDER BY created_at DESC",
                (article_id,),
            ).fetchall()

        version_list = [
            {
                "version": v["version"],
                "text": v["text"],
                "sha256_hash": v["sha256_hash"],
                "editing_metrics": json.loads(v["editing_metrics_json"])
                if v["editing_metrics_json"]
                else None,
                "created_at": v["created_at"],
            }
            for v in versions
        ]
        source_list = [
            {
                "source_id": s["source_id"],
                "filename": s["filename"],
                "file_type": s["file_type"],
                "sha256_hash": s["sha256_hash"],
                "record_count": s["record_count"],
                "records": json.loads(s["records_json"]),
                "created_at": s["created_at"],
            }
            for s in sources
        ]
        eval_list = [json.loads(ev["evaluation_json"]) for ev in evals]

        return {
            **dict(art),
            "versions": version_list,
            "sources": source_list,
            "evaluations": eval_list,
        }

    def get_evaluation(self, article_id: str, user_id: str, evaluation_id: str) -> Evaluation:
        self.get_article_detail(article_id, user_id)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT evaluation_json FROM evaluations WHERE article_id = ? AND evaluation_id = ?",
                (article_id, evaluation_id),
            ).fetchone()
        if not row:
            raise KeyError("Không tìm thấy kết quả đánh giá.")
        return Evaluation.model_validate_json(row["evaluation_json"])


def export_evaluation_json(evaluation: Evaluation) -> str:
    """Xuất log JSON đầy đủ bảo toàn cấu trúc lồng nhau claim/anchor và thông số hiệu đính."""
    return evaluation.model_dump_json(indent=2)


# Bảng giải thích cố định cho từng cột (Tiếng Việt & Tiếng Anh)
_SUMMARY_GLOSSARY_VI: list[tuple[str, str]] = [
    ("case_id", "Mã định danh bài viết / ca kiểm định."),
    ("session_id", "Mã phiên làm việc của biên tập viên."),
    ("evaluation_id", "Mã định danh duy nhất cho lần chạy đánh giá này."),
    ("article_version", "Số phiên bản bài viết được đánh giá (v1 là bản nháp ban đầu)."),
    ("product_type", "Nhóm sản phẩm nông nghiệp áp dụng cho bộ tiêu chí kiểm tra (fresh_produce, specialty_fruit, processed)."),
    ("model", "Tên mô hình AI đã sử dụng ở tầng xử lý."),
    ("quant", "Mức lượng tử hóa của mô hình."),
    ("run_status", "Trạng thái thực thi đánh giá (completed hoặc EVALUATION_FAILED)."),
    ("claim_count", "Tổng số luận điểm nguyên tử được tách ra từ bài viết."),
    ("supported_count", "Số luận điểm có bằng chứng hỗ trợ trực tiếp (SUPPORTED)."),
    ("contradictory_count", "Số luận điểm mâu thuẫn với dữ liệu nguồn (CONTRADICTORY)."),
    ("insufficient_count", "Số luận điểm chưa đủ bằng chứng trong tài liệu nguồn (INSUFFICIENT_EVIDENCE)."),
    ("needs_review_count", "Số luận điểm hỗn hợp hoặc cần biên tập viên xác minh thêm (NEEDS_REVIEW)."),
    ("d1_supported_rate", "Tỷ lệ luận điểm khớp với tài liệu nguồn trên tổng số luận điểm (0.0 – 1.0)."),
    ("d2_present_rate", "Tỷ lệ thông tin cốt lõi đã xuất hiện trong bài viết trên tổng số trường áp dụng (0.0 – 1.0)."),
    ("d3_warning_count", "Tổng số cảnh báo về văn phong hoặc từ ngữ phóng đại cần rà soát."),
    ("d4_valid_anchor_rate", "Tỷ lệ đoạn trích dẫn nguồn được xác thực khớp với tài liệu gốc (0.0 – 1.0)."),
    ("needs_review", "Cờ cảnh báo (TRUE/FALSE): bài viết có cần người biên tập rà soát trước khi đăng hay không."),
    ("edit_ratio", "Tỷ lệ chỉnh sửa (%) = WordEditDistance(bản gốc, bản sửa) / max(1, số từ bản sửa) × 100%."),
    ("word_edit_distance", "Khoảng cách chỉnh sửa cấp từ (tổng số từ thêm + xóa + thay thế so với bản gốc)."),
    ("words_added", "Số từ được thêm mới so với bản nháp ban đầu."),
    ("words_deleted", "Số từ bị xóa so với bản nháp ban đầu."),
    ("words_substituted", "Số từ bị thay thế so với bản nháp ban đầu."),
    ("active_review_seconds", "Tổng thời gian rà soát và hiệu đính thực tế (giây), tự tạm dừng khi rời cửa sổ làm việc."),
    ("latency_s", "Tổng thời gian xử lý của hệ thống cho lần đánh giá này (giây)."),
    ("total_tokens", "Tổng số token đã tiêu thụ cho lần đánh giá này."),
]

_SUMMARY_GLOSSARY_EN: list[tuple[str, str]] = [
    ("case_id", "Unique identifier of the article or evaluation case."),
    ("session_id", "Unique identifier of the editorial review session."),
    ("evaluation_id", "Unique identifier of this specific evaluation run."),
    ("article_version", "Version number of the evaluated article (v1 is the initial draft)."),
    ("product_type", "Agricultural product category used for completeness checks (fresh_produce, specialty_fruit, processed)."),
    ("model", "Name of the AI model used by the backend."),
    ("quant", "Quantization level of the model."),
    ("run_status", "Pipeline execution status (completed or EVALUATION_FAILED)."),
    ("claim_count", "Total number of atomic claims extracted from the article."),
    ("supported_count", "Number of claims directly supported by source evidence (SUPPORTED)."),
    ("contradictory_count", "Number of claims contradicting the source evidence (CONTRADICTORY)."),
    ("insufficient_count", "Number of claims lacking sufficient evidence in the provided sources (INSUFFICIENT_EVIDENCE)."),
    ("needs_review_count", "Number of mixed or ambiguous claims requiring human verification (NEEDS_REVIEW)."),
    ("d1_supported_rate", "Ratio of supported claims to total claims (0.0 – 1.0)."),
    ("d2_present_rate", "Ratio of applicable checklist fields present in the article (0.0 – 1.0)."),
    ("d3_warning_count", "Total number of tone or exaggerated-language warnings for review."),
    ("d4_valid_anchor_rate", "Ratio of validated source anchors matching the original documents (0.0 – 1.0)."),
    ("needs_review", "Safety flag (TRUE/FALSE): whether human editorial review is required before publishing."),
    ("edit_ratio", "Edit Ratio (%) = WordEditDistance(initial, edited) / max(1, word_count(edited)) * 100%."),
    ("word_edit_distance", "Token-level Levenshtein edit distance (inserted + deleted + substituted words vs. initial draft)."),
    ("words_added", "Number of words inserted compared to the initial draft."),
    ("words_deleted", "Number of words deleted compared to the initial draft."),
    ("words_substituted", "Number of words replaced compared to the initial draft."),
    ("active_review_seconds", "Active editorial review and editing time (seconds), automatically paused when tab loses focus."),
    ("latency_s", "Total end-to-end processing latency for this evaluation run (seconds)."),
    ("total_tokens", "Total model tokens consumed during this evaluation run."),
]

_CLAIMS_GLOSSARY_VI: list[tuple[str, str]] = [
    ("case_id", "Mã định danh bài viết / ca kiểm định."),
    ("evaluation_id", "Mã định danh duy nhất cho lần chạy đánh giá này."),
    ("article_version", "Số phiên bản bài viết được đánh giá."),
    ("claim_id", "Mã định danh của từng luận điểm nguyên tử trong bài viết."),
    ("claim_text", "Nội dung nguyên văn của luận điểm được trích xuất từ bài viết."),
    ("evidence_status", "Nhãn đối chiếu bằng chứng cấp luận điểm (SUPPORTED, CONTRADICTORY, INSUFFICIENT_EVIDENCE, NEEDS_REVIEW)."),
    ("failure_codes", "Các mã lỗi biên tập được chẩn đoán cho luận điểm (ERR_MISINTERPRETATION, ERR_UNSUPPORTED, ERR_TONE_MISMATCH, ERR_TRACEABILITY)."),
    ("reason", "Lập luận giải thích ngắn gọn lý do gán nhãn đối chiếu."),
    ("anchors", "Danh sách đoạn trích dẫn nguồn kèm định danh [source_id|record_id|valid]."),
    ("suggestion_action", "Loại hành động hỗ trợ do hệ thống đề xuất (fix_value, add_source, soften, choose_source, verify_source)."),
    ("suggestion_text", "Nội dung câu gợi ý chỉnh sửa bám bằng chứng (để trống nếu tài liệu nguồn thiếu dữ liệu)."),
    ("user_decision", "Quyết định của biên tập viên đối với gợi ý (pending, accepted, edited, ignored)."),
    ("edit_ratio", "Tỷ lệ chỉnh sửa (%) giữa bản gốc và bản đã hiệu đính."),
    ("word_edit_distance", "Khoảng cách chỉnh sửa cấp từ (tổng số từ thêm + xóa + thay thế so với bản gốc)."),
    ("active_review_seconds", "Tổng thời gian rà soát và hiệu đính thực tế (giây)."),
]

_CLAIMS_GLOSSARY_EN: list[tuple[str, str]] = [
    ("case_id", "Unique identifier of the article or evaluation case."),
    ("evaluation_id", "Unique identifier of this specific evaluation run."),
    ("article_version", "Version number of the evaluated article."),
    ("claim_id", "Identifier of each atomic claim extracted from the article."),
    ("claim_text", "Exact text span of the claim extracted from the article."),
    ("evidence_status", "Evidence verification status (SUPPORTED, CONTRADICTORY, INSUFFICIENT_EVIDENCE, NEEDS_REVIEW)."),
    ("failure_codes", "Editorial failure taxonomy codes assigned to the claim."),
    ("reason", "Concise reasoning explaining the assigned verification status."),
    ("anchors", "Validated source excerpts formatted as [source_id|record_id|valid]."),
    ("suggestion_action", "Recommended action type (fix_value, add_source, soften, choose_source, verify_source)."),
    ("suggestion_text", "Evidence-grounded rewrite suggestion (empty when source lacks data)."),
    ("user_decision", "Editor decision recorded for the suggestion (pending, accepted, edited, ignored)."),
    ("edit_ratio", "Edit Ratio (%) between the initial draft and the edited version."),
    ("word_edit_distance", "Token-level Levenshtein edit distance (inserted + deleted + substituted words)."),
    ("active_review_seconds", "Active editorial review and editing time (seconds)."),
]


def _style_worksheet(ws, max_col_width: int = 56) -> None:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    header_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=11, color="111827")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    thin_side = Side(border_style="thin", color="D1D5DB")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    ws.freeze_panes = "A2"
    if ws.max_row >= 1 and ws.max_column >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"

    for row_idx, row in enumerate(ws.iter_rows(), start=1):
        for cell in row:
            cell.border = border
            if row_idx == 1:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            else:
                cell.font = body_font
                if row_idx % 2 == 1:
                    cell.fill = zebra_fill
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

    ws.row_dimensions[1].height = 26

    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        longest = 0
        for row_idx in range(1, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            text = "" if val is None else str(val)
            longest = max(longest, max((len(line) for line in text.splitlines()), default=0))
        ws.column_dimensions[col_letter].width = max(14, min(longest + 4, max_col_width))


def export_evaluation_xlsx(evaluation: Evaluation, *, summary_only: bool = False) -> bytes:
    """Xuất tệp Excel (.xlsx) định dạng chuẩn kèm 2 sheet giải thích tên cột (Tiếng Việt & Tiếng Anh)."""
    from openpyxl import Workbook

    wb = Workbook()
    ws_data = wb.active
    ws_data.title = "Tom_tat" if summary_only else "Chi_tiet_luan_diem"

    e = evaluation.editing
    if summary_only:
        s = evaluation.summary
        ws_data.append([
            "case_id",
            "session_id",
            "evaluation_id",
            "article_version",
            "product_type",
            "model",
            "quant",
            "run_status",
            "claim_count",
            "supported_count",
            "contradictory_count",
            "insufficient_count",
            "needs_review_count",
            "d1_supported_rate",
            "d2_present_rate",
            "d3_warning_count",
            "d4_valid_anchor_rate",
            "needs_review",
            "edit_ratio",
            "word_edit_distance",
            "words_added",
            "words_deleted",
            "words_substituted",
            "active_review_seconds",
            "latency_s",
            "total_tokens",
        ])
        ws_data.append([
            evaluation.case_id,
            evaluation.session_id,
            evaluation.evaluation_id,
            evaluation.article_version,
            evaluation.product_type,
            evaluation.model,
            evaluation.quant,
            evaluation.run_status.value,
            len(evaluation.claims),
            s.d1_supported_count if s else 0,
            s.d1_contradictory_count if s else 0,
            s.d1_insufficient_count if s else 0,
            s.d1_needs_review_count if s else 0,
            s.d1_supported_rate if s else 0.0,
            s.d2_present_rate if s else 0.0,
            s.d3_warning_count if s else 0,
            s.d4_valid_anchor_rate if s else 0.0,
            s.needs_review if s else False,
            e.edit_ratio if e else 0.0,
            e.word_edit_distance if e else 0,
            e.words_added if e else 0,
            e.words_deleted if e else 0,
            e.words_substituted if e else 0,
            e.active_review_seconds if e else 0.0,
            evaluation.latency_s,
            evaluation.token_usage.total_tokens,
        ])
    else:
        ws_data.append([
            "case_id",
            "evaluation_id",
            "article_version",
            "claim_id",
            "claim_text",
            "evidence_status",
            "failure_codes",
            "reason",
            "anchors",
            "suggestion_action",
            "suggestion_text",
            "user_decision",
            "edit_ratio",
            "word_edit_distance",
            "active_review_seconds",
        ])
        for c in evaluation.claims:
            anchors_str = " ; ".join(
                f"[{a.source_id}|{a.record_id}|valid={a.valid}] {a.excerpt}"
                for a in c.evidence_anchors
            )
            ws_data.append([
                evaluation.case_id,
                evaluation.evaluation_id,
                evaluation.article_version,
                c.claim_id,
                c.text,
                c.evidence_status.value,
                ",".join(fc.value for fc in c.failure_codes),
                c.reason,
                anchors_str,
                c.suggestion.action_type if c.suggestion else "",
                (c.suggestion.text or "") if c.suggestion else "",
                c.suggestion.user_decision if c.suggestion else "",
                e.edit_ratio if e else 0.0,
                e.word_edit_distance if e else 0,
                e.active_review_seconds if e else 0.0,
            ])

    _style_worksheet(ws_data, max_col_width=56)

    # Sheet 2: Giải thích cột (Tiếng Việt)
    ws_vi = wb.create_sheet(title="Giai_thich_VI")
    ws_vi.append(["Tên cột", "Ý nghĩa (Tiếng Việt)"])
    glossary_vi = _SUMMARY_GLOSSARY_VI if summary_only else _CLAIMS_GLOSSARY_VI
    for col_name, desc in glossary_vi:
        ws_vi.append([col_name, desc])
    _style_worksheet(ws_vi, max_col_width=78)

    # Sheet 3: Column Glossary (English)
    ws_en = wb.create_sheet(title="Glossary_EN")
    ws_en.append(["Column Name", "Description (English)"])
    glossary_en = _SUMMARY_GLOSSARY_EN if summary_only else _CLAIMS_GLOSSARY_EN
    for col_name, desc in glossary_en:
        ws_en.append([col_name, desc])
    _style_worksheet(ws_en, max_col_width=78)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
