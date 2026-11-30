from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook

from aqp.anchors import validate_claim_anchors
from aqp.config import AppConfig, LLMConfig, PipelineConfig
from aqp.diagnose import compute_dimension_summary, diagnose_claims
from aqp.editmetrics import compute_edit_metrics
from aqp.llm import LLMSchemaError
from aqp.normalize import normalize_case, parse_evidence_file, parse_evidence_text
from aqp.pipeline import QualityPipeline
from aqp.schemas import (
    Anchor,
    Claim,
    EvidenceRecord,
    EvidenceStatus,
    FailureCode,
    RunStatus,
    TokenUsage,
    ToneWarning,
)
from aqp.storage import Storage, export_evaluation_json, export_evaluation_xlsx
from aqp.verify import check_deterministic_contradiction


def _sample_evidence() -> list[EvidenceRecord]:
    return [
        EvidenceRecord(
            source_id="SRC-001",
            record_id="REC-001",
            text="Ngày 20/10/2026: Thu hoạch lô XHL-09 giống xoài Cát Hòa Lộc.",
        ),
        EvidenceRecord(
            source_id="SRC-001",
            record_id="REC-002",
            text="Đo mẫu ngẫu nhiên ngày 20/10/2026: độ ngọt đạt 15.5 độ Brix.",
        ),
    ]


def test_normalize_empty_article_raises() -> None:
    with pytest.raises(ValueError, match="Vui lòng cung cấp đầy đủ"):
        normalize_case(article_text="   ", evidence=_sample_evidence(), product_type="specialty_fruit")


def test_normalize_immutability_and_hash() -> None:
    ev = _sample_evidence()
    case1 = normalize_case(
        article_text="Xoài thu hoạch ngày 20/10/2026.",
        evidence=ev,
        product_type="specialty_fruit",
    )
    case2 = normalize_case(
        article_text="Xoài thu hoạch ngày 20/10/2026.",
        evidence=ev,
        product_type="specialty_fruit",
    )
    assert case1.article_hash == case2.article_hash
    assert case1.evidence_hash == case2.evidence_hash


def test_parse_evidence_docx_and_xlsx() -> None:
    doc = Document()
    doc.add_paragraph("Ngày 20/10/2026: Thu hoạch 420 kg xoài.")
    buf_doc = io.BytesIO()
    doc.save(buf_doc)
    recs_doc = parse_evidence_file("nhat_ky.docx", buf_doc.getvalue())
    assert len(recs_doc) == 1
    assert "420 kg" in recs_doc[0].text

    wb = Workbook()
    ws = wb.active
    ws.append(["record_id", "text"])
    ws.append(["REC-X1", "pH đất 6.2, EC 1.2 mS/cm"])
    buf_xls = io.BytesIO()
    wb.save(buf_xls)
    recs_xls = parse_evidence_file("sensor.xlsx", buf_xls.getvalue())
    assert len(recs_xls) == 1
    assert recs_xls[0].record_id == "REC-X1"


def test_deterministic_contradiction_brix_and_date() -> None:
    ev = _sample_evidence()
    c_brix = Claim(claim_id="CLM-001", text="Độ ngọt đạt 18 độ Brix.", span=(0, 23))
    res_brix = check_deterministic_contradiction(c_brix, ev)
    assert res_brix is not None
    assert res_brix.evidence_status == EvidenceStatus.CONTRADICTORY
    assert "18" in res_brix.reason and "15.5" in res_brix.reason

    c_date = Claim(claim_id="CLM-002", text="Lô xoài được thu hoạch ngày 22/10/2026.", span=(0, 39))
    res_date = check_deterministic_contradiction(c_date, ev)
    assert res_date is not None
    assert res_date.evidence_status == EvidenceStatus.CONTRADICTORY


def test_anchor_validator_enforces_nfr4() -> None:
    ev = _sample_evidence()
    fake_claim = Claim(
        claim_id="CLM-001",
        text="Sản phẩm đạt chuẩn GlobalGAP.",
        span=(0, 29),
        evidence_status=EvidenceStatus.SUPPORTED,
        reason="Fake judge support",
        evidence_anchors=[
            Anchor(source_id="SRC-001", record_id="REC-001", excerpt="Đạt chứng nhận GlobalGAP 2026")
        ],
    )
    checked = validate_claim_anchors([fake_claim], ev, threshold=85.0)
    assert checked[0].evidence_anchors[0].valid is False
    assert checked[0].evidence_status == EvidenceStatus.INSUFFICIENT_EVIDENCE


def test_diagnose_mapping_and_needs_review() -> None:
    claims = [
        Claim(
            claim_id="CLM-001",
            text="Độ ngọt đạt 18 độ Brix.",
            span=(0, 23),
            evidence_status=EvidenceStatus.CONTRADICTORY,
            evidence_anchors=[Anchor(source_id="SRC-001", record_id="REC-002", excerpt="15.5 độ Brix", valid=True)],
        )
    ]
    tw = ToneWarning(
        warning_id="TONE-R001",
        rule_id="TONE-001",
        excerpt="thần dược",
        span=(30, 39),
        severity="high",
        reason="Phóng đại",
        source="rule",
    )
    diagnosed = diagnose_claims(claims=claims, tone_warnings=[tw])
    assert FailureCode.ERR_MISINTERPRETATION in diagnosed[0].failure_codes
    summary = compute_dimension_summary(
        claims=diagnosed,
        completeness=[],
        tone_warnings=[tw],
        technical_notes=[],
        weights={"d1_consistency": 0.4, "d2_completeness": 0.2, "d3_tone": 0.2, "d4_traceability": 0.2},
    )
    assert summary.needs_review is True


def test_edit_metrics_formula_4() -> None:
    m_same = compute_edit_metrics(
        initial_text="Xoài thu hoạch ngày 20/10.",
        edited_text="Xoài thu hoạch ngày 20/10.",
        active_review_seconds=12.5,
    )
    assert m_same.edit_ratio == 0.0
    assert m_same.unchanged is True

    m_diff = compute_edit_metrics(
        initial_text="Xoài thu hoạch ngày 22/10 đạt 18 Brix.",
        edited_text="Xoài thu hoạch ngày 20/10 đạt 15 Brix.",
        active_review_seconds=45.0,
    )
    assert m_diff.unchanged is False
    assert m_diff.words_substituted == 2
    assert m_diff.edit_ratio == round((2 / 9) * 100.0, 2)


def test_storage_and_export_roundtrip(tmp_path: Path) -> None:
    store = Storage(tmp_path / "test.db")
    user = store.register_user("chien", "123456", "Minh Chiến")
    art = store.create_article(
        user_id=user["user_id"],
        title="Bài test",
        product_type="specialty_fruit",
        initial_text="Xoài thu hoạch ngày 22/10/2026.",
    )
    ev = _sample_evidence()
    store.add_evidence_source(
        article_id=art["article_id"],
        user_id=user["user_id"],
        filename="evidence.json",
        file_type=".json",
        raw_bytes=b"[]",
        records=ev,
    )

    # Mô phỏng LLM trả sai schema -> pipeline phải trả EVALUATION_FAILED (Bảng 26)
    class FailingLLM:
        def call_structured(self, **kwargs):
            raise LLMSchemaError("Schema mismatch simulated")

    cfg = AppConfig(
        llm=LLMConfig(
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="qwen3-8b",
            quant="Q4_K_M",
            temperature=0.0,
            timeout_s=30,
            max_retries=1,
            batch_judge=True,
            disable_thinking_for_extract=True,
            disable_thinking_for_judge=False,
            disable_thinking_for_aux=True,
        ),
        pipeline=PipelineConfig(
            rubric_version="v1.0",
            anchor_match_threshold=85.0,
            prompt_versions={
                "claim_extract": "claim_extract.v1.md",
                "judge": "judge.v1.md",
                "completeness": "completeness.v1.md",
                "tone": "tone.v1.md",
                "rewrite": "rewrite.v1.md",
            },
            experimental_weights={"d1_consistency": 0.4, "d2_completeness": 0.2, "d3_tone": 0.2, "d4_traceability": 0.2},
        ),
        db_path=tmp_path / "test.db",
    )
    pipe = QualityPipeline(cfg, llm=FailingLLM())  # type: ignore[arg-type]
    ev_failed = pipe.run(
        article_text="Xoài thu hoạch ngày 22/10/2026.",
        evidence=ev,
        product_type="specialty_fruit",
    )
    assert ev_failed.run_status == RunStatus.EVALUATION_FAILED

    store.save_evaluation(art["article_id"], user["user_id"], ev_failed)
    loaded = store.get_evaluation(art["article_id"], user["user_id"], ev_failed.evaluation_id)
    assert loaded.evaluation_id == ev_failed.evaluation_id

    json_out = export_evaluation_json(loaded)
    assert json.loads(json_out)["run_status"] == "EVALUATION_FAILED"
    xlsx_bytes = export_evaluation_xlsx(loaded, summary_only=True)
    assert len(xlsx_bytes) > 0
