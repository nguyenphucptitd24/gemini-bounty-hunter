"""Bộ điều phối gọi đa model (Google AI Studio + OpenRouter) theo vai trò."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


class LLMRouter:
    """Gọi đúng model cho từng vai trò (scorer, generator, editor, judge) từ models.yaml."""

    def __init__(self, project_root: Path | None = None) -> None:
        self.root = project_root or Path(__file__).resolve().parent.parent
        load_dotenv(self.root / ".env")

        models_path = self.root / "config" / "models.yaml"
        with models_path.open("r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        self.roles: dict[str, dict[str, Any]] = cfg.get("roles", {})

    def get_role_config(self, role: str) -> dict[str, Any]:
        if role not in self.roles:
            raise ValueError(f"Không tìm thấy vai trò '{role}' trong config/models.yaml")
        return self.roles[role]

    def call(
        self,
        role: str,
        prompt: str,
        system_prompt: str = "",
        json_mode: bool = False,
    ) -> str:
        """Gọi LLM theo vai trò đã cấu hình (tự động fallback sang Gemini nếu thiếu OpenRouter key)."""
        cfg = self.get_role_config(role)
        provider = cfg.get("provider", "gemini").lower()
        model = cfg["model"]
        temperature = float(cfg.get("temperature", 0.2))

        if provider == "openrouter":
            or_key = os.getenv("OPENROUTER_API_KEY", "").strip()
            if not or_key or or_key == "your_openrouter_api_key_here":
                fallback_cfg = self.get_role_config("scorer")
                fallback_model = fallback_cfg["model"]
                print(
                    f"   [Fallback] Chưa có OPENROUTER_API_KEY -> vai '{role}' tạm dùng Gemini ({fallback_model})."
                )
                return self._call_gemini(fallback_model, prompt, system_prompt, temperature, json_mode)
            return self._call_openrouter(model, prompt, system_prompt, temperature, json_mode)

        if provider == "gemini":
            try:
                return self._call_gemini(model, prompt, system_prompt, temperature, json_mode)
            except Exception as exc:
                fallback_model = self.get_role_config("scorer")["model"]
                if model != fallback_model and "NOT_FOUND" in str(exc):
                    print(f"   [Fallback] Model {model} không khả dụng -> dùng {fallback_model}.")
                    return self._call_gemini(fallback_model, prompt, system_prompt, temperature, json_mode)
                raise

        raise ValueError(f"Provider không được hỗ trợ: {provider}")

    def _call_gemini(
        self,
        model: str,
        prompt: str,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key or api_key == "your_gemini_api_key_here":
            raise RuntimeError(
                "Thiếu GEMINI_API_KEY trong file .env. "
                "Lấy key miễn phí tại https://aistudio.google.com/apikey"
            )

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        config_kwargs: dict[str, Any] = {"temperature": temperature}
        if system_prompt:
            config_kwargs["system_instruction"] = system_prompt
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"

        last_exc: Exception | None = None
        for attempt, delay in enumerate((5, 12, 25, 0), start=1):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                return (response.text or "").strip()
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                if ("503" in err_str or "UNAVAILABLE" in err_str or "429" in err_str) and delay > 0:
                    print(f"   [Gemini] Server đang bận (lần {attempt}/4) -> tự thử lại sau {delay}s...")
                    time.sleep(delay)
                    continue
                raise
        raise last_exc  # pragma: no cover

    def _call_openrouter(
        self,
        model: str,
        prompt: str,
        system_prompt: str,
        temperature: float,
        json_mode: bool,
    ) -> str:
        api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not api_key or api_key == "your_openrouter_api_key_here":
            raise RuntimeError(
                "Thiếu OPENROUTER_API_KEY trong file .env. "
                "Lấy key tại https://openrouter.ai/keys"
            )

        from openai import OpenAI

        client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
        )
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        resp = client.chat.completions.create(**kwargs)
        return (resp.choices[0].message.content or "").strip()
