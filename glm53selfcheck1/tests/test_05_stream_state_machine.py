"""#5 流式状态机与工具流：Chat delta/finish_reason/原生 usage/[DONE]，tool_stream 组合与重组。

覆盖空增量、预算耗尽、异常结束；usage 在 [DONE] 前一块返回；初始 HTTP 200
不能掩盖流内错误；工具参数、索引和调用 ID 须正确重组。
Responses/Messages 流式状态机未交付，SKIPPED。
"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import (
    BASIC_TOOLS, chat_req, is_4xx, skip_protocol, valid_tool_calls,
)


def _last_usage_chunk(raw: str) -> dict | None:
    """从 SSE 原文找最后一个含 usage 的 data chunk（用于核对计量事件位置）。"""
    last = None
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[len("data:"):].strip()
        if payload == "[DONE]":
            continue
        try:
            chunk = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if chunk.get("usage"):
            last = chunk
    return last


def test_05_stream_state_machine(client, rec):
    """完整流：delta 序列（容忍空增量）、finish_reason、[DONE] 终结、无流内 error"""
    req = chat_req(client.model, content="用两句话介绍上海。", max_tokens=8192, stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    raw = result.raw_text or ""
    rec.expect("chunk 序列非空", result.n_chunks > 0, f"n_chunks={result.n_chunks}")
    rec.expect("流内无 error 字段（初始 200 不能掩盖流内错误）", '"error"' not in raw,
               raw[:300])
    rec.expect("流以 data: [DONE] 终结", "data: [DONE]" in raw, raw[-120:])
    rec.expect("finish_reason == stop", result.finish_reason == "stop",
               f"finish_reason={result.finish_reason}")
    rec.expect("重组 content 非空", bool(result.content.strip()))
    rec.extra["n_chunks"] = result.n_chunks


def test_05_usage_event_before_done(client, rec):
    """计量事件位置：最终 usage chunk 位于 [DONE] 前一块（choices 为空数组的计量专用块）"""
    req = chat_req(client.model, content="用两句话介绍上海。", max_tokens=1024, stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    raw = result.raw_text or ""
    chunk = _last_usage_chunk(raw)
    rec.expect("存在最终 usage chunk", chunk is not None, "未找到含 usage 的 data chunk")
    if chunk is not None:
        rec.extra["final_usage_chunk"] = chunk
        # PDF 仅要求"usage 在 [DONE] 前一块返回计量"，未强制计量块 choices=[]
        # （OpenAI 惯例为独立计量块 choices=[]，官方也可能把 usage 合入 finish chunk）
        rec.check("计量专用块 choices 为空数组（OpenAI 惯例，按原厂行为对照）",
                  chunk.get("choices") == [],
                  f"choices={chunk.get('choices')}（官方也可能 usage 合入 finish chunk，非空 choices 不违背 PDF）",
                  soft=True)
        rec.expect("计量块在 [DONE] 之前（PDF 明确要求）", raw.rfind('"usage"') < raw.rfind("data: [DONE]"),
                   "usage 位于 [DONE] 之后或未找到 [DONE]")


def test_05_stream_budget_exhausted(client, rec):
    """预算耗尽（流式）：max_tokens=16 长文请求 → finish_reason=length"""
    req = chat_req(client.model, content="写一篇不少于 2000 字的文章。", max_tokens=16, stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("finish_reason=length", result.finish_reason == "length",
               f"finish_reason={result.finish_reason}")
    rec.expect("流正常终结（[DONE]）", "data: [DONE]" in (result.raw_text or ""), "未见 [DONE]")


def test_05_tool_stream_default_false(client, rec):
    """tool_stream 省略（默认 false）：流式工具调用重组后 ID/name/arguments 合法"""
    req = chat_req(client.model, content="北京今天天气怎么样？", max_tokens=8192,
                   tools=BASIC_TOOLS, tool_choice="auto", stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("finish_reason == tool_calls", result.finish_reason == "tool_calls",
               f"finish_reason={result.finish_reason}")
    ok, msg = valid_tool_calls(result.tool_calls)
    rec.expect("默认 tool_stream=false 重组 tool_calls 合法", ok, msg)
    if result.tool_calls:
        rec.expect("索引从 0 开始", result.tool_calls[0].get("index", 0) == 0,
                   f"index={result.tool_calls[0].get('index')}")
        name = result.tool_calls[0]["function"]["name"]
        rec.expect("调用名为声明工具 get_weather", name == "get_weather", f"name={name}")


def test_05_tool_stream_true_reassembly(client, rec):
    """tool_stream=true：分片 tool_calls 正确重组（调用 ID、索引、name、arguments JSON）"""
    req = chat_req(client.model, content="北京今天天气怎么样？", max_tokens=8192,
                   tools=BASIC_TOOLS, tool_choice="auto", stream=True, tool_stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("finish_reason == tool_calls", result.finish_reason == "tool_calls",
               f"finish_reason={result.finish_reason}")
    ok, msg = valid_tool_calls(result.tool_calls)
    rec.expect("tool_stream=true 分片重组合法", ok, msg)
    if result.tool_calls:
        tc = result.tool_calls[0]
        rec.expect("调用 ID 非空", bool(tc.get("id")), f"id={tc.get('id')!r}")
        rec.expect("调用名为声明工具 get_weather", tc["function"]["name"] == "get_weather",
                   f"name={tc['function']['name']}")
        args = json.loads(tc["function"]["arguments"])
        rec.expect("arguments 含 city 参数", "city" in args, f"args={args}")


def test_05_tool_stream_invalid_value(client, rec):
    """tool_stream 非法值（非布尔）：返回 4xx"""
    req = chat_req(client.model, content="hi", max_tokens=16, stream=True, tool_stream="yes")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("tool_stream='yes' 返回 4xx", is_4xx(result.status_code),
               f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_05_tool_stream_without_stream_probe(client, rec):
    """非法组合对照：stream=false + tool_stream=true（接受/拒绝按原厂契约，soft）"""
    req = chat_req(client.model, content="hi", max_tokens=16, stream=False, tool_stream=True)
    req.pop("stream_options", None)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("非流式 + tool_stream=true 被拒绝", is_4xx(result.status_code),
              f"status={result.status_code}（非法组合被接受时需与原厂行为一致）", soft=True)


def test_05_stream_error_not_masked_by_200(client, rec):
    """异常结束：非法模型的流式请求——4xx 或流内 error，均不得作为成功放行"""
    req = chat_req("gst-nonexistent-model-9z8x", content="hi", max_tokens=16, stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.expect("非法模型流式返回 4xx（初始即拒绝）", True, f"status={result.status_code}")
        return
    raw = result.raw_text or ""
    rec.expect("初始 200 时流内必须含 error（不能掩盖异常）",
               result.status_code == 200 and '"error"' in raw,
               f"status={result.status_code} raw[:200]={raw[:200]!r}")


def test_05_responses_stream_events(responses_client, rec):
    """Responses 流式状态机：创建/正文增量/completed 终态，计量位于 completed 事件的 response.usage，无 failed"""
    req = {"model": responses_client.model, "input": "用两句话介绍上海。",
           "max_output_tokens": 8192, "stream": True}
    result = responses_client.chat(req)
    rec.attach_result(req, result, responses_client.url, responses_client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    raw = result.raw_text or ""
    rec.expect("含创建事件 response.created", "response.created" in raw, raw[:200])
    rec.expect("含正文增量 response.output_text.delta", "response.output_text.delta" in raw, raw[:300])
    rec.expect("终态为 response.completed（非 failed/incomplete 伪装成功）",
               "response.completed" in raw and "response.failed" not in raw, raw[-300:])
    body = result.response_json or {}
    rec.expect("completed 事件的 response 含原生 usage（计量在终态事件，不逐块相加）",
               bool(body.get("usage")), f"usage={body.get('usage')}")
    usage = body.get("usage") or {}
    rec.expect("usage.total_tokens = input+output（终态计量不重复累计）",
               usage.get("total_tokens") == usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
               f"usage={usage}")


def test_05_messages_stream_events(messages_client, rec):
    """Messages 流式状态机：完整事件序列，计量位于 message_delta，无 error 事件"""
    req = {"model": messages_client.model, "max_tokens": 8192, "stream": True,
           "messages": [{"role": "user", "content": "用两句话介绍上海。"}]}
    result = messages_client.chat(req)
    rec.attach_result(req, result, messages_client.url, messages_client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    raw = result.raw_text or ""
    for ev in ("message_start", "content_block_start", "content_block_delta",
               "content_block_stop", "message_delta", "message_stop"):
        rec.expect(f"含事件 {ev}", ev in raw, f"缺少 {ev}")
    rec.expect("事件顺序正确（message_start < message_delta < message_stop）",
               raw.find("message_start") < raw.find("message_delta") < raw.find("message_stop"),
               "事件顺序异常")
    rec.expect("流内无 error 事件（初始 200 不掩盖流内错误）", '"type":"error"' not in raw and '"error":{' not in raw,
               raw[:300])
    rec.expect("message_delta 含 output_tokens 计量（按协议计量所在事件）",
               '"message_delta"' in raw and '"output_tokens"' in raw, raw[-400:])
