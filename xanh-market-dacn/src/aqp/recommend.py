from __future__ import annotations

from pydantic import BaseModel

from aqp.config import load_prompt
from aqp.llm import LLMClient
from aqp.schemas import (
    ChecklistItem,
    Claim,
    EvidenceStatus,
    FailureCode,
    Suggestion,
    TokenUsage,
    ToneWarning,
)


class RewriteResponse(BaseModel):
    suggested_text: str
    limit_note: str

_TONE_SOFTEN_SYSTEM_PROMPT = """Bạn là biên tập viên truyền thông nông sản chuyên chỉnh sửa văn phong trung tính, mộc mạc.

Quy tắc bắt buộc:
1. Viết lại trọn vẹn câu văn gốc bằng giọng văn chân thật, trung tính; loại bỏ các từ ngữ phóng đại, khẳng định tuyệt đối ("100%", "tuyệt đối", "số 1") hoặc tuyên bố chữa bệnh/thần dược ("thần dược", "chữa khỏi", "tăng cường miễn dịch").
2. Giữ lại phần thông tin thực tế đã có trong câu gốc (nếu có); TUYỆT ĐỐI không tự bịa thêm công dụng y tế, chứng nhận hay số liệu mới.
3. Nếu toàn bộ câu chỉ là lời quảng cáo phóng đại không chứa dữ kiện thực tế nào có thể giữ lại, hãy trả về `suggested_text` là chuỗi rỗng "" và ghi rõ trong `limit_note` rằng biên tập viên nên lược bỏ câu này.
4. TUYỆT ĐỐI KHÔNG viết lời giải thích hay câu từ chối (như "Không có bằng chứng hỗ trợ...", "Không thể xác định...") vào trường `suggested_text`.
5. Trả về đúng JSON theo schema yêu cầu."""

_META_REFUSAL_CUES = (
    "không có bằng chứng",
    "không đủ bằng chứng",
    "không thể xác định",
    "không thể hiệu đính",
    "không đủ dữ kiện",
    "vui lòng bổ sung",
    "chưa có dữ liệu nguồn",
)

_NEGATIVE_DENIAL_CUES = (
    "chưa đạt",
    "chưa đăng ký",
    "chưa có chứng nhận",
    "không đạt",
    "không có chứng nhận",
    "không đăng ký",
)

def _is_meta_refusal(text: str) -> bool:
    low = text.strip().lower()
    return any(cue in low for cue in _META_REFUSAL_CUES)

def _generate_grounded_rewrite(
    *,
    llm: LLMClient,
    prompt_filename: str,
    task_instruction: str,
    target_text: str,
    evidence_excerpts: list[str],
    disable_thinking: bool = True,
) -> tuple[RewriteResponse, TokenUsage]:
    system_prompt = load_prompt(prompt_filename)
    ev_block = "\n".join(f"- {ex}" for ex in evidence_excerpts) if evidence_excerpts else "(Không có)"
    user_prompt = (
        f"Nhiệm vụ: {task_instruction}\n\n"
        f"Đoạn văn gốc cần sửa:\n{target_text}\n\n"
        f"Bằng chứng căn cứ (CHỈ được dùng dữ kiện bên dưới):\n{ev_block}"
    )
    parsed, usage, _ = llm.call_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=RewriteResponse,
        schema_name="grounded_rewrite",
        disable_thinking=disable_thinking,
    )
    return parsed, usage


def generate_claim_recommendations(
    *,
    claims: list[Claim],
    llm: LLMClient,
    prompt_filename: str,
    disable_thinking: bool = True,
) -> tuple[list[Claim], TokenUsage]:
    total_usage = TokenUsage()
    updated_claims: list[Claim] = []

    for claim in claims:
        valid_anchors = [a for a in claim.evidence_anchors if a.valid is True]
        codes = set(claim.failure_codes)

        if FailureCode.ERR_MISINTERPRETATION in codes and valid_anchors:
            evidence_texts = [a.excerpt for a in valid_anchors]
            ev_joined_lower = " ".join(evidence_texts).lower()
            # Chỉ coi là phủ định chứng nhận khi chính tài liệu nguồn ghi rõ "chưa/không đạt chứng nhận"
            evidence_explicitly_denies = any(cue in ev_joined_lower for cue in _NEGATIVE_DENIAL_CUES)

            if evidence_explicitly_denies:
                suggestion = Suggestion(
                    action_type="remove_claim",
                    title="Đề xuất lược bỏ thông tin chưa được chứng nhận",
                    text=None,
                    grounded_in=valid_anchors,
                    limit_note=(
                        "Tài liệu nguồn xác nhận lô hàng chưa có chứng nhận/đặc tính này. "
                        "Nên lược bỏ khỏi bài viết thay vì ghi câu phủ định gây giảm uy tín sản phẩm."
                    ),
                    requires_confirmation=True,
                )
            else:
                rw, usage = _generate_grounded_rewrite(
                    llm=llm,
                    prompt_filename=prompt_filename,
                    task_instruction=(
                        f"Sửa lại câu văn gốc để thay thế đúng số liệu, ngày tháng hoặc chi tiết sai lệch theo bằng chứng ({claim.reason}). "
                        "BẮT BUỘC viết lại trọn vẹn câu văn đã sửa vào trường `suggested_text`, KHÔNG được để chuỗi rỗng."
                    ),
                    target_text=claim.text,
                    evidence_excerpts=evidence_texts,
                    disable_thinking=disable_thinking,
                )
                total_usage.add(usage)
                suggested = rw.suggested_text.strip()

                if not suggested or _is_meta_refusal(suggested):
                    # Thử gọi lại 1 lần với chỉ thị sửa trực tiếp nếu model lỡ trả rỗng
                    rw_retry, usage_retry = _generate_grounded_rewrite(
                        llm=llm,
                        prompt_filename=prompt_filename,
                        task_instruction=(
                            "Giữ nguyên cấu trúc câu gốc, chỉ thay phần thông tin sai bằng dữ kiện chính xác có trong Bằng chứng căn cứ."
                        ),
                        target_text=claim.text,
                        evidence_excerpts=evidence_texts,
                        disable_thinking=disable_thinking,
                    )
                    total_usage.add(usage_retry)
                    suggested = rw_retry.suggested_text.strip()

                if suggested and not _is_meta_refusal(suggested):
                    suggestion = Suggestion(
                        action_type="fix_value",
                        title="Đề xuất sửa lại đúng theo dữ liệu nguồn",
                        text=suggested,
                        grounded_in=valid_anchors,
                        limit_note=rw.limit_note.strip()
                        or "Chỉ chỉnh sửa phần dữ kiện mâu thuẫn theo bằng chứng; biên tập viên cần xác nhận.",
                        requires_confirmation=True,
                    )
                else:
                    suggestion = Suggestion(
                        action_type="remove_claim",
                        title="Đề xuất lược bỏ hoặc tự sửa câu mâu thuẫn",
                        text=None,
                        grounded_in=valid_anchors,
                        limit_note="Không thể tự động viết lại câu trung tính từ đoạn trích nguồn; biên tập viên nên xóa hoặc tự chỉnh lại.",
                        requires_confirmation=True,
                    )
        elif FailureCode.ERR_TONE_MISMATCH in codes and claim.evidence_status == EvidenceStatus.SUPPORTED:
            rw, usage = _generate_grounded_rewrite(
                llm=llm,
                prompt_filename=prompt_filename,
                task_instruction=(
                    "Viết lại câu theo văn phong mộc mạc, trung tính, loại bỏ từ ngữ phóng đại/tuyệt đối hóa."
                ),
                target_text=claim.text,
                evidence_excerpts=[a.excerpt for a in valid_anchors],
                disable_thinking=disable_thinking,
            )
            total_usage.add(usage)
            suggestion = Suggestion(
                action_type="soften",
                title="Đề xuất diễn đạt trung tính hơn",
                text=rw.suggested_text.strip(),
                grounded_in=valid_anchors,
                limit_note=rw.limit_note.strip()
                or "Gợi ý điều chỉnh văn phong để biên tập viên rà soát, không phải kết luận pháp lý.",
                requires_confirmation=True,
            )
        elif FailureCode.ERR_TRACEABILITY in codes and not valid_anchors:
            suggestion = Suggestion(
                action_type="choose_source",
                title="Chưa truy vết được nguồn — nên bổ sung nguồn hoặc xóa câu",
                text=None,
                grounded_in=[],
                limit_note=(
                    "Không tìm thấy đoạn trích khớp trong tập bằng chứng hiện có. "
                    "Bạn có thể xóa câu này khỏi bài hoặc bổ sung tài liệu gốc."
                ),
                requires_confirmation=True,
            )
        elif FailureCode.ERR_UNSUPPORTED in codes:
            suggestion = Suggestion(
                action_type="add_source",
                title="Chưa có bằng chứng hỗ trợ — nên xóa câu hoặc bổ sung nguồn",
                text=None,
                grounded_in=valid_anchors,
                limit_note=(
                    "Tài liệu nguồn không đề cập đến thông tin này nên hệ thống không tự tạo dữ kiện thay thế. "
                    "Bạn có thể bấm xóa câu này khỏi bài hoặc tải thêm chứng từ liên quan."
                ),
                requires_confirmation=True,
            )
        else:
            suggestion = Suggestion(
                action_type="verify_source",
                title="Đã có bằng chứng hỗ trợ — đối soát tính phù hợp",
                text=None,
                grounded_in=valid_anchors,
                limit_note="Luận điểm khớp với đoạn trích nguồn; kiểm tra lại ngữ cảnh hiển thị trước khi đăng.",
                requires_confirmation=False,
            )

        updated_claims.append(claim.model_copy(update={"suggestion": suggestion}))

    return updated_claims, total_usage


def generate_completeness_recommendations(
    *,
    completeness: list[ChecklistItem],
    llm: LLMClient,
    prompt_filename: str,
    article_text: str = "",
    disable_thinking: bool = True,
) -> tuple[list[ChecklistItem], TokenUsage]:
    total_usage = TokenUsage()
    updated_completeness: list[ChecklistItem] = []

    for item in completeness:
        if item.status == "missing_source_has" and item.evidence_anchor and item.evidence_anchor.valid:
            target_desc = f"Bổ sung mục còn thiếu: {item.label}"
            if article_text.strip():
                target_desc += f"\n\nNội dung bài viết hiện có (KHÔNG lặp lại các ý đã nêu ở đây):\n{article_text.strip()}"

            rw, usage = _generate_grounded_rewrite(
                llm=llm,
                prompt_filename=prompt_filename,
                task_instruction=(
                    f"Trường hợp B (Bổ sung thông tin còn thiếu): Viết 1 câu giới thiệu tự nhiên bổ sung thông tin "
                    f"'{item.label}' từ Bằng chứng căn cứ. Tuyệt đối không lặp lại các thông tin đã có sẵn trong bài viết."
                ),
                target_text=target_desc,
                evidence_excerpts=[item.evidence_anchor.excerpt],
                disable_thinking=disable_thinking,
            )
            total_usage.add(usage)
            suggested_text = rw.suggested_text.strip()
            sugg = Suggestion(
                action_type="add_field",
                title=f"Bổ sung thông tin '{item.label}' từ hồ sơ nguồn",
                text=suggested_text if suggested_text and not _is_meta_refusal(suggested_text) else None,
                grounded_in=[item.evidence_anchor],
                limit_note=rw.limit_note.strip() or "Câu bổ sung chỉ dựa trên đoạn trích từ hồ sơ lô hàng.",
                requires_confirmation=True,
            )
            updated_completeness.append(item.model_copy(update={"suggestion": sugg}))
        elif item.status == "missing_source_lacks":
            sugg = Suggestion(
                action_type="add_source",
                title=f"Chưa có dữ liệu nguồn cho '{item.label}'",
                text=None,
                grounded_in=[],
                limit_note="Hồ sơ nguồn không có trường này; hệ thống không tự tạo dữ kiện.",
                requires_confirmation=True,
            )
            updated_completeness.append(item.model_copy(update={"suggestion": sugg}))
        else:
            updated_completeness.append(item)

    return updated_completeness, total_usage


def generate_tone_recommendations(
    *,
    tone_warnings: list[ToneWarning],
    llm: LLMClient,
    prompt_filename: str,
    claims: list[Claim] | None = None,
    disable_thinking: bool = True,
) -> tuple[list[ToneWarning], TokenUsage]:
    total_usage = TokenUsage()
    updated_tone: list[ToneWarning] = []

    def _norm(text: str) -> str:
        return " ".join(text.strip().lower().split())

    def _overlaps_rewritten_claim(tw: ToneWarning) -> bool:
        for cl in (claims or []):
            if not (cl.suggestion and cl.suggestion.text):
                continue
            if tw.span is not None and cl.span[0] < tw.span[1] and tw.span[0] < cl.span[1]:
                return True
            if tw.excerpt and (
                tw.excerpt.lower() in cl.text.lower() or cl.text.lower() in tw.excerpt.lower()
            ):
                return True
        return False

    for tw in tone_warnings:
        if _overlaps_rewritten_claim(tw):
            continue

        user_prompt = (
            f"Lý do cảnh báo: {tw.reason}\n\n"
            f"Câu gốc cần điều chỉnh văn phong:\n{tw.excerpt}"
        )
        rw, usage, _ = llm.call_structured(
            system_prompt=_TONE_SOFTEN_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_model=RewriteResponse,
            schema_name="tone_soften_rewrite",
            disable_thinking=disable_thinking,
        )
        total_usage.add(usage)
        suggested = rw.suggested_text.strip()

        if not suggested or _is_meta_refusal(suggested) or _norm(suggested) == _norm(tw.excerpt):
            sugg = Suggestion(
                action_type="soften",
                title="Nên lược bỏ hoặc tự viết lại câu phóng đại",
                text=None,
                grounded_in=[],
                limit_note=(
                    rw.limit_note.strip()
                    if rw.limit_note.strip() and not _is_meta_refusal(rw.limit_note)
                    else "Câu này chứa ngôn ngữ phóng đại không có dữ kiện thực tế để chuyển sang giọng trung tính; biên tập viên nên tự xóa hoặc viết lại."
                ),
                requires_confirmation=True,
            )
            updated_tone.append(tw.model_copy(update={"suggestion": sugg}))
            continue

        sugg = Suggestion(
            action_type="soften",
            title="Gợi ý diễn đạt trung tính (Cần người rà soát)",
            text=suggested,
            grounded_in=[],
            limit_note=(
                "Cảnh báo ngôn ngữ chỉ mang tính hỗ trợ biên tập viên rà soát, không phải kết luận pháp lý."
            ),
            requires_confirmation=True,
        )
        updated_tone.append(tw.model_copy(update={"suggestion": sugg}))

    return updated_tone, total_usage


def generate_recommendations(
    *,
    claims: list[Claim],
    completeness: list[ChecklistItem],
    tone_warnings: list[ToneWarning],
    llm: LLMClient,
    prompt_filename: str,
    disable_thinking: bool = True,
    article_text: str = ""
) -> tuple[list[Claim], list[ChecklistItem], list[ToneWarning], TokenUsage]:
    total_usage = TokenUsage()
    rec_claims, u1 = generate_claim_recommendations(
        claims=claims, llm=llm, prompt_filename=prompt_filename, disable_thinking=disable_thinking
    )
    rec_comp, u2 = generate_completeness_recommendations(
        completeness=completeness, llm=llm, prompt_filename=prompt_filename, article_text=article_text, disable_thinking=disable_thinking
    )
    rec_tone, u3 = generate_tone_recommendations(
        tone_warnings=tone_warnings,
        llm=llm,
        prompt_filename=prompt_filename,
        claims=rec_claims,
        disable_thinking=disable_thinking,
    )
    total_usage.add(u1)
    total_usage.add(u2)
    total_usage.add(u3)
    return rec_claims, rec_comp, rec_tone, total_usage
