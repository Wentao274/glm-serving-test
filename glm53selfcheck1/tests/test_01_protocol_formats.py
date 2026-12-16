"""#1 三协议与响应格式：按交付范围分别验证 Chat、Responses、Messages 的流式与非流式。

本次交付范围为 GLM-5.3 Chat Completions；Responses/Messages 未交付，按文档要求
事前确认不适用并 SKIPPED 记录（不以 Chat 结果替代）。
Chat 核对：messages[] → choices[].message、角色、内容类型、模型回显、结束状态与错误包装。
"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import chat_req, error_body_info, is_4xx, skip_protocol

_FINISH_REASONS = {"stop", "length", "tool_calls", "content_filter"}


def test_01_chat_nonstream_format(client, rec):
    """Chat 非流式：messages[] → choices[].message，角色/内容类型/模型回显/结束状态完整"""
    req = chat_req(client.model, content="用一句话介绍你自己。", max_tokens=1024)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    body = result.response_json or {}
    choices = body.get("choices") or []
    rec.expect("choices[] 非空", bool(choices), f"body keys={list(body)}")
    msg = (choices[0].get("message") or {}) if choices else {}
    rec.expect("choices[0].message.role == assistant", msg.get("role") == "assistant",
               f"role={msg.get('role')!r}")
    rec.expect("message.content 为非空字符串（文本内容类型）",
               isinstance(msg.get("content"), str) and bool(msg.get("content").strip()),
               f"type={type(msg.get('content')).__name__}")
    rec.expect("模型回显与请求一致", body.get("model") == client.model,
               f"echo={body.get('model')!r}")
    rec.expect("结束状态 finish_reason 为原生枚举", body.get("choices", [{}])[0].get("finish_reason") in _FINISH_REASONS,
               f"finish_reason={body.get('choices', [{}])[0].get('finish_reason')!r}")
    rec.expect("响应对象 object=chat.completion 且含 id/created",
               body.get("object") == "chat.completion" and bool(body.get("id")) and bool(body.get("created")),
               f"object={body.get('object')!r} id={body.get('id')!r}")
    rec.extra["final_url"] = client.chat_completions_url
    rec.extra["model_echo"] = body.get("model")


def test_01_chat_stream_format(client, rec):
    """Chat 流式：SSE data 序列、choices[].delta、finish_reason 与 data: [DONE] 终结"""
    req = chat_req(client.model, content="用一句话介绍你自己。", max_tokens=1024, stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("SSE 含 data 行", "data:" in (result.raw_text or ""), f"n_chunks={result.n_chunks}")
    rec.expect("流式重组 content 非空", bool(result.content.strip()))
    rec.expect("结束状态 finish_reason 为原生枚举", result.finish_reason in _FINISH_REASONS,
               f"finish_reason={result.finish_reason!r}")
    rec.expect("流以 data: [DONE] 终结", "data: [DONE]" in (result.raw_text or ""),
               "raw tail=" + (result.raw_text or "")[-120:])
    ct = (result.response_headers or {}).get("content-type", "")
    rec.expect("Content-Type 为 text/event-stream", "text/event-stream" in ct, f"content-type={ct!r}")


def test_01_chat_error_wrapper(client, rec):
    """Chat 错误包装：非法模型请求返回原生结构化 error（保留原始文案与字段）"""
    req = chat_req("gst-nonexistent-model-9z8x", content="hi", max_tokens=8)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("返回 4xx（模型标识错误）", is_4xx(result.status_code), f"status={result.status_code}")
    ok, detail = error_body_info(result)
    rec.expect("原生错误结构含 error.message/type/code", ok, detail)


def test_01_responses_nonstream(client, rec):
    """Responses 非流式：input/instructions → output[]（未交付协议，SKIPPED）"""
    skip_protocol("Responses")


def test_01_responses_stream(client, rec):
    """Responses 流式：创建事件/增量/终态（未交付协议，SKIPPED）"""
    skip_protocol("Responses")


def test_01_messages_nonstream(client, rec):
    """Messages 非流式：messages[]/system → content[]（未交付协议，SKIPPED）"""
    skip_protocol("Messages")


def test_01_messages_stream(client, rec):
    """Messages 流式：message_start/内容块/message_stop（未交付协议，SKIPPED）"""
    skip_protocol("Messages")
