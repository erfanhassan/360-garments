from dataclasses import dataclass
import json
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import get_settings


DEFAULT_MODELS = {
    "gemini": "gemini-2.0-flash",
    "anthropic": "claude-3-5-sonnet-latest",
    "openai": "gpt-4o-mini",
    "deterministic": "grounded-executive-v1",
}


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    structured_json: Optional[Dict[str, Any]] = None
    used_fallback: bool = False


class MultiProviderLLMAdapter:
    """
    Unified Multi-Provider LLM Adapter supporting Gemini, Anthropic Claude, and OpenAI.
    Configurable via .env (AI_PROVIDER, GEMINI_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY)
    or per-factory settings (factory_settings.ai_provider, factory_settings.ai_model).
    """

    def resolve_provider(
        self,
        factory_provider: Optional[str] = None,
        factory_model: Optional[str] = None,
    ) -> tuple[str, str]:
        settings = get_settings()
        pref = (factory_provider or settings.AI_PROVIDER or "auto").strip().lower()

        if pref == "auto":
            if settings.GEMINI_API_KEY:
                pref = "gemini"
            elif settings.ANTHROPIC_API_KEY:
                pref = "anthropic"
            elif settings.OPENAI_API_KEY:
                pref = "openai"
            else:
                pref = "deterministic"

        # Verify chosen provider has credentials; otherwise safely fall back to deterministic
        if pref == "gemini" and not settings.GEMINI_API_KEY:
            pref = "deterministic"
        elif pref == "anthropic" and not settings.ANTHROPIC_API_KEY:
            pref = "deterministic"
        elif pref == "openai" and not settings.OPENAI_API_KEY:
            pref = "deterministic"

        model = (
            factory_model
            or settings.AI_MODEL
            or DEFAULT_MODELS.get(pref, DEFAULT_MODELS["deterministic"])
        )
        return pref, model

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        factory_provider: Optional[str] = None,
        factory_model: Optional[str] = None,
        expect_json: bool = False,
        fallback_text: Optional[str] = None,
        fallback_json: Optional[Dict[str, Any]] = None,
    ) -> LLMResponse:
        provider, model = self.resolve_provider(factory_provider, factory_model)
        if provider == "deterministic":
            return LLMResponse(
                text=fallback_text or json.dumps(fallback_json or {}, indent=2),
                provider="deterministic",
                model=DEFAULT_MODELS["deterministic"],
                structured_json=fallback_json,
                used_fallback=True,
            )

        try:
            if provider == "gemini":
                raw = self._call_gemini(model, system_prompt, user_prompt, expect_json)
            elif provider == "anthropic":
                raw = self._call_anthropic(model, system_prompt, user_prompt)
            elif provider == "openai":
                raw = self._call_openai(model, system_prompt, user_prompt, expect_json)
            else:
                raise ValueError(f"Unsupported AI provider: {provider}")

            parsed_json = self._try_parse_json(raw) if expect_json else None
            return LLMResponse(
                text=raw,
                provider=provider,
                model=model,
                structured_json=parsed_json,
                used_fallback=False,
            )
        except Exception:
            return LLMResponse(
                text=fallback_text or json.dumps(fallback_json or {}, indent=2),
                provider="deterministic",
                model=DEFAULT_MODELS["deterministic"],
                structured_json=fallback_json,
                used_fallback=True,
            )

    def _call_gemini(
        self, model: str, system_prompt: str, user_prompt: str, expect_json: bool
    ) -> str:
        settings = get_settings()
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={settings.GEMINI_API_KEY}"
        )
        generation_config: Dict[str, Any] = {"temperature": 0.2}
        if expect_json:
            generation_config["responseMimeType"] = "application/json"

        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": generation_config,
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]

    def _call_anthropic(
        self, model: str, system_prompt: str, user_prompt: str
    ) -> str:
        settings = get_settings()
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": settings.ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": 1500,
            "temperature": 0.2,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            blocks = data.get("content", [])
            return "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")

    def _call_openai(
        self, model: str, system_prompt: str, user_prompt: str, expect_json: bool
    ) -> str:
        settings = get_settings()
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if expect_json:
            payload["response_format"] = {"type": "json_object"}
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    @staticmethod
    def _try_parse_json(raw: str) -> Optional[Dict[str, Any]]:
        try:
            return json.loads(raw)
        except Exception:
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end > start:
                try:
                    return json.loads(raw[start : end + 1])
                except Exception:
                    return None
            return None


llm_adapter = MultiProviderLLMAdapter()
