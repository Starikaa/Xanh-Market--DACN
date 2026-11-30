from __future__ import annotations

from aqp.schemas import (
    ChecklistItem,
    Claim,
    DimensionSummary,
    EvidenceStatus,
    FailureCode,
    TechnicalTermNote,
    ToneWarning,
)


def _spans_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def diagnose_claims(
    *,
    claims: list[Claim],
    tone_warnings: list[ToneWarning],
) -> list[Claim]:
    """Ánh xạ trạng thái D1 + anchor + cảnh báo D3 sang FailureCode (Bảng 23, giữ tách biệt với EvidenceStatus)."""
    diagnosed: list[Claim] = []

    for claim in claims:
        codes: list[FailureCode] = []

        if claim.evidence_status == EvidenceStatus.CONTRADICTORY:
            codes.append(FailureCode.ERR_MISINTERPRETATION)
        elif claim.evidence_status in (
            EvidenceStatus.INSUFFICIENT_EVIDENCE,
            EvidenceStatus.NEEDS_REVIEW,
        ):
            codes.append(FailureCode.ERR_UNSUPPORTED)

        has_valid_anchor = any(a.valid is True for a in claim.evidence_anchors)
        has_invalid_anchor = any(a.valid is False for a in claim.evidence_anchors)
        if has_invalid_anchor or (
            claim.evidence_status != EvidenceStatus.SUPPORTED and not has_valid_anchor
        ):
            if has_invalid_anchor or claim.evidence_status == EvidenceStatus.NEEDS_REVIEW:
                codes.append(FailureCode.ERR_TRACEABILITY)

        for tw in tone_warnings:
            if tw.span is not None and _spans_overlap(claim.span, tw.span):
                codes.append(FailureCode.ERR_TONE_MISMATCH)
                break
            if tw.excerpt and tw.excerpt.lower() in claim.text.lower():
                codes.append(FailureCode.ERR_TONE_MISMATCH)
                break

        # Giữ thứ tự, loại trùng
        unique_codes = list(dict.fromkeys(codes))
        diagnosed.append(claim.model_copy(update={"failure_codes": unique_codes}))

    return diagnosed


def compute_dimension_summary(
    *,
    claims: list[Claim],
    completeness: list[ChecklistItem],
    tone_warnings: list[ToneWarning],
    technical_notes: list[TechnicalTermNote],
    weights: dict[str, float],
) -> DimensionSummary:
    """Tính tổng hợp 4 chiều D1–D4 và cờ an toàn 'needs_review' độc lập với điểm tổng hợp (Mục 5.2.2)."""
    total_claims = len(claims)
    sup = sum(1 for c in claims if c.evidence_status == EvidenceStatus.SUPPORTED)
    con = sum(1 for c in claims if c.evidence_status == EvidenceStatus.CONTRADICTORY)
    ins = sum(1 for c in claims if c.evidence_status == EvidenceStatus.INSUFFICIENT_EVIDENCE)
    nrv = sum(1 for c in claims if c.evidence_status == EvidenceStatus.NEEDS_REVIEW)
    d1_rate = round(sup / total_claims, 4) if total_claims else 1.0

    # Chỉ tính tỷ lệ đầy đủ D2 trên các trường thực sự có dữ liệu trong hồ sơ nguồn (Bảng 22 & Mục 5.2.1)
    present = sum(1 for item in completeness if item.status == "present")
    missing_has = sum(1 for item in completeness if item.status == "missing_source_has")
    missing_lacks = sum(1 for item in completeness if item.status == "missing_source_lacks")
    grounded_fields = present + missing_has
    d2_rate = round(present / grounded_fields, 4) if grounded_fields > 0 else 1.0

    high_sev = sum(1 for w in tone_warnings if w.severity == "high")
    d3_score = max(0.0, 1.0 - 0.35 * high_sev - 0.15 * (len(tone_warnings) - high_sev))

    all_anchors = [a for c in claims for a in c.evidence_anchors]
    valid_anchors = sum(1 for a in all_anchors if a.valid is True)
    d4_rate = round(valid_anchors / len(all_anchors), 4) if all_anchors else (1.0 if sup == 0 else 0.0)

    q_raw = round(
        (
            weights.get("d1_consistency", 0.4) * d1_rate
            + weights.get("d2_completeness", 0.2) * d2_rate
            + weights.get("d3_tone", 0.2) * d3_score
            + weights.get("d4_traceability", 0.2) * d4_rate
        )
        * 100.0,
        1,
    )

    reasons: list[str] = []
    if con > 0:
        reasons.append(f"Có {con} luận điểm mâu thuẫn với dữ liệu nguồn.")
    if ins > 0:
        reasons.append(f"Có {ins} luận điểm chưa đủ bằng chứng trong tài liệu nguồn.")
    if nrv > 0:
        reasons.append(f"Có {nrv} luận điểm cần biên tập viên xác minh lại.")
    if high_sev > 0:
        reasons.append(f"Có {high_sev} cảnh báo văn phong hoặc ngôn ngữ quảng cáo mức cao.")
    if missing_has > 0:
        reasons.append(f"Thiếu {missing_has} thông tin quan trọng vốn có sẵn trong tài liệu nguồn.")

    return DimensionSummary(
        d1_supported_rate=d1_rate,
        d1_supported_count=sup,
        d1_contradictory_count=con,
        d1_insufficient_count=ins,
        d1_needs_review_count=nrv,
        d2_present_rate=d2_rate,
        d2_missing_source_has_count=missing_has,
        d2_missing_source_lacks_count=missing_lacks,
        d3_warning_count=len(tone_warnings),
        d3_high_severity_count=high_sev,
        d4_valid_anchor_rate=d4_rate,
        d4_technical_term_count=len(technical_notes),
        experimental_q_raw=q_raw,
        needs_review=len(reasons) > 0,
        needs_review_reasons=reasons,
    )
