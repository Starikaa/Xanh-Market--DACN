from __future__ import annotations

import re

from rapidfuzz.distance import Levenshtein

from aqp.schemas import EditingMetrics

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def tokenize_words(text: str) -> list[str]:
    """Tách từ cấp token (bảo toàn dấu tiếng Việt và chữ số)."""
    return _WORD_RE.findall(text.lower())


def compute_edit_metrics(
    *,
    initial_text: str,
    edited_text: str,
    active_review_seconds: float,
) -> EditingMetrics:
    """Tính Edit Ratio (%) theo Công thức (4) Mục 5.7.1 và thống kê số từ thêm/xóa/sửa."""
    tokens_initial = tokenize_words(initial_text)
    tokens_edited = tokenize_words(edited_text)

    if initial_text.strip() == edited_text.strip():
        return EditingMetrics(
            edit_ratio=0.0,
            word_edit_distance=0,
            initial_word_count=len(tokens_initial),
            edited_word_count=len(tokens_edited),
            words_added=0,
            words_deleted=0,
            words_substituted=0,
            active_review_seconds=round(max(0.0, active_review_seconds), 2),
            unchanged=True,
        )

    ops = Levenshtein.editops(tokens_initial, tokens_edited)
    words_added = sum(1 for op in ops if op.tag == "insert")
    words_deleted = sum(1 for op in ops if op.tag == "delete")
    words_substituted = sum(1 for op in ops if op.tag == "replace")
    distance = words_added + words_deleted + words_substituted

    # Công thức (4): EditRatio = WordEditDistance(T_initial, T_edited) / max(1, |T_edited|) * 100%
    edit_ratio = round((distance / max(1, len(tokens_edited))) * 100.0, 2)

    return EditingMetrics(
        edit_ratio=edit_ratio,
        word_edit_distance=distance,
        initial_word_count=len(tokens_initial),
        edited_word_count=len(tokens_edited),
        words_added=words_added,
        words_deleted=words_deleted,
        words_substituted=words_substituted,
        active_review_seconds=round(max(0.0, active_review_seconds), 2),
        unchanged=False,
    )
