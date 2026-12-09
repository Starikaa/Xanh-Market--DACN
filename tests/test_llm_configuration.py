from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

import main
from aqp.config import LLMConfig, get_llm_provider, load_app_config
from aqp.llm import LLMClient, list_available_models


def test_load_config_uses_ollama_provider_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aqp.config.load_dotenv", lambda *_args, **_kwargs: None)
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    config = load_app_config()

    assert config.llm.provider == "ollama"
    assert config.llm.base_url == "http://localhost:11434/v1"
    assert config.llm.api_key == "ollama"


def test_load_config_preserves_endpoint_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aqp.config.load_dotenv", lambda *_args, **_kwargs: None)
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9000/v1")
    monkeypatch.setenv("LLM_API_KEY", "custom-key")

    config = load_app_config()

    assert config.llm.base_url == "http://127.0.0.1:9000/v1"
    assert config.llm.api_key == "custom-key"


def test_unknown_provider_is_reported() -> None:
    with pytest.raises(ValueError, match="LLM_PROVIDER không hợp lệ"):
        get_llm_provider("unknown")


def test_list_available_models_uses_openai_compatible_model_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeOpenAI:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)
            self.models = SimpleNamespace(
                list=lambda: SimpleNamespace(
                    data=[
                        SimpleNamespace(id="z-model"),
                        SimpleNamespace(id="a-model"),
                        SimpleNamespace(id="a-model"),
                    ]
                )
            )

    monkeypatch.setattr("aqp.llm.OpenAI", FakeOpenAI)

    models = list_available_models(
        base_url="http://localhost:11434/v1",
        api_key="ollama",
    )

    assert models == ["a-model", "z-model"]
    assert captured == {
        "base_url": "http://localhost:11434/v1",
        "api_key": "ollama",
        "timeout": 10,
    }


@pytest.mark.parametrize(
    ("model", "expected_system_prompt"),
    [
        ("llama3.2", "system instructions"),
        ("qwen3:8b", "/no_think\nsystem instructions"),
    ],
)
def test_thinking_prefix_is_only_sent_to_qwen3(
    monkeypatch: pytest.MonkeyPatch,
    model: str,
    expected_system_prompt: str,
) -> None:
    captured: dict[str, object] = {}

    class Output(BaseModel):
        answer: str

    class FakeOpenAI:
        def __init__(self, **_kwargs: object) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: (
                        captured.update(kwargs)
                        or SimpleNamespace(
                            choices=[
                                SimpleNamespace(
                                    message=SimpleNamespace(content='{"answer":"ok"}')
                                )
                            ],
                            usage=None,
                        )
                    )
                )
            )

    monkeypatch.setattr("aqp.llm.OpenAI", FakeOpenAI)
    llm = LLMClient(
        LLMConfig(
            base_url="http://localhost:11434/v1",
            api_key="ollama",
            model=model,
            quant="",
            temperature=0.0,
            timeout_s=10,
            max_retries=1,
            batch_judge=False,
            disable_thinking_for_extract=True,
            disable_thinking_for_judge=False,
            disable_thinking_for_aux=False,
            provider="ollama",
        )
    )

    llm.call_structured(
        system_prompt="system instructions",
        user_prompt="user request",
        response_model=Output,
        schema_name="output",
        disable_thinking=True,
    )

    messages = captured["messages"]
    assert messages[0]["content"] == expected_system_prompt


def test_terminal_provider_selection_accepts_number(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt: "2")

    assert main._prompt_provider("lmstudio") == "ollama"


def test_terminal_model_selection_accepts_number(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "main.list_available_models",
        lambda **_kwargs: ["llama3.2", "mistral"],
    )
    monkeypatch.setattr("builtins.input", lambda _prompt: "2")

    model = main._prompt_model(
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        timeout_s=10,
        default_model="llama3.2",
    )

    assert model == "mistral"


def test_terminal_model_selection_allows_manual_model_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("main.list_available_models", lambda **_kwargs: [])
    monkeypatch.setattr("builtins.input", lambda _prompt: "custom-model")

    model = main._prompt_model(
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        timeout_s=10,
        default_model="configured-model",
    )

    assert model == "custom-model"


def test_main_uses_selected_provider_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    config = SimpleNamespace(
        llm=SimpleNamespace(
            provider="lmstudio",
            base_url="http://localhost:1234/v1",
            api_key="lm-studio",
            model="qwen3-8b",
            timeout_s=120,
        )
    )
    monkeypatch.setattr(main, "load_app_config", lambda: config)
    monkeypatch.setattr(
        main.sys,
        "argv",
        ["main.py", "--provider", "ollama", "--model", "mistral"],
    )
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(
        main.uvicorn,
        "run",
        lambda *args, **kwargs: captured.update({"args": args, "kwargs": kwargs}),
    )
    for name in ("LLM_PROVIDER", "LLM_MODEL", "LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    main.main()

    assert os.environ["LLM_PROVIDER"] == "ollama"
    assert os.environ["LLM_MODEL"] == "mistral"
    assert os.environ["LLM_BASE_URL"] == "http://localhost:11434/v1"
    assert os.environ["LLM_API_KEY"] == "ollama"
    assert captured["args"] == ("app.server:app",)
