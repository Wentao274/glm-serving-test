"""CACHE-02 / CACHE-03 TTL（缓存存活时长）。

《GLM-5.3 供应商自测基线标准》三、缓存基线：
  TTL 基线 ~10min（600s 仍命中），达标线 ≥ 60s
  测试方法：warm 后间隔 60s 再次请求，检查仍命中（cached_tokens > 0）

- test_cache_02_ttl_60s      ：达标线判定（默认执行，间隔 --ttl-interval，默认 60s）
- test_cache_03_ttl_600s     ：基线参考值验证（heavy，--include-heavy，间隔 --ttl-full-interval，默认 600s）
"""

from __future__ import annotations

import time

import pytest

from engineering.core.recorder import build_curl

from cache_ttl.core.prompts import (
    build_request, build_tail, build_warm_prompt, get_cached_tokens,
    hit_rate, new_nonce, redact_request, split_prefix_tail,
)


def _run_ttl_case(client, rec, cache_tuning, *, interval: float, j: dict) -> None:
    """TTL 用例公共流程：warm → 等待 interval → 同前缀 probe → 判定仍命中。

    j：调用方在 skip 判断前已写入 rec.extra["baseline_judgment"] 的判定字典，
    本流程就地更新 measured/met。
    """
    nonce = new_nonce()
    warm_content = build_warm_prompt(cache_tuning.warm_tokens, nonce)
    prefix, tail = split_prefix_tail(warm_content, prefix_ratio=0.9)
    probe_content = prefix + build_tail(len(tail))
    phases: list[dict] = []
    rec.extra["phases"] = phases

    # Warm：写入缓存
    warm_req = build_request(client.model, warm_content)
    warm_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    warm_res = client.chat(warm_req)
    warm_done = time.monotonic()
    phases.append({
        "name": f"① Warm：写入缓存（目标 ~{cache_tuning.warm_tokens} tokens，nonce={nonce}）",
        "ts": warm_ts,
        "latency_s": round(warm_res.latency_s, 3),
        "usage": warm_res.usage,
        "request": redact_request(warm_req),
        "response": warm_res.response_json if warm_res.response_json is not None else warm_res.raw_text[:2000],
        "curl": build_curl("POST", client.chat_completions_url,
                           client.masked_headers(), redact_request(warm_req)),
    })
    rec.expect("Warm 请求 HTTP 2xx", warm_res.ok,
               f"status={warm_res.status_code} err={warm_res.error}")

    # 等待 interval（TTL 观测窗口）
    time.sleep(interval)
    actual = time.monotonic() - warm_done

    # Probe：同前缀 90% + 不同尾部 10%，检查仍命中
    probe_req = build_request(client.model, probe_content)
    probe_ts = time.strftime("%Y-%m-%d %H:%M:%S")
    probe_res = client.chat(probe_req)
    rec.attach_result(probe_req, probe_res,
                      client.chat_completions_url, client.masked_headers())
    rec.extra["timeline"] = (f"Warm 完成 {warm_ts} → Probe 发起 {probe_ts}"
                             f"（实际间隔 {actual:.1f}s，要求 ≥ {interval}s）")
    rec.expect("Probe 请求 HTTP 2xx", probe_res.ok,
               f"status={probe_res.status_code} err={probe_res.error}")

    cached = get_cached_tokens(probe_res.usage)
    pt = (probe_res.usage or {}).get("prompt_tokens", 0)
    rate = hit_rate(cached or 0, pt)
    j["measured"] = f"间隔 {actual:.1f}s 后 cached_tokens={cached or 0:,}（命中率 {rate:.2%}）"
    rec.extra["compute"] = (f"TTL 判定：warm 后间隔 {actual:.1f}s（要求 ≥ {interval}s）再请求，"
                            f"cached_tokens={cached or 0:,} > 0 即视为仍命中；"
                            f"命中率 = {cached or 0:,} ÷ {pt:,} = {rate:.2%}（硬阈值 ≥80%）")
    rec.expect(f"间隔 {interval}s 后缓存仍命中（cached_tokens > 0）",
               cached is not None and cached > 0,
               f"实际间隔 {actual:.1f}s，cached_tokens={cached}")
    # 按客户要求加严：TTL 观测点命中率 ≥80% 为硬判定（低于即失败）
    rec.expect("TTL 观测点命中率 ≥ 80%（硬阈值）", rate >= 0.80,
               f"命中率={rate:.2%}（cached={cached or 0:,} / prompt={pt:,}）")
    j["met"] = True


def test_cache_02_ttl_60s(client, rec, smoke_gate, cache_tuning):
    """CACHE-02 TTL ≥ 60s：warm 后间隔 60s 再请求，缓存仍命中（cached_tokens > 0）"""
    j = {"case_no": "CACHE-02", "metric": "TTL（缓存存活时长）",
         "baseline": "~10min（600s 仍命中）", "threshold": "≥ 60s 仍命中",
         "measured": "—", "met": False}
    rec.extra["baseline_judgment"] = j
    if not smoke_gate["ok"]:
        pytest.skip("冒烟未通过，跳过大 token 用例："
                    f"{smoke_gate.get('chat_error') or smoke_gate.get('models_error')}")
    _run_ttl_case(client, rec, cache_tuning, interval=cache_tuning.ttl_interval, j=j)


@pytest.mark.heavy
def test_cache_03_ttl_600s(client, rec, settings, smoke_gate, cache_tuning):
    """CACHE-03 TTL 基线参考：warm 后间隔 600s 仍命中（heavy，--include-heavy）"""
    j = {"case_no": "CACHE-03", "metric": "TTL 基线参考（600s 仍命中）",
         "baseline": "~10min（600s 仍命中）", "threshold": "600s 后仍命中（cached_tokens > 0）",
         "measured": "—", "met": False}
    rec.extra["baseline_judgment"] = j
    if not settings.include_heavy:
        pytest.skip("需 --include-heavy 运行（TTL 600s 基线参考验证，挂起约 10 分钟）")
    if not smoke_gate["ok"]:
        pytest.skip("冒烟未通过，跳过大 token 用例："
                    f"{smoke_gate.get('chat_error') or smoke_gate.get('models_error')}")
    _run_ttl_case(client, rec, cache_tuning, interval=cache_tuning.ttl_full_interval, j=j)
