"""#2 usage 与缓存计量：原生计量字段、总量/缓存子集/思考计量不重复累计、流式取最终计量。

Chat 契约：usage.prompt_tokens/completion_tokens/total_tokens；
缓存读取核对 usage.prompt_tokens_details.cached_tokens（缺失不记为 0）。
流式取最终有效计量，不把累计 usage 逐块相加。
"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import (
    cached_field_present, chat_req, get_cached_tokens, skip_protocol,
)

_CONTENT = "请用三句话介绍杭州。"


def _check_int_fields(rec, usage: dict, label: str) -> None:
    for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
        v = usage.get(k)
        rec.expect(f"{label} usage.{k} 为整数", isinstance(v, int) and not isinstance(v, bool),
                   f"{k}={v!r}; usage={usage}")


def test_02_nonstream_usage_fields(client, rec):
    """非流式：三字段齐全且 total=prompt+completion（不重复累计）"""
    req = chat_req(client.model, content=_CONTENT, max_tokens=1024)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    usage = result.usage or {}
    rec.expect("usage 存在", bool(usage), f"usage={usage}")
    _check_int_fields(rec, usage, "非流式")
    pt, ct, tt = usage.get("prompt_tokens"), usage.get("completion_tokens"), usage.get("total_tokens")
    rec.expect("total_tokens = prompt_tokens + completion_tokens（总量不重复累计）",
               tt == pt + ct, f"total={tt} prompt={pt} completion={ct}")
    cached = get_cached_tokens(usage)
    rec.expect("缓存读取字段 cached_tokens 存在（prompt_tokens_details 或顶层）",
               cached_field_present(usage), f"usage={usage}")
    details = usage.get("prompt_tokens_details")
    rec.check("cached_tokens 位于 GLM 契约位置 prompt_tokens_details",
              isinstance(details, dict) and "cached_tokens" in details,
              f"prompt_tokens_details={details}", soft=True)
    if cached is not None:
        rec.expect("cached_tokens ≤ prompt_tokens（缓存子集不重复累计）", cached <= pt,
                   f"cached={cached} prompt={pt}")
        rec.extra["cached_tokens"] = cached


def test_02_thinking_metering_no_double_count(client, rec):
    """思考计量：reasoning_tokens（如返回）为 completion 子集，不重复计入 total"""
    req = chat_req(client.model, content=_CONTENT, max_tokens=2048)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    usage = result.usage or {}
    details = usage.get("completion_tokens_details") or {}
    reasoning = details.get("reasoning_tokens")
    rec.extra["completion_tokens_details"] = details
    if reasoning is None:
        rec.check("思考计量 reasoning_tokens 返回", False,
                  "未返回 completion_tokens_details.reasoning_tokens（如契约声明需返回请人工核对）", soft=True)
        return
    rec.expect("reasoning_tokens ≤ completion_tokens（思考为子集不重复累计）",
               reasoning <= usage.get("completion_tokens", 0),
               f"reasoning={reasoning} completion={usage.get('completion_tokens')}")
    rec.expect("total_tokens 仍等于 prompt+completion（思考不另计）",
               usage.get("total_tokens") == usage.get("prompt_tokens") + usage.get("completion_tokens"),
               f"usage={usage}")


def test_02_stream_final_usage(client, rec):
    """流式：最终有效计量在 [DONE] 前返回，且与非流式同输入 prompt_tokens 一致（不逐块相加）"""
    ns_req = chat_req(client.model, content=_CONTENT, max_tokens=1024)
    ns = client.chat(ns_req)
    rec.expect("非流式对照请求 2xx", ns.ok, f"status={ns.status_code}")
    st_req = chat_req(client.model, content=_CONTENT, max_tokens=1024, stream=True)
    st = client.chat(st_req)
    rec.attach_result(st_req, st, client.chat_completions_url, client.masked_headers())
    rec.expect("流式 HTTP 2xx", st.ok, f"status={st.status_code} err={st.error}")
    usage = st.usage or {}
    rec.expect("流中含最终 usage", bool(usage), "未收到 usage（要求 stream_options.include_usage 生效）")
    _check_int_fields(rec, usage, "流式")
    raw = st.raw_text or ""
    usage_pos = raw.rfind('"usage"')
    done_pos = raw.rfind("data: [DONE]")
    rec.expect("计量块位于 [DONE] 之前（[DONE] 前一块返回 usage）",
               usage_pos != -1 and done_pos != -1 and usage_pos < done_pos,
               f"usage_pos={usage_pos} done_pos={done_pos}")
    rec.expect("流式最终 prompt_tokens 与非流式一致（取最终计量而非逐块相加）",
               usage.get("prompt_tokens") == (ns.usage or {}).get("prompt_tokens"),
               f"stream={usage.get('prompt_tokens')} nonstream={(ns.usage or {}).get('prompt_tokens')}")
    rec.extra["nonstream_usage"] = ns.usage


def test_02_responses_usage(responses_client, rec):
    """Responses：input/output/total 齐全且不重复累计；缓存读取按 input_tokens_details.cached_tokens 核对"""
    req = {"model": responses_client.model, "input": "请用三句话介绍杭州。", "max_output_tokens": 1024}
    result = responses_client.chat(req)
    rec.attach_result(req, result, responses_client.url, responses_client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    usage = result.usage or {}
    rec.expect("usage 存在", bool(usage), f"usage={usage}")
    for k in ("input_tokens", "output_tokens", "total_tokens"):
        v = usage.get(k)
        rec.expect(f"usage.{k} 为整数", isinstance(v, int) and not isinstance(v, bool),
                   f"{k}={v!r}; usage={usage}")
    it, ot, tt = usage.get("input_tokens"), usage.get("output_tokens"), usage.get("total_tokens")
    rec.expect("total_tokens = input_tokens + output_tokens（不重复累计）",
               tt == it + ot, f"total={tt} input={it} output={ot}")
    details = usage.get("input_tokens_details")
    cached = (details or {}).get("cached_tokens")
    rec.expect("缓存读取字段 input_tokens_details.cached_tokens 存在（缺失不记为 0）",
               isinstance(details, dict) and "cached_tokens" in details,
               f"input_tokens_details={details}")
    if isinstance(cached, int):
        rec.expect("cached_tokens ≤ input_tokens（缓存子集不重复累计）", cached <= it,
                   f"cached={cached} input={it}")
        rec.extra["cached_tokens"] = cached
    reasoning = (usage.get("output_tokens_details") or {}).get("reasoning_tokens")
    if reasoning is not None:
        rec.expect("reasoning_tokens ≤ output_tokens（思考为子集不重复累计）", reasoning <= ot,
                   f"reasoning={reasoning} output={ot}")


def test_02_messages_usage(messages_client, rec):
    """Messages：input/output_tokens 齐全；cache_read/cache_creation 如有返回分别核对，不重复累计"""
    req = {"model": messages_client.model, "max_tokens": 1024,
           "messages": [{"role": "user", "content": "请用三句话介绍杭州。"}]}
    result = messages_client.chat(req)
    rec.attach_result(req, result, messages_client.url, messages_client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    usage = result.usage or {}
    rec.expect("usage 存在", bool(usage), f"usage={usage}")
    for k in ("input_tokens", "output_tokens"):
        v = usage.get(k)
        rec.expect(f"usage.{k} 为整数", isinstance(v, int) and not isinstance(v, bool),
                   f"{k}={v!r}; usage={usage}")
    # 缓存读/写计量：如有返回分别核对（缺失不记为 0；不并入 input_tokens 重复累计）
    for k in ("cache_read_input_tokens", "cache_creation_input_tokens"):
        if k in usage:
            v = usage[k]
            rec.expect(f"{k} 为整数（缓存{'读取' if 'read' in k else '写入'}计量）",
                       isinstance(v, int) and not isinstance(v, bool) and v >= 0, f"{k}={v!r}")
        else:
            rec.check(f"{k} 返回（缓存{'读取' if 'read' in k else '写入'}计量）", False,
                      f"未返回 {k}（如契约声明需返回请人工核对；不把缺失记为 0）", soft=True)
    rec.extra["usage_full"] = usage
    rec.extra["metering_note"] = "Messages 总输入口径按 #13：input_tokens + cache_read_input_tokens；缓存写入另列不重复累计"
