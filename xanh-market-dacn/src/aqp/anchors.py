from __future__ import annotations

import re

from rapidfuzz import fuzz

from aqp.retrieve import index_evidence
from aqp.schemas import Anchor, Claim, EvidenceRecord, EvidenceStatus


def _normalize_for_match(text: str) -> str:
    lowered = text.lower().strip()
    lowered = re.sub(r"[–—−]", "-", lowered)
    lowered = re.sub(r"[“”\"'‘’]", "", lowered)
    lowered = re.sub(r"\s+", " ", lowered)
    return lowered.strip(" .;:,")


def _score_against_text(norm_excerpt: str, norm_target: str) -> float:
    if not norm_excerpt or not norm_target:
        return 0.0
    if norm_excerpt in norm_target:
        return 100.0
    return float(fuzz.partial_ratio(norm_excerpt, norm_target))


def validate_anchor(
    anchor: Anchor,
    evidence_index: dict[tuple[str, str], EvidenceRecord],
    threshold: float = 85.0,
) -> Anchor:
    """Kiểm tra bằng code xem excerpt có tồn tại thật trong tập bằng chứng đã nạp hay không (NFR4)."""
    norm_excerpt = _normalize_for_match(anchor.excerpt)
    if not norm_excerpt or not evidence_index:
        return anchor.model_copy(update={"valid": False, "match_score": 0.0})

    # 1. Kiểm tra trực tiếp đúng (source_id, record_id)
    record = evidence_index.get((anchor.source_id, anchor.record_id))
    if record is not None:
        direct_score = _score_against_text(norm_excerpt, _normalize_for_match(record.text))
        if direct_score >= threshold:
            return anchor.model_copy(update={"valid": True, "match_score": round(direct_score, 2)})

    all_records = list(evidence_index.values())
    same_source = [r for r in all_records if r.source_id == anchor.source_id]
    other_sources = [r for r in all_records if r.source_id != anchor.source_id]
    ordered_records = same_source + other_sources

    # 2. Tự động tìm đúng record_id nếu LLM ghi nhầm mã dòng (ví dụ REC-PDF-02 thay vì PDF-P1-002)
    best_rec: EvidenceRecord | None = None
    best_score = 0.0
    for rec in ordered_records:
        score = _score_against_text(norm_excerpt, _normalize_for_match(rec.text))
        if score > best_score:
            best_score = score
            best_rec = rec
        if score == 100.0:
            break

    if best_rec is not None and best_score >= threshold:
        return anchor.model_copy(
            update={
                "source_id": best_rec.source_id,
                "record_id": best_rec.record_id,
                "valid": True,
                "match_score": round(best_score, 2),
            }
        )

    # 3. Kiểm tra trên toàn văn đã ghép của từng nguồn (xử lý đoạn trích nằm trải nhiều dòng PDF/TXT)
    grouped: dict[str, list[EvidenceRecord]] = {}
    for rec in ordered_records:
        grouped.setdefault(rec.source_id, []).append(rec)

    joined_by_source = {
        sid: _normalize_for_match(" ".join(r.text for r in recs))
        for sid, recs in grouped.items()
    }
    for sid, norm_joined in joined_by_source.items():
        score = _score_against_text(norm_excerpt, norm_joined)
        if score >= threshold:
            primary_rec = max(
                grouped[sid],
                key=lambda r: _score_against_text(norm_excerpt, _normalize_for_match(r.text)),
            )
            return anchor.model_copy(
                update={
                    "source_id": primary_rec.source_id,
                    "record_id": primary_rec.record_id,
                    "valid": True,
                    "match_score": round(score, 2),
                }
            )

    # 4. Hỗ trợ đoạn trích ghép từ nhiều mảnh thông tin rời rạc có thật trong nguồn (phân tách bởi ; / ... / |)
    raw_clauses = re.split(r"\s*(?:\.\.\.|…|;|\||\n)\s*", anchor.excerpt)
    clauses = [_normalize_for_match(c) for c in raw_clauses if len(_normalize_for_match(c)) >= 6]
    if len(clauses) >= 2:
        all_joined = list(joined_by_source.values())
        clause_scores = [
            max((_score_against_text(c, nj) for nj in all_joined), default=0.0)
            for c in clauses
        ]
        if all(sc >= threshold for sc in clause_scores):
            avg_score = sum(clause_scores) / len(clause_scores)
            primary_rec = best_rec or ordered_records[0]
            return anchor.model_copy(
                update={
                    "source_id": primary_rec.source_id,
                    "record_id": primary_rec.record_id,
                    "valid": True,
                    "match_score": round(avg_score, 2),
                }
            )

    return anchor.model_copy(update={"valid": False, "match_score": round(best_score, 2)})


def validate_claim_anchors(
    claims: list[Claim],
    evidence: list[EvidenceRecord],
    threshold: float = 85.0,
) -> list[Claim]:
    """Xác thực toàn bộ anchor của các claim và thực thi NFR4 (100% SUPPORTED phải có anchor hợp lệ)."""
    evidence_index = index_evidence(evidence)
    validated_claims: list[Claim] = []

    for claim in claims:
        checked_anchors = [
            validate_anchor(anchor, evidence_index, threshold=threshold)
            for anchor in claim.evidence_anchors
        ]
        has_valid_anchor = any(a.valid is True for a in checked_anchors)

        new_status = claim.evidence_status
        new_reason = claim.reason
        if new_status == EvidenceStatus.SUPPORTED and not has_valid_anchor:
            new_status = EvidenceStatus.INSUFFICIENT_EVIDENCE
            new_reason = (
                f"{claim.reason} (Không tìm thấy đoạn trích khớp trực tiếp trong tài liệu nguồn đã tải lên.)"
            ).strip()

        validated_claims.append(
            claim.model_copy(
                update={
                    "evidence_status": new_status,
                    "reason": new_reason,
                    "evidence_anchors": checked_anchors,
                }
            )
        )

    return validated_claims