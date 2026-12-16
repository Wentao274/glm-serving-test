"""CACHE-01 缓存命中率（90% 前缀重复）。

《GLM-5.3 供应商自测基线标准》三、缓存基线 — 标准测试方法：
  1. Warm：发送 ~70k tokens 的 prompt，等待响应完成
  2. 等待 30s
  3. Probe：发送相同前缀（前 90%）+ 不同尾部（10%），检查 usage.cached_tokens > 0
  4. 命中率 = cached_tokens / prompt_tokens，需 ≥ 80%（基线 87–90%）
"""

from __future__ import annotations

import time

import pytest

from engineering.core.recorder import build_curl

from cache_ttl.core.prompts import (
    build_request, build_tail, build_warm_prompt, get_cached_tokens,
    hit_rate, new_nonce, redact_request, split_prefix_tail,
)


def test_cache_01_hit_rate(client, rec, smoke_gate, cache_tuning):
    """CACHE-01 缓存命中率（90% 前缀重复）：Warm ~70k → 等 30s → 同前缀 Probe，命中率 ≥ 80%"""
    j = {"case_no": "CACHE-01", "metric": "缓存命中率（90% 前缀重复）",
         "baseline": "87–90%", "threshold": "≥ 80%", "measured": "—", "met": False}
    rec.extra["baseline_judgment"] = j
    if not smoke_gate["ok"]:
        pytest.skip("冒烟未通过，跳过大 token 用例："
                    f"{smoke_gate.get('chat_error') or smoke_gate.get('models_error')}")

    nonce = new_nonce()
    warm_content = build_warm_prompt(cache_tuning.warm_tokens, nonce)
    prefix, tail = split_prefix_tail(warm_content, prefix_ratio=0.9)
    probe_content = prefix + build_tail(len(tail))
    phases: list[dict] = []
    rec.extra["phases"] = phases

    # ① Warm：发送 ~70k tokens 的 prompt，等待响应完成
    warm_req = build_request(client.model, warm_content)
    warm_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    warm_res = client.chat(warm_req)
    phases.append({
        "name": f"① Warm：写入缓存（目标 ~{cache_tuning.warm_tokens} tokens，nonce={nonce}）",
        "ts": warm_ts,
        "latency_s": round(warm_res.latency_s, 3),
        "usage": warm_res.usage,
        # 请求体保留完整原文（证据完整保存；HTML 由 _MAX_HTML_FIELD 截断展示）
        "request": warm_req,
        "response": warm_res.response_json if warm_res.response_json is not None else warm_res.raw_text[:2000],
        "curl": build_curl("POST", client.chat_completions_url,
                           client.masked_headers(), redact_request(warm_req)),
    })
    rec.expect("Warm 请求 HTTP 2xx", warm_res.ok,
               f"status={warm_res.status_code} err={warm_res.error}")
    warm_pt = (warm_res.usage or {}).get("prompt_tokens", 0)
    rec.check("Warm 规模达到 ~70k tokens（实测 ≥ 60k）", warm_pt >= 60000,
              f"warm prompt_tokens={warm_pt:,}（目标 {cache_tuning.warm_tokens:,}）", soft=True)

    # ② 等待 30s
    time.sleep(cache_tuning.probe_delay)

    # ③ Probe：相同前缀（前 90%）+ 不同尾部（10%）
    probe_req = build_request(client.model, probe_content)
    probe_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    probe_res = client.chat(probe_req)
    rec.attach_result(probe_req, probe_res,
                      client.chat_completions_url, client.masked_headers())
    rec.extra["timeline"] = (f"Warm 完成 {warm_ts} → 等待 {cache_tuning.probe_delay}s（文档步骤②）"
                             f" → Probe 发起 {probe_ts}")
    rec.expect("Probe 请求 HTTP 2xx", probe_res.ok,
               f"status={probe_res.status_code} err={probe_res.error}")

    # ④ 命中率 = cached_tokens / prompt_tokens，需 ≥ 80%
    cached = get_cached_tokens(probe_res.usage)
    pt = (probe_res.usage or {}).get("prompt_tokens", 0)
    rate = hit_rate(cached or 0, pt)
    j["measured"] = f"{rate:.2%}（cached={cached or 0:,} / prompt={pt:,}）"
    rec.extra["compute"] = (f"命中率 = cached_tokens ÷ prompt_tokens = {cached or 0:,} ÷ {pt:,} "
                            f"= {rate:.2%}（达标线 ≥ 80%，基线 87–90%）")
    rec.expect("Probe cached_tokens > 0（缓存命中）",
               cached is not None and cached > 0, f"cached_tokens={cached}")
    rec.expect("缓存命中率 ≥ 80%（达标线）", rate >= 0.80,
               f"cached={cached or 0:,} / prompt={pt:,} = {rate:.2%}")
    rec.check("命中率达到基线区间（≥ 87%）", rate >= 0.87,
              f"命中率={rate:.2%}，基线 87–90%", soft=True)
    j["met"] = True
