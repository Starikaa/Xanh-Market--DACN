from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

LLMProviderName = Literal["lmstudio", "ollama"]


@dataclass(frozen=True)
class LLMProvider:
    display_name: str
    base_url: str
    api_key: str


LLM_PROVIDERS: dict[LLMProviderName, LLMProvider] = {
    "lmstudio": LLMProvider(
        display_name="LM Studio",
        base_url="http://localhost:1234/v1",
        api_key="lm-studio",
    ),
    "ollama": LLMProvider(
        display_name="Ollama",
        base_url="http://localhost:11434/v1",
        api_key="ollama",
    ),
}


def normalize_llm_provider(name: str) -> LLMProviderName:
    if name == "lmstudio":
        return "lmstudio"
    if name == "ollama":
        return "ollama"
    supported = ", ".join(LLM_PROVIDERS)
    raise ValueError(f"LLM_PROVIDER không hợp lệ: '{name}'. Chọn một trong: {supported}.")


def get_llm_provider(name: str) -> LLMProvider:
    return LLM_PROVIDERS[normalize_llm_provider(name)]


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    quant: str
    temperature: float
    timeout_s: int
    max_retries: int
    batch_judge: bool
    disable_thinking_for_extract: bool
    disable_thinking_for_judge: bool
    disable_thinking_for_aux: bool
    provider: LLMProviderName = "lmstudio"


@dataclass(frozen=True)
class PipelineConfig:
    rubric_version: str
    anchor_match_threshold: float
    prompt_versions: dict[str, str]
    experimental_weights: dict[str, float]


@dataclass(frozen=True)
class AppConfig:
    llm: LLMConfig
    pipeline: PipelineConfig
    db_path: Path


def load_app_config(config_path: Path | None = None) -> AppConfig:
    """Tải cấu hình từ config/config.yaml và ghi đè bằng biến môi trường .env nếu có."""
    load_dotenv(PROJECT_ROOT / ".env")
    path = config_path or (CONFIG_DIR / "config.yaml")
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp cấu hình: {path}")

    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    llm_raw = raw["llm"]
    pipe_raw = raw["pipeline"]
    storage_raw = raw["storage"]

    provider_name = normalize_llm_provider(
        os.getenv("LLM_PROVIDER", llm_raw.get("provider", "lmstudio")).strip().lower()
    )
    provider = get_llm_provider(provider_name)
    llm_cfg = LLMConfig(
        base_url=os.getenv("LLM_BASE_URL", llm_raw.get("base_url", provider.base_url)),
        api_key=os.getenv("LLM_API_KEY", llm_raw.get("api_key", provider.api_key)),
        model=os.getenv("LLM_MODEL", llm_raw["model"]),
        quant=os.getenv("LLM_QUANT", llm_raw["quant"]),
        temperature=float(llm_raw["temperature"]),
        timeout_s=int(llm_raw["timeout_s"]),
        max_retries=int(llm_raw["max_retries"]),
        batch_judge=bool(llm_raw["batch_judge"]),
        disable_thinking_for_extract=bool(llm_raw["disable_thinking_for_extract"]),
        disable_thinking_for_judge=bool(llm_raw["disable_thinking_for_judge"]),
        disable_thinking_for_aux=bool(llm_raw["disable_thinking_for_aux"]),
        provider=provider_name,
    )
    pipe_cfg = PipelineConfig(
        rubric_version=str(pipe_raw["rubric_version"]),
        anchor_match_threshold=float(pipe_raw["anchor_match_threshold"]),
        prompt_versions=dict(pipe_raw["prompt_versions"]),
        experimental_weights=dict(pipe_raw["experimental_weights"]),
    )
    db_raw = os.getenv("DB_PATH", storage_raw["db_path"])
    db_path = Path(db_raw)
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path

    return AppConfig(llm=llm_cfg, pipeline=pipe_cfg, db_path=db_path)


def load_prompt(filename: str) -> str:
    """Đọc nội dung tệp prompt có đánh phiên bản trong src/aqp/prompts/."""
    path = PROMPTS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp prompt: {path}")
    return path.read_text(encoding="utf-8").strip()


def load_checklist(product_type: str) -> dict[str, Any]:
    """Đọc checklist D2 theo loại sản phẩm trong config/checklists/."""
    path = CONFIG_DIR / "checklists" / f"{product_type}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy checklist cho loại sản phẩm '{product_type}': {path}")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def list_product_types() -> list[dict[str, str]]:
    """Liệt kê các loại sản phẩm được cấu hình trong config/checklists/."""
    items: list[dict[str, str]] = []
    for path in sorted((CONFIG_DIR / "checklists").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        items.append({
            "product_type": data["product_type"],
            "display_name": data["display_name"],
        })
    return items


def load_tone_rules() -> list[dict[str, Any]]:
    """Đọc bộ quy tắc cảnh báo văn phong D3 trong config/tone_rules.yaml."""
    path = CONFIG_DIR / "tone_rules.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp quy tắc văn phong: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return list(data["rules"])
