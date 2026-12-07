"""AI 翻譯：OpenAI / Claude / Gemini / 本機 Ollama。用 JSON Schema 要模型逐句回傳譯文，句數要和原文一樣。"""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

Provider = Literal["openai", "anthropic", "gemini", "ollama"]

# 沒指定模型時用的預設（Ollama 依本機已下載的模型，必須指定）
DEFAULT_MODELS = {"openai": "gpt-6.2-sol", "anthropic": "claude-haiku-5-5", "gemini": "gemini-4-hydrogen"}
LANG_NAMES = {"zh-TW": "Traditional Chinese (Taiwan)", "zh-CN": "Simplified Chinese", "en": "English",
              "ja": "Japanese", "ko": "Korean"}
BATCH = 50  # 一次送的句數：太多時模型較容易漏句或併句
SCHEMA = {
    "type": "object",
    "properties": {"translations": {"type": "array", "items": {"type": "string"}}},
    "required": ["translations"],
    "additionalProperties": False,
}


def translate(texts: list[str], target: str, provider: Provider, model: str, api_key: str,
              on_progress: Callable[[int], None]) -> list[str]:
    system = (
        f"You translate YouTube video subtitles into {LANG_NAMES[target]}. "
        "The user sends a JSON array of consecutive subtitle lines; one sentence may be split across several lines. "
        'Reply with {"translations": [...]} holding exactly one translation per input line, in the same order: '
        "never merge, split, skip or add lines. Use the neighbouring lines for context and keep names and terms consistent."
    )
    call = _caller(provider, model, api_key or None)  # 沒填 key 時交給 SDK 讀環境變數
    batches = [texts[i:i + BATCH] for i in range(0, len(texts), BATCH)]
    done = 0

    def run(batch: list[str]) -> list[str]:
        nonlocal done
        out: list[str] = []
        for _ in range(2):  # 句數對不上時重試一次
            out = json.loads(call(system, json.dumps(batch, ensure_ascii=False)))["translations"]
            if len(out) == len(batch):
                done += 1
                on_progress(done * 100 // len(batches))
                return [str(x).strip() for x in out]
        raise RuntimeError(f"譯文句數對不上（原文 {len(batch)} 句，譯文 {len(out)} 句）")

    # 雲端 API 平行送四批；本機 Ollama 一次只跑一批，平行只會互搶資源
    with ThreadPoolExecutor(1 if provider == "ollama" else 4) as pool:
        return [t for part in pool.map(run, batches) for t in part]


def _caller(provider: Provider, model: str, api_key: str | None) -> Callable[[str, str], str]:
    """回傳 call(system, user) -> 模型輸出的 JSON 字串。SDK 在用到時才 import，啟動不必載入四套。"""
    if provider == "openai":
        import openai

        client = openai.OpenAI(api_key=api_key)

        def call_openai(system: str, user: str) -> str:
            r = client.responses.create(
                model=model, instructions=system, input=user,
                text={"format": {"type": "json_schema", "name": "subtitles", "strict": True, "schema": SCHEMA}},
            )
            if r.status != "completed":
                raise RuntimeError(f"OpenAI 回應未完成：{r.status}")
            return r.output_text
        return call_openai

    if provider == "anthropic":
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)

        def call_anthropic(system: str, user: str) -> str:
            r = client.messages.create(
                model=model, max_tokens=16000, system=system, messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
            )
            if r.stop_reason != "end_turn":  # refusal / max_tokens 時內容不完整
                raise RuntimeError(f"Claude 回應中止：{r.stop_reason}")
            return next(b.text for b in r.content if b.type == "text")
        return call_anthropic

    if provider == "gemini":
        from google import genai
        from google.genai.interactions import Interaction

        client = genai.Client(api_key=api_key)

        def call_gemini(system: str, user: str) -> str:
            r = client.interactions.create(
                model=model, system_instruction=system, input=user, store=False,
                response_format={"type": "text", "mime_type": "application/json", "schema": SCHEMA},
            )
            assert isinstance(r, Interaction)  # 沒有 stream=True 就不是串流
            if r.status != "completed" or not r.output_text:
                raise RuntimeError(f"Gemini 回應未完成：{r.status}")
            return r.output_text
        return call_gemini

    import ollama

    client = ollama.Client()  # 預設 http://localhost:11434，可用 OLLAMA_HOST 改

    def call_ollama(system: str, user: str) -> str:
        r = client.chat(model=model, format=SCHEMA, messages=[
            {"role": "system", "content": system}, {"role": "user", "content": user}])
        return r.message.content or ""
    return call_ollama


def ollama_models() -> list[str]:
    import ollama

    return [m.model for m in ollama.Client().list().models if m.model]
