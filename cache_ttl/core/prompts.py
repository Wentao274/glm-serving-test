"""缓存基线测试辅助：~70k tokens prompt 构造、cached_tokens 取值、命中率计算。

对应《GLM-5.3 供应商自测基线标准》三、缓存基线：
  1. Warm：发送 ~70k tokens 的 prompt，等待响应完成
  2. 等待 30s
  3. Probe：发送相同前缀（前 90%）+ 不同尾部（10%），检查 usage.cached_tokens > 0
  4. 命中率 = cached_tokens / prompt_tokens，需 ≥ 80%
"""

from __future__ import annotations

import copy
import time
import uuid

# 英文填充文本的经验字符/token 比（GLM 分词英文约 3.5~4+，取 4.0 保守不欠规模）
CHARS_PER_TOKEN = 4.0

# warm 正文填充句（带分段序号，避免长程重复被模型侧压缩策略特殊对待）
_FILLER = (
    "The quick brown fox jumps over the lazy dog near the river bank. "
    "Pack my box with five dozen liquor jugs before noon tomorrow. "
    "How vexingly quick daft zebras jump across the bright meadow. "
)
# probe 新尾部填充句（与 warm 正文内容不同，保证 10% 尾部不命中）
_TAIL_FILLER = (
    "Bright vixens leap over dozy fowl quacking softly across the hilltop. "
    "Jack amazed a few girls by dropping twelve antique vases daily. "
    "Five quirky wizards brew jovial potions under the crimson moon. "
)


def new_nonce() -> str:
    """会话级唯一标识：置于 prompt 开头，隔离每次运行/每个用例的缓存命名空间。"""
    return f"{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"


def build_warm_prompt(target_tokens: int = 70000, nonce: str | None = None) -> str:
    """构造 ~target_tokens 规模的 warm prompt（开头嵌入 nonce）。

    规模为字符级估算（chars/token≈4.0），实际 prompt_tokens 以服务端 usage 为准。
    """
    nonce = nonce or new_nonce()
    head = f"[cache-baseline-probe nonce={nonce}]\n"
    target_chars = max(int(target_tokens * CHARS_PER_TOKEN) - len(head), 0)
    parts = [head]
    total = 0
    idx = 0
    while total < target_chars:
        seg = f"Segment {idx:06d}: {_FILLER}\n"
        parts.append(seg)
        total += len(seg)
        idx += 1
    return "".join(parts)


def split_prefix_tail(content: str, prefix_ratio: float = 0.9) -> tuple[str, str]:
    """按字符把 warm prompt 切成 90% 前缀 + 10% 尾部。"""
    cut = int(len(content) * prefix_ratio)
    return content[:cut], content[cut:]


def build_tail(length: int) -> str:
    """构造与 warm 尾部内容不同的新尾部（长度对齐，保持 probe 总规模≈warm）。"""
    parts: list[str] = []
    total = 0
    idx = 0
    while total < length:
        seg = f"TailSeg {idx:06d}: {_TAIL_FILLER}\n"
        parts.append(seg)
        total += len(seg)
        idx += 1
    return "".join(parts)[:length]


def build_request(model: str, content: str, max_tokens: int = 8) -> dict:
    """warm/probe 通用请求体：小 max_tokens 控制成本，非流式。"""
    return {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": False,
    }


def redact_request(req: dict, keep: int = 500) -> dict:
    """报告中展示的截断版请求体（70k tokens 原文不进入报告，证据以 usage 数值为准）。"""
    r = copy.deepcopy(req)
    for m in r.get("messages", []):
        c = m.get("content")
        if isinstance(c, str) and len(c) > keep:
            m["content"] = (
                c[:keep] + f"\n... [截断展示，原始长度 {len(c)} 字符，"
                f"完整内容不在报告中保留]"
            )
    return r


def get_cached_tokens(usage: dict) -> int | None:
    """cached_tokens 兼容两种返回位置（OpenAI 约定）：
    顶层 usage.cached_tokens 或 usage.prompt_tokens_details.cached_tokens。"""
    if not isinstance(usage, dict):
        return None
    v = usage.get("cached_tokens")
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict):
        v = details.get("cached_tokens")
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    return None


def hit_rate(cached_tokens: int, prompt_tokens: int) -> float:
    """命中率 = cached_tokens / prompt_tokens（文档步骤④）。"""
    return cached_tokens / prompt_tokens if prompt_tokens > 0 else 0.0
