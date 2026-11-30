from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class EvidenceStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    CONTRADICTORY = "CONTRADICTORY"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class FailureCode(str, Enum):
    ERR_UNSUPPORTED = "ERR_UNSUPPORTED"
    ERR_MISINTERPRETATION = "ERR_MISINTERPRETATION"
    ERR_INCOMPLETE = "ERR_INCOMPLETE"
    ERR_TONE_MISMATCH = "ERR_TONE_MISMATCH"
    ERR_TRACEABILITY = "ERR_TRACEABILITY"


class RunStatus(str, Enum):
    COMPLETED = "completed"
    EVALUATION_FAILED = "EVALUATION_FAILED"


class SessionState(str, Enum):
    DRAFT = "DRAFT"
    READY = "READY"
    EVALUATING = "EVALUATING"
    EVALUATED = "EVALUATED"
    EDITED = "EDITED"
    RE_EVALUATING = "RE_EVALUATING"


ChecklistStatus = Literal["present", "missing_source_has", "missing_source_lacks", "n/a"]
SuggestionDecision = Literal["pending", "accepted", "edited", "ignored"]
SeverityLevel = Literal["low", "medium", "high"]


class EvidenceRecord(BaseModel):
    source_id: str
    record_id: str
    text: str
    meta: dict[str, Any] = Field(default_factory=dict)


class NormalizedCase(BaseModel):
    case_id: str
    product_type: str
    article_text: str
    article_hash: str
    evidence: list[EvidenceRecord]
    evidence_hash: str


class Anchor(BaseModel):
    source_id: str
    record_id: str
    excerpt: str
    valid: bool | None = None
    match_score: float | None = None


class Suggestion(BaseModel):
    action_type: Literal[
        "verify_source",
        "add_source",
        "fix_value",
        "soften",
        "add_field",
        "choose_source",
        "simplify_spec",
        "remove_claim",
    ]
    title: str
    text: str | None = None
    grounded_in: list[Anchor] = Field(default_factory=list)
    limit_note: str
    requires_confirmation: bool = True
    user_decision: SuggestionDecision = "pending"
    applied_text: str | None = None


class Claim(BaseModel):
    claim_id: str
    text: str
    span: tuple[int, int]
    evidence_status: EvidenceStatus = EvidenceStatus.INSUFFICIENT_EVIDENCE
    reason: str = ""
    failure_codes: list[FailureCode] = Field(default_factory=list)
    evidence_anchors: list[Anchor] = Field(default_factory=list)
    suggestion: Suggestion | None = None
    verified_by: Literal["deterministic_rule", "llm_judge", "empty_evidence"] = "llm_judge"


class ChecklistItem(BaseModel):
    field_id: str
    label: str
    required: bool
    status: ChecklistStatus
    note: str = ""
    evidence_anchor: Anchor | None = None
    suggestion: Suggestion | None = None


class MediaReminder(BaseModel):
    needed: bool
    reason: str
    detected_specs: list[str] = Field(default_factory=list)


class ToneWarning(BaseModel):
    warning_id: str
    rule_id: str
    excerpt: str
    span: tuple[int, int] | None = None
    severity: SeverityLevel
    reason: str
    source: Literal["rule", "llm_rubric"]
    needs_human_review: bool = True
    is_legal_conclusion: bool = False
    suggestion: Suggestion | None = None


class TechnicalTermNote(BaseModel):
    note_id: str = ""
    term: str
    excerpt: str
    plain_explanation: str
    grounded_in: list[Anchor] = Field(default_factory=list)
    limit_note: str
    user_decision: SuggestionDecision = "pending"
    applied_text: str | None = None


class DimensionSummary(BaseModel):
    d1_supported_rate: float
    d1_supported_count: int
    d1_contradictory_count: int
    d1_insufficient_count: int
    d1_needs_review_count: int
    d2_present_rate: float
    d2_missing_source_has_count: int
    d2_missing_source_lacks_count: int
    d3_warning_count: int
    d3_high_severity_count: int
    d4_valid_anchor_rate: float
    d4_technical_term_count: int
    experimental_q_raw: float | None = None
    needs_review: bool
    needs_review_reasons: list[str] = Field(default_factory=list)


class EditingMetrics(BaseModel):
    edit_ratio: float
    word_edit_distance: int
    initial_word_count: int
    edited_word_count: int
    words_added: int
    words_deleted: int
    words_substituted: int
    active_review_seconds: float
    unchanged: bool = False


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: TokenUsage) -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.total_tokens += other.total_tokens


class Evaluation(BaseModel):
    schema_version: str = "1.0"
    case_id: str
    session_id: str
    evaluation_id: str
    article_version: int
    product_type: str
    article_text: str
    article_hash: str
    evidence_hash: str
    rubric_version: str
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    model: str
    quant: str
    claims: list[Claim] = Field(default_factory=list)
    completeness: list[ChecklistItem] = Field(default_factory=list)
    media_reminder: MediaReminder | None = None
    tone_warnings: list[ToneWarning] = Field(default_factory=list)
    technical_notes: list[TechnicalTermNote] = Field(default_factory=list)
    summary: DimensionSummary | None = None
    editing: EditingMetrics | None = None
    latency_s: float = 0.0
    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    cost_usd: float | None = 0.0
    run_status: RunStatus = RunStatus.COMPLETED
    error_message: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
