from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

from aqp.schemas import EvidenceRecord, NormalizedCase


def compute_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _format_flat_dict(obj: dict) -> str:
    ignored_keys = {"source_id", "record_id", "meta"}
    parts: list[str] = []
    for k, v in obj.items():
        if k in ignored_keys or v is None:
            continue
        if isinstance(v, dict):
            nested = _format_flat_dict(v)
            if nested:
                parts.append(f"{k}: ({nested})")
        elif isinstance(v, list):
            items_str = [
                _format_flat_dict(el) if isinstance(el, dict) else str(el).strip()
                for el in v
                if el is not None and str(el).strip()
            ]
            if items_str:
                parts.append(f"{k}: {'; '.join(items_str)}")
        else:
            val_str = str(v).strip()
            if val_str:
                parts.append(f"{k}: {val_str}")
    return " | ".join(parts)


def _extract_json_records(data: object, default_source_id: str) -> list[EvidenceRecord]:
    """Tách dữ liệu JSON (mảng hoặc object lồng nhiều cấp) thành danh sách EvidenceRecord gọn, dễ trích dẫn."""
    records: list[EvidenceRecord] = []

    def add_record(text_val: str, src_id: str = default_source_id, rec_id: str | None = None, meta: dict | None = None) -> None:
        clean = text_val.strip()
        if not clean:
            return
        idx = len(records) + 1
        records.append(
            EvidenceRecord(
                source_id=src_id,
                record_id=rec_id or f"REC-{idx:03d}",
                text=clean,
                meta=meta or {},
            )
        )

    def walk(node: object, prefix: str = "", inherited_src: str = default_source_id) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, prefix=prefix, inherited_src=inherited_src)
            return

        if isinstance(node, dict):
            src_id = str(node.get("source_id") or inherited_src)
            rec_id = str(node["record_id"]) if node.get("record_id") else None
            meta = dict(node.get("meta") or {}) if isinstance(node.get("meta"), dict) else {}

            if "text" in node and node["text"] is not None and str(node["text"]).strip():
                add_record(str(node["text"]).strip(), src_id=src_id, rec_id=rec_id, meta=meta)
                return

            scalar_parts: list[str] = []
            nested_entries: list[tuple[str, object]] = []
            for k, v in node.items():
                if k in {"source_id", "record_id", "meta"} or v is None:
                    continue
                if isinstance(v, (dict, list)):
                    nested_entries.append((k, v))
                else:
                    val_str = str(v).strip()
                    if val_str:
                        scalar_parts.append(f"{k}: {val_str}")

            if scalar_parts:
                line = " | ".join(scalar_parts)
                if prefix:
                    line = f"{prefix} — {line}"
                add_record(line, src_id=src_id, rec_id=rec_id, meta=meta)

            for k, v in nested_entries:
                next_prefix = f"{prefix} > {k}" if prefix else k
                if isinstance(v, list) and all(not isinstance(el, (dict, list)) for el in v):
                    vals = [str(el).strip() for el in v if el is not None and str(el).strip()]
                    if vals:
                        add_record(f"{next_prefix}: {', '.join(vals)}", src_id=src_id, meta=meta)
                else:
                    walk(v, prefix=next_prefix, inherited_src=src_id)
            return

        if node is not None and str(node).strip():
            line = f"{prefix}: {str(node).strip()}" if prefix else str(node).strip()
            add_record(line, src_id=inherited_src)

    walk(data)
    return records


def parse_evidence_text(raw_text: str, source_id: str = "SRC-TEXT") -> list[EvidenceRecord]:
    """Phân tích dữ liệu bằng chứng nhập trực tiếp (JSON mảng/object hoặc văn bản chia dòng/đoạn)."""
    text = raw_text.strip()
    if not text:
        return []

    if text.startswith("[") or text.startswith("{"):
        data = json.loads(text)
        records = _extract_json_records(data, default_source_id=source_id)
        if not records:
            raise ValueError("Tệp JSON không có nội dung hợp lệ.")
        return records

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return [
        EvidenceRecord(
            source_id=source_id,
            record_id=f"REC-{idx:03d}",
            text=line,
            meta={"line": idx},
        )
        for idx, line in enumerate(lines, start=1)
    ]


def parse_evidence_file(
    filename: str,
    content: bytes,
    source_id: str | None = None,
) -> list[EvidenceRecord]:
    """Đọc tệp bằng chứng (.json, .csv, .txt, .docx, .pdf văn bản, .xlsx) thành danh sách EvidenceRecord."""
    ext = Path(filename).suffix.lower()
    src_id = source_id or f"SRC-{uuid.uuid4().hex[:6].upper()}"

    if ext == ".json":
        decoded = content.decode("utf-8")
        return parse_evidence_text(decoded, source_id=src_id)

    if ext == ".txt":
        decoded = content.decode("utf-8")
        return parse_evidence_text(decoded, source_id=src_id)

    if ext == ".csv":
        decoded = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded))
        if not reader.fieldnames:
            raise ValueError(f"Tệp CSV '{filename}' không có dòng tiêu đề.")
        records: list[EvidenceRecord] = []
        for idx, row in enumerate(reader, start=1):
            if "text" in row and (row["text"] or "").strip():
                row_text = row["text"].strip()
            else:
                parts = [f"{k}: {v.strip()}" for k, v in row.items() if v and v.strip()]
                row_text = " | ".join(parts)
            if not row_text:
                continue
            records.append(
                EvidenceRecord(
                    source_id=(row.get("source_id") or src_id).strip(),
                    record_id=(row.get("record_id") or f"ROW-{idx:03d}").strip(),
                    text=row_text,
                    meta={"filename": filename, "row": idx},
                )
            )
        if not records:
            raise ValueError(f"Tệp CSV '{filename}' không có dữ liệu hợp lệ.")
        return records

    if ext == ".docx":
        doc = Document(io.BytesIO(content))
        blocks: list[str] = []
        for para in doc.paragraphs:
            if para.text.strip():
                blocks.append(para.text.strip())
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))
        if not blocks:
            raise ValueError(f"Tệp DOCX '{filename}' không có nội dung văn bản.")
        return [
            EvidenceRecord(
                source_id=src_id,
                record_id=f"DOC-{idx:03d}",
                text=block,
                meta={"filename": filename, "block": idx},
            )
            for idx, block in enumerate(blocks, start=1)
        ]

    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(content))
        records = []
        rec_idx = 0
        for page_num, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if not page_text:
                continue
            raw_lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
            merged_blocks: list[str] = []
            for line in raw_lines:
                starts_new = bool(
                    not merged_blocks
                    or line.startswith(("-", "•", "*", "[", "REC-"))
                    or (len(line) >= 2 and line[0].isdigit() and line[1] in ".)")
                    or merged_blocks[-1].endswith((".", "!", "?", ";", ":"))
                )
                if starts_new:
                    merged_blocks.append(line)
                else:
                    merged_blocks[-1] = f"{merged_blocks[-1]} {line}"

            for block in merged_blocks:
                rec_idx += 1
                records.append(
                    EvidenceRecord(
                        source_id=src_id,
                        record_id=f"PDF-P{page_num}-{rec_idx:03d}",
                        text=block,
                        meta={"filename": filename, "page": page_num},
                    )
                )
        if not records:
            raise ValueError(
                f"Tệp PDF '{filename}' không trích xuất được văn bản "
                "(hệ thống hiện chưa hỗ trợ đọc tệp PDF dạng ảnh scan)."
            )
        return records

    if ext == ".xlsx":
        wb = load_workbook(io.BytesIO(content), data_only=True)
        records = []
        rec_idx = 0
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                continue
            headers = [str(h).strip() if h is not None else f"Col{i+1}" for i, h in enumerate(rows[0])]
            for row_num, row_vals in enumerate(rows[1:], start=2):
                if all(v is None or str(v).strip() == "" for v in row_vals):
                    continue
                row_map = {
                    headers[i]: str(val).strip()
                    for i, val in enumerate(row_vals)
                    if i < len(headers) and val is not None and str(val).strip() != ""
                }
                rec_idx += 1
                row_text = row_map.get("text") or " | ".join(f"{k}: {v}" for k, v in row_map.items())
                records.append(
                    EvidenceRecord(
                        source_id=row_map.get("source_id", src_id),
                        record_id=row_map.get("record_id", f"XLS-{sheet_name}-R{row_num}"),
                        text=row_text,
                        meta={"filename": filename, "sheet": sheet_name, "row": row_num},
                    )
                )
        if not records:
            raise ValueError(f"Tệp Excel '{filename}' không có dòng dữ liệu hợp lệ.")
        return records

    raise ValueError(
        f"Định dạng tệp '{ext}' chưa được hỗ trợ. Hỗ trợ: .json, .csv, .txt, .docx, .pdf, .xlsx."
    )


def normalize_case(
    *,
    article_text: str,
    evidence: list[EvidenceRecord],
    product_type: str,
    case_id: str | None = None,
    allow_empty_evidence: bool = False,
) -> NormalizedCase:
    """Kiểm tra hợp lệ đầu vào (UC-01 EX1, Bảng 26), cấp case_id và tính hash bất biến (NFR7)."""
    clean_article = article_text.strip()
    if not clean_article:
        raise ValueError("Vui lòng cung cấp đầy đủ cả bài viết AI và dữ liệu bằng chứng trước khi tiếp tục.")

    if not evidence and not allow_empty_evidence:
        raise ValueError("Vui lòng cung cấp đầy đủ cả bài viết AI và dữ liệu bằng chứng trước khi tiếp tục.")

    clean_article.encode("utf-8")
    evidence_serialized = json.dumps(
        [rec.model_dump() for rec in evidence],
        ensure_ascii=False,
        sort_keys=True,
    )

    return NormalizedCase(
        case_id=case_id or f"CASE-{uuid.uuid4().hex[:8].upper()}",
        product_type=product_type,
        article_text=clean_article,
        article_hash=compute_sha256(clean_article),
        evidence=[rec.model_copy(deep=True) for rec in evidence],
        evidence_hash=compute_sha256(evidence_serialized),
    )
