from __future__ import annotations

from aqp.schemas import EvidenceRecord


def format_evidence_context(evidence: list[EvidenceRecord]) -> str:
    """Đóng gói toàn bộ evidence kèm định danh source_id/record_id cho prompt PoC."""
    if not evidence:
        return "(Không có dữ liệu bằng chứng được cung cấp.)"

    blocks: list[str] = []
    for rec in evidence:
        meta_str = ""
        if rec.meta:
            meta_parts = [f"{k}={v}" for k, v in rec.meta.items()]
            meta_str = f" ({', '.join(meta_parts)})"
        blocks.append(f"[{rec.source_id} | {rec.record_id}]{meta_str}: {rec.text}")
    return "\n".join(blocks)


def index_evidence(evidence: list[EvidenceRecord]) -> dict[tuple[str, str], EvidenceRecord]:
    """Tạo bảng tra cứu nhanh theo (source_id, record_id)."""
    return {(rec.source_id, rec.record_id): rec for rec in evidence}
