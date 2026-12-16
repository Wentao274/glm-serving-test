"""按档位构造压测 prompt：共享 95% 长前缀 + 每请求不同 5% 随机尾。

共享前缀用于利用供应商前缀缓存降低压测成本（报告注明缓存策略）；
--stress-no-shared-prefix 时切换为每请求全独立 prompt（无共享前缀，测冷启动 TTFT）。
"""

from __future__ import annotations

import uuid

from cache_ttl.core.prompts import build_tail, build_warm_prompt, new_nonce


def build_tier_prompts(target_tokens: int, requests: int,
                       shared_prefix: bool = True) -> dict:
    """构造一档压测 prompt 包（实际 prompt_tokens 以服务端 usage 为准）。

    返回：
      shared_body: 共享主体全文（shared_prefix=True 时）；独立构造时为 None。
      items: [(full_prompt, tail_text)] —— 每请求完整 prompt 与其随机尾。
    证据保存策略：共享主体只存一份全文，每请求 tail 单独记录，
    即可完整重建每个原始请求（shared_body + tail），避免重复存储大 prompt。
    """
    if shared_prefix:
        body = build_warm_prompt(int(target_tokens * 0.95), new_nonce())
        tail_len = max(int(target_tokens * 0.05 * 4), 64)  # 尾部约 5%（按字符估算）
        items = []
        for i in range(requests):
            tail = build_tail(tail_len) + f" [req-{i}-{uuid.uuid4().hex[:8]}]"
            items.append((body + tail, tail))
        return {"shared_body": body, "items": items}
    items = []
    for i in range(requests):
        tail = f" [req-{i}-{uuid.uuid4().hex[:8]}]"
        items.append((build_warm_prompt(target_tokens, new_nonce()) + tail, tail))
    return {"shared_body": None, "items": items}
