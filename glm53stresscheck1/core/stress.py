"""流式并发执行器：每档 N 请求、固定并发，逐请求记录 TTFT/耗时/usage/错误。

全部请求 stream=true（SSE 流式），max_tokens 默认 512（PDF 测试条件）。
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from engineering.core.client import VendorClient


@dataclass
class ReqResult:
    index: int
    ok: bool
    status: int | None = None
    ttft_s: float | None = None
    latency_s: float = 0.0
    completion_tokens: int = 0
    prompt_tokens: int = 0
    cached_tokens: int = 0
    finish_reason: str | None = None
    error: str | None = None
    tpot_ms: float | None = None   # per-request (latency−TTFT)/(completion_tokens−1)
    raw_usage: dict = field(default_factory=dict)
    # 证据字段：原始请求与响应
    tail_text: str = ""            # 该请求随机尾（配合 shared_body 重建原始 prompt）
    request: dict = field(default_factory=dict)   # 完整请求体（model/max_tokens/stream）
    response_json: dict | None = None             # 流式重组后的响应对象
    raw_sse: str = ""              # 原始 SSE 流（截断保存）
    response_headers: dict = field(default_factory=dict)


def _one(settings, prompt: str, index: int, output_tokens: int, timeout: float,
         tail_text: str = "") -> ReqResult:
    client = VendorClient(settings.base_url, settings.api_key, settings.model, timeout)
    req = {
        "model": settings.model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": output_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    started = time.monotonic()
    result = client.chat(req)
    latency = time.monotonic() - started
    usage = result.usage or {}
    completion = usage.get("completion_tokens", 0) or 0
    ttft = result.ttft_s
    tpot = None
    if ttft is not None and completion > 1:
        tpot = (latency - ttft) / (completion - 1) * 1000.0
    return ReqResult(
        index=index,
        ok=result.ok and not result.error,
        status=result.status_code,
        ttft_s=ttft,
        latency_s=latency,
        completion_tokens=completion,
        prompt_tokens=usage.get("prompt_tokens", 0) or 0,
        cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0,
        finish_reason=result.finish_reason,
        error=result.error,
        tpot_ms=tpot,
        raw_usage=usage,
        tail_text=tail_text,
        request=req,
        response_json=result.response_json,
        raw_sse=(result.raw_text or "")[:262144],  # 原始 SSE 截断保存（256KB/请求）
        response_headers=result.response_headers or {},
    )


def run_tier(settings, prompts: list, concurrency: int,
             output_tokens: int, timeout: float) -> list[ReqResult]:
    """以固定并发执行一档全部流式请求，返回逐请求结果。

    prompts 元素为 (full_prompt, tail_text) 元组（tail 用于证据重建）。
    """
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = [ex.submit(_one, settings, full, i, output_tokens, timeout, tail)
                   for i, (full, tail) in enumerate(prompts)]
        return [f.result() for f in futures]
