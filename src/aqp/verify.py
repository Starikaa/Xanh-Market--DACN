from __future__ import annotations

import re

from pydantic import BaseModel

from aqp.config import load_prompt
from aqp.llm import LLMClient, LLMSchemaError
from aqp.retrieve import format_evidence_context
from aqp.schemas import Anchor, Claim, EvidenceRecord, EvidenceStatus, TokenUsage

# Mẫu trích xuất ngày (dd/mm/yyyy hoặc dd/mm) và số đo kèm đơn vị phổ biến trong nông nghiệp
_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
_METRIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("brix", re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:độ\s*)?brix\b", re.IGNORECASE)),
    ("ph", re.compile(r"\bph(?:\s*đất|\s*trung\s*bình)?\s*(?:ở\s*mức|đạt|là|:)?\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)),
    ("ec", re.compile(r"\bec\s*(?:ở\s*mức|đạt|là|:)?\s*(\d+(?:[.,]\d+)?)\s*ms/cm\b", re.IGNORECASE)),
    ("humidity", re.compile(r"độ\s*ẩm(?:\s*đất)?\s*(?:ở\s*mức|đạt|là|:)?\s*(\d+(?:[.,]\d+)?)\s*%", re.IGNORECASE)),
    ("yield_kg", re.compile(r"(\d+(?:[.,]\d+)?)\s*kg\b", re.IGNORECASE)),
]
_NON_HARVEST_DATE_RE = re.compile(
    r"(?:trước|sau|cách\s+ly(?:\s+trước)?|kiểm\s+tra(?:\s+nhanh)?\s+trước)\s+(?:khi\s+)?thu\s+hoạch[^.;\n]*?\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b",
    re.IGNORECASE,
)
_NON_HARVEST_CONTEXT_RE = re.compile(
    r"(?:trước|sau|cách\s+ly(?:\s+trước)?|kiểm\s+tra(?:\s+nhanh)?\s+trước)\s+(?:khi\s+)?thu\s+hoạch",
    re.IGNORECASE,
)


def _extract_harvest_dates(text: str) -> set[tuple[int, int, int | None]]:
    """Chỉ lấy ngày của sự kiện thu hoạch thật, bỏ qua các mốc 'trước/sau thu hoạch'."""
    cleaned = _NON_HARVEST_DATE_RE.sub(" ", text)
    cleaned = _NON_HARVEST_CONTEXT_RE.sub(" ", cleaned)
    if "thu hoạch" not in cleaned.lower():
        return set()
    return _extract_dates(cleaned)

class JudgeAnchorOut(BaseModel):
    source_id: str
    record_id: str
    excerpt: str


class SingleJudgeResponse(BaseModel):
    # Thứ tự bắt buộc theo Mục 0 & 4.4: reason TRƯỚC status (Reasoning-before-Scoring)
    reason: str
    status: EvidenceStatus
    anchors: list[JudgeAnchorOut]


class BatchJudgeItem(BaseModel):
    claim_id: str
    reason: str
    status: EvidenceStatus
    anchors: list[JudgeAnchorOut]


class BatchJudgeResponse(BaseModel):
    results: list[BatchJudgeItem]


def _normalize_float(raw: str) -> float:
    return float(raw.replace(",", "."))


def _extract_dates(text: str) -> set[tuple[int, int, int | None]]:
    found: set[tuple[int, int, int | None]] = set()
    for d, m, y in _DATE_RE.findall(text):
        year = int(y) if y else None
        if year is not None and year < 100:
            year += 2000
        found.add((int(d), int(m), year))
    return found


def _dates_equal(a: tuple[int, int, int | None], b: tuple[int, int, int | None]) -> bool:
    if a[0] != b[0] or a[1] != b[1]:
        return False
    return a[2] is None or b[2] is None or a[2] == b[2]


def _format_date(d: tuple[int, int, int | None]) -> str:
    return f"{d[0]:02d}/{d[1]:02d}/{d[2]}" if d[2] else f"{d[0]:02d}/{d[1]:02d}"


def check_deterministic_contradiction(
    claim: Claim,
    evidence: list[EvidenceRecord],
) -> Claim | None:
    """Bước 1 tất định: gom toàn bộ mâu thuẫn về thông số đo và ngày thu hoạch trong cùng một luận điểm."""
    reasons: list[str] = []
    anchors_map: dict[tuple[str, str], Anchor] = {}

    # 1. So sánh thông số đo kèm đơn vị (Brix, pH, EC, độ ẩm, kg)
    for metric_name, pattern in _METRIC_PATTERNS:
        claim_matches = pattern.findall(claim.text)
        if not claim_matches:
            continue
        claim_vals = {_normalize_float(v) for v in claim_matches}
        ev_vals: set[float] = set()
        ev_recs: list[EvidenceRecord] = []
        for rec in evidence:
            rec_matches = pattern.findall(rec.text)
            if rec_matches:
                for rv in rec_matches:
                    ev_vals.add(_normalize_float(rv))
                ev_recs.append(rec)
        if ev_vals and claim_vals.isdisjoint(ev_vals):
            c_str = ", ".join(str(v) for v in sorted(claim_vals))
            e_str = ", ".join(str(v) for v in sorted(ev_vals))
            reasons.append(
                f"Mâu thuẫn số liệu ({metric_name.upper()}): bài viết nêu {c_str} "
                f"nhưng dữ liệu nguồn ghi nhận {e_str}."
            )
            for rec in ev_recs:
                anchors_map[(rec.source_id, rec.record_id)] = Anchor(
                    source_id=rec.source_id,
                    record_id=rec.record_id,
                    excerpt=rec.text,
                )

    # 2. So sánh ngày thu hoạch trực tiếp nếu cả claim và record đều nhắc đến "thu hoạch"
    if "thu hoạch" in claim.text.lower():
        claim_dates = _extract_harvest_dates(claim.text)
        if claim_dates:
            ev_dates: list[tuple[tuple[int, int, int | None], EvidenceRecord]] = []
            for rec in evidence:
                for dt in _extract_harvest_dates(rec.text):
                    ev_dates.append((dt, rec))
            if ev_dates:
                matched_any = any(
                    _dates_equal(cd, ed) for cd in claim_dates for ed, _ in ev_dates
                )
                if not matched_any:
                    c_str = ", ".join(_format_date(d) for d in sorted(claim_dates))
                    e_str = ", ".join(sorted({_format_date(ed) for ed, _ in ev_dates}))
                    reasons.append(
                        f"Mâu thuẫn ngày thu hoạch: bài viết ghi {c_str} "
                        f"nhưng nhật ký nguồn ghi {e_str}."
                    )
                    for _, rec in ev_dates:
                        anchors_map[(rec.source_id, rec.record_id)] = Anchor(
                            source_id=rec.source_id,
                            record_id=rec.record_id,
                            excerpt=rec.text,
                        )

    if not reasons:
        return None

    return claim.model_copy(
        update={
            "evidence_status": EvidenceStatus.CONTRADICTORY,
            "reason": " ".join(reasons),
            "evidence_anchors": list(anchors_map.values()),
            "verified_by": "deterministic_rule",
        }
    )


def verify_claims(
    *,
    claims: list[Claim],
    evidence: list[EvidenceRecord],
    llm: LLMClient,
    prompt_filename: str,
    batch_judge: bool = True,
    disable_thinking: bool = False,
) -> tuple[list[Claim], TokenUsage]:
    """Đối chiếu từng luận điểm với bằng chứng: Bước 1 tất định + Bước 2 LLM-as-a-Judge."""
    total_usage = TokenUsage()
    if not claims:
        return [], total_usage

    # Ngoại lệ Bảng 26: evidence rỗng -> không kết luận sai, đánh dấu INSUFFICIENT_EVIDENCE
    if not evidence:
        return [
            claim.model_copy(
                update={
                    "evidence_status": EvidenceStatus.INSUFFICIENT_EVIDENCE,
                    "reason": "Chưa có dữ liệu bằng chứng được cung cấp để kiểm chứng luận điểm này.",
                    "evidence_anchors": [],
                    "verified_by": "empty_evidence",
                }
            )
            for claim in claims
        ], total_usage

    resolved: dict[str, Claim] = {}
    remaining: list[Claim] = []

    for claim in claims:
        det = check_deterministic_contradiction(claim, evidence)
        if det is not None:
            resolved[claim.claim_id] = det
        else:
            remaining.append(claim)

    if remaining:
        system_prompt = load_prompt(prompt_filename)
        evidence_ctx = format_evidence_context(evidence)

        if batch_judge:
            claims_block = "\n".join(f"- {c.claim_id}: {c.text}" for c in remaining)
            user_prompt = (
                f"=== TẬP DỮ LIỆU BẰNG CHỨNG (EVIDENCE) ===\n{evidence_ctx}\n\n"
                f"=== DANH SÁCH LUẬN ĐIỂM CẦN ĐỐI CHIẾU ===\n{claims_block}\n\n"
                "Hãy đối chiếu ĐẦY ĐỦ tất cả claim_id ở trên và trả về JSON."
            )
            parsed, usage, _ = llm.call_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=BatchJudgeResponse,
                schema_name="batch_claim_judge",
                disable_thinking=disable_thinking,
            )
            total_usage.add(usage)
            by_id = {item.claim_id: item for item in parsed.results}
            for claim in remaining:
                if claim.claim_id not in by_id:
                    raise LLMSchemaError(
                        f"LLM Judge thiếu kết quả đối chiếu cho '{claim.claim_id}'."
                    )
                res = by_id[claim.claim_id]
                resolved[claim.claim_id] = claim.model_copy(
                    update={
                        "evidence_status": res.status,
                        "reason": res.reason.strip(),
                        "evidence_anchors": [
                            Anchor(
                                source_id=a.source_id.strip(),
                                record_id=a.record_id.strip(),
                                excerpt=a.excerpt.strip(),
                            )
                            for a in res.anchors
                        ],
                        "verified_by": "llm_judge",
                    }
                )
        else:
            for claim in remaining:
                user_prompt = (
                    f"=== TẬP DỮ LIỆU BẰNG CHỨNG (EVIDENCE) ===\n{evidence_ctx}\n\n"
                    f"=== LUẬN ĐIỂM CẦN ĐỐI CHIẾU ({claim.claim_id}) ===\n{claim.text}"
                )
                parsed, usage, _ = llm.call_structured(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_model=SingleJudgeResponse,
                    schema_name="single_claim_judge",
                    disable_thinking=disable_thinking,
                )
                total_usage.add(usage)
                resolved[claim.claim_id] = claim.model_copy(
                    update={
                        "evidence_status": parsed.status,
                        "reason": parsed.reason.strip(),
                        "evidence_anchors": [
                            Anchor(
                                source_id=a.source_id.strip(),
                                record_id=a.record_id.strip(),
                                excerpt=a.excerpt.strip(),
                            )
                            for a in parsed.anchors
                        ],
                        "verified_by": "llm_judge",
                    }
                )

    return [resolved[c.claim_id] for c in claims], total_usage
