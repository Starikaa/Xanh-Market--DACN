from __future__ import annotations

import time
from typing import Any, TypeVar

from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from aqp.config import LLMConfig
from aqp.schemas import TokenUsage

T = TypeVar("T", bound=BaseModel)


class LLMConnectionError(RuntimeError):
    """Lỗi mất kết nối, timeout hoặc quá tải dịch vụ LLM sau khi đã retry tối đa."""


class LLMSchemaError(ValueError):
    """Lỗi đầu ra LLM không khớp JSON Schema yêu cầu (dẫn tới EVALUATION_FAILED)."""


def list_available_models(*, base_url: str, api_key: str, timeout_s: int = 10) -> list[str]:
    """Liệt kê model từ endpoint OpenAI-compatible của Ollama hoặc LM Studio."""
    client = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout_s)
    return sorted({item.id for item in client.models.list().data if item.id})


def to_strict_json_schema(model_cls: type[BaseModel]) -> dict[str, Any]:
    """Chuyển Pydantic JSON schema sang dạng phẳng để các local model xử lý ổn định."""
    raw = model_cls.model_json_schema()
    defs = raw.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, list):
            return [resolve(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            ref_name = node["$ref"].split("/")[-1]
            return resolve(defs[ref_name])
        cleaned: dict[str, Any] = {}
        for key, value in node.items():
            if key in {"title", "default"}:
                continue
            cleaned[key] = resolve(value)
        if cleaned.get("type") == "object" and "properties" in cleaned:
            cleaned["additionalProperties"] = False
            cleaned["required"] = list(cleaned["properties"].keys())
        return cleaned

    return resolve(raw)


class LLMClient:
    """Wrapper gọi API OpenAI-compatible với structured output và đo latency/token."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self.client = OpenAI(
            base_url=config.base_url,
            api_key=config.api_key,
            timeout=config.timeout_s,
        )

    def call_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        schema_name: str,
        disable_thinking: bool = False,
    ) -> tuple[T, TokenUsage, float]:
        is_qwen3 = "qwen3" in self.config.model.casefold()
        final_system = (
            f"/no_think\n{system_prompt}"
            if disable_thinking and is_qwen3
            else system_prompt
        )
        json_schema = to_strict_json_schema(response_model)

        last_exc: Exception | None = None
        for attempt in range(1, self.config.max_retries + 1):
            t0 = time.perf_counter()
            try:
                response = self.client.chat.completions.create(
                    model=self.config.model,
                    temperature=self.config.temperature,
                    messages=[
                        {"role": "system", "content": final_system},
                        {"role": "user", "content": user_prompt},
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": schema_name,
                            "strict": True,
                            "schema": json_schema,
                        },
                    },
                )
                elapsed = time.perf_counter() - t0
                content = response.choices[0].message.content
                if not content or not content.strip():
                    raise LLMSchemaError(f"LLM trả về nội dung rỗng cho schema '{schema_name}'.")

                usage_raw = response.usage
                usage = TokenUsage(
                    prompt_tokens=int(usage_raw.prompt_tokens) if usage_raw else 0,
                    completion_tokens=int(usage_raw.completion_tokens) if usage_raw else 0,
                    total_tokens=int(usage_raw.total_tokens) if usage_raw else 0,
                )
                try:
                    parsed = response_model.model_validate_json(content)
                except ValidationError as exc:
                    raise LLMSchemaError(
                        f"Đầu ra LLM sai schema '{schema_name}': {exc}"
                    ) from exc

                return parsed, usage, elapsed

            except (APIConnectionError, APITimeoutError, RateLimitError, InternalServerError) as exc:
                last_exc = exc
                if attempt < self.config.max_retries:
                    time.sleep(min(2.0 * attempt, 5.0))
                continue

        raise LLMConnectionError(
            "Không thể kết nối với máy chủ xử lý AI. Vui lòng kiểm tra lại kết nối và thử lại."
        )
