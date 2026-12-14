"""Multi-provider LLM client with real API adapters and deterministic Local Reasoning fallback."""

import json
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from agent_platform.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    LLM_PROVIDER,
    MODEL_COSTS_PER_1M,
    OPENAI_API_KEY,
    OPENAI_MODEL,
)


def resolve_active_provider() -> Tuple[str, str]:
    """Return (provider_name, model_name) based on config and available API keys."""
    if LLM_PROVIDER == "gemini" or (LLM_PROVIDER == "auto" and GEMINI_API_KEY):
        return ("gemini", GEMINI_MODEL)
    if LLM_PROVIDER == "openai" or (LLM_PROVIDER == "auto" and OPENAI_API_KEY):
        return ("openai", OPENAI_MODEL)
    if LLM_PROVIDER == "anthropic" or (LLM_PROVIDER == "auto" and ANTHROPIC_API_KEY):
        return ("anthropic", ANTHROPIC_MODEL)
    return ("local", "local-reasoning-v1")


def estimate_cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    in_rate, out_rate = MODEL_COSTS_PER_1M.get(model, (0.0, 0.0))
    return round((tokens_in * in_rate + tokens_out * out_rate) / 1_000_000.0, 6)


def _extract_json_object(text: str) -> Dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
            if text.startswith("json"):
                text = text[4:].strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start : end + 1])
    return json.loads(text)


def call_external_llm(
    system_prompt: str,
    user_prompt: str,
    provider: Optional[str] = None,
) -> Dict[str, Any]:
    """Call Gemini, OpenAI, or Anthropic REST APIs and return parsed JSON + telemetry."""
    prov, model = resolve_active_provider()
    if provider and provider != "auto":
        prov = provider
        model = {
            "gemini": GEMINI_MODEL,
            "openai": OPENAI_MODEL,
            "anthropic": ANTHROPIC_MODEL,
        }.get(prov, "local-reasoning-v1")

    t0 = time.perf_counter()
    if prov == "gemini" and GEMINI_API_KEY:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }
        resp = httpx.post(url, json=payload, timeout=25.0)
        resp.raise_for_status()
        data = resp.json()
        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
        usage = data.get("usageMetadata", {})
        tin = int(usage.get("promptTokenCount", len(user_prompt) // 4))
        tout = int(usage.get("candidatesTokenCount", len(raw_text) // 4))
        latency = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "provider": "gemini",
            "model": model,
            "parsed": _extract_json_object(raw_text),
            "tokens_in": tin,
            "tokens_out": tout,
            "latency_ms": latency,
            "cost_usd": estimate_cost_usd(model, tin, tout),
        }

    if prov == "openai" and OPENAI_API_KEY:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {OPENAI_API_KEY}"}
        payload = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = httpx.post(url, headers=headers, json=payload, timeout=25.0)
        resp.raise_for_status()
        data = resp.json()
        raw_text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        tin = int(usage.get("prompt_tokens", len(user_prompt) // 4))
        tout = int(usage.get("completion_tokens", len(raw_text) // 4))
        latency = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "provider": "openai",
            "model": model,
            "parsed": _extract_json_object(raw_text),
            "tokens_in": tin,
            "tokens_out": tout,
            "latency_ms": latency,
            "cost_usd": estimate_cost_usd(model, tin, tout),
        }

    if prov == "anthropic" and ANTHROPIC_API_KEY:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": 1800,
            "temperature": 0.2,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        resp = httpx.post(url, headers=headers, json=payload, timeout=25.0)
        resp.raise_for_status()
        data = resp.json()
        raw_text = data["content"][0]["text"]
        usage = data.get("usage", {})
        tin = int(usage.get("input_tokens", len(user_prompt) // 4))
        tout = int(usage.get("output_tokens", len(raw_text) // 4))
        latency = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "provider": "anthropic",
            "model": model,
            "parsed": _extract_json_object(raw_text),
            "tokens_in": tin,
            "tokens_out": tout,
            "latency_ms": latency,
            "cost_usd": estimate_cost_usd(model, tin, tout),
        }

    raise RuntimeError("No external LLM provider configured")
