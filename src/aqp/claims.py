from __future__ import annotations

from pydantic import BaseModel

from aqp.config import load_prompt
from aqp.llm import LLMClient, LLMSchemaError
from aqp.schemas import Claim, TokenUsage


class ExtractedClaimItem(BaseModel):
    text: str


class ClaimExtractionResponse(BaseModel):
    claims: list[ExtractedClaimItem]


def extract_claims(
    *,
    article_text: str,
    llm: LLMClient,
    prompt_filename: str,
    disable_thinking: bool = True,
) -> tuple[list[Claim], TokenUsage]:
    """Tách bài viết thành danh sách atomic claim và định vị chính xác span trong bản gốc."""
    system_prompt = load_prompt(prompt_filename)
    user_prompt = f"Bài viết cần tách luận điểm:\n\n{article_text}"

    parsed, usage, _ = llm.call_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=ClaimExtractionResponse,
        schema_name="claim_extraction",
        disable_thinking=disable_thinking,
    )

    claims: list[Claim] = []
    search_cursor = 0
    for idx, item in enumerate(parsed.claims, start=1):
        quote = item.text.strip()
        if not quote:
            continue
        start = article_text.find(quote, search_cursor)
        if start == -1:
            start = article_text.find(quote)
        if start == -1:
            raise LLMSchemaError(
                f"Luận điểm trích xuất không khớp nguyên văn bài viết gốc: '{quote}'"
            )
        end = start + len(quote)
        search_cursor = end
        claims.append(
            Claim(
                claim_id=f"CLM-{idx:03d}",
                text=quote,
                span=(start, end),
            )
        )

    return claims, usage
