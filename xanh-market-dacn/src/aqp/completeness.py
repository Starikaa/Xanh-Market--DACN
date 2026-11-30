from __future__ import annotations

import re

from pydantic import BaseModel
from rapidfuzz import fuzz

from aqp.anchors import validate_anchor
from aqp.config import load_checklist, load_prompt
from aqp.llm import LLMClient, LLMSchemaError
from aqp.retrieve import format_evidence_context, index_evidence
from aqp.schemas import (
    Anchor,
    ChecklistItem,
    ChecklistStatus,
    EvidenceRecord,
    MediaReminder,
    TokenUsage,
)


class ChecklistItemLLM(BaseModel):
    field_id: str
    note: str
    status: ChecklistStatus
    source_id: str
    record_id: str
    evidence_excerpt: str


class CompletenessResponse(BaseModel):
    items: list[ChecklistItemLLM]
    media_evidence_needed: bool
    media_reason: str
    detected_specs: list[str]


def check_completeness(
    *,
    article_text: str,
    evidence: list[EvidenceRecord],
    product_type: str,
    llm: LLMClient,
    prompt_filename: str,
    anchor_threshold: float = 85.0,
    disable_thinking: bool = True,
) -> tuple[list[ChecklistItem], MediaReminder, TokenUsage]:
    """Đánh giá tính đầy đủ D2 theo checklist YAML sản phẩm và nhắc ảnh đối chứng FR6."""
    checklist_cfg = load_checklist(product_type)
    fields_cfg = checklist_cfg["fields"]
    system_prompt = load_prompt(prompt_filename)

    fields_text = "\n".join(
        f"- {f['field_id']}: {f['label']} (bắt buộc: {'có' if f['required'] else 'không'})"
        for f in fields_cfg
    )
    user_prompt = (
        f"Loại sản phẩm: {checklist_cfg['display_name']} ({product_type})\n\n"
        f"=== CHECKLIST CẦN KIỂM TRA ===\n{fields_text}\n\n"
        f"=== BÀI VIẾT ===\n{article_text}\n\n"
        f"=== TẬP BẰNG CHỨNG ===\n{format_evidence_context(evidence)}\n\n"
        "Với các trạng thái không có evidence trích dẫn, để chuỗi rỗng "" cho source_id, record_id, evidence_excerpt."
    )

    parsed, usage, _ = llm.call_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=CompletenessResponse,
        schema_name="completeness_check",
        disable_thinking=disable_thinking,
    )

    ev_index = index_evidence(evidence)
    by_field = {item.field_id: item for item in parsed.items}
    results: list[ChecklistItem] = []

    for f in fields_cfg:
        fid = f["field_id"]
        if fid not in by_field:
            raise LLMSchemaError(f"Kết quả D2 thiếu trường checklist '{fid}'.")
        llm_item = by_field[fid]
        status = llm_item.status
        anchor: Anchor | None = None
        note = llm_item.note.strip()

        if status == "missing_source_has":
            raw_anchor = Anchor(
                source_id=llm_item.source_id.strip(),
                record_id=llm_item.record_id.strip(),
                excerpt=llm_item.evidence_excerpt.strip(),
            )
            checked = validate_anchor(raw_anchor, ev_index, threshold=anchor_threshold)
            if checked.valid:
                article_low = article_text.lower()
                excerpt_low = checked.excerpt.lower()
                note_low = note.lower()

                # 1. Kiểm tra mã định danh (VG-..., TCVN..., Nghị định...) hoặc tên chứng nhận đã xuất hiện trong bài
                codes_in_excerpt = re.findall(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b", checked.excerpt)
                code_already_in_article = bool(codes_in_excerpt) and all(
                    code.lower() in article_low for code in codes_in_excerpt
                )
                cert_tokens = re.findall(
                    r"\b(?:ocop(?:\s*\d\s*sao)?|vietgap|globalgap|haccp|iso\s*\d+|tcvn\s*\d+(?::\d+)?|tự công bố)\b",
                    excerpt_low,
                )
                cert_already_in_article = bool(cert_tokens) and any(
                    tok in article_low for tok in cert_tokens
                )
                # 2. Kiểm tra trường hợp LLM tự nhận xét bài viết đã đề cập nhưng lại chọn nhầm status
                note_says_present = (
                        ("bài viết đã đề cập" in note_low or "bài viết đề cập" in note_low)
                        and "chưa" not in note_low
                        and "không" not in note_low
                )

                if code_already_in_article or cert_already_in_article or note_says_present:
                    status = "present"
                    note = "Thông tin đã xuất hiện trong bài viết."
                else:
                    anchor = checked
            else:
                status = "missing_source_lacks"
                note = "Chưa có dữ liệu nguồn xác thực được cho trường này."

        results.append(
            ChecklistItem(
                field_id=fid,
                label=f["label"],
                required=bool(f["required"]),
                status=status,
                note=note,
                evidence_anchor=anchor,
            )
        )

    media_reminder = MediaReminder(
        needed=parsed.media_evidence_needed,
        reason=parsed.media_reason.strip(),
        detected_specs=[s.strip() for s in parsed.detected_specs if s.strip()],
    )
    return results, media_reminder, usage
