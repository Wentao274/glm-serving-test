"""#9 参数及输入边界：必填缺失、null/空值、错误类型、非法枚举、数值边界、未知字段与过大请求。

GLM-5.3 Chat messages[] 至少一条，角色 system/user/assistant/tool，不能只含
system 或 assistant；工具回填须满足对应结构；合法输入不得被静默丢弃/改写/降级；
非法输入按原厂契约处理；冲突组合覆盖思考/采样/输出格式/预算。
"""

from __future__ import annotations

import pytest

from glm53selfcheck1.core.helpers import BASIC_TOOLS, chat_req, is_4xx

_Q = "Say OK and nothing else."


def _expect_4xx(rec, result, req, client, label: str) -> None:
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect(f"{label} 返回 4xx", is_4xx(result.status_code),
               f"status={result.status_code} body[:200]={(result.raw_text or '')[:200]!r}")


def test_09_messages_missing(client, rec):
    """必填缺失：请求体不含 messages → 4xx"""
    req = {"model": client.model, "max_tokens": 8}
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "messages 缺失")


def test_09_messages_null(client, rec):
    """null 值：messages=null → 4xx"""
    req = chat_req(client.model, content=_Q, max_tokens=8)
    req["messages"] = None
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "messages=null")


def test_09_messages_empty_array(client, rec):
    """空值：messages=[]（至少一条）→ 4xx"""
    req = chat_req(client.model, messages=[], max_tokens=8)
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "messages=[]")


def test_09_only_system_rejected(client, rec):
    """只含 system 消息（契约不允许）→ 4xx"""
    req = chat_req(client.model, messages=[{"role": "system", "content": "你是助手。"}], max_tokens=8)
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "仅 system")


def test_09_only_assistant_rejected(client, rec):
    """只含 assistant 消息（契约不允许）→ 4xx"""
    req = chat_req(client.model, messages=[{"role": "assistant", "content": "你好。"}], max_tokens=8)
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "仅 assistant")


def test_09_invalid_role(client, rec):
    """非法角色枚举：role=robot（合法为 system/user/assistant/tool）→ 4xx"""
    req = chat_req(client.model, messages=[{"role": "robot", "content": _Q}], max_tokens=8)
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "role=robot")


def test_09_content_wrong_type(client, rec):
    """错误类型：content 为数字而非字符串/内容块 → 4xx"""
    req = chat_req(client.model, messages=[{"role": "user", "content": 123}], max_tokens=8)
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "content=123")


def test_09_model_missing(client, rec):
    """必填缺失：不含 model → 4xx"""
    req = {"messages": [{"role": "user", "content": _Q}], "max_tokens": 8}
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "model 缺失")


def test_09_unknown_field_probe(client, rec):
    """未知字段：合法请求附带未声明字段（接受/忽略按原厂，不得影响合法输入的处理）"""
    req = chat_req(client.model, content=_Q, max_tokens=1024, gst_unknown_field="probe-value")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    if result.ok:
        rec.expect("合法输入未被降级（content 非空）", bool(result.content.strip()))
    rec.check("未知字段被拒绝", is_4xx(result.status_code),
              f"status={result.status_code}（接受/忽略时需与原厂行为一致）", soft=True)


def test_09_empty_content_probe(client, rec):
    """空字符串 content（空值边界）：接受或拒绝按原厂（soft）"""
    req = chat_req(client.model, messages=[{"role": "user", "content": ""}], max_tokens=16)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("空 content 被拒绝", is_4xx(result.status_code),
              f"status={result.status_code}", soft=True)


def test_09_consecutive_same_role_accepted(client, rec):
    """连续同角色（user+user）：合法输入组合，接受且有效回答"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "请记住数字 731。"},
        {"role": "user", "content": "我刚才让你记住的数字是什么？只回答数字。"},
    ], max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx（连续同角色不被拒绝）", result.ok,
               f"status={result.status_code} err={result.error}")
    rec.expect("有效回答 content 非空", bool(result.content.strip()))
    rec.check("历史未被丢弃（回答含 731）", "731" in result.content,
              f"content[:120]={result.content[:120]!r}", soft=True)


def test_09_tool_message_requires_call_id(client, rec):
    """工具回填结构：role=tool 缺 tool_call_id → 4xx"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": _Q},
        {"role": "tool", "content": '{"temperature": 25}'},
    ], max_tokens=8, tools=BASIC_TOOLS)
    result = client.chat(req)
    _expect_4xx(rec, result, req, client, "tool 消息缺 tool_call_id")


@pytest.mark.heavy
def test_09_oversized_request(client, rec, settings):
    """过大请求（heavy，~110 万 tokens）：超过 GLM-5.3 的 1M(1048576) 上下文应 4xx，不静默截断。

    GLM-5.3 支持 1M(1048576) 上下文。构造 ~110 万 tokens（>1048576）：
    - 返回 4xx → 通过（超过 1M 按原厂契约拒绝）；
    - 返回 200 且 prompt_tokens > 1048576 → SKIPPED：供应商接受超 1M 输入（上限超过标称），
      未触发 oversized 拒绝，记录实测接受规模；
    - 返回 200 但 prompt_tokens ≤ 1048576（被截到 1M 上限附近/以下）→ 失败：
      未按契约拒绝且静默截断降级。
    """
    if not settings.include_heavy:
        pytest.skip("需 --include-heavy 运行（#9 oversized ~110 万 tokens 高消耗门控）")
    from cache_ttl.core.prompts import build_warm_prompt, new_nonce, redact_request

    target = 1100000  # > 1M(1048576)
    rec.extra["context_note"] = "GLM-5.3 支持 1M(1048576) 上下文；oversized 构造 ~110 万 tokens（>1048576）"
    big = build_warm_prompt(target, new_nonce())
    req = chat_req(client.model, content=big, max_tokens=1)
    result = client.chat(req, timeout=600)
    rec.attach_result(redact_request(req), result, client.chat_completions_url, client.masked_headers())
    pt = (result.usage or {}).get("prompt_tokens", 0)
    rec.extra["probes"] = [{"target_tokens": target, "input_chars": len(big),
                            "status": result.status_code, "prompt_tokens": pt}]
    if is_4xx(result.status_code):
        rec.expect("超过 1M 上下文返回 4xx（过大请求按原厂契约拒绝）", True,
                   f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")
        return
    rec.expect("请求响应为合法终态（非 5xx/传输错误）", result.ok,
               f"status={result.status_code} err={result.error}")
    if pt > 1048576:
        pytest.skip(
            f"供应商完整接受 {pt} tokens（>1M 标称 1048576），未触发 oversized 拒绝："
            f"实际上限超过 GLM-5.3 标称 1M，无法构造有效 oversize 样本（非缺陷，能力超过标称）"
        )
    rec.expect("超过 1M(1048576) 的请求应返回 4xx（不得静默截断到 1M 上限）",
               is_4xx(result.status_code),
               f"status={result.status_code} prompt_tokens={pt}（输入目标 {target} tokens，"
               f"被接受/截断到 ≤1M，未按原厂契约拒绝，构成静默截断降级）")


def test_09_conflict_thinking_disabled_with_effort(client, rec):
    """冲突组合：thinking.type=disabled + reasoning_effort=low（按原厂行为，soft）"""
    req = chat_req(client.model, content=_Q, max_tokens=512,
                   thinking={"type": "disabled"}, reasoning_effort="low")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("disabled+effort 冲突被拒绝", is_4xx(result.status_code),
              f"status={result.status_code}（接受时需与原厂行为一致）", soft=True)


def test_09_json_with_tiny_budget(client, rec):
    """冲突组合：json_object + max_tokens=8（预算耗尽）→ finish=length，不得伪装成功"""
    req = chat_req(client.model, content='请输出 JSON：{"a": 1, "b": 2, "c": 3}',
                   max_tokens=8, response_format={"type": "json_object"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("预算耗尽 finish_reason=length", result.finish_reason == "length",
               f"finish_reason={result.finish_reason}")
