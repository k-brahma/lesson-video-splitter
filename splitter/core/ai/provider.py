"""Provider helpers for AI backends used by splitter."""

from __future__ import annotations

import os
from typing import Dict, List, Optional

import requests

SUPPORTED_AI_PROVIDERS = ("anthropic", "gemini", "openai")

AI_PROVIDER_DISPLAY_NAMES = {
    "anthropic": "Anthropic",
    "gemini": "Gemini",
    "openai": "OpenAI",
}

AI_PROVIDER_API_KEY_ENVS = {
    "anthropic": "CLAUDE_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
}

AI_PROVIDER_MODEL_ENVS = {
    "anthropic": "CLAUDE_MODEL",
    "gemini": "GEMINI_MODEL",
    "openai": "OPENAI_MODEL",
}

AI_PROVIDER_DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5",
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-5-mini",
}

_AI_PROVIDER_ALIASES = {
    "anthropic": "anthropic",
    "claude": "anthropic",
    "gemini": "gemini",
    "google": "gemini",
    "openai": "openai",
    "gpt": "openai",
}


class ProviderAPIError(RuntimeError):
    """Structured API error used across provider integrations."""

    def __init__(self, provider: str, status_code: Optional[int], detail: str):
        self.provider = normalize_ai_provider(provider)
        self.status_code = status_code
        self.detail = detail.strip() or "Unknown provider error"
        super().__init__(self.__str__())

    def __str__(self) -> str:
        label = get_ai_provider_display_name(self.provider)
        if self.status_code is not None:
            return f"{label} {self.status_code} / {self.detail}"
        return f"{label} / {self.detail}"


def normalize_ai_provider(provider: Optional[str]) -> str:
    """Normalize provider names and aliases."""
    normalized = (provider or "").strip().lower()
    if not normalized:
        return "anthropic"
    if normalized not in _AI_PROVIDER_ALIASES:
        raise ValueError(
            f"Unsupported AI provider: {provider}. "
            f"Supported providers: {', '.join(SUPPORTED_AI_PROVIDERS)}"
        )
    return _AI_PROVIDER_ALIASES[normalized]


def get_default_ai_provider() -> str:
    """Return the UI default provider from env, falling back safely."""
    try:
        return normalize_ai_provider(os.getenv("AI_PROVIDER", "anthropic"))
    except ValueError:
        return "anthropic"


def get_effective_ai_provider(provider: Optional[str] = None) -> str:
    """Return the selected provider for backend calls.

    Backend defaults remain anthropic for compatibility when no provider is
    explicitly supplied by the caller.
    """
    return normalize_ai_provider(provider or "anthropic")


def get_ai_provider_display_name(provider: Optional[str]) -> str:
    """Return the display label for a provider."""
    normalized = normalize_ai_provider(provider)
    return AI_PROVIDER_DISPLAY_NAMES[normalized]


def format_ai_sender_label(provider: Optional[str], model: Optional[str] = None) -> str:
    """Return a chat-friendly AI sender label including the model when known."""
    label = "AI"
    if provider:
        try:
            label = get_ai_provider_display_name(provider)
        except ValueError:
            label = provider.strip() or "AI"

    model_name = (model or "").strip()
    if model_name.startswith("models/"):
        model_name = model_name[len("models/"):]

    if model_name:
        return f"{label} {model_name}"
    return label


def get_ai_provider_api_key_env(provider: Optional[str]) -> str:
    """Return the env var name that stores the provider API key."""
    normalized = normalize_ai_provider(provider)
    return AI_PROVIDER_API_KEY_ENVS[normalized]


def get_ai_provider_model_env(provider: Optional[str]) -> str:
    """Return the env var name that stores the provider model name."""
    normalized = normalize_ai_provider(provider)
    return AI_PROVIDER_MODEL_ENVS[normalized]


def get_ai_provider_api_key(provider: Optional[str]) -> Optional[str]:
    """Return provider API key from env."""
    env_name = get_ai_provider_api_key_env(provider)
    return os.getenv(env_name)


def has_ai_provider_api_key(provider: Optional[str]) -> bool:
    """Whether the provider API key is configured."""
    return bool(get_ai_provider_api_key(provider))


def get_ai_provider_model(provider: Optional[str]) -> str:
    """Return configured model name or provider default."""
    normalized = normalize_ai_provider(provider)
    env_name = AI_PROVIDER_MODEL_ENVS[normalized]
    return os.getenv(env_name, AI_PROVIDER_DEFAULT_MODELS[normalized])


def build_missing_api_key_message(provider: Optional[str]) -> str:
    """Human-friendly missing API key message."""
    normalized = normalize_ai_provider(provider)
    env_name = get_ai_provider_api_key_env(normalized)
    label = "Claude" if normalized == "anthropic" else get_ai_provider_display_name(normalized)
    return f"{label} APIキーが設定されていません。{env_name} を .env に設定してください。"


def extract_anthropic_text(response: object) -> str:
    """Extract text blocks from an Anthropic response, skipping thinking blocks."""
    content = getattr(response, "content", None) or []
    text_parts = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text:
            text_parts.append(text)
    if not text_parts:
        raise ValueError("Anthropic response did not contain a text block.")
    return "".join(text_parts)


def get_anthropic_model_options(model: str) -> Dict[str, object]:
    """Return compatibility options required by specific Anthropic models."""
    if model.startswith("claude-sonnet-5"):
        return {"thinking": {"type": "disabled"}}
    return {}


def call_provider_text(
    provider: str,
    model: str,
    api_key: str,
    user_prompt: Optional[str] = None,
    system_prompt: Optional[str] = None,
    messages: Optional[List[Dict[str, str]]] = None,
    max_output_tokens: int = 4000,
    temperature: Optional[float] = 0.3,
) -> str:
    """Call Gemini or OpenAI text generation.

    Anthropic is intentionally handled in existing SDK-based code paths.
    """
    normalized = normalize_ai_provider(provider)
    if normalized == "anthropic":
        raise ValueError("Anthropic calls should use the Anthropic SDK path.")
    if not api_key:
        raise ValueError(build_missing_api_key_message(normalized))

    if normalized == "gemini":
        return _call_gemini_text(
            model=model,
            api_key=api_key,
            user_prompt=user_prompt,
            system_prompt=system_prompt,
            messages=messages,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
    if normalized == "openai":
        return _call_openai_text(
            model=model,
            api_key=api_key,
            user_prompt=user_prompt,
            system_prompt=system_prompt,
            messages=messages,
            max_output_tokens=max_output_tokens,
        )

    raise ValueError(f"Unsupported AI provider: {provider}")


def _call_gemini_text(
    model: str,
    api_key: str,
    user_prompt: Optional[str],
    system_prompt: Optional[str],
    messages: Optional[List[Dict[str, str]]],
    max_output_tokens: int,
    temperature: Optional[float],
) -> str:
    model_name = model if model.startswith("models/") else f"models/{model}"
    url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent"

    contents = _build_gemini_contents(user_prompt=user_prompt, messages=messages)
    payload: Dict[str, object] = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max_output_tokens,
        },
    }
    if system_prompt:
        payload["system_instruction"] = {
            "parts": [{"text": system_prompt}],
        }
    if temperature is not None:
        payload["generationConfig"]["temperature"] = temperature

    try:
        response = requests.post(
            url,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=120,
        )
    except requests.RequestException as exc:
        raise ProviderAPIError("gemini", None, str(exc)) from exc

    data = _parse_json_response(response, "gemini")
    candidates = data.get("candidates") or []
    if not candidates:
        prompt_feedback = data.get("promptFeedback") or {}
        detail = prompt_feedback.get("blockReason") or "No candidate returned by Gemini."
        raise ProviderAPIError("gemini", response.status_code, str(detail))

    parts = ((candidates[0].get("content") or {}).get("parts") or [])
    text_parts = [part.get("text", "") for part in parts if isinstance(part, dict) and part.get("text")]
    if not text_parts:
        raise ProviderAPIError("gemini", response.status_code, "Gemini response did not contain text output.")
    return "\n".join(text_parts).strip()


def _build_gemini_contents(
    user_prompt: Optional[str],
    messages: Optional[List[Dict[str, str]]],
) -> List[Dict[str, object]]:
    if messages:
        contents: List[Dict[str, object]] = []
        for item in messages:
            role = "model" if item.get("role") == "assistant" else "user"
            contents.append(
                {
                    "role": role,
                    "parts": [{"text": item.get("content", "")}],
                }
            )
        return contents
    return [{"role": "user", "parts": [{"text": user_prompt or ""}]}]


def _call_openai_text(
    model: str,
    api_key: str,
    user_prompt: Optional[str],
    system_prompt: Optional[str],
    messages: Optional[List[Dict[str, str]]],
    max_output_tokens: int,
) -> str:
    payload: Dict[str, object] = {
        "model": model,
        "input": _build_openai_input(user_prompt=user_prompt, messages=messages),
        "max_output_tokens": max_output_tokens,
    }
    if system_prompt:
        payload["instructions"] = system_prompt

    try:
        response = requests.post(
            "https://api.openai.com/v1/responses",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=120,
        )
    except requests.RequestException as exc:
        raise ProviderAPIError("openai", None, str(exc)) from exc

    data = _parse_json_response(response, "openai")
    if data.get("status") == "incomplete":
        # 途中で切れた応答を返すと、呼び出し側で壊れた JSON として扱われてしまう。
        reason = (data.get("incomplete_details") or {}).get("reason") or "unknown"
        raise ProviderAPIError(
            "openai",
            response.status_code,
            f"応答が途中で打ち切られました (reason={reason}, max_output_tokens={max_output_tokens})",
        )
    output_text = (data.get("output_text") or "").strip()
    if output_text:
        return output_text

    output_items = data.get("output") or []
    texts: List[str] = []
    for item in output_items:
        for content in item.get("content", []) or []:
            if content.get("type") == "output_text" and content.get("text"):
                texts.append(content["text"])
    if texts:
        return "\n".join(texts).strip()

    raise ProviderAPIError("openai", response.status_code, "OpenAI response did not contain text output.")


def _build_openai_input(
    user_prompt: Optional[str],
    messages: Optional[List[Dict[str, str]]],
) -> List[Dict[str, object]]:
    if messages:
        items = []
        for item in messages:
            items.append(
                {
                    "role": item.get("role", "user"),
                    "content": item.get("content", ""),
                }
            )
        return items
    return [{"role": "user", "content": user_prompt or ""}]


def _parse_json_response(response: requests.Response, provider: str) -> Dict[str, object]:
    try:
        data = response.json()
    except ValueError as exc:
        detail = response.text.strip() or "Invalid JSON response"
        raise ProviderAPIError(provider, response.status_code, detail) from exc

    if response.status_code >= 400:
        error_obj = data.get("error") or {}
        if isinstance(error_obj, dict):
            detail = error_obj.get("message") or error_obj.get("status") or str(error_obj)
        else:
            detail = str(error_obj or data)
        raise ProviderAPIError(provider, response.status_code, detail)

    return data
