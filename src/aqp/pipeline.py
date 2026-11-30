from __future__ import annotations

import time
import uuid

from aqp.anchors import validate_claim_anchors
from aqp.claims import extract_claims
from aqp.completeness import check_completeness
from aqp.config import AppConfig
from aqp.diagnose import compute_dimension_summary, diagnose_claims
from aqp.llm import LLMClient, LLMSchemaError
from aqp.normalize import compute_sha256, normalize_case
from aqp.recommend import (
    generate_claim_recommendations,
    generate_completeness_recommendations,
    generate_recommendations,
    generate_tone_recommendations,
)
from aqp.schemas import (
    Evaluation,
    EvidenceRecord,
    RunStatus,
    TokenUsage,
)
from aqp.tone import check_tone_and_readability
from aqp.verify import verify_claims


class QualityPipeline:
    """Điều phối luồng đánh giá đa chiều (D1–D4) theo Chương 5 và xử lý ngoại lệ Bảng 26."""

    def __init__(self, config: AppConfig, llm: LLMClient | None = None) -> None:
        self.config = config
        self.llm = llm or LLMClient(config.llm)

    def run(
        self,
        *,
        article_text: str,
        evidence: list[EvidenceRecord],
        product_type: str,
        case_id: str | None = None,
        session_id: str | None = None,
        article_version: int = 1,
        allow_empty_evidence: bool = False,
    ) -> Evaluation:
        t0 = time.perf_counter()
        normalized = normalize_case(
            article_text=article_text,
            evidence=evidence,
            product_type=product_type,
            case_id=case_id,
            allow_empty_evidence=allow_empty_evidence,
        )

        sid = session_id or f"SESSION-{uuid.uuid4().hex[:8].upper()}"
        eval_id = f"EVAL-{uuid.uuid4().hex[:8].upper()}"
        total_usage = TokenUsage()
        p_vers = self.config.pipeline.prompt_versions

        try:
            # Bước 3: Tách luận điểm nguyên tử + span chính xác
            claims, u1 = extract_claims(
                article_text=normalized.article_text,
                llm=self.llm,
                prompt_filename=p_vers["claim_extract"],
                disable_thinking=self.config.llm.disable_thinking_for_extract,
            )
            total_usage.add(u1)

            # Bước 4: Đối chiếu bằng chứng (tất định + LLM-as-a-Judge)
            verified_claims, u2 = verify_claims(
                claims=claims,
                evidence=normalized.evidence,
                llm=self.llm,
                prompt_filename=p_vers["judge"],
                batch_judge=self.config.llm.batch_judge,
                disable_thinking=self.config.llm.disable_thinking_for_judge,
            )
            total_usage.add(u2)

            # Bước 4b: Xác thực anchor bằng code (NFR4)
            anchored_claims = validate_claim_anchors(
                claims=verified_claims,
                evidence=normalized.evidence,
                threshold=self.config.pipeline.anchor_match_threshold,
            )

            # Chiều D2: Checklist đầy đủ + nhắc ảnh thực tế FR6
            completeness_items, media_reminder, u3 = check_completeness(
                article_text=normalized.article_text,
                evidence=normalized.evidence,
                product_type=normalized.product_type,
                llm=self.llm,
                prompt_filename=p_vers["completeness"],
                anchor_threshold=self.config.pipeline.anchor_match_threshold,
                disable_thinking=self.config.llm.disable_thinking_for_aux,
            )
            total_usage.add(u3)

            # Chiều D3 & D4: Cảnh báo văn phong + thuật ngữ cần bình dân hóa FR7
            tone_warnings, tech_notes, u4 = check_tone_and_readability(
                article_text=normalized.article_text,
                llm=self.llm,
                prompt_filename=p_vers["tone"],
                disable_thinking=self.config.llm.disable_thinking_for_aux,
            )
            total_usage.add(u4)

            # Bước 5: Chẩn đoán mã lỗi FailureCode (Bảng 23)
            diagnosed_claims = diagnose_claims(
                claims=anchored_claims,
                tone_warnings=tone_warnings,
            )

            # Bước 6: Sinh gợi ý bám evidence (Bảng 27)
            rec_claims, rec_completeness, rec_tone, u5 = generate_recommendations(
                claims=diagnosed_claims,
                completeness=completeness_items,
                tone_warnings=tone_warnings,
                llm=self.llm,
                prompt_filename=p_vers["rewrite"],
                disable_thinking=self.config.llm.disable_thinking_for_aux,
                article_text=normalized.article_text,
            )
            total_usage.add(u5)

            summary = compute_dimension_summary(
                claims=rec_claims,
                completeness=rec_completeness,
                tone_warnings=rec_tone,
                technical_notes=tech_notes,
                weights=self.config.pipeline.experimental_weights,
            )

            return Evaluation(
                case_id=normalized.case_id,
                session_id=sid,
                evaluation_id=eval_id,
                article_version=article_version,
                product_type=normalized.product_type,
                article_text=normalized.article_text,
                article_hash=normalized.article_hash,
                evidence_hash=normalized.evidence_hash,
                rubric_version=self.config.pipeline.rubric_version,
                prompt_versions=p_vers,
                model=self.config.llm.model,
                quant=self.config.llm.quant,
                claims=rec_claims,
                completeness=rec_completeness,
                media_reminder=media_reminder,
                tone_warnings=rec_tone,
                technical_notes=tech_notes,
                summary=summary,
                latency_s=round(time.perf_counter() - t0, 3),
                token_usage=total_usage,
                cost_usd=0.0,
                run_status=RunStatus.COMPLETED,
            )

        except LLMSchemaError as exc:
            # Ngoại lệ Bảng 26: Đầu ra mô hình sai schema -> đánh dấu EVALUATION_FAILED, không hiển thị dữ liệu lỗi
            return Evaluation(
                case_id=normalized.case_id,
                session_id=sid,
                evaluation_id=eval_id,
                article_version=article_version,
                product_type=normalized.product_type,
                article_text=normalized.article_text,
                article_hash=normalized.article_hash,
                evidence_hash=normalized.evidence_hash,
                rubric_version=self.config.pipeline.rubric_version,
                prompt_versions=p_vers,
                model=self.config.llm.model,
                quant=self.config.llm.quant,
                latency_s=round(time.perf_counter() - t0, 3),
                token_usage=total_usage,
                cost_usd=0.0,
                run_status=RunStatus.EVALUATION_FAILED,
                error_message=str(exc),
            )

    def run_step1_claims(
        self,
        *,
        article_text: str,
        evidence: list[EvidenceRecord],
        product_type: str,
        case_id: str | None = None,
        session_id: str | None = None,
        article_version: int = 1,
        allow_empty_evidence: bool = False,
    ) -> Evaluation:
        """Bước 1/3: Tách luận điểm, đối chiếu bằng chứng, xác thực anchor và sinh gợi ý sửa dữ kiện."""
        t0 = time.perf_counter()
        normalized = normalize_case(
            article_text=article_text,
            evidence=evidence,
            product_type=product_type,
            case_id=case_id,
            allow_empty_evidence=allow_empty_evidence,
        )
        sid = session_id or f"SESSION-{uuid.uuid4().hex[:8].upper()}"
        eval_id = f"EVAL-{uuid.uuid4().hex[:8].upper()}"
        total_usage = TokenUsage()
        p_vers = self.config.pipeline.prompt_versions

        try:
            claims, u1 = extract_claims(
                article_text=normalized.article_text,
                llm=self.llm,
                prompt_filename=p_vers["claim_extract"],
                disable_thinking=self.config.llm.disable_thinking_for_extract,
            )
            total_usage.add(u1)

            verified_claims, u2 = verify_claims(
                claims=claims,
                evidence=normalized.evidence,
                llm=self.llm,
                prompt_filename=p_vers["judge"],
                batch_judge=self.config.llm.batch_judge,
                disable_thinking=self.config.llm.disable_thinking_for_judge,
            )
            total_usage.add(u2)

            anchored_claims = validate_claim_anchors(
                claims=verified_claims,
                evidence=normalized.evidence,
                threshold=self.config.pipeline.anchor_match_threshold,
            )
            diagnosed_claims = diagnose_claims(claims=anchored_claims, tone_warnings=[])
            rec_claims, u3 = generate_claim_recommendations(
                claims=diagnosed_claims,
                llm=self.llm,
                prompt_filename=p_vers["rewrite"],
                disable_thinking=self.config.llm.disable_thinking_for_aux,
            )
            total_usage.add(u3)

            summary = compute_dimension_summary(
                claims=rec_claims,
                completeness=[],
                tone_warnings=[],
                technical_notes=[],
                weights=self.config.pipeline.experimental_weights,
            )
            return Evaluation(
                case_id=normalized.case_id,
                session_id=sid,
                evaluation_id=eval_id,
                article_version=article_version,
                product_type=normalized.product_type,
                article_text=normalized.article_text,
                article_hash=normalized.article_hash,
                evidence_hash=normalized.evidence_hash,
                rubric_version=self.config.pipeline.rubric_version,
                prompt_versions=p_vers,
                model=self.config.llm.model,
                quant=self.config.llm.quant,
                claims=rec_claims,
                summary=summary,
                latency_s=round(time.perf_counter() - t0, 3),
                token_usage=total_usage,
                cost_usd=0.0,
                run_status=RunStatus.COMPLETED,
            )
        except LLMSchemaError as exc:
            return Evaluation(
                case_id=normalized.case_id,
                session_id=sid,
                evaluation_id=eval_id,
                article_version=article_version,
                product_type=normalized.product_type,
                article_text=normalized.article_text,
                article_hash=normalized.article_hash,
                evidence_hash=normalized.evidence_hash,
                rubric_version=self.config.pipeline.rubric_version,
                prompt_versions=p_vers,
                model=self.config.llm.model,
                quant=self.config.llm.quant,
                latency_s=round(time.perf_counter() - t0, 3),
                token_usage=total_usage,
                cost_usd=0.0,
                run_status=RunStatus.EVALUATION_FAILED,
                error_message=str(exc),
            )

    def run_step2_completeness(
        self,
        *,
        evaluation: Evaluation,
        article_text: str,
        evidence: list[EvidenceRecord],
    ) -> Evaluation:
        """Bước 2/3: Kiểm tra tính đầy đủ trên văn bản đã chỉnh sửa sau Bước 1."""
        t0 = time.perf_counter()
        clean_text = article_text.strip()
        if not clean_text:
            raise ValueError("Nội dung bài viết không được để trống.")

        p_vers = self.config.pipeline.prompt_versions
        usage = evaluation.token_usage.model_copy()

        completeness_items, media_reminder, u1 = check_completeness(
            article_text=clean_text,
            evidence=evidence,
            product_type=evaluation.product_type,
            llm=self.llm,
            prompt_filename=p_vers["completeness"],
            anchor_threshold=self.config.pipeline.anchor_match_threshold,
            disable_thinking=self.config.llm.disable_thinking_for_aux,
        )
        usage.add(u1)

        rec_completeness, u2 = generate_completeness_recommendations(
            completeness=completeness_items,
            llm=self.llm,
            prompt_filename=p_vers["rewrite"],
            article_text=clean_text,
            disable_thinking=self.config.llm.disable_thinking_for_aux,
        )
        usage.add(u2)

        summary = compute_dimension_summary(
            claims=evaluation.claims,
            completeness=rec_completeness,
            tone_warnings=evaluation.tone_warnings,
            technical_notes=evaluation.technical_notes,
            weights=self.config.pipeline.experimental_weights,
        )
        return evaluation.model_copy(
            update={
                "article_text": clean_text,
                "article_hash": compute_sha256(clean_text),
                "completeness": rec_completeness,
                "media_reminder": media_reminder,
                "summary": summary,
                "latency_s": round(evaluation.latency_s + (time.perf_counter() - t0), 3),
                "token_usage": usage,
            }
        )

    def run_step3_tone(
        self,
        *,
        evaluation: Evaluation,
        article_text: str,
    ) -> Evaluation:
        """Bước 3/3: Rà soát văn phong và bình dân hóa thông số trên văn bản đã hoàn thiện sau Bước 2."""
        t0 = time.perf_counter()
        clean_text = article_text.strip()
        if not clean_text:
            raise ValueError("Nội dung bài viết không được để trống.")

        p_vers = self.config.pipeline.prompt_versions
        usage = evaluation.token_usage.model_copy()

        tone_warnings, tech_notes, u1 = check_tone_and_readability(
            article_text=clean_text,
            llm=self.llm,
            prompt_filename=p_vers["tone"],
            disable_thinking=self.config.llm.disable_thinking_for_aux,
        )
        usage.add(u1)

        rec_tone, u2 = generate_tone_recommendations(
            tone_warnings=tone_warnings,
            llm=self.llm,
            prompt_filename=p_vers["rewrite"],
            claims=None,
            disable_thinking=self.config.llm.disable_thinking_for_aux,
        )
        usage.add(u2)

        summary = compute_dimension_summary(
            claims=evaluation.claims,
            completeness=evaluation.completeness,
            tone_warnings=rec_tone,
            technical_notes=tech_notes,
            weights=self.config.pipeline.experimental_weights,
        )
        return evaluation.model_copy(
            update={
                "article_text": clean_text,
                "article_hash": compute_sha256(clean_text),
                "tone_warnings": rec_tone,
                "technical_notes": tech_notes,
                "summary": summary,
                "latency_s": round(evaluation.latency_s + (time.perf_counter() - t0), 3),
                "token_usage": usage,
            }
        )
