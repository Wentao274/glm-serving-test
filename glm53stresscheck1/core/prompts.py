"""按档位构造压测 prompt：共享 95% 长前缀 + 每请求不同 5% 随机尾。

共享前缀用于利用供应商前缀缓存降低压测成本（报告注明缓存策略）；
--stress-no-shared-prefix 时切换为每请求全独立 prompt（无共享前缀，测冷启动 TTFT）。
"""

from __future__ import annotations

import uuid

from cache_ttl.core.prompts import build_tail, build_warm_prompt, new_nonce


def build_tier_prompts(target_tokens: int, requests: int,
                       shared_prefix: bool = True) -> list[str]:
    """返回 requests 个目标规模的 prompt（实际 prompt_tokens 以服务端 usage 为准）。

    shared_prefix=True：同一主体（含 nonce 头）+ 每请求不同随机尾（约 5% 长度）。
    shared_prefix=False：每请求独立 nonce 主体（前缀缓存基本不命中）。
    """
    if shared_prefix:
        body = build_warm_prompt(int(target_tokens * 0.95), new_nonce())
        tail_len = max(int(target_tokens * 0.05 * 4), 64)  # 尾部约 5%（按字符估算）
        return [body + build_tail(tail_len) + f" [req-{i}-{uuid.uuid4().hex[:8]}]"
                for i in range(requests)]
    return [build_warm_prompt(target_tokens, new_nonce()) + f" [req-{i}-{uuid.uuid4().hex[:8]}]"
            for i in range(requests)]
