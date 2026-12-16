"""#3 常驻思考与推理强度：thinking.type 仅 enabled；reasoning_effort low/high/max，默认 max。

覆盖省略、合法档位、非法值及与采样/工具的组合；thinking.type=disabled 作为
接受/拒绝对照（不因 200 认定关闭生效）；核对可见思考内容、增量及有效最终回答
（只有思考不算完成任务）。low 不代表关闭。
"""

from __future__ import annotations

import pytest

from glm53selfcheck1.core.helpers import (
    BASIC_TOOLS, chat_req, is_4xx, skip_protocol, valid_tool_calls,
)

_REASONING_Q = "鸡兔同笼，共有 35 个头，94 只脚。请计算鸡和兔各有多少只。"


def _expect_thinking_and_answer(rec, result, label: str) -> None:
    rec.expect(f"{label} HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect(f"{label} 可见思考内容 reasoning_content 非空", bool(result.reasoning_content.strip()),
               f"reasoning_len={len(result.reasoning_content)}")
    rec.expect(f"{label} 有效最终回答 content 非空（只有思考不算完成）", bool(result.content.strip()),
               f"content[:80]={result.content[:80]!r}")


def test_03_thinking_default_omitted(client, rec):
    """省略 thinking：常驻思考默认启用，返回可见思考 + 有效最终回答"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "省略 thinking")


def test_03_thinking_enabled_explicit(client, rec):
    """thinking.type=enabled（契约唯一声明值）：可见思考 + 有效最终回答"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, thinking={"type": "enabled"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "enabled")


def test_03_thinking_disabled_contract_probe(client, rec):
    """thinking.type=disabled：接受/拒绝对照——拒绝或忽略均符合契约；200 不等于关闭生效"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, thinking={"type": "disabled"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.expect("disabled 被拒绝（符合仅 enabled 契约）", True,
                   f"status={result.status_code}")
        return
    rec.expect("disabled 请求响应合法（2xx）", result.ok,
               f"status={result.status_code} err={result.error}")
    if result.reasoning_content.strip():
        rec.expect("disabled 被忽略（仍返回思考，符合仅 enabled 契约）", True,
                   f"reasoning_len={len(result.reasoning_content)}")
    else:
        rec.check("disabled 未真正关闭思考", False,
                  "disabled 后无思考输出：供应商支持关闭，与「仅允许 enabled」声明不一致，需对照原厂确认", soft=True)
    rec.expect("有效最终回答 content 非空", bool(result.content.strip()))


def test_03_effort_omitted_default_max(client, rec):
    """reasoning_effort 省略（默认 max）：有效回答 + 可见思考"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "省略 effort")
    rec.extra["default_effort_note"] = "契约默认 max；响应无档位回显时以有效思考与回答为准"


@pytest.mark.parametrize("effort", ["low", "high", "max"])
def test_03_effort_valid_levels(client, rec, effort):
    """reasoning_effort 合法档位 low/high/max：均返回可见思考（low 不代表关闭）+ 有效回答"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, reasoning_effort=effort)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, f"effort={effort}")


@pytest.mark.parametrize("bad", ["medium", "ultra", "minimal", "off"])
def test_03_effort_invalid_values(client, rec, bad):
    """reasoning_effort 非法值（非 low/high/max 枚举）：应按契约拒绝 4xx"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=64, reasoning_effort=bad)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect(f"effort={bad!r} 返回 4xx（非法枚举拒绝）", is_4xx(result.status_code),
               f"status={result.status_code} body[:200]={(result.raw_text or '')[:200]!r}")


def test_03_effort_with_sampling(client, rec):
    """effort=high 与采样组合（temperature/top_p）：合法组合返回有效回答与思考"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096,
                   reasoning_effort="high", temperature=0.2, top_p=0.5)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "effort+采样")


def test_03_effort_with_tools(client, rec):
    """effort=low 与工具组合：工具调用结构合法或给出有效回答"""
    req = chat_req(client.model, content="北京今天天气怎么样？", max_tokens=2048,
                   reasoning_effort="low", tools=BASIC_TOOLS, tool_choice="auto")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    if result.tool_calls:
        ok, msg = valid_tool_calls(result.tool_calls)
        rec.expect("工具组合下 tool_calls 结构合法", ok, msg)
    else:
        rec.expect("工具组合下有效最终回答 content 非空", bool(result.content.strip()))


def test_03_thinking_stream_increments(client, rec):
    """流式：思考增量（reasoning_content delta）可见，最终回答非空且流正常终结"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, stream=True,
                   thinking={"type": "enabled"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "流式 enabled")
    rec.expect("finish_reason == stop", result.finish_reason == "stop",
               f"finish_reason={result.finish_reason}")
    rec.extra["n_chunks"] = result.n_chunks


def test_03_responses_reasoning_effort(client, rec):
    """Responses reasoning.effort 接受性探针（未交付协议，SKIPPED）"""
    skip_protocol("Responses")


def test_03_messages_effort_and_thinking(client, rec):
    """Messages output_config.effort / thinking.type/budget_tokens 接受性探针（未交付协议，SKIPPED）"""
    skip_protocol("Messages")
