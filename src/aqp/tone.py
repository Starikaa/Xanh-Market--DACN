from __future__ import annotations

import re

from pydantic import BaseModel

from aqp.config import load_prompt, load_tone_rules
from aqp.llm import LLMClient
from aqp.schemas import SeverityLevel, TechnicalTermNote, TokenUsage, ToneWarning


class LLMToneWarningOut(BaseModel):
    excerpt: str
    severity: SeverityLevel
    reason: str


class LLMTechnicalTermOut(BaseModel):
    term: str
    excerpt: str
    plain_explanation: str


class ToneRubricResponse(BaseModel):
    warnings: list[LLMToneWarningOut]
    technical_terms: list[LLMTechnicalTermOut]


def _find_exact_or_ci(haystack: str, needle: str) -> str | None:
    if not needle:
        return None
    if needle in haystack:
        return needle
    match = re.search(re.escape(needle), haystack, flags=re.IGNORECASE)
    return match.group(0) if match else None


_SEVERITY_RANK: dict[SeverityLevel, int] = {"low": 1, "medium": 2, "high": 3}


def _spans_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _extract_sentence_span(article_text: str, start: int, end: int) -> tuple[str, tuple[int, int]]:
    """Mở rộng vị trí khớp từ khóa ra trọn vẹn câu chứa nó (không cắt nhầm dấu thập phân như 15.5)."""
    sent_start = 0
    for m in re.finditer(r"[.!?](?=\s|$)|\n", article_text[:start]):
        sent_start = m.end()
    while sent_start < len(article_text) and article_text[sent_start].isspace():
        sent_start += 1

    tail_match = re.search(r"[.!?](?=\s|$)|\n", article_text[end:])
    if tail_match:
        match_char = tail_match.group(0)
        sent_end = end + tail_match.start() if match_char == "\n" else end + tail_match.end()
    else:
        sent_end = len(article_text)

    sentence = article_text[sent_start:sent_end].strip()
    if not sentence:
        return article_text[start:end], (start, end)
    actual_start = article_text.find(sentence, sent_start)
    if actual_start == -1:
        actual_start = sent_start
    return sentence, (actual_start, actual_start + len(sentence))


def check_tone_rules_deterministic(article_text: str) -> list[ToneWarning]:
    """Quét từ/cụm từ phóng đại theo config/tone_rules.yaml và gom theo trọn câu."""
    rules = load_tone_rules()
    by_sentence: dict[tuple[int, int], dict] = {}

    for rule in rules:
        pattern = re.compile(rule["pattern"], re.IGNORECASE)
        for match in pattern.finditer(article_text):
            sent_text, sent_span = _extract_sentence_span(article_text, match.start(), match.end())
            keyword = match.group(0)
            if sent_span not in by_sentence:
                by_sentence[sent_span] = {
                    "rule_id": rule["rule_id"],
                    "excerpt": sent_text,
                    "span": sent_span,
                    "severity": rule["severity"],
                    "keywords": [keyword],
                    "reasons": [rule["reason"]],
                }
            else:
                entry = by_sentence[sent_span]
                if keyword.lower() not in [k.lower() for k in entry["keywords"]]:
                    entry["keywords"].append(keyword)
                if rule["reason"] not in entry["reasons"]:
                    entry["reasons"].append(rule["reason"])
                if _SEVERITY_RANK[rule["severity"]] > _SEVERITY_RANK[entry["severity"]]:
                    entry["severity"] = rule["severity"]

    warnings: list[ToneWarning] = []
    for idx, (_, entry) in enumerate(sorted(by_sentence.items()), start=1):
        kw_str = ", ".join(f"'{k}'" for k in entry["keywords"])
        reason = f"Phát hiện cụm từ {kw_str}: {' '.join(entry['reasons'])}"
        warnings.append(
            ToneWarning(
                warning_id=f"TONE-R{idx:03d}",
                rule_id=entry["rule_id"],
                excerpt=entry["excerpt"],
                span=entry["span"],
                severity=entry["severity"],
                reason=reason,
                source="rule",
                needs_human_review=True,
                is_legal_conclusion=False,
            )
        )
    return warnings


def check_tone_and_readability(
    *,
    article_text: str,
    llm: LLMClient,
    prompt_filename: str,
    disable_thinking: bool = True,
) -> tuple[list[ToneWarning], list[TechnicalTermNote], TokenUsage]:
    """Đánh giá D3 (quy tắc YAML + rubric LLM) và phát hiện thuật ngữ cần bình dân hóa FR7 (D4)."""
    rule_warnings = check_tone_rules_deterministic(article_text)
    existing_spans = {w.span for w in rule_warnings if w.span is not None}

    system_prompt = load_prompt(prompt_filename)
    user_prompt = f"=== BÀI VIẾT CẦN RÀ SOÁT VĂN PHONG & THUẬT NGỮ ===\n{article_text}"

    parsed, usage, _ = llm.call_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=ToneRubricResponse,
        schema_name="tone_and_terms",
        disable_thinking=disable_thinking,
    )

    llm_warnings: list[ToneWarning] = []
    for idx, item in enumerate(parsed.warnings, start=1):
        matched_excerpt = _find_exact_or_ci(article_text, item.excerpt.strip())
        if not matched_excerpt:
            continue
        pos = article_text.find(matched_excerpt)
        sent_text, span = _extract_sentence_span(article_text, pos, pos + len(matched_excerpt))
        if any(_spans_overlap(span, ex) for ex in existing_spans):
            continue
        existing_spans.add(span)
        llm_warnings.append(
            ToneWarning(
                warning_id=f"TONE-L{idx:03d}",
                rule_id="LLM-RUBRIC-D3",
                excerpt=sent_text,
                span=span,
                severity=item.severity,
                reason=item.reason.strip(),
                source="llm_rubric",
                needs_human_review=True,
                is_legal_conclusion=False,
            )
        )

    def _norm_ws(s: str) -> str:
        return re.sub(r"\s+", " ", s.strip().lower()).rstrip(".,;:!?")

    def _already_explained(target: str) -> bool:
        pos = article_text.lower().find(target.lower())
        if pos == -1:
            return False
        # Lấy trọn vẹn câu chứa thông số (tính cả phần nằm trong target và phần đứng sau target)
        sent_text, _ = _extract_sentence_span(article_text, pos, pos + len(target))
        sent_low = sent_text.lower()
        explanation_cues = (
            "(",
            "mang lại",
            "cho thấy",
            "với mức",
            "giúp ",
            "phù hợp để",
            "cảm nhận",
            "nghĩa là",
            "tức là",
            "dễ hiểu",
        )
        return any(cue in sent_low for cue in explanation_cues)

    norm_article = _norm_ws(article_text)
    seen_terms: set[str] = set()
    tech_notes: list[TechnicalTermNote] = []
    for t in parsed.technical_terms:
        term = t.term.strip()
        raw_excerpt = t.excerpt.strip()
        explanation = re.sub(r"^\((.*)\)$", r"\1", t.plain_explanation.strip()).strip()
        if not term or not explanation:
            continue

        matched_excerpt = _find_exact_or_ci(article_text, raw_excerpt) or _find_exact_or_ci(article_text, term)
        if not matched_excerpt:
            continue

        # Bỏ qua nếu câu gợi ý giống hệt đoạn gốc hoặc đã có sẵn trong bài viết
        if _norm_ws(explanation) == _norm_ws(matched_excerpt) or _norm_ws(explanation) in norm_article:
            continue

        norm_key = re.sub(r"\s+", " ", term.lower()).split("(")[0].strip()
        if norm_key in seen_terms:
            continue
        if _already_explained(matched_excerpt):
            continue

        seen_terms.add(norm_key)
        tech_notes.append(
            TechnicalTermNote(
                note_id=f"TECH-{len(tech_notes) + 1:03d}",
                term=term,
                excerpt=matched_excerpt,
                plain_explanation=explanation,
                limit_note=(
                    "Diễn giải giúp người mua dễ hiểu hơn, giữ nguyên giá trị đo thực tế "
                    "và không suy diễn thêm công dụng ngoài bằng chứng."
                ),
            )
        )

    return rule_warnings + llm_warnings, tech_notes, usage