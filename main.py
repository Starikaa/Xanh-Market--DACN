from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import uvicorn
from openai import OpenAIError

ROOT_DIR = Path(__file__).resolve().parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from aqp.config import LLM_PROVIDERS, get_llm_provider, load_app_config
from aqp.llm import list_available_models


def _prompt_provider(default_provider: str) -> str:
    providers = list(LLM_PROVIDERS)
    default_index = providers.index(default_provider) + 1
    print("Select LLM provider:")
    for index, name in enumerate(providers, start=1):
        print(f"  {index}. {LLM_PROVIDERS[name].display_name} ({name})")

    while True:
        choice = input(f"Enter a number or provider name [{default_index}]: ").strip()
        if not choice:
            return default_provider
        if choice in providers:
            return choice
        if choice.isdigit() and 1 <= int(choice) <= len(providers):
            return providers[int(choice) - 1]
        print("Invalid choice. Select a provider from the list.")


def _prompt_model(
    *,
    base_url: str,
    api_key: str,
    timeout_s: int,
    default_model: str,
) -> str:
    try:
        models = list_available_models(
            base_url=base_url,
            api_key=api_key,
            timeout_s=timeout_s,
        )
    except OpenAIError as exc:
        print(
            f"Could not list models ({type(exc).__name__}). "
            "Check the server or enter a model ID manually."
        )
        models = []

    if not models:
        print("The server returned no models.")
        while True:
            model = input(f"Enter model ID [{default_model}]: ").strip() or default_model
            if model:
                return model

    print("Available models:")
    for index, model in enumerate(models, start=1):
        print(f"  {index}. {model}")
    print("  0. Enter another model ID")

    default_index = models.index(default_model) + 1 if default_model in models else 1
    while True:
        choice = input(f"Select a number or enter a model ID [{default_index}]: ").strip()
        if not choice:
            return models[default_index - 1]
        if choice in models:
            return choice
        if choice.isdigit():
            index = int(choice)
            if 1 <= index <= len(models):
                return models[index - 1]
            if index == 0:
                model = input("Model ID: ").strip()
                if model:
                    return model
        print("Invalid choice. Select a listed model or enter a model ID.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Start Xanh Story Quality.")
    parser.add_argument("--provider", choices=tuple(LLM_PROVIDERS))
    parser.add_argument("--model", help="Model ID; use terminal selection when omitted.")
    parser.add_argument("--base-url", help="Override the provider's OpenAI-compatible endpoint.")
    args = parser.parse_args()

    config = load_app_config()
    interactive = sys.stdin.isatty()
    provider_name = args.provider or config.llm.provider
    if interactive and not args.provider:
        provider_name = _prompt_provider(provider_name)

    provider = get_llm_provider(provider_name)
    provider_changed = provider_name != config.llm.provider
    current_default_url = get_llm_provider(config.llm.provider).base_url
    base_url = args.base_url or (
        provider.base_url
        if provider_changed and config.llm.base_url == current_default_url
        else config.llm.base_url
    )
    api_key = config.llm.api_key
    current_default_key = get_llm_provider(config.llm.provider).api_key
    if provider_changed and api_key == current_default_key:
        api_key = provider.api_key

    model = args.model or config.llm.model
    if interactive and not args.model:
        model = _prompt_model(
            base_url=base_url,
            api_key=api_key,
            timeout_s=min(config.llm.timeout_s, 10),
            default_model=model,
        )

    os.environ["LLM_PROVIDER"] = provider_name
    os.environ["LLM_MODEL"] = model
    os.environ["LLM_BASE_URL"] = base_url
    os.environ["LLM_API_KEY"] = api_key

    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "8000"))
    print(f"LLM: {provider.display_name} - {model} ({base_url})")
    print(f"Starting Xanh Story Quality PoC at: http://{host}:{port}")
    uvicorn.run("app.server:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
